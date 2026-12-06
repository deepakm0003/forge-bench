"""Parse model output: SEARCH/REPLACE edit blocks, fenced files and JSON.

Edit block format (robust for large files - the model never rewrites a whole
3,800-line module)::

    FILE: src/click/core.py
    <<<<<<< SEARCH
    exact existing lines
    =======
    replacement lines
    >>>>>>> REPLACE

A SEARCH block must match exactly once; otherwise the edit is rejected and
the error is fed back to the model in the next repair round.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

BLOCK_RE = re.compile(
    r"FILE:\s*(?P<file>\S+)\s*\n<<<<<<< SEARCH\n(?P<search>.*?)\n?=======\n(?P<replace>.*?)\n?>>>>>>> REPLACE",
    re.S,
)


@dataclass
class Edit:
    file: str
    search: str
    replace: str


XML_FILE_RE = re.compile(r"<file>\s*(?P<file>\S+?)\s*</file>(?P<body>.*?)(?=<file>|\Z)", re.S)
XML_PAIR_RE = re.compile(r"<search>\n?(?P<search>.*?)\n?</search>\s*<replace>\n?(?P<replace>.*?)\n?</replace>", re.S)


def parse_edits(text: str) -> list[Edit]:
    """Accept the documented SEARCH/REPLACE format, and the XML-ish
    <file>/<search>/<replace> variant some models fall back to."""
    edits = [Edit(m["file"], m["search"], m["replace"]) for m in BLOCK_RE.finditer(text)]
    if not edits:
        for fm in XML_FILE_RE.finditer(text):
            for pm in XML_PAIR_RE.finditer(fm["body"]):
                edits.append(Edit(fm["file"], pm["search"], pm["replace"]))
    return edits


def apply_edits(root: Path, edits: list[Edit], allowed_prefix: str) -> list[str]:
    errors = []
    for e in edits:
        if not e.file.startswith(allowed_prefix):
            errors.append(f"{e.file}: edits are only allowed under {allowed_prefix}")
            continue
        path = root / e.file
        if not e.search.strip():
            if path.exists():
                errors.append(f"{e.file}: empty SEARCH only allowed for new files")
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(e.replace + "\n", encoding="utf-8", newline="\n")
            continue
        if not path.exists():
            errors.append(f"{e.file}: file does not exist")
            continue
        text = path.read_text(encoding="utf-8")
        count = text.count(e.search)
        if count != 1:
            errors.append(f"{e.file}: SEARCH block matched {count} times (must be exactly 1):\n{e.search[:300]}")
            continue
        path.write_text(text.replace(e.search, e.replace, 1), encoding="utf-8", newline="\n")
    return errors


def extract_fenced(text: str, lang: str | None = None) -> list[str]:
    pattern = r"```" + (re.escape(lang) if lang else r"[\w+-]*") + r"\s*\n(.*?)```"
    return [m.strip("\n") + "\n" for m in re.findall(pattern, text, flags=re.S)]


def extract_json(text: str):
    blocks = extract_fenced(text, "json")
    candidates = blocks + [text]
    for c in candidates:
        try:
            return json.loads(c)
        except ValueError:
            m = re.search(r"(\[.*\]|\{.*\})", c, flags=re.S)
            if m:
                try:
                    return json.loads(m.group(1))
                except ValueError:
                    continue
    raise ValueError("no JSON found in model output")


def extract_section(text: str, name: str) -> str | None:
    """Return the body of a `<name>...</name>` tagged section."""
    m = re.search(rf"<{name}>\s*(.*?)\s*</{name}>", text, flags=re.S)
    return m.group(1).strip() + "\n" if m else None

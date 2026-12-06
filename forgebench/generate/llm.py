"""Model backends for the generative stage, with a content-addressed cache.

Backends (select with ``--backend`` or ``FORGE_BACKEND``):

* ``anthropic``   Anthropic Messages API (``ANTHROPIC_API_KEY``, optional
                  ``ANTHROPIC_BASE_URL``).  Default model ``claude-opus-5-5``.
* ``openai``      Any OpenAI-compatible Chat Completions endpoint
                  (``OPENAI_API_KEY`` + ``OPENAI_BASE_URL``) - OpenAI, Gemini
                  (``https://generativelanguage.googleapis.com/v1beta/openai``),
                  OpenRouter, Groq, vLLM, Ollama ...
* ``claude-code`` The Claude Code CLI in headless mode (``claude -p``); can
                  also run *agentically* inside a worktree (edits files itself).
* ``replay``      Cache only - reproduces a previous run byte-for-byte and
                  fails on a cache miss.  Makes generation repeatable for judges.

Every request/response pair is stored under ``.work/llm-cache/<sha256>.json``
(key = backend-independent hash of model + system + prompt), so re-running the
pipeline never re-pays for identical calls and runs can be audited.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ..config import WORK_DIR

CACHE_DIR = WORK_DIR / "llm-cache"


class LLMError(RuntimeError):
    pass


@dataclass
class LLM:
    backend: str
    model: str
    temperature: float = 0.2
    max_tokens: int = 32000
    calls: int = 0
    cache_hits: int = 0

    # ----------------------------------------------------------- public
    def complete(self, system: str, prompt: str, *, tag: str = "") -> str:
        key = hashlib.sha256(json.dumps([self.model, system, prompt]).encode()).hexdigest()
        path = CACHE_DIR / f"{key}.json"
        if path.exists():
            self.cache_hits += 1
            return json.loads(path.read_text(encoding="utf-8"))["response"]
        if self.backend == "replay":
            raise LLMError(f"replay cache miss for {tag or key[:12]}")
        start = time.monotonic()
        text = self._dispatch(system, prompt)
        self.calls += 1
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "tag": tag, "backend": self.backend, "model": self.model,
            "seconds": round(time.monotonic() - start, 1),
            "system": system, "prompt": prompt, "response": text,
        }, indent=1), encoding="utf-8")
        return text

    def agentic_edit(self, worktree: Path, prompt: str, *, tag: str = "") -> str:
        """Let a coding agent edit files in `worktree` directly (claude-code only)."""
        if self.backend != "claude-code":
            raise LLMError("agentic editing requires the claude-code backend")
        exe = shutil.which("claude") or "claude"
        cmd = [exe, "-p", "--output-format", "json", "--permission-mode", "acceptEdits",
               "--allowedTools", "Read,Edit,Write,Glob,Grep", "--model", self.model]
        proc = subprocess.run(cmd, input=prompt, cwd=worktree, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=1800)
        self.calls += 1
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            raise LLMError(f"claude-code returned non-JSON output: {proc.stdout[-500:]} {proc.stderr[-500:]}")
        if data.get("is_error"):
            raise LLMError(f"claude-code error: {data.get('result')}")
        return data.get("result", "")

    # ---------------------------------------------------------- backends
    def _dispatch(self, system: str, prompt: str) -> str:
        if self.backend == "anthropic":
            return self._anthropic(system, prompt)
        if self.backend == "openai":
            return self._openai(system, prompt)
        if self.backend == "claude-code":
            return self._claude_code(system, prompt)
        raise LLMError(f"unknown backend {self.backend!r}")

    def _post(self, url: str, headers: dict, payload: dict, retries: int = 4) -> dict:
        body = json.dumps(payload).encode()
        for attempt in range(retries):
            req = urllib.request.Request(url, data=body, headers={"content-type": "application/json", **headers})
            try:
                with urllib.request.urlopen(req, timeout=600) as resp:
                    return json.loads(resp.read().decode())
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace")[:500]
                if exc.code in (429, 500, 502, 503, 529) and attempt < retries - 1:
                    time.sleep(2 ** attempt * 5)
                    continue
                raise LLMError(f"HTTP {exc.code} from {url}: {detail}") from None
            except urllib.error.URLError as exc:
                if attempt < retries - 1:
                    time.sleep(2 ** attempt * 5)
                    continue
                raise LLMError(f"cannot reach {url}: {exc}") from None
        raise LLMError("unreachable")

    def _anthropic(self, system: str, prompt: str) -> str:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        base = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
        data = self._post(
            f"{base}/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            {"model": self.model, "max_tokens": self.max_tokens, "temperature": self.temperature,
             "system": system, "messages": [{"role": "user", "content": prompt}]},
        )
        return "".join(block.get("text", "") for block in data.get("content", []))

    def _openai(self, system: str, prompt: str) -> str:
        key = os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise LLMError("OPENAI_API_KEY (or GEMINI_API_KEY) is not set")
        base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        payload = {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
        if "gemini" in self.model:
            # Hidden "thinking" tokens count against max_tokens on Gemini; keep
            # reasoning short so the visible answer is never truncated.
            payload["reasoning_effort"] = os.environ.get("FORGE_REASONING_EFFORT", "low")
        data = self._post(f"{base}/chat/completions", {"authorization": f"Bearer {key}"}, payload)
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise LLMError(f"model output truncated at max_tokens={self.max_tokens}")
        return choice["message"]["content"]

    def _claude_code(self, system: str, prompt: str) -> str:
        exe = shutil.which("claude")
        if not exe:
            raise LLMError("claude CLI not found on PATH")
        cmd = [exe, "-p", "--output-format", "json", "--model", self.model,
               "--append-system-prompt", system, "--allowedTools", ""]
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=1800)
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            raise LLMError(f"claude-code returned non-JSON output: {proc.stdout[-500:]} {proc.stderr[-500:]}")
        if data.get("is_error"):
            raise LLMError(f"claude-code error: {data.get('result')}")
        return data.get("result", "")


DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "claude-code": "claude-opus-5-5",
    "openai": "gpt-5",
    "replay": "claude-opus-5-5",
}


def make_llm(backend: str | None = None, model: str | None = None) -> LLM:
    backend = backend or os.environ.get("FORGE_BACKEND") or "anthropic"
    model = model or os.environ.get("FORGE_MODEL") or DEFAULT_MODELS.get(backend, "claude-opus-5-5")
    return LLM(backend=backend, model=model)

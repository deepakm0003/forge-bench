# Response files: read command-line arguments from `@file`

Long command lines are hard to share, version and reuse, and Windows limits
command-line length. Many tools (`gcc`, `javac`, `msbuild`, Python's
`argparse` with `fromfile_prefix_chars`) support **response files**: a token
like `@args.txt` is replaced by the arguments stored in that file. Add opt-in
response-file support to Click.

## Public API

- `click.Context.__init__` accepts a new keyword argument
  `response_file_prefix: str | None = None`, stored as
  `ctx.response_file_prefix`. Like `show_default`, if it is not given (or
  `None`), a context inherits the value from its parent context.
- As with every context argument, it can be set through
  `context_settings={"response_file_prefix": "@"}` on a command or group, or
  passed as an extra keyword argument to `Command.main()` /
  `CliRunner.invoke()`.
- When the prefix is `None` (the default) or empty, behaviour is unchanged.

## Where expansion happens

Expansion happens in `Command.make_context()`, after the context has been
created and **before** the arguments are parsed, and only:

- for a **top-level** context (no parent context). The whole command line,
  including the tokens destined for subcommands, is expanded **exactly once**
  there. Subcommand contexts never expand again, even if their own
  `context_settings` set a prefix.
- when not doing resilient parsing (`ctx.resilient_parsing` is false, as
  during shell completion).

## Expansion rules

With prefix `P` (any non-empty string, e.g. `"@"` or `"+@"`), the tokens are
processed left to right:

1. A token equal to `--` stops expansion. This token and every following
   token, whether from the command line or from a response file being
   expanded, are passed through unchanged.
2. A token starting with `P` twice (e.g. `@@user`) is an escaped literal: one
   `P` is removed (`@user`), and the result is not expanded further.
3. A token equal to `P` alone is passed through unchanged.
4. Any other token starting with `P` names a response file: the path is the
   rest of the token, relative to the current working directory. The token
   is replaced, in place, by the arguments read from that file:
   - the file is read as UTF-8 text;
   - each line is one argument, with leading and trailing whitespace
     (including `\r`) removed. Spaces inside a line are kept, so
     `Alice Smith` is a single argument;
   - empty lines, and lines whose stripped text starts with `#`, are ignored;
   - the resulting arguments go through these same rules, so response files
     can reference other response files (`@other.txt`), contain escaped
     literals (`@@x`) or contain `--`.
5. All other tokens are passed through unchanged.

The same file may be used several times on one command line.

## Errors

Both raise `click.UsageError` (exit code 2) with the top-level context. In
the messages, `<path>` is the path as written after the prefix, formatted
with `repr()`:

- If the file cannot be opened or read (missing, a directory, unreadable):
  `Could not read response file '<path>'.`
- If a response file includes itself, directly or indirectly (compare files by
  `os.path.realpath`): `Response file '<path>' includes itself recursively.`
  Here `<path>` is the token that would start the cycle again.

## Notes

- Do not change any other parsing behaviour; keep the existing test-suite
  passing. Only use standard-library modules Click already imports.

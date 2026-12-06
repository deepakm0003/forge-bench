# Declarative dependency rules between options: `requires` and `conflicts_with`

CLI authors regularly need rules such as "`--output` only makes sense together
with `--format`" or "`--quiet` cannot be combined with `--verbose`". In Click
today, every project re-implements these checks by hand inside its callbacks,
with inconsistent error messages. Add first-class support to `click.Option`.

## Public API

`click.Option` (and so `@click.option(...)`) accepts two new keyword arguments:

- `requires`: the **name** of another parameter of the same command, or a
  sequence of names. Whenever this option is provided, each named parameter
  must also be provided.
- `conflicts_with`: a name or a sequence of names of parameters of the same
  command that must **not** be provided together with this option.

Names are parameter *names* (the Python identifier, e.g. `"token_file"` for
`--token-file`), not option strings. A name may refer to an `Option` or an
`Argument`.

The values are stored on the option as tuples, in the given order:

```python
opt = click.Option(["--a"], requires="b", conflicts_with=["c", "d"])
opt.requires == ("b",)
opt.conflicts_with == ("c", "d")
click.Option(["--x"]).requires == ()   # default: empty tuple (same for conflicts_with)
```

## What "provided" means

A parameter counts as provided only if its value came from the **command line**,
an **environment variable** or an interactive **prompt**, i.e.
`ctx.get_parameter_source(name)` is `ParameterSource.COMMANDLINE`,
`ParameterSource.ENVIRONMENT` or `ParameterSource.PROMPT`. Values coming from
the parameter's `default` or from the context's `default_map` do **not** count.

## When and how rules are checked

- Rules are checked while the command parses its arguments, **after** all of
  its parameters have been processed (so environment variables and prompts
  have already been resolved) and before the command callback runs. If a
  rule is violated, the callback is not invoked.
- Nothing is checked during resilient parsing (`ctx.resilient_parsing`,
  used by shell completion), not even unknown names (see below).
- Eager options such as `--help` keep working even if the other given options
  violate a rule.
- Options are examined in **declaration order** (the order of
  `command.get_params(ctx)`). For each option that was provided, its
  `requires` names are checked first (in the order given), then its
  `conflicts_with` names (in the order given). The **first** violation is
  reported. The order of the tokens on the command line does not matter.
  A conflict is reported by the option that declares it.

## Errors

A violation raises `click.UsageError` (exit code 2, with the usual usage line
and `Error:` prefix). The message uses each parameter's
`get_error_hint(ctx)`, exactly:

- requires: `{option} cannot be used without {other}.`
  e.g. `'-o' / '--output' cannot be used without '--fmt'.`
- conflicts: `{option} cannot be used together with {other}.`
  e.g. `'--quiet' cannot be used together with '--verbose'.`

For an optional argument named `src` (`required=False`), `get_error_hint`
returns `'[SRC]'`, e.g. `'--recursive' cannot be used without '[SRC]'.`

If a `requires` or `conflicts_with` entry does not match the name of any
parameter of the command, parsing raises
`TypeError("Option '<name>' references unknown parameter '<other>'.")`, where
both names are the parameter names. This check happens whenever the command
parses its arguments (outside resilient parsing), before any rule is checked,
even if the option was not given.

## Notes

- Works for commands nested in groups (each command checks its own options).
- Existing behaviour must not change for options that do not use the new
  arguments; keep the existing test-suite passing.

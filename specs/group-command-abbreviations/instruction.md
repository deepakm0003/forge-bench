# Unambiguous subcommand abbreviations for `click.Group`

Tools like `git`, `pip` and `hg` users are used to typing a short prefix of a
subcommand (`mycli stat` for `mycli status`). Click's documentation shows how
to hand-roll an "aliased group" for this, but every project copies that
recipe. Add built-in, opt-in support for abbreviated subcommand names.

## Public API

- `click.Group.__init__` accepts a new keyword argument
  `allow_abbreviations: bool = False`, stored as the attribute
  `group.allow_abbreviations`. Because group decorators forward their keyword
  arguments, `@click.group(allow_abbreviations=True)` and
  `@parent.group(allow_abbreviations=True)` work as well.
- The setting applies only to the group it is set on. It is **not**
  inherited by nested groups.

## Resolution rules

Abbreviation is part of `Group.resolve_command(ctx, args)`, so plain, nested
and `chain=True` groups all behave the same way. For the first token of
`args`:

1. An exact name, including the existing `ctx.token_normalize_func`
   fallback, always wins. Behaviour is unchanged when an exact match exists,
   even if the token is also a prefix of other names (`st` runs `st`, not `start`).
2. Otherwise, if `allow_abbreviations` is true and the token is not empty,
   collect every **visible** subcommand whose name starts with the token.
   Use `self.list_commands(ctx)` / `self.get_command(ctx, name)`, so lazily
   loaded groups work. **Hidden** commands never take part in abbreviation
   matching, though they can still be invoked by their exact name.
   If the context has a `token_normalize_func`, it is applied to the token
   and to each subcommand name before comparing.
3. If exactly **one** subcommand matches, resolve to it. `resolve_command`
   returns the subcommand's **full registered name**, so `ctx.info_name` of
   the subcommand context and `ctx.invoked_subcommand` of the group are the
   full name, not the prefix. Remaining arguments are forwarded unchanged.
4. If **several** subcommands match, raise `click.UsageError` (exit code 2)
   with the message
   `Ambiguous command '<token>'. Could be: <name1>, <name2>.`, listing the
   matching full names sorted alphabetically and separated by `, `, e.g.
   `Ambiguous command 'sta'. Could be: start, status.` Here `<token>` is the
   token as typed by the user, formatted with `repr()` as in the example.
   During resilient parsing (`ctx.resilient_parsing`, used by shell
   completion) do not raise: resolve to no command instead.
5. If **nothing** matches, the existing `NoSuchCommand` error
   (`No such command '<token>'.`, possibly followed by Click's existing
   "Did you mean ...?" suggestion) is raised unchanged.

## Notes

- Groups without `allow_abbreviations=True` must behave exactly as before.
- Keep the existing test-suite passing.

# Group subcommands into named sections in help output

Large CLIs (`docker`, `kubectl`, `gh`) don't dump every subcommand under one
"Commands" heading. They organise them into sections such as "Management
Commands" or "Database". In Click every subcommand is listed in a single
"Commands" section. Add a way to assign subcommands to named help sections,
and to control the order of those sections.

## Public API

1. `click.Command.__init__` accepts a new keyword argument
   `help_section: str | None = None`, stored as `command.help_section`.
   Because `Group` subclasses `Command` and the decorators forward keyword
   arguments, `@click.command(help_section=...)`, `@group.command(help_section=...)`
   and `@group.group(help_section=...)` all work.
2. `click.Group.__init__` accepts a new keyword argument
   `section_order: Sequence[str] | None = None`, stored as
   `group.section_order`, always a **tuple** (`()` when not given).

## Help output (`Group.format_commands`)

When a group formats its subcommand listing:

- Visible subcommands are taken, as today, from `self.list_commands(ctx)` /
  `self.get_command(ctx, name)`, skipping hidden ones, and keep that order
  inside each section.
- Subcommands whose `help_section` is `None` go into the default section,
  headed **`Commands`**, exactly as today.
- Each distinct non-`None` `help_section` value becomes its own section, using
  that string as the heading (e.g. `Database:`), written with
  `formatter.section(...)` and `formatter.write_dl(...)` like the default
  section. Column alignment is therefore computed per section.
- **Section order:**
  1. the default `Commands` section always comes first;
  2. then the sections named in the group's `section_order`, in that order
     (names that no visible subcommand uses are ignored);
  3. then all remaining sections, in order of their **first appearance** in the
     `list_commands` order.
- A section without any visible subcommand (including the default section) is
  not printed at all. If all visible subcommands have a custom section, there is no
  `Commands:` heading.
- The short-help truncation limit is computed as before, from the longest
  visible subcommand name across all sections.
- If no subcommand uses `help_section`, the output must be byte-for-byte
  identical to the current output.

`section_order` only affects the group it is set on. A nested group uses its
own `section_order` for its own help page. `CommandCollection` inherits the
behaviour automatically.

## Example

```python
@click.group()
def cli(): ...

@cli.command(help_section="Database")
def migrate(): """Run migrations."""

@cli.command()
def serve(): """Start the server."""

@cli.command(help_section="Admin")
def users(): """Manage users."""
```

`cli --help` lists:

```
Commands:
  serve  Start the server.

Database:
  migrate  Run migrations.

Admin:
  users  Manage users.
```

With `@click.group(section_order=["Admin"])`, the `Admin` section comes
before `Database`.

## Notes

- Do not change `to_info_dict()` output; keep the existing test-suite passing.

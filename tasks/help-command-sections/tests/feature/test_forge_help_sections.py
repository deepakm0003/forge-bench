"""Hidden feature tests: grouping subcommands into help sections."""

import click
from click.testing import CliRunner


def _sections(help_text):
    """Parse a help page into an ordered list of (heading, [command names])
    for every section after "Options"."""
    sections = []
    current = None
    for line in help_text.splitlines():
        if line and not line.startswith(" ") and line.endswith(":"):
            current = (line[:-1], [])
            sections.append(current)
        elif current is not None and line.startswith("  ") and line.strip():
            current[1].append(line.split()[0])
    return [s for s in sections if s[0] not in ("Options", "Usage")]


def _help(cli, args=("--help",)):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == 0, result.output
    return result.output


def _app(**group_kwargs):
    @click.group(**group_kwargs)
    def cli():
        """Ops tool."""

    @cli.command(help_section="Database")
    def migrate():
        """Run migrations."""

    @cli.command()
    def serve():
        """Start the server."""

    @cli.command(help_section="Database")
    def dump():
        """Dump the database."""

    @cli.command(help_section="Admin")
    def users():
        """Manage users."""

    @cli.command()
    def version():
        """Show the version."""

    return cli


def test_attribute_defaults():
    assert click.Command("x").help_section is None
    assert click.Command("x", help_section="Tools").help_section == "Tools"
    assert click.Group().section_order == ()
    assert click.Group(section_order=["B", "A"]).section_order == ("B", "A")


def test_decorators_forward_help_section():
    @click.command(help_section="Misc")
    def a():
        pass

    @click.group(help_section="Groups")
    def g():
        pass

    assert a.help_section == "Misc"
    assert g.help_section == "Groups"


def test_default_section_first_then_first_appearance():
    assert _sections(_help(_app())) == [
        ("Commands", ["serve", "version"]),
        ("Database", ["dump", "migrate"]),
        ("Admin", ["users"]),
    ]


def test_help_text_is_still_shown_in_sections():
    output = _help(_app())
    db_index = output.index("Database:")
    assert output.index("dump", db_index) < output.index("Dump the database.", db_index)
    assert "Run migrations." in output[db_index:]


def test_default_section_omitted_when_every_command_has_a_section():
    @click.group()
    def cli():
        pass

    @cli.command(help_section="Build")
    def compile():
        """Compile."""

    @cli.command(help_section="Build")
    def link():
        """Link."""

    output = _help(cli)
    assert "Commands:" not in output
    assert _sections(output) == [("Build", ["compile", "link"])]


def test_hidden_commands_are_excluded_and_empty_sections_dropped():
    @click.group()
    def cli():
        pass

    @cli.command()
    def run():
        """Run."""

    @cli.command(help_section="Internal", hidden=True)
    def debug():
        """Debug."""

    @cli.command(help_section="Tools", hidden=True)
    def secret():
        """Secret."""

    @cli.command(help_section="Tools")
    def fmt():
        """Format."""

    output = _help(cli)
    assert "Internal:" not in output
    assert _sections(output) == [("Commands", ["run"]), ("Tools", ["fmt"])]


def test_section_order_controls_custom_sections():
    sections = _sections(_help(_app(section_order=["Admin", "Database"])))
    assert [name for name, _ in sections] == ["Commands", "Admin", "Database"]


def test_section_order_partial_and_unknown_names():
    @click.group(section_order=["Zeta", "does-not-exist"])
    def cli():
        pass

    @cli.command(help_section="Alpha")
    def a():
        pass

    @cli.command(help_section="Beta")
    def b():
        pass

    @cli.command(help_section="Zeta")
    def z():
        pass

    @cli.command()
    def plain():
        pass

    sections = _sections(_help(cli))
    assert sections == [
        ("Commands", ["plain"]),
        ("Zeta", ["z"]),
        ("Alpha", ["a"]),
        ("Beta", ["b"]),
    ]


def test_default_section_cannot_be_reordered():
    sections = _sections(_help(_app(section_order=["Admin"])))
    assert sections[0][0] == "Commands"


def test_subgroups_can_have_sections_and_their_own_order():
    @click.group()
    def cli():
        pass

    @cli.group(help_section="Infra", section_order=["Danger"])
    def cluster():
        """Manage clusters."""

    @cluster.command(help_section="Safe")
    def status():
        pass

    @cluster.command(help_section="Danger")
    def destroy():
        pass

    @cli.command()
    def init():
        pass

    assert _sections(_help(cli)) == [("Commands", ["init"]), ("Infra", ["cluster"])]
    assert _sections(_help(cli, ["cluster", "--help"])) == [
        ("Danger", ["destroy"]),
        ("Safe", ["status"]),
    ]


def test_custom_list_commands_order_is_respected():
    class OrderedGroup(click.Group):
        def list_commands(self, ctx):
            return list(self.commands)

    @click.group(cls=OrderedGroup)
    def cli():
        pass

    @cli.command(help_section="Second")
    def zeta():
        pass

    @cli.command(help_section="First")
    def alpha():
        pass

    @cli.command(help_section="Second")
    def beta():
        pass

    assert _sections(_help(cli)) == [("Second", ["zeta", "beta"]), ("First", ["alpha"])]


def test_command_collection_uses_sections():
    @click.group()
    def g1():
        pass

    @g1.command(help_section="Data")
    def load():
        pass

    @click.group()
    def g2():
        pass

    @g2.command()
    def ping():
        pass

    cli = click.CommandCollection(sources=[g1, g2])
    assert _sections(_help(cli)) == [("Commands", ["ping"]), ("Data", ["load"])]


def test_columns_are_aligned_per_section():
    @click.group()
    def cli():
        pass

    @cli.command(help_section="S")
    def a():
        """Short name."""

    @cli.command(help_section="S")
    def much_longer_name():
        """Long name."""

    output = _help(cli)
    lines = [l for l in output.splitlines() if l.startswith("  a ") or l.startswith("  much")]
    assert lines[0].index("Short name.") == lines[1].index("Long name.")

"""Hidden feature tests: Option(requires=..., conflicts_with=...)."""

import pytest

import click
from click.testing import CliRunner


def _export_cli():
    @click.command()
    @click.option("-o", "--output", requires="fmt", help="Output file.")
    @click.option("--fmt", envvar="EXPORT_FMT", default="json", show_default=True)
    @click.option("--quiet", is_flag=True, conflicts_with=["verbose", "debug"])
    @click.option("--verbose", is_flag=True)
    @click.option("--debug", is_flag=True)
    def cli(output, fmt, quiet, verbose, debug):
        click.echo(f"output={output} fmt={fmt} quiet={quiet} verbose={verbose} debug={debug}")

    return cli


def _last_line(result):
    return result.output.strip().splitlines()[-1]


def test_attributes_are_normalized_to_tuples():
    opt = click.Option(["--a"], requires="b", conflicts_with=["c", "d"])
    assert opt.requires == ("b",)
    assert opt.conflicts_with == ("c", "d")
    plain = click.Option(["--x"])
    assert plain.requires == ()
    assert plain.conflicts_with == ()


def test_no_options_is_fine():
    result = CliRunner().invoke(_export_cli(), [])
    assert result.exit_code == 0, result.output
    assert result.output == "output=None fmt=json quiet=False verbose=False debug=False\n"


def test_requires_satisfied():
    result = CliRunner().invoke(_export_cli(), ["-o", "out.txt", "--fmt", "csv"])
    assert result.exit_code == 0, result.output
    assert "output=out.txt fmt=csv" in result.output


def test_requires_violated_default_does_not_count():
    result = CliRunner().invoke(_export_cli(), ["--output", "out.txt"])
    assert result.exit_code == 2
    assert _last_line(result) == "Error: '-o' / '--output' cannot be used without '--fmt'."
    assert "Usage:" in result.output


def test_requires_satisfied_by_environment_variable():
    result = CliRunner().invoke(_export_cli(), ["-o", "x"], env={"EXPORT_FMT": "yaml"})
    assert result.exit_code == 0, result.output
    assert "fmt=yaml" in result.output


def test_requires_not_satisfied_by_default_map():
    result = CliRunner().invoke(
        _export_cli(), ["-o", "x"], default_map={"fmt": "toml"}
    )
    assert result.exit_code == 2
    assert "cannot be used without '--fmt'" in result.output


@pytest.mark.parametrize("other", ["--verbose", "--debug"])
def test_conflicts_violated(other):
    result = CliRunner().invoke(_export_cli(), ["--quiet", other])
    assert result.exit_code == 2
    assert _last_line(result) == f"Error: '--quiet' cannot be used together with '{other}'."


def test_conflict_reported_regardless_of_command_line_order():
    result = CliRunner().invoke(_export_cli(), ["--verbose", "--quiet"])
    assert result.exit_code == 2
    assert _last_line(result) == "Error: '--quiet' cannot be used together with '--verbose'."


def test_non_conflicting_combination_allowed():
    result = CliRunner().invoke(_export_cli(), ["--verbose", "--debug"])
    assert result.exit_code == 0, result.output


def test_conflict_with_environment_variable():
    @click.command()
    @click.option("--token", envvar="TOKEN", conflicts_with="token_file")
    @click.option("--token-file")
    def cli(token, token_file):
        click.echo("ok")

    result = CliRunner().invoke(cli, ["--token-file", "t.txt"], env={"TOKEN": "s3cr3t"})
    assert result.exit_code == 2
    assert _last_line(result) == "Error: '--token' cannot be used together with '--token-file'."


def test_requires_an_argument_uses_its_error_hint():
    @click.command()
    @click.option("--recursive", is_flag=True, requires="src")
    @click.argument("src", required=False)
    def cli(recursive, src):
        click.echo("ok")

    runner = CliRunner()
    assert runner.invoke(cli, ["--recursive", "dir"]).exit_code == 0
    result = runner.invoke(cli, ["--recursive"])
    assert result.exit_code == 2
    assert _last_line(result) == "Error: '--recursive' cannot be used without '[SRC]'."


def test_first_violation_in_declaration_order_is_reported():
    @click.command()
    @click.option("--a", is_flag=True, requires="b")
    @click.option("--b", is_flag=True)
    @click.option("--c", is_flag=True, conflicts_with="a")
    def cli(a, b, c):
        click.echo("ok")

    result = CliRunner().invoke(cli, ["--c", "--a"])
    assert result.exit_code == 2
    assert _last_line(result) == "Error: '--a' cannot be used without '--b'."


def test_requires_checked_before_conflicts_for_same_option():
    @click.command()
    @click.option("--a", is_flag=True, requires="b", conflicts_with="c")
    @click.option("--b", is_flag=True)
    @click.option("--c", is_flag=True)
    def cli(a, b, c):
        click.echo("ok")

    result = CliRunner().invoke(cli, ["--a", "--c"])
    assert _last_line(result) == "Error: '--a' cannot be used without '--b'."


def test_prompted_value_counts_as_provided():
    @click.command()
    @click.option("--user", requires="password")
    @click.option("--password", prompt=True)
    def cli(user, password):
        click.echo(f"{user}:{password}")

    result = CliRunner().invoke(cli, ["--user", "bob"], input="hunter2\n")
    assert result.exit_code == 0, result.output
    assert result.output.endswith("bob:hunter2\n")


def test_callback_not_invoked_on_violation():
    calls = []

    @click.command()
    @click.option("--a", is_flag=True, conflicts_with="b")
    @click.option("--b", is_flag=True)
    def cli(a, b):
        calls.append((a, b))

    CliRunner().invoke(cli, ["--a", "--b"])
    assert calls == []


def test_help_is_still_available():
    result = CliRunner().invoke(_export_cli(), ["--quiet", "--verbose", "--help"])
    assert result.exit_code == 0
    assert "Usage:" in result.output


def test_unknown_parameter_name_raises_type_error():
    @click.command()
    @click.option("--a", requires="nope")
    def cli(a):
        pass

    with pytest.raises(TypeError) as exc_info:
        cli.main(["--a", "1"], standalone_mode=False)
    assert str(exc_info.value) == "Option 'a' references unknown parameter 'nope'."


def test_unknown_name_detected_even_when_option_not_given():
    @click.command()
    @click.option("--a", conflicts_with=["missing"])
    def cli(a):
        pass

    with pytest.raises(TypeError):
        cli.main([], standalone_mode=False)


def test_rules_in_group_subcommand():
    @click.group()
    def grp():
        pass

    @grp.command()
    @click.option("--all", "all_", is_flag=True, conflicts_with="name")
    @click.option("--name")
    def rm(all_, name):
        click.echo("removed")

    runner = CliRunner()
    assert runner.invoke(grp, ["rm", "--all"]).output == "removed\n"
    result = runner.invoke(grp, ["rm", "--all", "--name", "x"])
    assert result.exit_code == 2
    assert _last_line(result) == "Error: '--all' cannot be used together with '--name'."


def test_resilient_parsing_skips_checks():
    cli = _export_cli()
    ctx = cli.make_context("cli", ["--quiet", "--verbose"], resilient_parsing=True)
    assert ctx.params["quiet"] is True
    assert ctx.params["verbose"] is True

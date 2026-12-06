"""Hidden feature tests: Group(allow_abbreviations=True)."""

import pytest

import click
from click.testing import CliRunner


def _make_group(**kwargs):
    kwargs.setdefault("allow_abbreviations", True)

    @click.group(**kwargs)
    @click.pass_context
    def cli(ctx):
        pass

    for name in ("start", "status", "stop", "list"):

        def callback(name=name):
            ctx = click.get_current_context()
            click.echo(f"{name} info_name={ctx.info_name}")

        cli.command(name)(callback)

    @cli.command("secret-reset", hidden=True)
    def secret_reset():
        click.echo("secret-reset")

    return cli


def _last_line(result):
    return result.output.strip().splitlines()[-1]


def test_default_is_disabled():
    @click.group()
    def cli():
        pass

    assert cli.allow_abbreviations is False
    assert click.Group().allow_abbreviations is False
    assert _make_group().allow_abbreviations is True


def test_disabled_group_does_not_expand_prefixes():
    result = CliRunner().invoke(_make_group(allow_abbreviations=False), ["lis"])
    assert result.exit_code == 2
    assert _last_line(result).startswith("Error: No such command 'lis'.")


@pytest.mark.parametrize(
    ("token", "expected"),
    [("l", "list"), ("li", "list"), ("star", "start"), ("statu", "status"), ("sto", "stop")],
)
def test_unique_prefix_resolves_to_full_name(token, expected):
    result = CliRunner().invoke(_make_group(), [token])
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected} info_name={expected}\n"


def test_exact_name_still_works():
    result = CliRunner().invoke(_make_group(), ["stop"])
    assert result.output == "stop info_name=stop\n"


@pytest.mark.parametrize(
    ("token", "candidates"),
    [("s", "start, status, stop"), ("st", "start, status, stop"), ("sta", "start, status")],
)
def test_ambiguous_prefix_is_a_usage_error(token, candidates):
    result = CliRunner().invoke(_make_group(), [token])
    assert result.exit_code == 2
    assert _last_line(result) == f"Error: Ambiguous command '{token}'. Could be: {candidates}."
    assert "Usage:" in result.output


def test_no_match_keeps_no_such_command_error():
    result = CliRunner().invoke(_make_group(), ["zzz"])
    assert result.exit_code == 2
    assert _last_line(result).startswith("Error: No such command 'zzz'.")


def test_hidden_commands_cannot_be_abbreviated_but_exact_name_works():
    runner = CliRunner()
    result = runner.invoke(_make_group(), ["secret"])
    assert result.exit_code == 2
    assert _last_line(result).startswith("Error: No such command 'secret'.")
    assert runner.invoke(_make_group(), ["secret-reset"]).output == "secret-reset\n"


def test_hidden_command_does_not_cause_ambiguity():
    @click.group(allow_abbreviations=True)
    def cli():
        pass

    @cli.command()
    def deploy():
        click.echo("deploy")

    @cli.command(hidden=True)
    def debug():
        click.echo("debug")

    assert CliRunner().invoke(cli, ["de"]).output == "deploy\n"


def test_exact_match_wins_over_longer_names():
    @click.group(allow_abbreviations=True)
    def cli():
        pass

    @cli.command("st")
    def st():
        click.echo("st")

    @cli.command("start")
    def start():
        click.echo("start")

    runner = CliRunner()
    assert runner.invoke(cli, ["st"]).output == "st\n"
    assert runner.invoke(cli, ["sta"]).output == "start\n"


def test_empty_token_is_not_an_abbreviation():
    @click.group(allow_abbreviations=True)
    def cli():
        pass

    @cli.command()
    def only():
        click.echo("only")

    result = CliRunner().invoke(cli, [""])
    assert result.exit_code == 2
    assert "No such command ''." in result.output


def test_invoked_subcommand_is_full_name():
    seen = []

    @click.group(allow_abbreviations=True)
    @click.pass_context
    def cli(ctx):
        seen.append(ctx.invoked_subcommand)

    @cli.command()
    def migrate():
        pass

    @cli.command()
    def merge():
        pass

    CliRunner().invoke(cli, ["mig"])
    assert seen == ["migrate"]


def test_arguments_after_abbreviation_are_forwarded():
    @click.group(allow_abbreviations=True)
    def cli():
        pass

    @cli.command()
    @click.option("--force", is_flag=True)
    @click.argument("name")
    def remove(force, name):
        click.echo(f"remove {name} force={force}")

    result = CliRunner().invoke(cli, ["rem", "--force", "pkg"])
    assert result.output == "remove pkg force=True\n"


def test_chain_mode_resolves_each_abbreviation():
    @click.group(chain=True, allow_abbreviations=True)
    def cli():
        pass

    @cli.command()
    def build():
        click.echo("build")

    @cli.command()
    def publish():
        click.echo("publish")

    result = CliRunner().invoke(cli, ["bu", "pub"])
    assert result.exit_code == 0, result.output
    assert result.output == "build\npublish\n"


def test_token_normalize_func_is_applied_to_names_and_prefix():
    @click.group(
        allow_abbreviations=True,
        context_settings={"token_normalize_func": lambda s: s.lower()},
    )
    def cli():
        pass

    @cli.command("Deploy")
    def deploy():
        click.echo("deploy")

    result = CliRunner().invoke(cli, ["DEP"])
    assert result.exit_code == 0, result.output
    assert result.output == "deploy\n"


def test_setting_is_not_inherited_by_subgroups():
    @click.group(allow_abbreviations=True)
    def cli():
        pass

    @cli.group()
    def remote():
        pass

    @remote.command()
    def add():
        click.echo("add")

    runner = CliRunner()
    assert runner.invoke(cli, ["rem", "add"]).output == "add\n"
    result = runner.invoke(cli, ["rem", "ad"])
    assert result.exit_code == 2
    assert "No such command 'ad'." in result.output


def test_subgroup_can_enable_it_independently():
    @click.group()
    def cli():
        pass

    @cli.group(allow_abbreviations=True)
    def remote():
        pass

    @remote.command()
    def add():
        click.echo("add")

    runner = CliRunner()
    assert runner.invoke(cli, ["remote", "a"]).output == "add\n"
    assert runner.invoke(cli, ["rem", "a"]).exit_code == 2


def test_lazy_group_uses_list_commands_and_get_command():
    class LazyGroup(click.Group):
        def list_commands(self, ctx):
            return ["alpha", "beta"]

        def get_command(self, ctx, name):
            if name in ("alpha", "beta"):
                return click.Command(name, callback=lambda: click.echo(name))
            return None

    cli = LazyGroup(allow_abbreviations=True)
    assert CliRunner().invoke(cli, ["b"]).output == "beta\n"


def test_resilient_parsing_does_not_raise_on_ambiguity():
    cli = _make_group()
    ctx = cli.make_context("cli", ["st"], resilient_parsing=True)
    name, cmd, rest = cli.resolve_command(ctx, ["st"])
    assert cmd is None


def test_resolve_command_returns_full_name():
    cli = _make_group()
    ctx = cli.make_context("cli", ["li"])
    name, cmd, rest = cli.resolve_command(ctx, ["li", "x"])
    assert name == "list"
    assert cmd is cli.commands["list"]
    assert rest == ["x"]

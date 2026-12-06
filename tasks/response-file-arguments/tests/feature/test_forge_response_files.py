"""Hidden feature tests: response files (@file arguments)."""

import os

import pytest

import click
from click.testing import CliRunner


def _echo_cli(prefix="@"):
    @click.command(context_settings={"response_file_prefix": prefix})
    @click.option("--name", multiple=True)
    @click.option("-v", "--verbose", is_flag=True)
    @click.argument("items", nargs=-1)
    def cli(name, verbose, items):
        click.echo(f"name={list(name)} verbose={verbose} items={list(items)}")

    return cli


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


@pytest.fixture
def runner(tmp_path, monkeypatch):
    # Relative response-file paths are resolved against the current working
    # directory, so run every test inside a fresh temporary directory.
    monkeypatch.chdir(tmp_path)
    return CliRunner()


def test_context_attribute_defaults_to_none():
    ctx = click.Context(click.Command("x"))
    assert ctx.response_file_prefix is None
    ctx = click.Context(click.Command("x"), response_file_prefix="@")
    assert ctx.response_file_prefix == "@"


def test_child_context_inherits_prefix():
    parent = click.Context(click.Command("p"), response_file_prefix="@")
    child = click.Context(click.Command("c"), parent=parent)
    assert child.response_file_prefix == "@"
    other = click.Context(click.Command("c"), parent=parent, response_file_prefix="+")
    assert other.response_file_prefix == "+"


def test_disabled_by_default(runner):
    @click.command()
    @click.argument("items", nargs=-1)
    def cli(items):
        prefix = click.get_current_context().response_file_prefix
        click.echo(f"{list(items)} prefix={prefix}")

    _write("args.txt", "--oops\n")
    result = runner.invoke(cli, ["@args.txt"])
    assert result.output == "['@args.txt'] prefix=None\n"


def test_basic_expansion_one_argument_per_line(runner):
    _write("args.txt", "--name\nAlice Smith\n-v\nfirst item\n")
    result = runner.invoke(_echo_cli(), ["@args.txt", "last"])
    assert result.exit_code == 0, result.output
    assert result.output == (
        "name=['Alice Smith'] verbose=True items=['first item', 'last']\n"
    )


def test_blank_lines_comments_and_whitespace(runner):
    _write("args.txt", "\n# a comment\n   --name   \n\n   bob  \n  # indented comment\n\r\n")
    result = runner.invoke(_echo_cli(), ["@args.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "name=['bob'] verbose=False items=[]\n"


def test_position_is_preserved(runner):
    _write("mid.txt", "b\nc\n")
    result = runner.invoke(_echo_cli(), ["a", "@mid.txt", "d"])
    assert result.output == "name=[] verbose=False items=['a', 'b', 'c', 'd']\n"


def test_nested_response_files(runner):
    os.mkdir("conf")
    _write("outer.txt", "one\n@conf/inner.txt\nfour\n")
    _write(os.path.join("conf", "inner.txt"), "two\nthree\n")
    result = runner.invoke(_echo_cli(), ["@outer.txt"])
    assert result.output == "name=[] verbose=False items=['one', 'two', 'three', 'four']\n"


def test_same_file_may_be_used_twice(runner):
    _write("x.txt", "x\n")
    result = runner.invoke(_echo_cli(), ["@x.txt", "@x.txt"])
    assert result.output == "name=[] verbose=False items=['x', 'x']\n"


def test_doubled_prefix_escapes_literal(runner):
    _write("a.txt", "@@handle\n")
    result = runner.invoke(_echo_cli(), ["@@user", "@a.txt"])
    assert result.output == "name=[] verbose=False items=['@user', '@handle']\n"


def test_bare_prefix_is_literal(runner):
    result = runner.invoke(_echo_cli(), ["@"])
    assert result.output == "name=[] verbose=False items=['@']\n"


def test_double_dash_stops_expansion(runner):
    _write("a.txt", "x\n")
    result = runner.invoke(_echo_cli(), ["@a.txt", "--", "@a.txt", "@@b"])
    assert result.output == "name=[] verbose=False items=['x', '@a.txt', '@@b']\n"


def test_double_dash_inside_file_stops_expansion(runner):
    _write("a.txt", "x\n--\n@b.txt\n")
    _write("b.txt", "never\n")
    result = runner.invoke(_echo_cli(), ["@a.txt", "@b.txt"])
    assert result.output == "name=[] verbose=False items=['x', '@b.txt', '@b.txt']\n"


def test_missing_file_is_usage_error(runner):
    result = runner.invoke(_echo_cli(), ["@missing.txt"])
    assert result.exit_code == 2
    assert result.output.strip().splitlines()[-1] == (
        "Error: Could not read response file 'missing.txt'."
    )


def test_directory_is_usage_error(runner):
    os.mkdir("adir")
    result = runner.invoke(_echo_cli(), ["@adir"])
    assert result.exit_code == 2
    assert "Could not read response file 'adir'." in result.output


def test_recursion_is_detected(runner):
    _write("a.txt", "x\n@b.txt\n")
    _write("b.txt", "@a.txt\n")
    result = runner.invoke(_echo_cli(), ["@a.txt"])
    assert result.exit_code == 2
    assert result.output.strip().splitlines()[-1] == (
        "Error: Response file 'a.txt' includes itself recursively."
    )


def test_self_include_is_detected(runner):
    _write("self.txt", "@self.txt\n")
    result = runner.invoke(_echo_cli(), ["@self.txt"])
    assert result.exit_code == 2
    assert "Response file 'self.txt' includes itself recursively." in result.output


def test_custom_multi_character_prefix(runner):
    _write("a.txt", "from-file\n")
    result = runner.invoke(_echo_cli(prefix="+@"), ["+@a.txt", "@a.txt", "+@+@lit"])
    assert result.output == "name=[] verbose=False items=['from-file', '@a.txt', '+@lit']\n"


def test_prefix_passed_as_main_extra(runner):
    @click.command()
    @click.argument("items", nargs=-1)
    def cli(items):
        click.echo(list(items))

    _write("a.txt", "p\nq\n")
    result = runner.invoke(cli, ["@a.txt"], response_file_prefix="@")
    assert result.output == "['p', 'q']\n"


def test_group_expands_whole_command_line_once(runner):
    @click.group(context_settings={"response_file_prefix": "@"})
    def cli():
        pass

    @cli.command()
    @click.option("--to")
    @click.argument("words", nargs=-1)
    def send(to, words):
        ctx = click.get_current_context()
        click.echo(f"to={to} words={list(words)} prefix={ctx.response_file_prefix}")

    _write("cmd.txt", "send\n--to\nops team\n")
    _write("words.txt", "@@literal\n")
    result = runner.invoke(cli, ["@cmd.txt", "@words.txt"])
    assert result.exit_code == 0, result.output
    # "@@literal" is unescaped exactly once, it is not expanded again by
    # the subcommand.
    assert result.output == "to=ops team words=['@literal'] prefix=@\n"


def test_subcommand_setting_alone_does_not_expand(runner):
    @click.group()
    def cli():
        pass

    @cli.command(context_settings={"response_file_prefix": "@"})
    @click.argument("words", nargs=-1)
    def sub(words):
        click.echo(list(words))

    _write("a.txt", "x\n")
    result = runner.invoke(cli, ["sub", "@a.txt"])
    assert result.output == "['@a.txt']\n"


def test_utf8_content(runner):
    with open("u.txt", "w", encoding="utf-8") as f:
        f.write("--name\nJosé Ångström\n")
    result = runner.invoke(_echo_cli(), ["@u.txt"])
    assert result.exit_code == 0, result.output
    assert "name=['José Ångström']" in result.output


def test_resilient_parsing_does_not_expand(runner):
    cli = _echo_cli()
    ctx = cli.make_context("cli", ["@missing.txt"], resilient_parsing=True)
    assert ctx.params["items"] == ("@missing.txt",)


def test_double_dash_itself_reaches_the_parser(runner):
    # "--" is passed through, so a following "-v" is a positional argument
    # rather than the --verbose flag.
    _write("a.txt", "--\n-v\n")
    result = runner.invoke(_echo_cli(), ["@a.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "name=[] verbose=False items=['-v']\n"

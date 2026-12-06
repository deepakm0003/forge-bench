"""Hidden feature tests: click.Duration parameter type."""

from datetime import timedelta

import pytest

import click
from click.testing import CliRunner


def _duration_cli(**type_kwargs):
    @click.command()
    @click.option("--timeout", type=click.Duration(**type_kwargs))
    def cli(timeout):
        click.echo(repr(timeout))

    return cli


def test_exported_from_package_and_types_module():
    assert click.Duration is click.types.Duration
    assert issubclass(click.Duration, click.ParamType)
    assert click.Duration.name == "duration"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("90s", timedelta(seconds=90)),
        ("1h30m", timedelta(hours=1, minutes=30)),
        ("2d", timedelta(days=2)),
        ("1w", timedelta(weeks=1)),
        ("500ms", timedelta(milliseconds=500)),
        ("5m", timedelta(minutes=5)),
        ("5ms", timedelta(milliseconds=5)),
        ("1.5h", timedelta(minutes=90)),
        ("0.25s", timedelta(milliseconds=250)),
        ("1w2d3h4m5s6ms", timedelta(weeks=1, days=2, hours=3, minutes=4, seconds=5, milliseconds=6)),
        ("2D12H", timedelta(days=2, hours=12)),
        ("1h 30m", timedelta(hours=1, minutes=30)),
        ("  45m  ", timedelta(minutes=45)),
        ("0s", timedelta(0)),
    ],
)
def test_component_strings(value, expected):
    assert click.Duration().convert(value, None, None) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("90", timedelta(seconds=90)),
        ("0", timedelta(0)),
        ("2.5", timedelta(seconds=2.5)),
        (" 7 ", timedelta(seconds=7)),
    ],
)
def test_plain_numbers_are_seconds(value, expected):
    assert click.Duration().convert(value, None, None) == expected


def test_non_string_values():
    d = click.Duration()
    td = timedelta(minutes=3)
    assert d.convert(td, None, None) is td
    assert d.convert(5, None, None) == timedelta(seconds=5)
    assert d.convert(1.5, None, None) == timedelta(seconds=1.5)
    assert d.convert(0, None, None) == timedelta(0)
    assert d.convert(0.5, None, None) == timedelta(milliseconds=500)


@pytest.mark.parametrize(
    "value",
    ["", "   ", "abc", "1x", "h", "ms", "-5s", "+5s", "1m1h", "1h1h", "1s1m",
     "1.5.2s", "5 s", "1hms", ".5s", "1,5s"],
)
def test_invalid_strings(value):
    with pytest.raises(click.BadParameter) as exc_info:
        click.Duration().convert(value, None, None)
    assert exc_info.value.message == f"{value!r} is not a valid duration."


def test_negative_number_is_invalid():
    with pytest.raises(click.BadParameter):
        click.Duration().convert(-1, None, None)


def test_command_line_conversion_and_error_exit_code():
    runner = CliRunner()
    result = runner.invoke(_duration_cli(), ["--timeout", "1h30m"])
    assert result.exit_code == 0, result.output
    assert result.output == repr(timedelta(hours=1, minutes=30)) + "\n"

    result = runner.invoke(_duration_cli(), ["--timeout", "soon"])
    assert result.exit_code == 2
    assert "Invalid value for '--timeout': 'soon' is not a valid duration." in result.output


def test_default_and_envvar():
    @click.command()
    @click.option("--every", type=click.Duration(), default="10m", envvar="EVERY")
    def cli(every):
        click.echo(every.total_seconds())

    runner = CliRunner()
    assert runner.invoke(cli, []).output == "600.0\n"
    assert runner.invoke(cli, [], env={"EVERY": "2h"}).output == "7200.0\n"


def test_metavar_in_help():
    result = CliRunner().invoke(_duration_cli(), ["--help"])
    assert result.exit_code == 0
    assert "--timeout DURATION" in result.output


def test_minimum_bound():
    d = click.Duration(min=timedelta(minutes=1))
    assert d.convert("1m", None, None) == timedelta(minutes=1)  # inclusive
    with pytest.raises(click.BadParameter) as exc_info:
        d.convert("30s", None, None)
    assert exc_info.value.message == "Duration 0:00:30 is shorter than the minimum of 0:01:00."


def test_maximum_bound():
    d = click.Duration(max=timedelta(hours=2))
    assert d.convert("2h", None, None) == timedelta(hours=2)  # inclusive
    with pytest.raises(click.BadParameter) as exc_info:
        d.convert("1d", None, None)
    assert (
        exc_info.value.message
        == "Duration 1 day, 0:00:00 is longer than the maximum of 2:00:00."
    )


def test_bounds_apply_to_timedelta_values():
    d = click.Duration(min=timedelta(seconds=10), max=timedelta(seconds=20))
    with pytest.raises(click.BadParameter):
        d.convert(timedelta(seconds=5), None, None)
    with pytest.raises(click.BadParameter):
        d.convert(timedelta(seconds=25), None, None)
    assert d.convert(timedelta(seconds=15), None, None) == timedelta(seconds=15)


def test_bounds_through_command_line():
    cli = _duration_cli(min=timedelta(seconds=1), max=timedelta(minutes=5))
    result = CliRunner().invoke(cli, ["--timeout", "10m"])
    assert result.exit_code == 2
    assert "Duration 0:10:00 is longer than the maximum of 0:05:00." in result.output


def test_min_greater_than_max_rejected():
    with pytest.raises(ValueError):
        click.Duration(min=timedelta(hours=2), max=timedelta(hours=1))


def test_info_dict():
    assert click.Duration().to_info_dict() == {
        "param_type": "Duration",
        "name": "duration",
        "min": None,
        "max": None,
    }
    info = click.Duration(min=timedelta(minutes=1), max=timedelta(hours=1)).to_info_dict()
    assert info["min"] == 60.0
    assert info["max"] == 3600.0

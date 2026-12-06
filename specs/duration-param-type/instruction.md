# Add a `click.Duration` parameter type

Command-line tools often take time spans: timeouts, retry intervals,
cache lifetimes. Today, Click users must accept a plain number of seconds or
write their own `ParamType`. Add a built-in **`Duration`** parameter type that
parses human-friendly durations such as `90s`, `1h30m` or `2d` into
`datetime.timedelta` objects.

## Public API

- Add a new class `Duration` to `click/types.py`, subclassing `click.ParamType`,
  and export it from the top-level package so that `click.Duration` and
  `click.types.Duration` are the same object.
- `Duration.name` is `"duration"`. The default metavar shown in help output
  is therefore `DURATION` (for example `--timeout DURATION`).
- Constructor: `Duration(min: timedelta | None = None, max: timedelta | None = None)`.
  Both bounds are optional and **inclusive**. If both are given and
  `min > max`, raise `ValueError`.

## Accepted input

`convert(value, param, ctx)` must return a `datetime.timedelta`.

1. **Plain number** – a non-negative integer or decimal such as `90`, `0`,
   `2.5` is a number of **seconds**.
2. **Component string** – one or more `<number><unit>` components, where
   `<number>` is a non-negative integer or decimal (`1`, `1.5`, `0.25`) and
   `<unit>` is one of:

   | unit | meaning      |
   |------|--------------|
   | `w`  | weeks        |
   | `d`  | days         |
   | `h`  | hours        |
   | `m`  | minutes      |
   | `s`  | seconds      |
   | `ms` | milliseconds |

   Rules:
   - Units must appear from largest to smallest (`1h30m` is valid, `30m1h` is not).
   - Each unit may appear at most once (`1h1h` is invalid).
   - Matching is case-insensitive (`2D12H` == `2d12h`).
   - Whitespace is allowed before, after and between components (`1h 30m`),
     but **not** between a number and its unit (`5 s` is invalid).
   - The component values are added up, e.g. `1w2d3h4m5s6ms`.
3. **Non-string values** – a `timedelta` is returned unchanged (same object,
   still subject to the bounds); a non-negative `int` or `float` is treated as
   seconds. Negative numbers are invalid.

Anything else is invalid: the empty string, signs (`-5s`, `+5s`), unknown
units, numbers without a leading digit (`.5s`), or malformed numbers
(`1.5.2s`, `1,5s`).

## Errors

Use `self.fail(...)` so Click reports a usage error (exit code 2) with the
usual `Invalid value for '--opt': ...` prefix. Messages must be exactly:

- invalid input: `{value!r} is not a valid duration.`, for example
  `'soon' is not a valid duration.`
- below `min`: `Duration {value} is shorter than the minimum of {min}.`
- above `max`: `Duration {value} is longer than the maximum of {max}.`

In the bound messages, `{value}`, `{min}` and `{max}` are the `str()` of the
`timedelta` objects, e.g.
`Duration 0:00:30 is shorter than the minimum of 0:01:00.`

## Introspection

`Duration(...).to_info_dict()` must return the standard `param_type` and
`name` keys plus `min` and `max`, given as **total seconds** (`float`) or
`None`:

```python
{"param_type": "Duration", "name": "duration", "min": 60.0, "max": None}
```

## Notes

- Defaults and environment variables must work like any other type
  (e.g. `default="10m"` yields `timedelta(minutes=10)`).
- Do not change the behaviour of any existing type, and keep the existing
  test-suite passing. Only import standard-library modules that Click already
  allows (see `tests/test_imports.py`).

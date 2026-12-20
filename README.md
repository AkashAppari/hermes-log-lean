# log-lean

A Hermes Agent plugin for noisy test and build failures. Its single
`transform_terminal_output` hook runs before truncation and secret redaction.
Hermes keeps the full capture separately. Requires Hermes 0.21+ and Python
3.11+ with only the standard library.

## When the hook filters

The raw capture must contain at least 4,000 characters or 80 LF characters.
The hook leaves its own output alone. Before classification it strips all
ANSI CSI sequences, including colors, cursor moves and erase commands, and
single-line OSC sequences terminated by BEL or ESC followed by a backslash.
It splits only on LF and requires at least six lines. If any raw line
exceeds 4,096 characters (4 KB of ASCII), the hook returns the original
capture without classifying lines.

At least five lines must be noise. Recognised test output includes

- pytest node IDs must start in column 0 and have up to 200 non-whitespace
  characters before the `::` separator and up to 400 after it. Bracketed
  parameters may contain colons, as in `tests/t.py::test_x[a:b]`. Bare
  `test_` names may be indented and have bracketed parameters.
  Both forms require PASSED, SKIPPED or XFAIL. A parenthesised reason
  and a percentage such as [ 42%] are optional.
- unittest results with `... ok`, `... skipped` or `... expected failure`
  and optional descriptions or reasons. These include indented
  `test_name (module.Class) ... ok` and two-line results with a
  `test_name (module.Class)` header followed by the docstring and status,
  such as `Rejects invalid input. ... ok`.
- Jest headings such as `● TypeError › renders` under a passing suite.
- Cargo results like `test module::name ... ok`, including `ignored`
  and benchmark results such as `bench: 1,234 ns/iter`.
- Go lines starting with === RUN, === PAUSE, === CONT, === NAME, === SKIP,
  --- PASS: or --- SKIP:.
- Lines starting with numbered TAP `ok`, the word `PASS`, ✓, ✔ or √.

Other noise includes dot-only lines, numeric progress counters
like [2/5], spinner-only or percentage-only lines, and lines starting in
column one with npm WARN, npm http, Downloading, Collecting, Installing
collected or Resolving dependencies. Blank lines and ordinary compiler
chatter do not count. A diagnostic takes precedence over noise.
Diagnostics include `FAILED`, `ERROR` and Jest headings starting with
`●` followed by whitespace outside passing suites. Python traceback
endings with class names ending in Error, Exception or Warning are
retained as diagnostics.

At least one diagnostic must remain after ignoring zero counts
(failure: 0, failures: 0 and 0 ERROR) and these passing formats.

Status words count only in their runner's line format. A bare PASSED,
a traceback source line starting with >, a pytest diff starting with E
and a Go diagnostic ending in got PASSED are not passing statuses.
Unknown statuses get ordinary diagnostic and context handling.

- The gate always ignores runner passes and checkmark lines, even when
  test names or reasons contain failure details. This also covers pytest
  XPASS, node IDs followed by an error class and PASSED, and indented
  `test_` names followed by an error class ending in Error and optional ok.
  These extra forms do not count toward the noise minimum.
- Lines starting with the word `PASS` or `ok` and lines ending in `SUCCESS`
  (without standalone FAIL, FAILED or ERROR) allow an override. A diagnostic
  on such a line can open the gate if it also contains `assert`, `panic`,
  `Error Trace`, `Traceback` or the substring `rror:`.
- ERROR after a timestamp (HH:MM:SS with optional ISO date, fractional
  seconds and Z), after DEBUG, INFO, WARN or WARNING (optionally bracketed),
  or as a leading [ERROR] tag. These are ignored only when the line contains
  none of fail, assert, error:, exception or traceback, ignoring case.
  A standalone ERROR still triggers filtering.

These exclusions apply only to the decision to filter. Once triggered,
the filter keeps two lines before and three
after each diagnostic, and retains summary lines among the final three lines.
It removes passing and progress noise, collapses blank runs and consecutive
duplicates, and keeps every diagnostic in order, including repeats.
Above 80 retained lines it shows the first
60 and last 20 separated by a marker. If that cut would hide a failure, or
if processing raises an exception, Hermes receives the original capture.
The header counts body lines including any marker and excludes itself.

## Example from pytest

In this verbose pytest example, 200 passing test IDs precede one failure.
The 214-line capture includes a collection line and ends with the failure
report. The filter keeps 12 body lines including the final summary.

```text
[log-lean] 214 lines -> 12 lines; full output kept by Hermes
tests/test_demo.py::test_bad FAILED                                     [100%]

================================ FAILURES ================================
________________________________ test_bad ________________________________
    def test_bad():
>       assert value == 29
E       assert 24 == 29

tests/test_demo.py:12: AssertionError
======================== short test summary info =========================
FAILED tests/test_demo.py::test_bad - assert 24 == 29
===================== 1 failed, 200 passed in 0.12s ======================
```

## Disable

Move the installed `~/.hermes/plugins/log-lean/` directory outside
`~/.hermes/plugins/` and restart Hermes. Move it back and restart to re-enable.

## Development and credits

Run `pytest -q` and `python -m compileall .` from the checkout.

Inspired by the MIT-licensed `run-lean.mjs` command wrapper in
[0xdierich/token-saver-hub](https://github.com/0xdierich/token-saver-hub).
This Hermes hook is an independent implementation. It is not a fork and
copies no code from that project. Licensed under the [MIT License](LICENSE).

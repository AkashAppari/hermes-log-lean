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
It splits only on LF and requires at least six lines.

At least five lines must be noise. Recognised test output includes

- pytest lines ending in `PASSED`, `SKIPPED` or `XFAIL`, optionally followed
  by a parenthesised reason and a percentage such as `[ 42%]`. The test
  name and percentage are both optional. `XPASS` does not count.
- unittest and cargo lines ending in `... ok`.
- Go lines starting with `=== RUN` or `--- PASS:`.
- Lines starting with numbered TAP `ok`, the word `PASS`, ✓ or √.

Other noise includes dot-only lines, numeric progress counters
like [2/5], spinner-only or percentage-only lines, and lines starting in
column one with npm WARN, npm http, Downloading, Collecting, Installing
collected or Resolving dependencies. Blank lines and ordinary compiler
chatter do not count. A diagnostic takes precedence over noise.
Diagnostics include `FAILED`, `ERROR` and Jest headings starting with
`●` followed by whitespace.

At least one diagnostic must remain after ignoring zero counts
(failure: 0, failures: 0 and 0 ERROR) and these passing formats.

- Lines beginning with PASS, ✓, ✔, √ or the TAP word ok with an optional
  number and optional dash, and Go lines beginning with --- PASS: or === RUN.
- The pytest statuses above on node IDs containing ::, even with parameters
  like [ERROR]. Without ::, these statuses and lines ending in SUCCESS qualify
  only without standalone FAIL, FAILED or ERROR tokens.
- Verbose unittest results ending in ... ok and indented test_ names
  followed by an error class ending in Error and an optional ok.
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

A local `pytest -q -s --color=no` run checked 101 values. Each case printed
a status line. The 218-line capture began like this (excerpt).

```text

ok 0 - checking round trip
.
ok 1 - checking round trip
.
ok 2 - checking round trip
.
```

The complete filtered result was eight lines plus the header.

```text
[log-lean] 218 lines -> 8 lines; full output kept by Hermes
        print(f"\nok {value} - checking round trip")
>       assert value % 100 == value
E       assert (100 % 100) == 100

test_demo_local.py:6: AssertionError
=========================== short test summary info ===========================
FAILED test_demo_local.py::test_round_trip[100] - assert (100 % 100) == 100
1 failed, 100 passed in 0.09s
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

# log-lean

A Hermes Agent plugin for noisy test and build failures. Its single
`transform_terminal_output` hook runs before truncation and secret redaction.
Requires Hermes 0.21+ and Python 3.11+ with only the standard library.

A line is removed only if it is recognised noise or an exact repeat of the line
before it. Any line the filter does not recognise is kept. Each run of removed
lines is replaced by `[... N lines removed by log-lean ...]`. The removed text is
not saved by this plugin, so rerun the command to see it.

## When the hook filters

Output from a command whose `returncode` is 0 is never changed. A missing or
unknown `returncode` is not treated as success. A capture containing
`-----BEGIN` is also left alone, because Hermes redacts a key only when its BEGIN
and END lines are both present.

Captures larger than 512 KB (524,288 UTF-8 bytes) or longer than 6,000 lines
are passed through untouched. A final LF does not add an extra line.
The raw capture must contain at least 4,000 characters or 80 LF characters.
The hook leaves its own output alone. Before classification it strips all
ANSI CSI sequences, including colors, cursor moves and erase commands, and
single-line OSC sequences terminated by BEL or ESC followed by a backslash.
It splits only on LF, ignores a trailing CR when matching, and requires at least
six lines. A raw line longer than 4,096 UTF-8 bytes leaves the entire capture
unchanged. So does any exception, and any result that would not be shorter.

At least five lines must be noise. Recognised test output includes

- pytest node IDs containing `::` must start in column 0. Each component
  allows up to 200 characters excluding whitespace and colons. Bare
  `test_` names may be indented and have bracketed parameters.
  Both forms require PASSED, SKIPPED or XFAIL. A parenthesised reason
  and a percentage such as [ 42%] are optional.
- pytest summary entries starting with XFAIL or xfail.
- In passing Jest output, a `console.*` line and its indented continuation
  count as passing unless the block contains `●`, `Expected`, `Received` or `✕`.
  A bare `Error:` inside `console.error` counts as noise for the failure gate.
- pytest-xdist results like `[gw2] [  1%] PASSED tests/a.py::test_x`, and the
  bare start line of a test that has such a result.
- unittest results with `... ok`, `... skipped` or `... expected failure`
  and optional descriptions or reasons. These include indented
  `test_name (module.Class) ... ok` and two-line results with a
  `test_name (module.Class)` header and a `Doctest:` result line.
- Cargo results like `test module::name ... ok`, including `ignored`
  and benchmark results such as `bench: 1,234 ns/iter`.
- Go lines starting with === RUN, === PAUSE, === CONT, === NAME, === SKIP,
  --- PASS: or --- SKIP:. A start line such as === RUN counts only if the
  same test later passed or was skipped, so a test that hung is still named.
- Lines starting with numbered TAP `ok`, the word `PASS`, ✓, ✔ or √.

Other noise includes dot-only lines, numeric progress counters
like [2/5], spinner-only or percentage-only lines, and lines starting in
column one with npm WARN, npm http, Downloading, Collecting, Installing
collected or Resolving dependencies. Blank lines and ordinary compiler
chatter do not count.

A line is never noise if it contains `fail`, `error`, `undefined`, `could not`
or `warning` in any case, apart from the XFAIL and `... expected failure`
statuses. This includes passing tests with such a word in their name. Counters
and package manager lines are also kept if they contain words like `cannot`,
`denied`, `killed` or `not found`, or an HTTP 4xx or 5xx status.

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
- Only lines starting with `PASS` or TAP `ok` and lines ending in `SUCCESS`
  (without standalone FAIL, FAILED or ERROR) allow an override. A diagnostic
  on such a line can open the gate if it also contains `assert`, `panic`,
  `Error Trace`, `Traceback` or the substring `rror:`.
- ERROR after a timestamp (HH:MM:SS with optional ISO date, fractional
  seconds and Z), after DEBUG, INFO, WARN or WARNING (optionally bracketed),
  or as a leading [ERROR] tag. These are ignored only when the line contains
  none of fail, assert, error:, exception or traceback, ignoring case.
  A standalone ERROR still triggers filtering.

These exclusions apply only to the decision to filter.

## What it removes

Once triggered, the filter removes noise and collapses consecutive identical
lines to the first one. Repeated diagnostics are never collapsed. A run of
removable lines stays if the marker would be longer than the text it replaces.

Failure blocks are protected, so even noise and repeats inside them stay. A block is

- a pytest failure section, up to the next section or a real pytest title such as
  `short test summary info`. A test that prints `==== step 2 ====` does not end it.
- a Python traceback with its exception message up to the next blank line, and any
  traceback chained to it. Docker Compose and CI timestamp prefixes are allowed.
- a standalone exception line and its message up to the next blank line.
- a unittest block starting with `FAIL: ` or `ERROR: ` and a test name, up to a rule of
  at least 20 equals signs or hyphens that is followed by another block or the verdict.

In a block longer than 40 lines, noise and repeats are removed outside the first
and last 20 lines. Unittest blocks are exempt from that cap. If more than 80 lines
would be kept in total, noise and repeats are removed from every block. Neither cap
removes any other line, so the output can be longer than 80 lines.

These notices are always kept, and any of them can trigger filtering:
`[Command timed out`, `[Command interrupted`, `OUTPUT TRUNCATED`, `Segmentation fault`,
`No space left on device`, `command not found` and `Fatal Python error`.

The header counts input lines, kept lines and removed lines. Markers are not counted.

## Example from pytest

The verbose pytest failure capture contains 160 passing tests and two
failures. Of its 213 lines, 53 are kept and one marker replaces the rest.

~~~text
[log-lean] 213 lines -> 53 lines, 160 removed (rerun the command to see them)
~~~

The second failure retains both sides of the dictionary diff.

~~~text
E         Full diff: (-: missing in left side, +: extra in left side)
E           {
E         -     'a': 2,
E         ?          ^
E         +     'a': 1,
E         ?          ^
E           }
~~~

## Disable

Move the installed `~/.hermes/plugins/log-lean/` directory outside
`~/.hermes/plugins/` and restart Hermes. Move it back and restart to re-enable.

## Development and credits

Run `pytest -q`, `python -m pytest -q` and `python -m compileall .` from the checkout.

`tests/fixtures/real/` holds scrubbed pytest, unittest and Python captures.
The script forces LF, concatenates stdout then stderr, and replaces local
paths, account and host names, emails and token-like strings before writing.
Regenerate them with `python scripts/capture_fixtures.py` from the checkout. The
`pytest744_*` captures match the pytest version on the agent host. To regenerate
those too, pass the path of an interpreter with pytest 7.4.4 and pytest-xdist.

Inspired by the MIT-licensed `run-lean.mjs` command wrapper in
[0xdierich/token-saver-hub](https://github.com/0xdierich/token-saver-hub).
This Hermes hook is an independent implementation. It is not a fork and
copies no code from that project. Licensed under the [MIT License](LICENSE).

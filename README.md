# log-lean

A Hermes Agent plugin for noisy test and build failures. Its single
`transform_terminal_output` hook runs before truncation and secret redaction.
Hermes keeps the full capture separately. Requires Hermes 0.21+ and Python
3.11+ with only the standard library.

## When the hook filters

Captures larger than 512 KB (524,288 UTF-8 bytes) or longer than 6,000 lines
are passed through untouched. A final LF does not add an extra line.
The raw capture must contain at least 4,000 characters or 80 LF characters.
The hook leaves its own output alone. Before classification it strips all
ANSI CSI sequences, including colors, cursor moves and erase commands, and
single-line OSC sequences terminated by BEL or ESC followed by a backslash.
It splits only on LF and requires at least six lines. A raw line longer
than 4,096 UTF-8 bytes leaves the entire capture unchanged.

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
- unittest results with `... ok`, `... skipped` or `... expected failure`
  and optional descriptions or reasons. These include indented
  `test_name (module.Class) ... ok` and two-line results with a
  `test_name (module.Class)` header and a `Doctest:` result line.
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
`●` followed by whitespace.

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

These exclusions apply only to the decision to filter. Once triggered,
the filter keeps pytest failure sections and bare Python tracebacks together,
including blanks and repeated lines. For these blocks longer than 40 lines it
keeps the first and last 20 with a trim marker between them. If the middle
contains a diagnostic or its immediate details, the hook returns the original
capture. Outside blocks it keeps two lines before and three after a diagnostic
and extends through consecutive indented or `E ` detail lines. After an
exception or assertion it keeps contiguous diff lines starting with
`-`, `+`, `?` or `!` until a blank line or block boundary. It removes
progress noise and collapses repeated context and blank lines. Repeated
diagnostics are retained. Summary tokens in the final three lines include
`passed`, `failed`, `error`, `exit code`, `BUILD FAILED`, `npm ERR!`, `real`
followed by a tab, and a leading uppercase `OK`.

Unittest blocks starting with `FAIL: ` or `ERROR: ` keep every message line,
including blank lines and diffs, without the 40-line trim. The block ends
at end of input or just before a full-width rule made entirely of at least
20 equals signs or at least 20 hyphens. The rule ends the block only if the
very next line starts with `FAIL: `, `ERROR: `, `Ran N test`, `Ran N tests`
or the word `OK` or `FAILED`. The opening rule before a traceback stays in the block.

Above 80 retained lines it shows the first 60 and last 20 separated by a
marker. If that cut would hide a diagnostic, start on an indented line or
intersect a retained block, the hook returns the original capture. Processing
exceptions also leave the capture unchanged.
The header counts body lines including any marker and excludes itself.

## Example from pytest

The verbose pytest failure capture contains 160 passing tests and two
failures. The 213 input lines become 38 body lines, or 39 lines including
this header.

~~~text
[log-lean] 213 lines -> 38 lines; full output kept by Hermes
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
Regenerate them with `python scripts/capture_fixtures.py` from the checkout.

Inspired by the MIT-licensed `run-lean.mjs` command wrapper in
[0xdierich/token-saver-hub](https://github.com/0xdierich/token-saver-hub).
This Hermes hook is an independent implementation. It is not a fork and
copies no code from that project. Licensed under the [MIT License](LICENSE).

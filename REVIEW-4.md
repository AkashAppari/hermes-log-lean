# REVIEW-4: log-lean test-runner noise recognition (branch fix/log-lean-noise, 055a4d2)

Scope: the diff against `main` in `lean.py`, `tests/test_lean.py` and `README.md`. Source was not modified.
`pytest -q` gives 66 passed. Every probe below was run against this branch. The same inputs on `main`
all return `None`, so each finding is new on this branch.

## A. Can a passing-line pattern swallow failure information?

Yes. `classify()` checks `_FAILURE` first, so explicit `FAILED`/`ERROR` lines, `E   assert ...` lines,
`AssertionError`, `Expected:` and the short-summary `FAILED ...` lines are safe. An `XPASS` line
classifies as OTHER, not NOISE. The leak is in lines that `_FAILURE` does not catch. The change from
`_NOISE.match` to `_NOISE.search` plus the unanchored `{_PYTEST_STATUS}` alternative

```
(?<!\S)(?:PASSED|SKIPPED|XFAIL)(?:\s+\(.*\))?(?:\s+\[\s*\d+%\])?\s*$
```

classifies as NOISE any line whose last token is `PASSED`, `SKIPPED` or `XFAIL` after whitespace.
`select()` then drops it even inside a failure's context window. Confirmed lines:

| Line | Kind | Effect |
|---|---|---|
| `>       assert outcome == PASSED` (pytest traceback source line) | NOISE | dropped. In probe A1 the output keeps `outcome = run()` and the `E` line but loses the failing statement |
| `E         - PASSED` / `E         + PASSED` (pytest diff lines) | NOISE | dropped from the diff |
| `E         ?  ^^^ SKIPPED` | NOISE | dropped |
| `    x_test.go:12: got PASSED` (Go `t.Errorf` output) | NOISE | dropped, and this line is the Go failure message |

The unanchored `\.\.\. ok\s*$` alternative has the same suffix problem in theory, for example an
`E` line ending in `... ok`. I found no realistic failing line of that shape.
Fix: anchor the pytest alternative in `_NOISE` to a test-ID shape, such as `^\S+::\S+\s` or
`^\s*test_\w+`. Do not apply it to any line beginning `>` or `E `.

## B. The gate

**B-1. Fully passing runs are now rewritten.** All three cases below are confirmed, and all return
`None` on `main`.

1. `go test -v` with a parallel test. The run has 80 `=== RUN` / `--- PASS:` lines and then
   `=== PAUSE TestRejectsTypeError` and `=== CONT  TestRejectsTypeError`. `TypeError` makes these
   FAILURE lines. `_PASS_SHAPED` covers `=== RUN` but not `=== PAUSE`, `=== CONT` or `=== NAME`. The
   new Go noise satisfies the five-noise floor, so the output is `86 lines -> 5 lines` for a passing run.
2. `python -m unittest -v`. The run has 85 `... ok` lines and then
   `test_s (m.T.test_s) ... skipped 'covers FAIL path'`. `\bFAIL\b` fires on the skip reason, and
   `... skipped '...'` is not pass-shaped. The output is `91 lines -> 4 lines`, and the final `OK (skipped=1)`
   is not among the kept lines.
3. `pytest -v` with `tests/t.py::test_TypeError XPASS [ 99%]`. `XPASS` is excluded from the
   pass-shaped statuses, and a non-strict XPASS does not fail the run. The output is `87 lines -> 3 lines`.

Root cause: the change adds noise patterns for runners whose other passing line types (`PAUSE`/`CONT`/`NAME`,
`skipped`, `expected failure`, `XPASS`) the gate exclusions never covered. Before this change these
runs were protected only because they produced no noise.

**B-2. A failure with no real runner noise can be rewritten.** Probe B4 is 85 `ctx` lines, an
`E AssertionError` line and six `E         -   PASSED` diff lines. The only noise comes from the diff
lines in A. The failure is real, so rewriting the output is acceptable in principle, but the diff
lines that met the noise floor are the lines that get removed. This is the A defect seen at the gate.

## C. The new regression tests

They test behaviour, not only that the result is non-None:
- `test_verbose_pytest_failure` asserts exact NOISE and FAILURE counts (200 and 4), that the `E` line
  and the `FAILED` short-summary line are present, that `PASSED` is absent, and that the run stays
  unfiltered below the noise floor.
- `test_verbose_runners` asserts that the output equals the failure block line for line for
  unittest, Go, cargo and Jest. This is the strongest test in the change.

Gaps:
- The pytest test does not assert the final `1 failed, 200 passed` line or the output length. A
  regression in `_SUMMARY` or in the last-three-lines window would pass.
- The `perf_counter() < 0.05` assertion depends on wall-clock time and may fail on a slow or loaded CI
  runner. Use a generous bound or move it to a separate benchmark.
- No test asserts that a source or diff line ending in `PASSED` survives (the A defect).

**Most important untested risk:** no test feeds each runner a **fully passing** verbose run and asserts
`None`. Examples are Go with `t.Parallel()`, unittest with skips or expected failures, and pytest with
XPASS. The new noise patterns made this path reachable, and B-1 shows that it fails.

## D. Public-repo hygiene

- Tracked files are `.gitignore`, `LICENSE`, `README.md`, `__init__.py`, `lean.py`, `plugin.yaml`,
  `pytest.ini` and `tests/test_lean.py`. I found no hostnames, machine paths, internal tool names,
  model or provider names, emails or tokens. Paths in the README (`~/.hermes/plugins/...`) are generic.
- `plugin.yaml` has `author: Akash Appari`. This is deliberate attribution, not a leak.
- The credit and licence wording for `0xdierich/token-saver-hub` is accurate and suitable.
- README against code: the noise and gate lists match the regexes, including optional names and
  percentages, XPASS excluded, the `::` rule and Jest `●`. Three gaps:
  1. "pytest lines ending in `PASSED`..." is literally correct, but it does not say that *any* line
     ending in those words counts, including traceback and diff lines (A).
  2. The example is still the older `-q` run (`218 -> 8`). The bug being fixed was in `-v` output, so
     the `221 -> 14` `-v` capture would make a better example.
  3. Go and unittest are listed as recognised, but the README does not say that `=== PAUSE`/`=== CONT`
     or unittest skip lines are unhandled.

## E. Verdict

**FIX FIRST.** Blocking: (1) stop fully passing verbose runs from being rewritten (B-1). Add
`=== (PAUSE|CONT|NAME)\s`, unittest `... skipped '...'` / `... expected failure`, and pytest `XPASS` to
the pass-shaped exclusions, and add one negative test per runner. (2) Anchor the pytest status
alternative in `_NOISE` to test-ID lines so that traceback source lines and assertion diff lines ending in `PASSED`/`SKIPPED`/`XFAIL` are no longer dropped (A).

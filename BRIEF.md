# Work order — Hermes plugin `log-lean`: failure-focused terminal output filter

## Context

Hermes Agent runs on hermes-server (Ubuntu 24.04, Python 3.14). Plugins are directories under
`~/.hermes/plugins/<name>/` containing a `plugin.yaml` and an `__init__.py` that exports
`register(ctx)`. A working sibling plugin is installed at `~/.hermes/plugins/progress-squash/`;
**read it first and copy its shape exactly** — it registers one `transform_terminal_output` hook
and is pure string processing.

Reference API (from progress-squash):

```yaml
# plugin.yaml
name: progress-squash
version: "1.0.0"
description: "..."
author: pierrenode
requires_hermes: ">=0.21"
provides_hooks:
  - transform_terminal_output
```

```python
# __init__.py
def _transform_terminal_output(output=None, **kwargs):
    if not isinstance(output, str):
        return None
    return squash(output)

def register(ctx) -> None:
    ctx.register_hook("transform_terminal_output", _transform_terminal_output)
```

The hook is called on the captured output of a terminal command **before** Hermes applies its
output limit and secret redaction. Returning `None` means "leave it byte-identical".

## Goal

A new plugin that shows the model the *failure* in noisy test/build output instead of hundreds of
passing lines, while losing nothing (Hermes keeps the raw output separately).

## Behaviour spec

`lean(text: str) -> str | None`

Act **only when all three** are true, otherwise return `None`:

1. the output is large: `len(text) >= 4000` **or** `text.count("\n") >= 80`
2. at least one failure signature matches (regex set below)
3. at least 5 noise lines are present (regexes below)

When it acts:

- strip ANSI SGR/OSC escapes first (`\x1b[...m`, `\x1b]...\x07`, `\x1b]...\x1b\\`)
- keep, **in original order**: every line matching a failure/context regex, plus up to 2 lines
  before and 3 lines after each match
- always keep the last 3 lines verbatim if they match an exit/summary token (`passed`, `failed`,
  `error`, `exit code`, `BUILD FAILED`, `npm ERR!`, `real\t`)
- drop: noise lines, blank-line runs (collapse 2+ blanks to one), duplicate consecutive lines
- prepend exactly one line:
  `[log-lean] <N> lines -> <M> lines; full output kept by Hermes`
- if the kept set still exceeds **80 lines**, keep the first 60 and the last 20 with a single
  `[... trimmed by log-lean ...]` marker line between them
- output must end with a newline if the input did

Never: rewrite output that has no failure signature; drop a line matching a failure regex;
reorder lines; parse or read files; use network, subprocess, environment variables, or settings.

**Idempotent:** if the text already starts with `[log-lean]`, return it unchanged.
**All-or-nothing:** if any internal step raises, return `None` (fail open — noise beats losing a cause).

### Failure regexes (case-sensitive unless noted)

`\bFAIL\b`, `\bFAILED\b`, `\bERROR\b`, `AssertionError`, `Expected:`, `Received:`,
`Traceback \(most recent call last\)`, `panicked at`, `\bfatal:`, `Unhandled`,
`TypeError`, `ReferenceError`, `SyntaxError`, `RangeError`, `error TS\d+`, `error\[E\d+\]`,
`✗`, `✕`, `\bnot ok \d+`, `npm ERR!`, `BUILD FAILED`, `Compilation error`, `^\s*E\s+assert`,
`FAILED \(failures=`, `FAILED tests/`, `\bfailures?:\s*\d+`, `(?i)^\s*(error|err)\b`

### Noise regexes

`^\s*ok \d+`, `^\s*✓`, `^\s*√`, `^\s*PASS`, `^\s*\.+\s*$`, `^\s*\[\d+/\d+\]`,
`^npm WARN`, `^npm http`, `^Downloading `, `^Collecting `, `^Installing collected`,
`^Resolving dependencies`, `^\s*$` (blank), and lines that are only progress-bar characters
(`[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏|/\\-]+` or digits with `%`).

## Deliverables

```
plugin.yaml
__init__.py          # thin: validate input, call lean(), register the hook
lean.py              # pure functions only: strip_ansi, classify, select, render
README.md            # what it does, before/after example, how to disable
tests/test_lean.py   # pytest
```

## Tests (pytest, no network, no fixtures on disk)

1. pytest failure with 300 `ok` lines → kept fails, passing lines gone, header present, exit summary kept
2. jest failure with 200 `✓` lines → same shape
3. rust `panicked at` block inside 150 lines of `Compiling` chatter
4. npm build failure (`npm ERR!`) with install noise
5. clean successful run with 500 passing lines → `None` (no failure signature)
6. small failure (< 4000 chars and < 80 lines) → `None` (untouched)
7. failure with fewer than 5 noise lines → `None`
8. ANSI-heavy output → escapes removed, no stray `[0m`
9. no trailing newline in input → output still correct
10. idempotency: `lean(lean(x)) == lean(x)`
11. output near the 80-line cap → trim marker present, first 60 + last 20 kept
12. pathological input (single 200 KB line) → returns within 100 ms or `None`, never raises

## Attribution and provenance

This is **not a fork and copies no code**. The idea comes from `0xdierich/token-saver-hub`'s
`run-lean.mjs` (MIT, 190 lines) — a wrapper that filters one command's output. This plugin is an
independent implementation of a different thing (a Hermes hook, not a wrapper). Say so in the
README, credit the inspiration by name and link, and keep the licence MIT.

## Constraints

- Python 3.11+ syntax; **stdlib only**; no dependencies; no `print` in library code
- Do not modify Hermes core, `progress-squash`, or any other plugin
- Do not install into `~/.hermes/plugins/` — Hermes installs after review
- Keep every function pure and unit-testable; type hints on public functions

## Acceptance (Hermes will verify)

- `pytest -q` green, `python -m compileall .` clean
- a real before/after on a realistic failing pytest run, with the line counts it reports
- `plugin.yaml` parses and matches progress-squash's key shape
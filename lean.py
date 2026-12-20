"""Pure filtering of captured terminal output."""

import re
from enum import Enum, auto

_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b\n]*(?:\x07|\x1b\\))")
_FAILURE = re.compile(
    r"\b(?:FAIL|FAILED|ERROR)\b|AssertionError|Expected:|Received:|"
    r"Traceback \(most recent call last\)|panicked at|\bfatal:|Unhandled|"
    r"TypeError|ReferenceError|SyntaxError|RangeError|error TS\d+|error\[E\d+\]|"
    r"✗|✕|^\s*●\s+|\bnot ok \d+|npm ERR!|BUILD FAILED|Compilation error|^\s*E\s+assert|"
    r"FAILED \(failures=|FAILED tests/|\bfailures?:\s*\d+|(?i:^\s*(error|err)\b)"
)
_ZERO_COUNT = re.compile(r"\bfailures?:\s*0\b|\b0\s+ERROR\b")
_NODE_ID = r"(?!>)[^\s:]{1,200}(?:::[^\s:]{1,200})+"
_PYTEST_ID = rf"^(?:{_NODE_ID}|\s*test_\w+(?:\[.*\])?)\s+"
_PYTEST_SUFFIX = r"(?:\s+\(.*\))?(?:\s+\[\s*\d+%\])?\s*$"
_PYTEST_STATUS = _PYTEST_ID + r"(?:PASSED|SKIPPED|XFAIL)" + _PYTEST_SUFFIX
_UNITTEST = r"^(?:(?!>|E\s)\S+ \(\S+\)|\s+test_\w+ \(\S+\)|\s*Doctest:.*?) \.\.\. "
_UNITTEST_OK = (
    rf"{_UNITTEST}(?:ok\b|skipped\b|expected failure\b)"
    r"|^\s*test_\w+ \(\S+\)\s*$"
)
_CARGO_OK = r"^test \S+ \.\.\. (?:ok\s*$|ignored\b|bench:\s+[\d,]+ ns/iter\b)"
_GO_STATUS = r"^\s*(?:=== (?:RUN|PAUSE|CONT|NAME|SKIP)\s+|--- (?:PASS|SKIP):)"
_FAILURE_DETAIL = re.compile(r"\bassert\b|\bpanic\b|Error Trace|Traceback|rror:")
_RUNNER_PASS = re.compile(
    r"^\s*(?:✓|✔|√)|"
    r"^\s+test_\w+\s+\w+Error(?:\s+ok)?\s*$|"
    rf"{_GO_STATUS}|{_CARGO_OK}|"
    rf"{_UNITTEST_OK}|"
    rf"{_PYTEST_STATUS}|{_PYTEST_ID}XPASS{_PYTEST_SUFFIX}|"
    rf"^{_NODE_ID}\s+\w+Error\s+PASSED{_PYTEST_SUFFIX}"
)
_BARE_PASS = re.compile(
    r"^\s*(?:ok\b|PASS\b)|"
    r"^(?!.*\b(?:FAIL|FAILED|ERROR)\b).*\bSUCCESS\s*$"
)
_LOG_ERROR = re.compile(
    r"^\s*(?:\d{4}-\d\d-\d\d[ T])?\d\d:\d\d:\d\d(?:[.,]\d+)?Z?\s+\[?ERROR\b"
    r"|^\s*(?:\[(?:DEBUG|INFO|WARN|WARNING)\]\s*|(?:DEBUG|INFO|WARN|WARNING)\s+)ERROR\b"
    r"|^\s*\[ERROR\]"
)
_LOG_FAILURE = re.compile(r"fail|assert|error:|exception|traceback", re.I)
_NOISE = re.compile(
    r"^\s*(?:ok \d+|✓|✔|√|PASS\b|\.+\s*$|\[\d+/\d+\]|(?:[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]+|\d+%)\s*$)"
    rf"|{_PYTEST_STATUS}"
    rf"|{_UNITTEST_OK}|{_CARGO_OK}|{_GO_STATUS}"
    r"|^(?:npm WARN|npm http|Downloading |Collecting |Installing collected|Resolving dependencies)"
)
_SUMMARY = re.compile(r"passed|failed|error|exit code|BUILD FAILED|npm ERR!|real\t", re.I)


class Kind(Enum):
    FAILURE = auto()
    NOISE = auto()
    BLANK = auto()
    OTHER = auto()


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def classify(line: str) -> Kind:
    if not line.strip():
        return Kind.BLANK
    if _FAILURE.search(line):
        return Kind.FAILURE
    return Kind.NOISE if _NOISE.match(line) else Kind.OTHER


def select(lines: list[str], kinds: list[Kind]) -> list[str]:
    """Merge overlapping windows before suppressing noise and repetitions."""
    keep = set()
    for i, kind in enumerate(kinds):
        if kind is Kind.FAILURE:
            keep.update(range(i - 2, i + 4))

    result: list[str] = []
    last_emitted = -1
    run_start = 0
    for i, (line, kind) in enumerate(zip(lines, kinds, strict=True)):
        if i and line != lines[i - 1]:
            run_start = i
        summary = i >= len(lines) - 3 and _SUMMARY.search(line)
        if not summary and (i not in keep or kind is Kind.NOISE):
            continue
        if kind is not Kind.FAILURE and last_emitted >= run_start:
            continue
        if kind is Kind.BLANK and result and not result[-1].strip():
            continue
        result.append(line)
        last_emitted = i
    return result


def render(lines: list[str], total: int, trailing_newline: bool) -> str | None:
    if len(lines) > 80:
        # A fixed head/tail cut must never hide a diagnostic.
        if any(_FAILURE.search(line) for line in lines[60:-20]):
            return None
        lines = lines[:60] + ["[... trimmed by log-lean ...]"] + lines[-20:]
    unit = "line" if len(lines) == 1 else "lines"
    header = f"[log-lean] {total} lines -> {len(lines)} {unit}; full output kept by Hermes"
    return "\n".join([header, *lines]) + ("\n" if trailing_newline else "")


def lean(text: str) -> str | None:
    """Return None whenever Hermes should use the original capture."""
    try:
        if text.startswith("[log-lean]"):
            return text
        if len(text) < 4000 and text.count("\n") < 80:
            return None
        lines = strip_ansi(text).split("\n")
        if lines[-1] == "":
            lines.pop()
        if len(lines) < 6:
            return None
        kinds = [classify(line) for line in lines]
        if kinds.count(Kind.NOISE) < 5:
            return None
        if not any(
            kind is Kind.FAILURE
            and not _RUNNER_PASS.match(line)
            and (not _BARE_PASS.match(line) or _FAILURE_DETAIL.search(line))
            and (not _LOG_ERROR.match(line) or _LOG_FAILURE.search(line))
            and _FAILURE.search(_ZERO_COUNT.sub(" ", line))
            for line, kind in zip(lines, kinds, strict=True)
        ):
            return None
        return render(select(lines, kinds), len(lines), text.endswith("\n"))
    except Exception:
        return None

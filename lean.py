"""Pure filtering of captured terminal output."""

import re
from enum import Enum, auto

_MAX_BYTES = 512 * 1024
_MAX_LINES = 6000
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b\n]*(?:\x07|\x1b\\))")
_FAILURE = re.compile(
    r'^\s*(?:E |>(?!>)|File "[^"]+", line \d+|StopIteration\b|'
    r'[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt)\b)|'
    r"\b(?:FAIL|FAILED|ERROR)\b|AssertionError|Expected:|Received:|"
    r"Traceback \(most recent call last\)|panicked at|\bfatal:|Unhandled|"
    r"TypeError|ReferenceError|SyntaxError|RangeError|error TS\d+|error\[E\d+\]|"
    r"✗|✕|^\s*●\s+|\bnot ok \d+|npm ERR!|BUILD FAILED|Compilation error|^\s*E\s+assert|"
    r"FAILED \(failures=|FAILED tests/|\bfailures?:\s*\d+|(?i:^\s*(error|err)\b)"
)
_ZERO_COUNT = re.compile(r"\bfailures?:\s*0\b|\b0\s+ERROR\b")
_NODE_ID = r"(?!>)[^\s:]{1,200}+(?:::[^\s:]{1,200}+){1,1365}+"
_PYTEST_ID = rf"^(?:{_NODE_ID}|\s{{0,4096}}+test_\w{{1,4096}}+(?:\[.{{0,4096}}\])?)\s{{1,4096}}+"
_PYTEST_SUFFIX = (
    r"(?:\s{1,4096}+\(.{0,4096}\))?+"
    r"(?:\s{1,4096}+\[\s{0,4096}+\d{1,4}+%\])?+\s{0,4096}+$"
)
_PYTEST_STATUS = _PYTEST_ID + r"(?:PASSED|SKIPPED|XFAIL)" + _PYTEST_SUFFIX
_XFAIL = r"^\s{0,4096}+(?i:xfail)\b"
_CONSOLE_PASS = re.compile(r"^\s*console\.error\b(?!.*(?:●|FAIL|Expected|Received|✕))")
_UNITTEST = r"^(?:(?!>|E\s)\S+ \(\S+\)|\s+test_\w+ \(\S+\)|\s*Doctest:.*?) \.\.\. "
_UNITTEST_OK = (
    rf"{_UNITTEST}(?:ok\b|skipped\b|expected failure\b)"
    r"|^\s*test_\w+ \(\S+\)\s*$"
)
_CARGO_OK = r"^test \S+ \.\.\. (?:ok\s*$|ignored\b|bench:)"
_GO_STATUS = r"^\s*(?:=== (?:RUN|PAUSE|CONT|NAME|SKIP)\s+|--- (?:PASS|SKIP):)"
_FAILURE_DETAIL = re.compile(r"\bassert\b|\bpanic\b|Error Trace|Traceback|rror:")
_RUNNER_PASS = re.compile(
    r"^\s*(?:✓|✔|√)|"
    r"^\s+test_\w+\s+\w+Error(?:\s+ok)?\s*$|"
    rf"{_XFAIL}|{_GO_STATUS}|{_CARGO_OK}|"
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
    rf"|{_XFAIL}|{_CONSOLE_PASS.pattern}|{_PYTEST_STATUS}"
    rf"|{_UNITTEST_OK}|{_CARGO_OK}|{_GO_STATUS}"
    r"|^(?:npm WARN|npm http|Downloading |Collecting |Installing collected|Resolving dependencies)"
)
_SUMMARY = re.compile(r"(?-i:^OK\b)|passed|failed|error|exit code|BUILD FAILED|npm ERR!|real\t", re.I)


class Kind(Enum):
    FAILURE = auto()
    NOISE = auto()
    BLANK = auto()
    OTHER = auto()


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def classify(line: str) -> Kind:
    if len(line) > 4096:
        return Kind.OTHER
    if not line.strip():
        return Kind.BLANK
    if _FAILURE.search(line):
        return Kind.FAILURE
    return Kind.NOISE if _NOISE.match(line) else Kind.OTHER


# Exclude pytest's "_ _ _ ..." separators between frames.
_HEADER = re.compile(r"^_+ (?![_ ]+$).+ _+\s*$")
_TRACE = "Traceback (most recent call last):"
_TRIM = "[... trimmed by log-lean ...]"


def _banner(line: str) -> bool:
    line = line.rstrip()
    return len(line) >= 8 and line.startswith("====") and line.endswith("====")


_RULE = re.compile(r"(?:-{4,}|={4,})\s*$")


def _continuation(line):
    return (bool(line.strip()) and not _RULE.fullmatch(line)
            and (line[0].isspace() or line.startswith(("E ", "-", "+", "?", "!"))))


_UNIT_START = ("FAIL: ", "ERROR: ")
_UNIT_RULE = re.compile(r"-{20,}|={20,}")
_UNIT_VERDICT = re.compile(r"^(?:Ran \d+ tests?|(?:OK|FAILED)\b)")


def _blocks(lines):
    """Yield half-open spans, giving enclosing pytest sections precedence."""
    i = 0
    while i < len(lines):
        start = i
        i += 1
        if _HEADER.match(lines[start]):
            while i < len(lines) and not (_HEADER.match(lines[i]) or _banner(lines[i])):
                i += 1
        elif lines[start].startswith(_UNIT_START):
            while i < len(lines):
                if i + 1 < len(lines) and _UNIT_RULE.fullmatch(lines[i]):
                    following = lines[i + 1]
                    if following.startswith(_UNIT_START) or _UNIT_VERDICT.match(following):
                        break
                i += 1
        elif lines[start].strip() == _TRACE:
            while i < len(lines):
                line = lines[i]
                if _HEADER.match(line) or _banner(line):
                    break
                i += 1
                if line and not line[0].isspace() and not line.startswith("E ") and line != _TRIM:
                    if _FAILURE.search(line):
                        while i < len(lines) and _continuation(lines[i]):
                            i += 1
                    break
        else:
            continue
        yield start, i


def select(lines: list[str], kinds: list[Kind]) -> list[str] | None:
    """Keep blocks intact and use local context for standalone diagnostics."""
    blocks = dict(_blocks(lines))
    details = set()
    following = False
    for i, (line, kind) in enumerate(zip(lines, kinds, strict=True)):
        if following and _continuation(line):
            details.add(i)
        else:
            following = kind is Kind.FAILURE
    keep = set()
    end = 0
    for i, kind in enumerate(kinds):
        if i in blocks:
            end = blocks[i]
        if i >= end and kind is Kind.FAILURE:
            keep.update(range(i - 2, i + 4))

    result: list[str] = []
    last_emitted = -1
    end = run_start = 0
    for i, (line, kind) in enumerate(zip(lines, kinds, strict=True)):
        if i in blocks:
            end = blocks[i]
            if end - i > 40 and not line.startswith(_UNIT_START):
                if any(kinds[j] is Kind.FAILURE or j in details for j in range(i + 20, end - 20)):
                    return None
                result.extend(lines[i:i + 20])
                result.append(_TRIM)
                result.extend(lines[end - 20:end])
            else:
                result.extend(lines[i:end])
        if i < end:
            continue
        if i == end or line != lines[i - 1]:
            run_start = i
        summary = i >= len(lines) - 3 and _SUMMARY.search(line)
        if i in details:
            result.append(line)
            last_emitted = i
            continue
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
        if any(start < len(lines) - 20 and end > 60 for start, end in _blocks(lines)):
            return None
        if _continuation(lines[60]):
            return None
        if any(_FAILURE.search(line) for line in lines[60:-20]):
            return None
        lines = lines[:60] + [_TRIM] + lines[-20:]
    unit = "line" if len(lines) == 1 else "lines"
    header = f"[log-lean] {total} lines -> {len(lines)} {unit}; full output kept by Hermes"
    return "\n".join([header, *lines]) + ("\n" if trailing_newline else "")


_PASS_SUMMARY = re.compile(r"^=*\s*(?:0 failed,\s*)?\d+ passed\b")
_FAILED_COUNT = re.compile(r"\b[1-9]\d* (?:failed|errors?)\b")
_DOC_TEST = re.compile(r"^\s*test_\w+ \(\S+\)\s*$")
_CONSOLE = re.compile(r"^\s*console\.\w+")
_CONSOLE_FAILURE = re.compile(r"●|Expected|Received|✕")


def _passing_console(lines):
    ignored = set()
    i = 0
    while i < len(lines):
        start = i
        i += 1
        if not _CONSOLE.match(lines[start]):
            continue
        while i < len(lines) and (not lines[i] or lines[i][0].isspace()) and not _CONSOLE.match(lines[i]):
            i += 1
        if not any(_CONSOLE_FAILURE.search(lines[j]) for j in range(start, i)):
            ignored.update(range(start, i))
    return ignored


def _diagnostics(lines, kinds):
    """Exclude runner output that can quote arbitrary error messages."""
    green_pytest = any(_PASS_SUMMARY.match(s) and not _FAILED_COUNT.search(s) for s in lines)
    green_jest = any(re.match(r"^\s*(?:PASS\s+\S|(?:Tests|Test Suites):\s+\d+ passed\b)", s)
                     and not _FAILED_COUNT.search(s) for s in lines)
    warnings = False
    console = _passing_console(lines) if green_jest else set()
    for i, (line, kind) in enumerate(zip(lines, kinds, strict=True)):
        if green_pytest and _banner(line):
            warnings = "warnings summary" in line.lower()
        if kind is not Kind.FAILURE or warnings or i in console or (
            green_jest and line.strip() == "● Console"
        ):
            continue
        if not green_jest and _CONSOLE_PASS.match(line):
            continue
        if i and _DOC_TEST.match(lines[i - 1]) and (
            re.search(r"\.\.\. (?:ok|expected failure)\s*$", line)
            or (i + 1 < len(lines) and lines[i + 1].strip() in ("ok", "expected failure"))
        ):
            continue
        yield line


def lean(text: str) -> str | None:
    """Return None whenever Hermes should use the original capture."""
    try:
        if len(text) > _MAX_BYTES or len(text.encode()) > _MAX_BYTES:
            return None
        newlines = text.count("\n")
        if newlines + int(not text.endswith("\n")) > _MAX_LINES:
            return None
        if any(len(line) > 4096 or len(line.encode()) > 4096 for line in text.split("\n")):
            return None
        if text.startswith("[log-lean]"):
            return text
        if len(text) < 4000 and newlines < 80:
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
            not _RUNNER_PASS.match(line)
            and (not _BARE_PASS.match(line) or _FAILURE_DETAIL.search(line))
            and (not _LOG_ERROR.match(line) or _LOG_FAILURE.search(line))
            and _FAILURE.search(_ZERO_COUNT.sub(" ", line))
            for line in _diagnostics(lines, kinds)
        ):
            return None
        selected = select(lines, kinds)
        if selected is None:
            return None
        return render(selected, len(lines), text.endswith("\n"))
    except Exception:
        return None

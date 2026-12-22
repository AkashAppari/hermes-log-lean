"""Remove recognised noise from captured terminal output.

A line is removed only if it is recognised noise or an exact repeat of the line
before it. Everything else is kept, and every removal leaves a marker. The
failure patterns never decide what is kept over an unknown line. They open the
gate, and they stop a failure from being treated as noise or as a repeat.
"""

import re
from enum import Enum, auto

_MAX_BYTES = 512 * 1024
_MAX_LINES = 6000
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b\n]*(?:\x07|\x1b\\))")
# An agent must never lose these, whatever else the line looks like.
_ALWAYS = (
    r"\[Command timed out|\[Command interrupted|OUTPUT TRUNCATED|Segmentation fault|"
    r"No space left on device|command not found|Fatal Python error"
)
_EXCEPTION = (
    r"^\s*(?:\S+:\d+:\s+)?(?:StopIteration\b|"
    r"[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Expired)\b|"
    r"(?:[A-Za-z_]\w*\.)+[A-Z]\w*(?=:\s))"
)
_FAILURE = re.compile(
    rf"{_ALWAYS}|{_EXCEPTION}|"
    r'^\s*(?:E |>\s{2}|File "[^"]+", line \d+)|'
    r"\b(?:FAIL|FAILED|ERROR)\b|AssertionError|Expected:|Received:|"
    r"Traceback \(most recent call last\)|panicked at|\bfatal:|Unhandled|"
    r"TypeError|ReferenceError|SyntaxError|RangeError|error TS\d+|error\[E\d+\]|"
    r"✗|✕|^\s*●\s+|\bnot ok \d+|npm ERR!|^npm (?:error|warn)\b|Compilation error|"
    r"\bfailures?:\s*\d+|\b[1-9]\d* failing\b|\bFound [1-9]\d* errors?\b|"
    r"\bundefined(?: reference|:)|make(?:\[\d+\])?: \*\*\*|\b[Ee]rror:|^::error\b|^\s*(?i:error|err)\b"
)
_ZERO_COUNT = re.compile(r"\bfailures?:\s*0\b|\b0\s+ERROR\b")
_NODE_ID = r"(?!>)[^\s:]{1,200}+(?:::[^\s:]{1,200}+){1,1365}+"
_PYTEST_ID = rf"^(?:{_NODE_ID}|\s{{0,4096}}+test_\w{{1,4096}}+(?:\[.{{0,4096}}\])?)\s{{1,4096}}+"
_PYTEST_SUFFIX = (
    r"(?:\s{1,4096}+\(.{0,4096}\))?+"
    r"(?:\s{1,4096}+\[\s{0,4096}+\d{1,4}+%\])?+\s{0,4096}+$"
)
_PYTEST_STATUS = _PYTEST_ID + r"(?:PASSED|SKIPPED|XFAIL)" + _PYTEST_SUFFIX
_QUIET = re.compile(r" *[.sxXFE][.sxXFE ]*(?:\[ *(?:[0-9]{1,2}|100)%\])?")
_XDIST = r"^\[gw\d+\]\s+(?:\[\s*\d+%\]\s+)?(?:PASSED|SKIPPED|XFAIL)\s+(?=\S)"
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
    rf"{_XDIST}|{_PYTEST_STATUS}|{_PYTEST_ID}XPASS{_PYTEST_SUFFIX}|"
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
# A line with one of these words is never noise. The XFAIL and "... expected failure"
# statuses are the only exceptions, because they contain "fail" and mean a pass.
_DIAGNOSTIC = r"(?i:(?<!\bx)(?<!\.\.\. expected )fail|error|undefined|could not|warning)"
# Progress lines carry free text, so they get a wider check than test results do.
_PROGRESS_DIAGNOSTIC = (
    r"(?i:cannot|can't|unable|denied|not found|no such|missing|refused|killed|abort|panic|"
    r"fatal|exception|traceback|corrupt|timed? ?out|unresolved|invalid|mismatch)|\b[A-Z]+ [45]\d\d\b"
)
_NOISE = re.compile(
    r"(?=(?:"
    r"^\s*(?:ok \d+|✓|✔|√|PASS\b|\.+\s*$|(?:[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]+|\d+%)\s*$)"
    rf"|{_XFAIL}|{_XDIST}|{_PYTEST_STATUS}"
    rf"|{_UNITTEST_OK}|{_CARGO_OK}|{_GO_STATUS}"
    r"|(?:\s*\[\d+/\d+\]|npm WARN|npm http|Downloading |Collecting |Installing collected|Resolving dependencies)"
    rf"(?!.*(?:{_PROGRESS_DIAGNOSTIC}))))(?!.*(?:{_DIAGNOSTIC}|{_ALWAYS}))"
)


class Kind(Enum):
    FAILURE = auto()
    NOISE = auto()
    BLANK = auto()
    OTHER = auto()


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def classify(line: str, *, quiet=True) -> Kind:
    if len(line) > 4096:
        return Kind.OTHER
    if not line.strip():
        return Kind.BLANK
    if quiet and _QUIET.fullmatch(line):
        return Kind.NOISE
    if _FAILURE.search(line):
        return Kind.FAILURE
    # A progress bar may overwrite itself with something that is not noise.
    if all(_NOISE.match(part) for part in line.split("\r") if part.strip()):
        return Kind.NOISE
    return Kind.OTHER


_GO_START = re.compile(r"^\s*=== (?:RUN|PAUSE|CONT|NAME)\s+(\S+)")
_GO_DONE = re.compile(r"^\s*(?:--- (?:PASS|SKIP):|=== SKIP)\s+(\S+)")
_XDIST_DONE = re.compile(rf"{_XDIST}(.+)")
_UNIT_NAME = re.compile(r"^\s*test_\w+ \(\S+\)\s*$")
_UNIT_DONE = re.compile(r"\.\.\. (?:ok|skipped\b.*|expected failure)\s*$")


def _classify_all(lines, quiet_end=0):
    """Classify lines, treating a test's start line as noise only if the test passed."""
    kinds = [classify(line, quiet=i < quiet_end) for i, line in enumerate(lines)]
    go = {m[1] for line in lines if (m := _GO_DONE.match(line))}
    xdist = {m[1].strip() for line in lines if (m := _XDIST_DONE.match(line))}
    for i, line in enumerate(lines):
        if kinds[i] is Kind.NOISE:
            if (m := _GO_START.match(line)) and m[1] not in go:
                kinds[i] = Kind.OTHER
            elif _UNIT_NAME.match(line) and not (
                i + 1 < len(lines) and _UNIT_DONE.search(lines[i + 1])
            ):
                kinds[i] = Kind.OTHER
        elif kinds[i] is Kind.OTHER and line.strip() in xdist and not re.search(_DIAGNOSTIC, line):
            kinds[i] = Kind.NOISE
    return kinds


# Exclude pytest's "_ _ _ ..." separators between frames.
_HEADER = re.compile(r"^_+ (?![_ ]+$).+ _+\s*$")
# Tests can print their own "==== text ====" lines, so only pytest's titles count.
_BANNER = re.compile(
    r"^={3,} (?:test session starts|FAILURES|ERRORS|PASSES|XFAILURES|XPASSES|"
    r"warnings summary(?: \(final\))?|(?:rerun )?short test summary info|rerun test summary info|"
    r"slowest (?:\d+ )?(?:test )?durations|tests coverage|no tests (?:ran|collected)\b.*|"
    r"\d+ (?:failed|passed|skipped|deselected|xfailed|xpassed|warnings?|errors?|rerun)\b.* in [\d.]+s.*"
    r") ={3,}\s*$"
)
_TRACEBACK = re.compile(r"^(.*?)Traceback \(most recent call last\):\s*$")
_CHAINED = (
    "During handling of the above exception, another exception occurred:",
    "The above exception was the direct cause of the following exception:",
)
_EXCEPTION_LINE = re.compile(rf"(?:{_EXCEPTION})(?::|\s*$| \[)")
_DIGIT = re.compile(r"\d")
_UNIT_START = ("FAIL: ", "ERROR: ")
_UNIT_HEADER = re.compile(r"^(?:FAIL|ERROR): [\w.]+(?: [(\[]|\s*$)")
_UNIT_RULE = re.compile(r"-{20,}|={20,}")
_UNIT_VERDICT = re.compile(r"^(?:Ran \d+ tests?|(?:OK|FAILED)\b)")


def _section(line):
    return _HEADER.match(line) or _BANNER.match(line)


def _message_end(i, body):
    """Skip an exception line and its message, which runs to the next blank line."""
    while (text := body(i)) is not None and text.strip() and not _TRACEBACK.match(text):
        i += 1
    return i


def _traceback_end(lines, i, prefix):
    """Find the end of a traceback, including any exceptions chained to it."""
    # CI timestamps change on every line, so compare prefixes with digits masked.
    masked = _DIGIT.sub("0", prefix)

    def body(j):
        if j >= len(lines) or _section(lines[j]):
            return None
        if _DIGIT.sub("0", lines[j][:len(prefix)]) == masked:
            return lines[j][len(prefix):]
        return "" if _DIGIT.sub("0", lines[j]).strip() == masked.strip() else None

    def skip_blank(j):
        while (text := body(j)) is not None and not text.strip():
            j += 1
        return j

    while True:
        while (text := body(i)) is not None and (not text.strip() or text[0].isspace()):
            i += 1
        i = _message_end(i, body)
        link = skip_blank(i)
        if (body(link) or "").strip() not in _CHAINED:
            return i
        i = skip_blank(link + 1)
        if not _TRACEBACK.match(body(i) or ""):
            return link + 1
        i += 1


def _blocks(lines, kinds):
    """Yield half-open failure spans, giving enclosing pytest sections precedence."""
    def body(j):
        return None if j >= len(lines) or _section(lines[j]) else lines[j]

    i = 0
    while i < len(lines):
        start = i
        i += 1
        if _HEADER.match(lines[start]):
            while i < len(lines) and not _section(lines[i]):
                i += 1
        elif kinds[start] is not Kind.FAILURE:
            continue
        elif _UNIT_HEADER.match(lines[start]):
            while i < len(lines):
                if i + 1 < len(lines) and _UNIT_RULE.fullmatch(lines[i]):
                    following = lines[i + 1]
                    if following.startswith(_UNIT_START) or _UNIT_VERDICT.match(following):
                        break
                i += 1
        elif match := _TRACEBACK.match(lines[start]):
            i = _traceback_end(lines, i, match[1])
        elif _EXCEPTION_LINE.match(lines[start]):
            i = _message_end(i, body)
        else:
            continue
        yield start, i


_BLOCK_CAP = 40
_TOTAL_CAP = 80


def _marker(count):
    return f"[... {count} lines removed by log-lean ...]"


def select(lines: list[str], kinds: list[Kind]) -> tuple[list[str], int]:
    """Return the output lines, including markers, and the number of lines removed."""
    removable = [
        kind is Kind.NOISE or (i > 0 and kind is not Kind.FAILURE and line == lines[i - 1])
        for i, (line, kind) in enumerate(zip(lines, kinds, strict=True))
    ]
    protected = set()
    bare = [line.rstrip("\r") for line in lines]
    for start, end in _blocks(bare, kinds):
        if end - start <= _BLOCK_CAP or _UNIT_HEADER.match(bare[start]):
            protected.update(range(start, end))
        else:
            half = _BLOCK_CAP // 2
            protected.update(range(start, start + half), range(end - half, end))
    if sum(i in protected or not drop for i, drop in enumerate(removable)) > _TOTAL_CAP:
        protected.clear()

    result: list[str] = []
    removed = i = 0
    while i < len(lines):
        start = i
        while i < len(lines) and removable[i] and i not in protected:
            i += 1
        if i == start:
            result.append(lines[i])
            i += 1
            continue
        run = lines[start:i]
        marker = _marker(len(run))
        # A marker longer than the text it replaces would only lose information.
        if sum(len(line) + 1 for line in run) <= len(marker) + 1:
            result.extend(run)
        else:
            result.append(marker)
            removed += len(run)
    return result, removed


def render(lines: list[str], total: int, removed: int, trailing_newline: bool) -> str:
    header = (f"[log-lean] {total} lines -> {total - removed} lines, "
              f"{removed} removed (rerun the command to see them)")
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
        if green_pytest and _BANNER.match(line):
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
        # Redaction runs later and needs a key's BEGIN and END lines together.
        if "-----BEGIN" in text or "-----BEGIN" in strip_ansi(text):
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
        bare = [line.rstrip("\r") for line in lines]
        # Quiet reports can contain matrix-shaped source text and repeated
        # diagnostics. Leave the entire report after the matrix intact.
        end = next((i for i, line in enumerate(bare) if _BANNER.match(line)
                    and "test session starts" not in line), len(lines))
        matrix = [line for line in bare[:end] if _QUIET.fullmatch(line)]
        # Bare x/s text alone is ambiguous outside a quiet run.
        quiet = any("%" in row or "F" in row or "E" in row for row in matrix)
        if quiet:
            summary = next((i for i in range(end, len(bare))
                            if "short test summary info" in bare[i] and _BANNER.match(bare[i])), end)
            entries = bare[summary:] if end < len(lines) else bare
            for marker, status in (("F", "FAILED "), ("E", "ERROR ")):
                if sum(row.count(marker) for row in matrix) > sum(
                    line.startswith(status) and bool(line[len(status):].strip()) for line in entries
                ):
                    return None
        else:
            end = len(lines)
        kinds = _classify_all(bare, end if quiet else 0)
        if kinds.count(Kind.NOISE) < 5:
            return None
        if not any(
            not _RUNNER_PASS.match(line)
            and (not _BARE_PASS.match(line) or _FAILURE_DETAIL.search(line))
            and (not _LOG_ERROR.match(line) or _LOG_FAILURE.search(line))
            and _FAILURE.search(_ZERO_COUNT.sub(" ", line))
            for line in _diagnostics(bare, kinds)
        ):
            return None
        kept, removed = select(lines[:end], kinds[:end])
        kept.extend(lines[end:])
        if not removed:
            return None
        result = render(kept, len(lines), removed, text.endswith("\n"))
        return result if len(result) < len(text) else None
    except Exception:
        return None

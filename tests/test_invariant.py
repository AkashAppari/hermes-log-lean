"""The retention invariant, with one test per audit finding (F1 to F11).

Each docstring says whether its input is REAL (captured from the named tool) or
REALISTIC (written by hand in the tool's format). Assertions compare literal lines or
use the parser below. None of them asks lean.py which lines matter.
"""
import re
from importlib import import_module
from pathlib import Path
from random import Random

import pytest

plugin = import_module(Path(__file__).resolve().parents[1].name)
lean = import_module(f"{plugin.__name__}.lean")
hook = plugin._transform_terminal_output

REAL = Path(__file__).parent / "fixtures" / "real"
TAP = [f"ok {i} - works" for i in range(1, 91)]
NINJA = [f"[{i}/200] Building CXX object src/CMakeFiles/app.dir/file{i}.cc.o" for i in range(1, 171)]
MARKER = re.compile(r"\[\.\.\. (\d+) lines removed by log-lean \.\.\.\]")
HEADER = re.compile(
    r"\[log-lean\] (\d+) lines -> (\d+) lines, (\d+) removed \(rerun the command to see them\)")


def removed_lines(raw, out):
    """Replay the output against the input and return the removed (index, line) pairs.

    This fails unless every kept line is in order and every removal has a marker
    in its place with the right count.
    """
    assert isinstance(out, str), "the filter declined"
    header, *body = out.removesuffix("\n").split("\n")
    source = raw.removesuffix("\n").split("\n")
    removed, i = [], 0
    for line in body:
        if match := MARKER.fullmatch(line):
            count = int(match[1])
            removed += list(enumerate(source))[i:i + count]
            i += count
        else:
            assert i < len(source) and line == source[i], f"unmarked removal before {line!r}"
            i += 1
    assert i == len(source), "unmarked removal at the end"
    total, kept, gone = map(int, HEADER.fullmatch(header).groups())
    assert (total, gone) == (len(source), len(removed)) and kept + gone == total
    return removed


def check(diagnostics, noise=TAP):
    """Require every diagnostic line to survive and all the noise to go."""
    raw = "\n".join([*noise, *diagnostics]) + "\n"
    out = lean.lean(raw)
    assert [line for _, line in removed_lines(raw, out)] == list(noise)
    return out


# F1. An unrecognised diagnostic must survive.

GCC = """\
src/main.c: In function 'main':
src/main.c:12:5: error: 'foo' undeclared (first use in this function)
   12 |     foo = 3;
      |     ^~~
src/main.c:12:5: note: each undeclared identifier is reported only once
make: *** [Makefile:14: src/main.o] Error 1"""
LD = """\
/usr/bin/ld: main.o: in function `main':
main.c:(.text+0x9): undefined reference to `first_symbol'
/usr/bin/ld: main.c:(.text+0x13): undefined reference to `second_symbol'
collect2: error: ld returned 1 exit status"""
RUSTC = """\
error[E0308]: mismatched types
 --> src/main.rs:2:18
  |
2 |     let x: i32 = "a";
  |            ---   ^^^ expected `i32`, found `&str`
  |            |
  |            expected due to this
error: could not compile `app` (bin "app") due to 1 previous error"""
GO = """\
# example.com/app
./a.go:7:2: undefined: bar
./b.go:12:2: undefined: foo
FAIL\texample.com/app [build failed]"""
MYPY = """\
a.py:2: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
Found 1 error in 1 file (checked 1 source file)"""
RUFF = """\
F401 [*] `os` imported but unused
 --> a.py:1:8
  |
1 | import os
  |        ^^
2 | x: int = "a"
  |
help: Remove unused import: `os`

Found 1 error.
[*] 1 fixable with the `--fix` option."""
CARGO = """\
---- tests::bad stdout ----
thread 'tests::bad' panicked at src/lib.rs:12:9:
assertion `left == right` failed: totals differ
  left: 4
 right: 5
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace"""
NPM10 = """\
npm error code 2
npm error path /srv/app/node_modules/native
npm error command failed
npm error gyp: binding.gyp not found
npm error A complete log of this run can be found in: /srv/app/debug-0.log"""
MOCHA = """\
  90 passing (9ms)
  2 failing

  1) s
       bad one:

      AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:

1 !== 2

      + expected - actual

      -1
      +2
      
      at Context.<anonymous> (t.js:1:108)

  2) s
       bad two:

      AssertionError [ERR_ASSERTION]: Expected values to be strictly deep-equal:
+ actual - expected

  {
+   a: 1
-   a: 2
  }
"""


@pytest.mark.parametrize("block, essential", [
    (GCC, "error: 'foo' undeclared"), (LD, "`second_symbol'"),
    (RUSTC, "expected `i32`, found `&str`"), (GO, "./b.go:12:2: undefined: foo"),
    (MYPY, "Incompatible types in assignment"), (RUFF, "F401 [*] `os` imported but unused"),
    (CARGO, "  left: 4"), (NPM10, "npm error code 2"), (MOCHA, "       bad two:"),
    ("Segmentation fault", "Segmentation fault"),
], ids=["gcc", "ld", "rustc", "go", "mypy", "ruff", "cargo", "npm10", "mocha", "segfault"])
def test_f1_unrecognised_diagnostics(block, essential):
    """REAL: mypy, ruff, mocha (stack shortened). REALISTIC: the rest."""
    assert essential in check(block.splitlines(), NINJA)
    # Far from anything recognisable, where neighbour rules would not reach.
    padded = [f"plain chatter {i}" for i in range(20)]
    assert essential in check([*padded, *block.splitlines(), *padded], NINJA)


def test_f1_unknown_text():
    """REALISTIC: a build failure in a format the filter has never seen."""
    check(["zorp: widget 7 rejected the frobnicator", "  hint: flip it", "ERROR"], NINJA)


# F2. Notices from Hermes and the system.

@pytest.mark.parametrize("notice", [
    "[Command timed out after 180s]", "[Command interrupted]",
    "... [OUTPUT TRUNCATED - 1200 chars omitted out of 51200 total] ...",
    "Segmentation fault (core dumped)", "tar: x.o: Cannot write: No space left on device",
    "bash: line 1: pytets: command not found", "Fatal Python error: Aborted", "Fatal Python error",
], ids=["timeout", "interrupt", "truncated", "segfault", "disk", "missing", "fatal", "fatal-bare"])
def test_f2_notices(notice):
    """REALISTIC: first three in the format Hermes writes, the rest from shells and CPython."""
    check([notice])  # The notice alone must be enough to open the gate.
    # A progress prefix, or a repeat past both caps, must not make it removable.
    check([f"[81/90] {notice}", f"ok 91 {notice}"])
    check(["________ test_x ________", *[notice] * 90])


# F3. The header.

def test_f3_header():
    """REAL: pytest 9.2.0."""
    raw = (REAL / "pytest_v_fail.txt").read_bytes().decode()
    header = lean.lean(raw).splitlines()[0]
    assert header == "[log-lean] 213 lines -> 53 lines, 160 removed (rerun the command to see them)"
    assert not re.search(r"(?i)kept|saved|copy|full output|hermes", header)


# F4. Successful commands.

NPM_BUILD = "\n> pkg@1.0 build\n> node build.js\n\n" + "\n".join(NINJA) + "\ndist/app.js  12.3 kB\nbuilt in 1.2s\n"
JEST = ("PASS ./a.test.js\n" + "".join(f"  ✓ renders item {i} (1 ms)\n" for i in range(90)) + "  ✓ rejects TypeError (1 ms)\n"
        + "\nTest Suites: 1 passed, 1 total\nTests:       90 passed, 90 total\n")


@pytest.mark.parametrize("raw", [NPM_BUILD, JEST], ids=["npm-build", "jest"])
def test_f4_success_is_untouched(raw):
    """REALISTIC: shaped after real npm 10.9 and jest --verbose runs."""
    context = dict(command="npm test", task_id="t", env_type="local", tool_call_id="c")
    assert hook(output=raw, returncode=0, **context) is None
    failing = raw + "ERROR in ./src/app.js\n"
    assert hook(output=failing, returncode=0, **context) is None
    # With no returncode, npm's "> pkg@1.0 build" echo is not a failure either.
    assert hook(output=raw, **context) is None
    # Anything but a known zero is not a success.
    for code in ({"returncode": 1}, {"returncode": None}, {"returncode": -11}, {}):
        assert "ERROR in ./src/app.js" in hook(output=failing, **code, **context)
    assert "dist/app.js" not in raw or "dist/app.js  12.3 kB" in hook(output=failing, **context)


# F5. Keys. Hermes redacts after the hook and needs BEGIN and END together.

@pytest.mark.parametrize("begin", [
    "-----BEGIN RSA PRIVATE KEY-----", "key: -----BEGIN PRIVATE KEY-----", "-----\x1b[0mBEGIN X-----",
], ids=["line", "inline", "coloured"])
def test_f5_keys(begin):
    """REALISTIC: a dumped key with filler for its body."""
    key = [begin, *["A" * 64] * 30, "-----END RSA PRIVATE KEY-----"]
    raw = "\n".join([*TAP, "ERROR", *key])
    assert lean.lean(raw) is None and hook(output=raw, returncode=1) is None
    assert lean.lean(raw.replace("BEGIN", "START")) is not None


# F6 to F8. Failure blocks. Lines that look like noise or repeats show where a block ends.

LOOKALIKES = ["✓ first expected tick, long enough to be worth trimming", "ok 1 expected TAP line, also long enough to trim"]


def test_f6a_chained_exceptions():
    """REALISTIC: CPython's chained traceback format."""
    first = ["Traceback (most recent call last):", '  File "a.py", line 2, in f', "KeyError: 'k'"]
    second = ["Traceback (most recent call last):", '  File "a.py", line 4, in f', "ValueError: bad", *LOOKALIKES]
    for phrase in ("During handling of the above exception, another exception occurred:",
                   "The above exception was the direct cause of the following exception:"):
        body = [*first, "", phrase, "", *second]
        check(body)
        kinds = [lean.classify(line) for line in body]
        assert list(lean._blocks(body, kinds)) == [(0, len(body))]


def test_f6a_real_chain():
    """REAL: pytest 9.2.0 and 7.4.4."""
    for name in ("pytest_v_shapes", "pytest744_v_shapes", "pytest744_xdist"):
        out = lean.lean((REAL / f"{name}.txt").read_bytes().decode())
        section = out[out.index("_ test_chained _"):]
        assert section.index("KeyError: 'k'") < section.index("During handling of the above") \
            < section.index("ValueError: boom")
        for line in ("E       second line", "E       a note", "lock held by pid 991"):
            assert line in out.splitlines()


PYDANTIC = """\
pydantic_core._pydantic_core.ValidationError: 2 validation errors for M
field_a
  Input should be an int [type=int_parsing, input_value='x', input_type=str]
    For further information visit https://errors.pydantic.dev/2.14/v/int_parsing
field_b
  Field required [type=missing, input_value={'field_a': 'x'}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/missing""".splitlines()


@pytest.mark.parametrize("head", [
    ["Traceback (most recent call last):", '  File "a.py", line 9, in <module>'], [],
], ids=["traceback", "standalone"])
def test_f6b_exception_continuation(head):
    """REAL: pydantic 2.14 text. The lookalike and repeated message lines are added."""
    message = [*PYDANTIC, *LOOKALIKES, "a repeated message line, long enough to be trimmed"]
    message.append(message[-1])
    raw = "\n".join([*TAP, *head, *message, "", *TAP])
    removed = removed_lines(raw, lean.lean(raw))
    assert [line for _, line in removed] == TAP * 2  # The blank line ended the message.


def test_f6c_other_exception_names():
    """REALISTIC: exception names with none of the usual endings."""
    for name in ("subprocess.TimeoutExpired", "TimeoutExpired", "queue.Empty"):
        line = f"{name}: Command 'x' timed out after 5 seconds"
        check([line])  # Recognised on its own, so it opens the gate.
        check(["Traceback (most recent call last):", '  File "a.py", line 1, in f', line, *LOOKALIKES])


@pytest.mark.parametrize("prefix", ["  app  | ", "2026-12-20T10:00:0{}.1234567Z "], ids=["compose", "actions"])
def test_f6d_prefixed_traceback(prefix):
    """REALISTIC: docker compose and GitHub Actions prefixes."""
    repeat = "a repeated message line, long enough to be trimmed"
    body = ["Traceback (most recent call last):", '  File "a.py", line 1, in f',
            "subprocess.TimeoutExpired: slow", repeat, repeat, "", repeat, repeat]
    lines = [prefix.format(i) + line for i, line in enumerate(body)]
    raw = "\n".join([*TAP, *lines])
    removed = [line for _, line in removed_lines(raw, lean.lean(raw))]
    # Timestamps make every Actions line unique, so only compose has a repeat to drop.
    assert removed == TAP + ([prefix + repeat] if "|" in prefix else [])
    kinds = [lean.classify(line) for line in lines]
    assert list(lean._blocks(lines, kinds))[0] == (0, 5)


def test_f7_printed_banner_and_captured_output():
    """REALISTIC: a pytest section whose test prints its own banner."""
    block = ["________ test_x ________", ">       assert 0", "E       assert 0",
             "---- Captured stdout call ----", "======== step 2 ========", *LOOKALIKES,
             "lock held by pid 991"]
    end = "=========== short test summary info ==========="
    raw = "\n".join([*TAP, *block, end, *TAP[:30]])
    # The printed banner is inside the block. The real one ends it.
    assert [line for _, line in removed_lines(raw, lean.lean(raw))] == TAP + TAP[:30]


def test_f7_caps_spare_unrecognised_lines():
    """REALISTIC: captured stdout that exceeds both caps."""
    unique = [f"worker {i} waiting" for i in range(100)]
    block = ["________ test_x ________", "E       assert 0", "---- Captured stdout call ----",
             *unique[:50], *TAP, "lock held by pid 991", *TAP, *unique[50:]]
    raw = "\n".join([*TAP, *block])
    assert [line for _, line in removed_lines(raw, lean.lean(raw))] == TAP * 3


def test_f8_tb_line():
    """REALISTIC: pytest --tb=line, reduced to the location line."""
    check(["path:13: ValueError: boom"])
    check(["/srv/app/test_p.py:13: ValueError: boom", *LOOKALIKES])


# F9. Noise prefixes cannot hide a diagnostic.

@pytest.mark.parametrize("line", [
    "[81/90] ld: fail", "[81/90] src/a.c:3:1: error: x", "[81/90] undefined symbol: foo",
    "[81/90] could not open lib.a", "[81/90] a.c:1:1: Warning: unused", "npm WARN lifecycle Failure",
    "npm WARN could not resolve", "npm http fetch error ETIMEDOUT", "npm http fetch GET 404 https://r/x 88ms",
    "npm warn ERESOLVE overriding peer dependency", "npm error code 2", "Downloading lib: could not connect",
    "✓ could not happen", "PASS with undefined value", "[81/90] Linking app\rlock held by pid 991", "[81/90] generated 3 errors",
    "tests/a.py::test_x SKIPPED (could not import lib)", "[81/90] cannot open output file",
])
def test_f9_noise_prefix_with_diagnostic(line):
    """REALISTIC: progress prefixes from ninja, npm 6 to 10, pip and test runners."""
    assert lean.classify(line) is not lean.Kind.NOISE
    check([line, "ERROR"])


def test_f9_npm10_is_failure_context():
    for line in ("npm error code 2", "npm warn deprecated glob@7.2.3"):
        assert lean.classify(line) is lean.Kind.FAILURE


# F11. xdist and CRLF.

def test_f11_xdist():
    """REAL: pytest 7.4.4 with xdist 3.9.0."""
    raw = (REAL / "pytest744_xdist.txt").read_bytes().decode()
    removed = [line for _, line in removed_lines(raw, lean.lean(raw))]
    assert len(removed) == 160  # A start line and a result line for each passing test.
    assert all("::test_ok[" in line for line in removed)
    assert lean.classify("[gw2] [  1%] PASSED tests/a.py::test_x[a b]") is lean.Kind.NOISE
    assert lean.classify("[gw2] [  1%] FAILED tests/a.py::test_x") is lean.Kind.FAILURE


def test_f11_crlf():
    """REAL: pytest 9.2.0 and unittest captures, with CRLF endings added."""
    for name in ("pytest_v_fail", "pytest_v_deep_traceback"):
        raw = (REAL / f"{name}.txt").read_bytes().decode()
        lf, crlf = (removed_lines(t, lean.lean(t)) for t in (raw, raw.replace("\n", "\r\n")))
        assert [i for i, _ in lf] == [i for i, _ in crlf] and len(lf) >= 80
    check([f"{line}\r" for line in ["Traceback (most recent call last):", "  x", "queue.Empty", *LOOKALIKES]])


def test_f11_crlf_unittest_block_ends():
    """REALISTIC: a CRLF unittest report followed by more passing output."""
    block = ["FAIL: test_x (m.T.test_x)", "AssertionError: 1 != 2", *LOOKALIKES, "",
             "-" * 70, "Ran 1 test in 0.1s", ""]
    raw = "\r\n".join([*TAP, *block, *TAP[:30]])
    assert len(removed_lines(raw, lean.lean(raw))) == len(TAP) + 30


# A test's start line is noise only once that test has passed.

def test_unfinished_tests_are_named():
    """REALISTIC: go test, xdist and unittest runs that die inside a test."""
    go = [line for i in range(40) for line in (f"=== RUN   TestOk{i}", f"--- PASS: TestOk{i} (0.00s)")]
    check(["=== RUN   TestHangs", "[Command timed out after 180s]"], go)
    xdist = [line for i in range(40) for line in (f"a.py::test_{i} ", f"[gw0] [  1%] PASSED a.py::test_{i} ")]
    check(["a.py::test_hangs ", "[Command timed out after 180s]"], xdist)
    check(["test_x (m.T.test_x)", "Checks the thing ... FAIL"])


# Versions. The agent host runs pytest 7.4.4 on Python 3.12.3.

def test_7_4_4_captures():
    """REAL: pytest 7.4.4, captured on Python 3.12.10 and not the host's 3.12.3."""
    for name in ("pytest744_v_fail", "pytest744_v_shapes"):
        raw = (REAL / f"{name}.txt").read_bytes().decode()
        assert "pytest-7.4.4" in raw
        removed = [line for _, line in removed_lines(raw, lean.lean(raw))]
        assert len(removed) in (80, 160) and all(" PASSED " in line for line in removed)


def test_7_4_4_shape_linux():
    """REALISTIC, 7.4.4-shape: the Linux host's one-line dict diff and 80-column rules."""
    check("""\
=================================== FAILURES ===================================
______________________________ test_another_fails ______________________________

    def test_another_fails():
>       assert {"a": 1} == {"a": 2}
E       AssertionError: assert {'a': 1} == {'a': 2}
E         Differing items:
E         {'a': 1} != {'a': 2}
E         Full diff:
E         - {'a': 2}
E         ?       ^
E         + {'a': 1}
E         ?       ^

tests/test_demo.py:17: AssertionError
=========================== short test summary info ============================
FAILED tests/test_demo.py::test_another_fails - AssertionError: assert {'a': 1} == {'a': 2}
======================== 1 failed, 90 passed in 0.12s =========================""".splitlines())


# The filter must still filter.

def test_filter_is_alive():
    """REAL: pytest 9.2.0. REALISTIC: a gcc build."""
    raw = (REAL / "pytest_v_fail.txt").read_bytes().decode()
    assert len(lean.lean(raw)) < len(raw) / 5
    raw = "\n".join([*NINJA, *GCC.splitlines()])
    assert len(lean.lean(raw)) < len(raw) / 10
    # A saving smaller than the header is not worth a rewrite.
    assert lean.lean("\n".join([*TAP[:6], "ERROR", *(f"plain {i}" for i in range(90))])) is None


@pytest.mark.parametrize("line", [
    "Traceback (most recent call last):", "src/a.ts(3,5): error TS2322: Type mismatch",
    "error[E0308]: mismatched types", "warning, then error[E0308]", "BUILD FAILED in 3s", "Unhandled rejection",
    "Uncaught ReferenceError x", "Uncaught SyntaxError x", "Uncaught RangeError x", "  ✗ adds numbers",
    "[Command timed out after 5s]", "src/a.c:1:1: error: x", "a.o: undefined reference to `x'",
    "a.go:1:1: undefined: x", "make: *** [all] Error 1", "::error title=Ruff (F401),file=a.py::unused import",
    "Found 2 errors.", "  2 failing", "npm error code 2",
])
def test_each_failure_matcher_opens_the_gate(line):
    """REALISTIC: the line is the capture's only diagnostic, so its matcher is essential."""
    check([line])
    assert lean.lean("\n".join([*TAP, "nothing wrong here"])) is None


@pytest.mark.parametrize("line", [
    "npm http fetch GET 200 https://registry.npmjs.org/a 88ms", "Resolving dependencies...",
    "npm WARN deprecated glob@7", "Downloading lib-1.0.whl", "Collecting lib", "[3/90] Building a.o",
    "[gw0] [ 10%] PASSED a.py::test_x", "a.py::test_x PASSED [ 10%]", "--- PASS: TestX (0.00s)",
    "test_x (m.T.test_x) ... ok", "test a::b ... ok", "✓ works", "PASS a.test.js",
])
def test_each_noise_matcher_removes(line):
    """REALISTIC: progress and pass lines, one format at a time."""
    noise = [line, line + " "] * 40
    raw = "\n".join([*TAP, *noise, "ERROR"])
    assert [text for _, text in removed_lines(raw, lean.lean(raw))] == TAP + noise


def test_any_input_obeys_the_invariant():
    """Random mixtures. `noise` is written out here and is not derived from lean.py."""
    noise = {"ok 7 - a passing TAP line", "✓ renders the page (3 ms)", "[3/90] Building CXX object a.o",
             "tests/a.py::test_x PASSED                        [ 10%]", "Collecting requests"}
    other = ["", "   ", "plain chatter", "E       assert 1 == 2", "________ test_x ________", "ERROR",
             "Traceback (most recent call last):", '  File "a.py", line 1, in f', "ValueError: bad",
             "======== step 2 ========", "=========== FAILURES ===========", "lock held by pid 991",
             "FAIL: test_x (m.T)", "-" * 70, "Ran 3 tests in 0.1s", "[81/90] ld: error: no such symbol",
             "During handling of the above exception, another exception occurred:",
             "✓ handles an undefined value", "+ added", "- removed", "Segmentation fault", "ok"]
    rng = Random(1184)
    filtered = 0
    for _ in range(400):
        lines = ["ERROR", *TAP]
        for _ in range(rng.randint(5, 60)):
            pool = sorted(noise) if rng.random() < 0.4 else other
            lines += [rng.choice(pool)] * rng.choice([1, 1, 1, 2, 60])
        raw = "\n".join(lines)
        removed = removed_lines(raw, lean.lean(raw))
        filtered += len(removed) > len(TAP)
        for i, line in removed:
            assert line in noise or line in TAP or line == lines[i - 1], line
    assert filtered > 300

from importlib import import_module
from pathlib import Path
from random import Random
from time import perf_counter
from unittest.mock import Mock

import pytest

plugin = import_module(Path(__file__).resolve().parents[1].name)
lean = import_module(f"{plugin.__name__}.lean")


def cut(count):
    return f"[... {count} lines removed by log-lean ...]"


@pytest.mark.parametrize("noise, failure, summary", [
    ("".join(f"ok {i}\n" for i in range(300)), "FAILED tests/test_api.py", "1 failed, 300 passed"),
    ("  ✓ works\n" * 200, "FAIL api.test.js\nExpected: 1\nReceived: 2", "1 failed, 200 passed"),
    ("npm http fetch\nDownloading lib\nCollecting foo\n" * 40, "npm ERR! build", "exit code 1"),
], ids=["tap", "jest", "npm"])
def test_noisy_runs(noise, failure, summary):
    raw = noise + failure + "\n" + "unrelated\n" * 10 + summary + "\n"
    result = lean.lean(raw)
    noisy, total = len(noise.splitlines()), len(raw.splitlines())
    removed = noisy + 9
    assert result.splitlines() == [
        f"[log-lean] {total} lines -> {total - removed} lines, {removed} removed (rerun the command to see them)",
        cut(noisy), *failure.splitlines(), "unrelated", cut(9), summary,
    ]
    assert result.endswith("\n")
    assert lean.lean(result) == result


@pytest.mark.parametrize("line", [
    "  test_ok[0] PASSED    [  0%]  ", "tests/test_demo.py::test_ok[0] PASSED",
    "tests/test_x.py::test_skip SKIPPED (reason)    [ 42%]",
    "tests/test_x.py::test_known XFAIL    [ 55%]", "test_known XFAIL (reason)",
])
def test_pytest_noise(line):
    assert lean.classify(line) is lean.Kind.NOISE


@pytest.mark.parametrize("status", ["FAILED", "ERROR", "XPASS", "PASSED extra"])
def test_pytest_non_noise(status):
    assert lean.classify(f"tests/test_x.py::test_bad {status} [100%]") is not lean.Kind.NOISE


@pytest.mark.parametrize("line", [
    ">       assert outcome == PASSED", "E         - PASSED", "E         + PASSED",
    "E         ?  ^^^ SKIPPED", "    x_test.go:12: got PASSED", "E         - ... ok",
    ">test.py::test_x PASSED", "PASSED", "message ... ok",
])
def test_status_in_failure_context(line):
    raw = "ok 1\n" * 80 + f"FAIL\n{line}\na\nb\nc\n"
    assert line in lean.lean(raw).splitlines()[1:]


@pytest.mark.parametrize("passing, status, summary", [
    ("✓ ok_12 (2 ms)", "✓ rejects TypeError (3 ms)", "Tests: 1 failed? no"),
    ("test_ok_{i} (m.T.test_ok_{i}) ... ok", "test_s (m.T.test_s) ... skipped 'TypeError path'",
     "OK (skipped=1)"),
    ("test_ok_{i} (m.T) ... ok", "test_s (m.T)\n Doctest: rejects TypeError: ... ok\n"
     "  test_name (module.Class) ... ok assert TypeError", "OK"),
    ("--- PASS: TestOk{i}", "=== SKIP TestTypeError\n--- SKIP: TestTypeError (0.00s)", "PASS"),
    ("test tests::ok_{i} ... ok", "test tests::TypeError ... ignored\n"
     "test tests::TypeError ... bench: 1,234 ns/iter", "test result: ok"),
    ("--- PASS: TestOk{i} (0.00s)", "=== PAUSE TestRejectsTypeError\n"
     "=== CONT  TestRejectsTypeError\n=== NAME  TestRejectsTypeError", "PASS"),
    ("test_ok{i} (m.T.test_ok{i}) ... ok", "test_s (m.T.test_s) ... skipped 'covers FAIL path'",
     "OK (skipped=1)"),
    ("tests/t.py::test_ok[{i}] PASSED", "tests/t.py::test_TypeError XPASS [ 99%]",
     "80 passed, 1 xpassed"),
], ids=["jest", "unittest", "doctest", "go-skip", "cargo", "go-pause", "unittest-skip", "xpass"])
def test_verbose_passing_run(passing, status, summary):
    passes = [passing.format(i=i) for i in range(80)]
    assert lean.lean("\n".join([*passes, status, summary])) is None


@pytest.mark.parametrize("line", [
    "test_s (m.T)", " Doctest: example ... ok", "  test_name (module.Class) ... ok description",
    "=== SKIP TestX", "--- SKIP: TestX (0.00s)", "test tests::x ... ignored",
    "test tests::x ... bench: 1,234 ns/iter",
])
def test_runner_noise(line):
    assert lean.classify(line) is lean.Kind.NOISE


@pytest.mark.parametrize("size", [200_000, 500_000])
def test_long_node_id(size):
    line = ("a::" * (size // 3 + 1))[:size]
    start = perf_counter()
    assert lean.classify(line) is lean.Kind.OTHER
    assert lean.lean("ok 1\n" * 80 + line) is None
    assert perf_counter() - start < 1.0


@pytest.mark.parametrize("detail", ["assert", "panic", "Error Trace", "Traceback", "TypeError:"])
def test_status_with_failure_detail(detail):
    prefix = "ok 1\n" * 80
    assert lean.lean(prefix + f"=== NAME  TestTypeError {detail}") is None
    for line in (f"PASS TypeError {detail}", f"ok 81 TypeError {detail}",
                 f"TypeError {detail} SUCCESS"):
        assert lean.lean(prefix + line).splitlines()[1:] == [cut(80), line]


def test_verbose_pytest_failure():
    passes = [f"{f'tests/test_demo.py::test_ok[{i}] PASSED':72} [{i // 2:3}%]"
              for i in range(200)]
    failure = """tests/test_demo.py::test_bad FAILED                                     [100%]

================================ FAILURES ================================
________________________________ test_bad ________________________________

    def test_bad():
>       assert value == 29
E       assert 24 == 29

tests/test_demo.py:12: AssertionError
======================== short test summary info =========================
FAILED tests/test_demo.py::test_bad - assert 24 == 29
===================== 1 failed, 200 passed in 0.12s ======================"""
    raw = "\n".join(["collected 201 items", *passes, failure])
    kinds = [lean.classify(line) for line in raw.splitlines()]
    assert kinds.count(lean.Kind.NOISE) == 200
    assert kinds.count(lean.Kind.FAILURE) == 5
    result = lean.lean(raw)
    assert isinstance(result, str)
    assert result.splitlines()[1:] == ["collected 201 items", cut(200), *failure.splitlines()]
    assert result.splitlines()[-1] == failure.splitlines()[-1]
    assert "E       assert 24 == 29" in result.splitlines()
    assert "FAILED tests/test_demo.py::test_bad" in result
    assert "PASSED" not in result
    assert lean.lean("\n".join(["context"] * 80 + passes[:4] + [failure])) is None


@pytest.mark.parametrize("noise, block", [
    ("test_ok (tests.test_x.T.test_ok) ... ok",
     "FAIL: test_bad (tests.test_x.T.test_bad)\nTraceback (most recent call last):\n"
     "  in test_bad\nAssertionError: 24 != 29"),
    ("=== RUN   TestOk{i}\n--- PASS: TestOk{i} (0.00s)",
     "--- FAIL: TestBad (0.00s)\n    Error Trace: x_test.go:12\n    expected 29"),
    ("test tests::ok_{i} ... ok",
     "---- tests::bad stdout ----\nthread 'tests::bad' panicked at src/lib.rs:12"),
    ("  ✓ renders item {i} (3 ms)", "  ● renders header › fails\n    missing heading"),
], ids=["unittest", "go", "cargo", "jest"])
def test_verbose_runners(noise, block):
    raw = "".join(noise.format(i=i) + "\n" for i in range(80)) + block
    count = len(raw.splitlines()) - len(block.splitlines())
    assert lean.lean(raw).splitlines()[1:] == [cut(count), *block.splitlines()]


def test_rust_context():
    chatter = [f"Compiling lib{i}" for i in range(150)]
    block = ["thread 'main' panicked at src/main.rs", "bounds", "stack", "frame"]
    raw = "\n".join(["50%"] * 60 + chatter[:75] + block + chatter[75:])
    result = lean.lean(raw)
    assert result.splitlines()[1:] == [cut(60)] + chatter[:75] + block + chatter[75:]
    assert not result.endswith("\n")


@pytest.mark.parametrize("raw", [
    "PASS suite\n" * 500,
    "ok 1\n" * 78 + "ERROR\n",
    "context\n" * 100 + "ok 1\n" * 4 + "ERROR",
    "FAILED " + "x" * 200_000,
], ids=["all-pass", "short", "little-noise", "long-line"])
def test_unchanged(raw):
    assert lean.lean(raw) is None


def test_ansi():
    raw = "\x1b[32m✓ pass\x1b[0m\n" * 79
    raw += "\x1b]8;;https://example.org\x07\x1b[31mERROR\x1b[0m\x1b]8;;\x1b\\\n"
    assert lean.lean(raw).splitlines()[1:] == [cut(79), "ERROR"]


def test_size_and_noise_boundaries():
    raw = "x" * 3684 + "\n" + (" " * 60 + ".\n") * 5 + "ERROR"
    assert len(raw) == 4000
    assert lean.lean(raw)
    assert lean.lean(raw[1:]) is None
    assert lean.lean("y\n" + raw.replace(".\n", "x\n", 1)) is None


def test_overlaps_and_blanks():
    raw = "PASS suite\n" * 90 + "PASS ERROR\n\n  \nTypeError\ntrace\ntrace\nPASS 2 passed"
    assert lean.lean(raw).splitlines()[1:] == [
        cut(90), "PASS ERROR", "", "  ", "TypeError", "trace", "trace", "PASS 2 passed"]


def test_cap():
    body = [f"line {i}" for i in range(82)]
    for i in range(2, 82, 6):
        body[i] = f"ERROR {i}"
    raw = "ok 1\n" * 60 + "\n".join(body)
    assert lean.lean(raw).splitlines()[1:] == [cut(60)] + body


def test_hook_and_exception(monkeypatch):
    ctx = Mock()
    plugin.register(ctx)
    name, hook = ctx.register_hook.call_args.args
    assert name == "transform_terminal_output"
    assert hook(output=42) is None
    raw = "ok 1\n" * 80 + "ERROR"
    assert hook(output=raw, command="demo") == lean.lean(raw)
    monkeypatch.setattr(lean, "select", Mock(side_effect=ValueError))
    assert hook(output=raw) is None


@pytest.mark.parametrize("block, expected", [
    (["ERROR a"] + ["y"] * 50 + ["exit code 1"] * 2 + ["z", "q"],
     ["ERROR a", "y", cut(49), "exit code 1", "exit code 1", "z", "q"]),
    (["foo", "x", "x", "x", "same line" * 5, "same line" * 5, "ctx", "ERROR boom"],
     ["foo", "x", "x", "x", "same line" * 5, cut(1), "ctx", "ERROR boom"]),
], ids=["after", "before"])
def test_first_visible_duplicate(block, expected):
    assert lean.lean("ok 1\n" * 80 + "\n".join(block)).splitlines()[1:] == [cut(80), *expected]


def test_osc_cannot_consume_following_lines():
    raw = "ok 1\n" * 80 + "\x1b]0;title\nERROR first\nmore\x07\nERROR second"
    result = lean.lean(raw).splitlines()
    assert result[0].startswith("[log-lean] 84 lines ->")
    assert result[1:] == [cut(80), *raw.splitlines()[-4:]]


def test_failure_order_and_multiplicity():
    rng = Random(731)
    choices = ["ERROR a", "FAILED b", "fatal: missing", "PASS TypeError",
               "ok 1", "50%", "PASS suite", "", "  ", "context", "exit code 1",
               "test_ok PASSED [ 42%]", "test_bad FAILED [100%]", "● fails",
               "test_known XFAIL", "test_skip SKIPPED (reason)", "ERROR ... ok"]
    diagnostics = {"ERROR a", "FAILED b", "fatal: missing", "PASS TypeError", "test_bad FAILED [100%]",
                   "● fails", "ERROR ... ok", "ERROR first", "ERROR last"}
    wrappers = [
        ("", ""),
        ("\x1b[31m", "\x1b[0m"),
        ("\x1b]8;;url\x07", "\x1b]8;;\x07"),
        ("\x1b]8;;url\x1b\\", "\x1b]8;;\x1b\\"),
    ]
    for _ in range(300):
        lines = ["ok 1"] * 80
        for _ in range(rng.randint(10, 70)):
            lines.append(lines[-1] if rng.random() < 0.25 else rng.choice(choices))
        wrapped = []
        for line in lines:
            start, end = rng.choice(wrappers)
            wrapped.append(start + line + end)
        # Allowing LF in the OSC class ([^\x07\x1b\n]* -> [^\x07\x1b]*)
        # swallows the diagnostic between these deliberately unmatched controls.
        probe = ["\x1b]0;title", "ERROR first", "more\x07", "ERROR last"]
        expected = [line for line in lines + probe if line in diagnostics]
        result = lean.lean("\n".join(wrapped + probe))
        assert result is not None
        actual = [line for line in result.split("\n")[1:] if line in diagnostics]
        assert actual == expected


def test_csi_before_anchored_error():
    raw = "ok 1\n" * 80 + "\x1b[2Kerror: linker failed"
    assert lean.lean(raw).splitlines()[1:] == [cut(80), "error: linker failed"]


@pytest.mark.parametrize("word", ["failed", "assert", "error:", "Exception", "Traceback"])
def test_log_failure(word):
    line = f"2026-12-20 12:00:00 ERROR {word}"
    assert lean.lean("ok 1\n" * 80 + line).splitlines()[1:] == [cut(80), line]


def test_blanks_do_not_count_as_noise():
    assert lean.lean("plain\n" * 100 + "\n" * 5 + "ERROR\n") is None


@pytest.mark.parametrize("summary", [
    "tests/test_x.py::test_rejects_TypeError PASSED                    [ 50%]",
    "tests/test_log.py::test_level[ERROR] PASSED",
    "test_rejects_TypeError PASSED [ 42%]",
    "tests/test_log.py::test_level[ERROR] SKIPPED (reason) [ 42%]",
    "test_rejects_TypeError XFAIL",
    "✔ rejects TypeError (0.4ms)",
    "ok 81 rejects TypeError",
    "ok - rejects TypeError",
    "ok rejects TypeError",
    "test_rejects_TypeError (tests.test_x.T.test_rejects_TypeError) ... ok",
    "--- PASS: TestTypeError (0.00s)",
    "=== RUN   TestUnhandledRejection",
    "test_TypeError (m.T.test_TypeError) ... expected failure",
    "  test_throws TypeError ok",
    "2026-12-20 12:00:00 ERROR retrying (expected in test)",
    "[ERROR] retrying",
    "INFO ERROR retrying",
    "PASS handles TypeError",
    "ok 81 - rejects TypeError",
    "test.py::test_throws TypeError PASSED",
    "  test_throws TypeError",
    "handles TypeError SUCCESS",
    "failures: 0",
    "Executed 100 of 100 SUCCESS (0 ERROR)",
])
def test_clean_run(summary):
    assert lean.lean("ok 1\n" * 80 + summary) is None


@pytest.mark.parametrize("diagnostic", [
    "ERROR a\x0cb\u2028c",
    "ERROR " + "frame\r" * 100 + "done\n",
    "ERROR details\r\n",
], ids=["unicode", "bare-cr", "crlf"])
def test_only_lf_splits_lines(diagnostic):
    raw = ("ok 1\r\n" * 80) + diagnostic
    assert lean.lean(raw) == (
        "[log-lean] 81 lines -> 1 lines, 80 removed (rerun the command to see them)\n"
        + cut(80) + "\n" + diagnostic
    )


def test_separators_and_nonconsecutive_context():
    block = "-----\n|\nERROR\ncontext\nok 1\ncontext"
    # Replacing one short line with a longer marker would gain nothing.
    assert lean.lean("ok 1\n" * 80 + block).partition("\n")[2] == cut(80) + "\n" + block


@pytest.mark.parametrize("status", [
    "--- SKIP: TestTypeError (0.00s)",
    "test module::TypeError ... ignored\ntest module::TypeError ... bench: 42",
    "XFAIL tests/test_x.py::test_x - AssertionError\nxfail TypeError",
    "test_x (module.T) ... skipped 'expected ERROR'",
    "  console.error TypeError: handled",
])
def test_green_status(status):
    assert lean.lean("ok 1\n" * 80 + status) is None


@pytest.mark.parametrize("marker", ["\u25cf", "FAIL", "Expected", "Received"])
def test_console_failure(marker):
    assert lean.lean("ok 1\n" * 80 + f"console.error TypeError {marker}") is not None


@pytest.mark.parametrize("line", ["=" * 200_000 + "/", "id::" * 125_000, "] SKIPPED (" * 10_000],
                         ids=["rule", "node-id", "skipped"])
def test_oversize_line(line):
    start = perf_counter()
    assert lean.lean("ok 1\n" * 80 + "ERROR\n" + line) is None
    assert perf_counter() - start < 2


def test_byte_limit_and_summary():
    prefix = "ok 1\n" * 80 + "ERROR\n"
    assert lean.lean(prefix + "x" * 4096 + "\nOK").endswith("\nOK")
    assert lean.lean(prefix + "\u00e9" * 2049) is None


@pytest.mark.parametrize("case, detail", [
    ("bad", "math is broken"),
    ("list", "First differing element 1:"),
    ("dict", "+ {'count': 21}"),
    ("string", "+     right"),
])
def test_unittest_messages(case, detail):
    raw = (Path(__file__).parent / "fixtures/real/unittest_v_fail.txt").read_text()
    start = raw.index(f"FAIL: test_{case} ")
    block = raw[start:].split("\n====", 1)[0]
    block = block.split("\n" + "-" * 70 + "\nRan", 1)[0]
    assert detail in block
    out = lean.lean("ok 1\n" * 80 + raw)
    assert out is not None and block + "\n" in out


@pytest.mark.parametrize("message", [
    "actual output:\nOK\nmore output",
    "diff:\n==== changed text\nremaining diff",
    "expected:\nfirst\n----------------\nlast",
])
def test_unittest_message_boundaries(message):
    block = f"FAIL: test_output\nAssertionError: mismatch\n{message}\n"
    raw = "ok 1\n" * 80 + block + "-" * 20 + "\nRan 1 test in 0.01s\n"
    assert block in lean.lean(raw)


def test_unittest_block_limits():
    prefix = "ok 1\n" * 80
    body = "ERROR: test_x\n" + "detail\n" * 48 + "^\n"
    assert lean.lean(prefix + body).splitlines()[1:] == [cut(80), *body.splitlines()]
    # Past the total cap only the repeats go.
    assert lean.lean(prefix + body + "detail\n" * 40).splitlines()[1:] == [
        cut(80), "ERROR: test_x", "detail", cut(47), "^", "detail", cut(39)]


def test_expected_failure_docstring():
    raw = "test_x (m.T.test_x)\nTypeError: invalid input ... expected failure\n" * 80
    assert lean.lean(raw + "Ran 80 tests in 0.01s\n\nOK (expected failures=80)\n") is None


@pytest.mark.parametrize("method", ["log", "warn", "error"])
def test_verbose_jest_console(method):
    raw = "PASS suite.test.js\n" + "  ✓ works\n" * 80 + f"  console.{method}\n    TypeError: handled\n"
    summary = "Test Suites: 1 passed, 1 total\nTests: 80 passed, 80 total\n"
    assert lean.lean(raw + summary) is None
    for marker in ("●", "Expected", "Received", "✕"):
        for text in (raw, raw.replace("\n    TypeError", " TypeError")):
            assert lean.lean(text + f"    {marker} mismatch\n" + summary) is not None


def test_capture_byte_limit():
    raw = "ok 1\n" * 80 + "ERROR\n"
    raw += ("é" * 1023 + "\n") * 255
    raw += "x" * (512 * 1024 - len(raw.encode()))
    assert lean.lean(raw) is not None
    assert lean.lean(raw + "x") is None


@pytest.mark.parametrize("ending", ["", "\n"])
def test_capture_line_limit(ending):
    raw = "ok 1\n" * 5999 + "ERROR" + ending
    assert lean.lean(raw) is not None
    assert lean.lean("ok 1\n" + raw) is None


def test_many_short_lines_time():
    raw = ("ok " + "1" * 22 + "\n") * 20_164 + "ERROR: " + "x" * 16 + "\n"
    assert len(raw) == 512 * 1024
    start = perf_counter()
    assert lean.lean(raw) is None
    assert perf_counter() - start < 0.05


def test_large_capture_time():
    raw = "ok 1234\n" * (1024 * 1024 // 8)
    start = perf_counter()
    assert lean.lean(raw) is None
    assert perf_counter() - start < 0.05

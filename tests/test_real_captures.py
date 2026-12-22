"""Regression checks using independent parsing of the captured pytest reports."""
import re
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

plugin = import_module(Path(__file__).resolve().parents[1].name)
lean = import_module(f"{plugin.__name__}.lean")

REAL = Path(__file__).parent / "fixtures" / "real"


def cut(count):
    return f"[... {count} lines removed by log-lean ...]"


NOISE = "ok 1\n" * 80


def read(name):
    return (REAL / f"{name}.txt").read_bytes().decode()


def blocks(text):
    assert text is not None
    sections = {}
    current = None
    for line in re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines():
        line = line.rstrip()
        title = re.fullmatch(r"_+ (.+) _+", line)
        if title and title[1].strip("_ "):
            current = sections[title[1]] = []
        elif line.startswith("====") and line.endswith("===="):
            current = None
        if current is not None:
            current.append(line)
    return sections


def test_liveness():
    out = lean.lean(read("pytest_v_fail"))
    assert out is not None and len(out.splitlines()) < 60


def test_exact_retention():
    for name in ("pytest_v_fail", "pytest_v_deep_traceback"):
        raw = read(name)
        expected = blocks(raw)
        assert len(expected) == 2
        actual = blocks(lean.lean(raw))
        assert list(actual) == list(expected)
        assert actual == expected
    diff = blocks(lean.lean(read("pytest_v_fail")))["test_another_fails"]
    # pytest 9 prints the braces on separate lines.
    assert "E         -     'a': 2," in diff
    assert "E         +     'a': 1," in diff


def test_deep_contiguous():
    raw = read("pytest_v_deep_traceback")
    body = blocks(lean.lean(raw))["test_deep_failure"]
    assert body == blocks(raw)["test_deep_failure"]
    # Default pytest tracebacks use path:line and source excerpts.
    frames = re.findall(r"(?:in |def )(f\d)\b", "\n".join(body))
    assert frames == ["f1", "f2", "f3", "f4"]
    assert "E       ValueError: boom: bad input 42" in body
    assert not any("test_second_failure" in line for line in body)


def test_long_attribution():
    raw = read("pytest_v_long_block")
    expected = blocks(raw)
    long = expected["test_nested_failure"]
    assert len(long) > 40
    actual = blocks(lean.lean(raw))
    assert list(actual) == ["test_nested_failure", "test_assert_failure"]
    assert actual["test_nested_failure"] == long
    assert "E   ValueError: deep boom at frame 55" in actual["test_nested_failure"]
    assert actual["test_assert_failure"] == expected["test_assert_failure"]


def test_bare_declines():
    assert lean.lean(read("bare_traceback_no_noise")) is None


def test_passing_runs():
    for name in ("pytest_v_pass", "pytest_v_pass_color"):
        assert lean.lean(read(name)) is None


def test_colour():
    out = lean.lean(read("pytest_v_fail_color"))
    assert out is not None and "\x1b" not in out


def test_idempotence():
    for name in ("pytest_v_fail", "pytest_v_fail_color", "pytest_v_deep_traceback", "pytest_v_long_block"):
        out = lean.lean(read(name))
        if out is None:
            continue
        assert out.startswith("[log-lean]")
        with patch.object(lean, "classify") as classify:
            assert lean.lean(out) is out
            classify.assert_not_called()


def test_classification():
    for line in ("E         - {'a': 2}", "E         + {'a': 1}", ">  assert outcome == PASSED",
                 "E   ValueError: boom", "E   KeyError: 'x'", "E   SystemExit: 1",
                 "E   StopIteration", "StopIteration", "pkg.CustomError: bad", "KeyboardInterrupt",
                 "SystemExit: 1", "CustomException", '  File "x", line 2, in run'):
        assert lean.classify(line) is lean.Kind.FAILURE
    for line in ("=== PAUSE TestX", "tests/test_x.py::test_ok[0] PASSED    [  1%]"):
        assert lean.classify(line) is lean.Kind.NOISE


def test_cap_boundary():
    for size in (40, 41):
        body = ["___ failure ___", "ERROR"] + [f"ok {i} {'x' * 50}" for i in range(size - 2)]
        out = lean.lean(NOISE + "\n".join(body)).splitlines()[1:]
        assert out == [cut(80)] + (body if size == 40 else body[:20] + [cut(1)] + body[-20:])
        body[2:] = [f"context {i}" for i in range(size - 2)]
        assert lean.lean(NOISE + "\n".join(body)).splitlines()[1:] == [cut(80)] + body


def test_quiet_large_fail():
    raw = read("pytest_q_large_fail")
    lines = raw.splitlines()
    n = next(i for i, line in enumerate(lines) if " FAILURES " in line)
    assert sum(row.count("F") for row in lines[:n]) == 60
    assert sum(line.startswith("FAILED tests/") for line in lines) == 60
    assert lines[-1].startswith("60 failed, 500 passed in ")
    out = lean.lean(raw)
    assert out is not None and len(out) < len(raw)
    header, marker, *report = out.splitlines()
    assert header.startswith(f"[log-lean] {len(lines)} lines -> {len(report)} lines, {n} removed ")
    assert marker == cut(n)
    assert report == lines[n:]


def test_quiet_large_pass():
    assert lean.lean(read("pytest_q_large_pass")) is None


def test_quiet_missing_summary():
    raw = read("pytest_q_large_fail")
    assert lean.lean(raw.split("short test summary info")[0]) is None
    assert lean.lean(raw.replace("FAILED tests/", "ERROR tests/", 1)) is None


def test_quiet_error_markers():
    raw = "s.xX E [ 50%]\n" * 80
    assert lean.lean(raw + "FAILED tests/test_demo.py::test_one\n") is None
    errors = "ERROR tests/test_demo.py::test_one\n" * 80
    assert lean.lean(raw + errors).endswith(errors)


def test_small_captures():
    for name in ("pytest_q_fail", "unittest_v_fail"):
        assert lean.lean(read(name)) is None


def test_bare_with_noise():
    body = read("bare_traceback_no_noise").splitlines()
    assert body[0] == "Traceback (most recent call last):"
    assert sum(line.startswith('  File "') for line in body) == 57
    out = lean.lean(NOISE + "\n".join(body + ["unrelated"]))
    assert out.splitlines()[1:] == [cut(80), *body, "unrelated"]


def test_global_cut():
    body = ["___ failure ___", "ERROR"] + ["context"] * 45
    out = lean.lean(NOISE + "\n".join(body * 2)).splitlines()[1:]
    assert out == [cut(80)] + (body[:20] + [cut(7)] + body[-20:]) * 2
    # Past 80 kept lines, repeats go wherever they are in a block.
    out = lean.lean(NOISE + "\n".join(body * 3)).splitlines()[1:]
    assert out == [cut(80)] + ["___ failure ___", "ERROR", "context", cut(44)] * 3


def test_fixture_privacy():
    for path in REAL.rglob("*"):
        if path.is_file():
            data = lean.strip_ansi(path.read_bytes().decode())
            data = data.replace("dev@example.invalid", "")
            assert not re.search(r"(?i)users[\\/]|/home/|@[\w.-]+\.\w+", data), path.name


def test_middle_diff():
    raw = read("pytest_v_diff")
    block = blocks(raw)["test_diff"]
    assert len(block) > 40
    assert any(re.match(r"E +assert ", line) for line in block[30:-20])
    out = blocks(lean.lean(raw))["test_diff"]
    # The repeated source comments are the only thing trimmed.
    assert len([line for line in block if line.strip() == "# context"]) == 34
    assert [line for line in out if "# context" not in line and "by log-lean" not in line] == [
        line for line in block if "# context" not in line]
    for pattern in (r"E +assert ", r"E +- ", r"E +\+ "):
        assert any(re.match(pattern, line) for line in block)


def test_exception_details():
    body = ["ValueError: mismatch"] + [f"    detail {i}" for i in range(10)]
    assert lean.lean(NOISE + "\n".join(body)).splitlines()[1:] == [cut(80), *body]


def test_scrub_before_write():
    tmp_path = Path.cwd() / "scratch"
    capture = import_module(f"{plugin.__name__}.scripts.capture_fixtures")
    token = "a1" * 24
    with patch.object(capture.getpass, "getuser", return_value="sampleuser"), \
         patch.object(capture.socket, "gethostname", return_value="samplehost"):
        raw = f"{tmp_path}/test.py::test_x sampleuser samplehost user@example.invalid token=abc {token}"
        clean = capture.scrub(raw, tmp_path)
    assert clean.endswith("/test.py::test_x dev host dev@example.invalid token=<redacted> <redacted>")
    assert str(tmp_path) not in clean


def test_unittest_diff():
    raw = (REAL.parent / "unittest_diff.txt").read_text()
    assert lean.lean(NOISE + raw).splitlines()[1:] == [cut(80), *raw.splitlines()]


def test_standalone_diff():
    body = ["ValueError: mismatch", "- left", "? ^", "+ right", "! note", "  more", "  more"]
    for boundary in ("", "   ", "----", "====", "==== next ====", "___ next ___"):
        raw = NOISE + "\n".join(body + [boundary, "+ unrelated"])
        assert lean.lean(raw).splitlines()[1:] == [cut(80), *body, boundary, "+ unrelated"]
    out = lean.lean(NOISE + "AssertionError: mismatch\n" + "- left\n" * 90)
    assert out.splitlines()[1:] == [cut(80), "AssertionError: mismatch", *["- left"] * 19, cut(51), *["- left"] * 20]


def test_green_pytest_warnings():
    raw = ("tests/t.py::test_w PASSED [ 33%]\n" * 80
           + "====== warnings summary ======\ntests/t.py::test_w\n"
           "  t.py:1: PytestWarning: TypeError: handled\n")
    for counts in ("3 passed", "3 passed, 0 failed"):
        assert lean.lean(raw + f"====== {counts}, 2 warnings in 0.10s ======") is None
    assert lean.lean(raw + "====== 3 passed, 1 failed in 0.10s ======") is not None


def test_green_jest_console():
    raw = ("PASS suite.test.js\n" * 80 + "  \u25cf Console\n\n    console.error\n"
           "      TypeError: handled\n    > 3 | console.error(err)\n"
           "Test Suites: 80 passed, 80 total\nTests: 80 passed, 80 total\n")
    assert lean.lean(raw) is None
    assert lean.lean(raw + "FAIL other.test.js\n") is not None


def test_green_unittest_docstring():
    raw = "test_x (m.T.test_x)\nTypeError: invalid input ... ok\n" * 80
    assert lean.lean(raw + "Ran 80 tests in 0.01s\n\nOK\n") is None


def test_fixture_paths():
    colour = lean.strip_ansi(read("pytest_v_fail_color"))
    assert re.search(r"(?:C:\\Python\d+\\python.exe|/opt/python/python[\d.]*)", colour)
    assert re.search(r"rootdir: (?:C:\\proj|/proj)", colour)
    capture = import_module(f"{plugin.__name__}.scripts.capture_fixtures")
    raw = r"C:\Users\sample\src\a.py /home/sample/lib/b.py /Users/sample/c.py"
    assert capture.scrub(raw, REAL) == r"C:\workspace\src\a.py /workspace/lib/b.py /workspace/c.py"


def test_readme_example():
    header = lean.lean(read("pytest_v_fail")).splitlines()[0]
    assert header in (REAL.parents[2] / "README.md").read_text(encoding="utf-8")

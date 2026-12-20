"""Regression checks using independent parsing of the captured pytest reports."""
import re
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

plugin = import_module(Path(__file__).resolve().parents[1].name)
lean = import_module(f"{plugin.__name__}.lean")

REAL = Path(__file__).parent / "fixtures" / "real"
MARKER = "[... trimmed by log-lean ...]"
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
    assert out is not None and len(out.splitlines()) < 50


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
    assert actual["test_nested_failure"] == long[:20] + [MARKER] + long[-20:]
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
        with patch.object(lean, "strip_ansi") as strip:
            assert lean.lean(out) is out
            strip.assert_not_called()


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
        body = ["___ failure ___", "ERROR"] + [f"context {i}" for i in range(size - 2)]
        out = lean.lean(NOISE + "\n".join(body)).splitlines()[1:]
        expected = body if size == 40 else body[:20] + [MARKER] + body[-20:]
        assert out == expected


def test_small_captures():
    for name in ("pytest_q_fail", "unittest_v_fail"):
        assert lean.lean(read(name)) is None


def test_bare_with_noise():
    body = read("bare_traceback_no_noise").splitlines()
    assert body[0] == "Traceback (most recent call last):"
    assert sum(line.startswith('  File "') for line in body) == 57
    out = lean.lean(NOISE + "\n".join(body + ["unrelated"]))
    assert out.splitlines()[1:] == body[:20] + [MARKER] + body[-20:]


def test_global_cut():
    body = ["___ failure ___", "ERROR"] + ["context"] * 45
    assert lean.lean(NOISE + "\n".join(body * 2)) is None

"""Regenerate the real terminal captures.

The first set uses the current Python and pytest. The pytest744_* set matches the
pytest version on the agent host and needs an interpreter that has pytest 7.4.4 and
pytest-xdist installed. Pass its path as the only argument. Without it those files
are left alone and the manifest keeps their old entries.
"""
import getpass
import os
import re
import socket
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

DEST = Path(__file__).resolve().parents[1] / "tests/fixtures/real"
SOURCES = {
    "quiet/tests/test_quiet.py": """import pytest

# Keep each run of F markers below the scrubber's token threshold.
parametrize = pytest.mark.parametrize

@parametrize("i", range(30))
def test_fail_first(i):
    assert i < 0

@parametrize("i", range(500))
def test_pass(i):
    assert i >= 0

@parametrize("i", range(30, 60))
def test_fail(i):
    assert i < 0
""",
    "tests/test_demo.py": """import pytest

@pytest.mark.parametrize("i", range(120))
def test_ok(i):
    assert i >= 0

@pytest.mark.parametrize("i", range(40))
def test_ok_named(i):
    assert isinstance(i, int)

def test_demo_fails():
    got = 24
    want = 29
    assert got == want

def test_another_fails():
    assert {"a": 1} == {"a": 2}
""",
    "deep/tests/test_deep.py": """import pytest

def f4():
    raise ValueError("boom: bad input 42")

def f3():
    return f4()

def f2():
    return f3()

def f1():
    return f2()

@pytest.mark.parametrize("i", range(80))
def test_ok(i):
    assert i >= 0

def test_deep_failure():
    f1()

def test_second_failure():
    assert len("abcd") == 3
""",
    "uni_test.py": """import unittest

class T(unittest.TestCase):
    def test_ok(self):
        for i in range(50):
            self.assertEqual(i, i)
    def test_bad(self):
        self.assertEqual(3 * 3, 10, msg="math is broken")
    def test_list(self):
        self.assertEqual([1, 20, 3], [1, 21, 3])
    def test_dict(self):
        self.assertEqual({"count": 20}, {"count": 21})
    def test_string(self):
        self.assertEqual('''  first
    left
  last
''', '''  first
    right
  last
''')

if __name__ == "__main__":
    unittest.main(verbosity=2)
""",
    "longpkg/tests/test_long.py": """import pytest
import nest_src

@pytest.mark.parametrize("i", range(80))
def test_ok(i):
    assert i >= 0

def test_nested_failure():
    nest_src.f0()

def test_assert_failure():
    assert len("abcd") == 3
""",
    "diff/test_diff.py": """import pytest

@pytest.mark.parametrize("i", range(80))
def test_ok(i):
    assert i >= 0

def test_diff():
""" + "    # context\n" * 34 + """    assert list(range(40)) == list(range(1, 41))
""",
    "shapes/test_shapes.py": """import pytest

@pytest.mark.parametrize("i", range(80))
def test_ok(i):
    assert i >= 0

def test_chained():
    try:
        {}["k"]
    except KeyError:
        raise ValueError("boom")

def test_note():
    error = ValueError("first line\\nsecond line")
    error.add_note("a note")
    raise error

def test_printed_banner():
    print("======== step 2 ========")
    print("lock held by pid 991")
    assert 0
""",
    "longpkg/nest_run.py": """import sys
sys.path.insert(0, "tests")
import nest_src

nest_src.f0()
""",
}
CASES = {
    "pytest_v_diff": ["-m", "pytest", "-vv", "--tb=long", "diff"],
    "pytest_v_pass": ["-m", "pytest", "-v", "tests", "-k", "not fails"],
    "pytest_v_pass_color": ["-m", "pytest", "-v", "tests", "-k", "not fails", "--color=yes"],
    "pytest_v_fail": ["-m", "pytest", "-v", "tests"],
    "pytest_v_fail_color": ["-m", "pytest", "-v", "tests", "--color=yes"],
    "pytest_v_deep_traceback": ["-m", "pytest", "-v", "deep/tests"],
    "pytest_q_fail": ["-m", "pytest", "-q", "deep/tests"],
    "pytest_q_large_fail": ["-m", "pytest", "-q"],
    "pytest_q_large_pass": ["-m", "pytest", "-q", "-k", "test_pass"],
    "unittest_v_fail": ["uni_test.py"],
    "pytest_v_long_block": ["-m", "pytest", "-v", "longpkg/tests"],
    "bare_traceback_no_noise": ["nest_run.py"],
    "pytest_v_shapes": ["-m", "pytest", "-v", "shapes"],
}
HOST_CASES = {
    "pytest744_v_fail": ["-m", "pytest", "-v", "tests", "-p", "no:xdist"],
    "pytest744_v_shapes": ["-m", "pytest", "-v", "shapes", "-p", "no:xdist"],
    "pytest744_xdist": ["-m", "pytest", "-v", "shapes", "-n", "2"],
}


def scrub(text, root, python=sys.executable):
    # Match complete directory components so sibling names survive unchanged.
    for path, win, unix in ((root, r"C:\proj", "/proj"),
                            (Path(python).parent, r"C:\Python313", "/opt/python"),
                            (Path(sys.prefix), r"C:\Python313", "/opt/python"),
                            (Path(sys.base_prefix), r"C:\Python313", "/opt/python"),
                            (Path(tempfile.gettempdir()), r"C:\Temp", "/tmp")):
        for form in {str(path), path.as_posix()}:
            replacement = win if os.name == "nt" else unix
            if "/" in form:
                replacement = replacement.replace("\\", "/")
            text = re.sub(re.escape(form) + r'(?=[\\/\s"]|$)', lambda _: replacement, text,
                          flags=re.I if os.name == "nt" else 0)
    text = re.sub(r'(?i)\b[A-Z]:[\\/]Users[\\/][^\\/\s"]+', lambda _: r"C:\workspace", text)
    text = re.sub(r'/(?:home|Users)/[^/\s"]+', "/workspace", text)
    text = re.sub(r"[\w.+-]+@[\w.-]+", "dev@example.invalid", text)
    text = re.sub(r"(?i)(\b(?:token|password|secret|api[_-]?key|bearer)[ :=]+)\S+", r"\1<redacted>", text)
    text = re.sub(r"\b(?:[a-zA-Z0-9][a-zA-Z0-9_-]{31,}|(?:sk-|ghp_)[\w-]{10,})\b", "<redacted>", text)
    for value, replacement in ((getpass.getuser(), "dev"), (socket.gethostname(), "host")):
        if value:
            text = re.sub(rf"(?i)(?<!\w){re.escape(value)}(?!\w)", replacement, text)
    return text


def capture(root, host_python=None):
    n = 55
    src = [f"def f{i}(): return f{i+1}()" for i in range(n)]
    src.append(f"def f{n}(): raise ValueError('deep boom at frame {n}')")
    for name, source in {**SOURCES, "longpkg/tests/nest_src.py": "\n".join(src) + "\n"}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8", newline="\n")

    # CI asks pytest to show the entire diff. A private temp root avoids cleanup errors.
    env = dict(os.environ, CI="true", PYTEST_DEBUG_TEMPROOT=str(root))
    if os.name == "nt":
        # Emit LF at the source, including stderr from uncaught exceptions.
        (root / "sitecustomize.py").write_text(
            "import sys\nfor stream in (sys.stdout, sys.stderr): stream.reconfigure(newline='\\n')\n"
        )
        env["PYTHONPATH"] = str(root)
    DEST.mkdir(parents=True, exist_ok=True)
    old_manifest = (DEST / "MANIFEST.txt").read_text(encoding="utf-8").splitlines()
    manifest = ["Scrubbed captures (LF forced, stdout then stderr) regenerated by scripts/capture_fixtures.py (CI=true)"]
    manifest += capture_cases(root, env, sys.executable, CASES)
    if host_python:
        manifest += capture_cases(root, env, host_python, HOST_CASES)
    else:
        start = next((i for i, line in enumerate(old_manifest) if "pytest 7.4.4" in line), None)
        manifest += [] if start is None else old_manifest[start - 1:]
    report = "\n".join(manifest) + "\n"
    print(report, end="")
    (DEST / "MANIFEST.txt").write_text(report, encoding="utf-8", newline="\n")


def capture_cases(root, env, python, cases):
    manifest = []
    for args in (["-V"], ["-m", "pytest", "--version"]):
        version = subprocess.check_output([python, *args], cwd=root, env=env, text=True).strip()
        manifest.append(f"python {' '.join(args)}: {version}")
    if cases is HOST_CASES and "pytest 7.4.4" not in manifest[-1]:
        raise RuntimeError(f"expected pytest 7.4.4, got {manifest[-1]}")
    for name, args in cases.items():
        folder = "longpkg" if args == ["nest_run.py"] else ""
        if name.startswith("pytest_q_large_"):
            folder = "quiet"
        command = (f"cd {folder} && " if folder else "") + subprocess.list2cmdline(["python", *args])
        run = subprocess.run([python, *args], cwd=root / folder,
                             env=env, capture_output=True)
        data = scrub((run.stdout + run.stderr).decode(), root, python).encode()
        passing = name.startswith("pytest_v_pass") or name == "pytest_q_large_pass"
        if run.returncode != (0 if passing else 1) or b"\r" in data:
            raise RuntimeError(f"{command}: exit {run.returncode}, CR count {data.count(bytes([13]))}, {data[-300:]!r}")
        with open(DEST / f"{name}.txt", "wb") as file:
            file.write(data)
        ansi = b"\x1b" in data
        trailing = data.endswith(b"\n")
        manifest.append(f"{name}.txt | {command} | {len(data)} bytes | {len(data.splitlines())} lines"
                        f" | ANSI={ansi} | trailing_newline={trailing}")
    return [scrub(line, root, python) for line in manifest]


if __name__ == "__main__":
    scratch = Path(tempfile.mkdtemp())
    try:
        capture(scratch, *sys.argv[1:2])
    finally:
        shutil.rmtree(scratch)

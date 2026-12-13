"""End-to-end proof that the `--strict-extra-skips` gate is live.

The unit tests in `tests/test_skip_guard.py` exercise the decision logic and the session-exit flip
against synthetic reports. This module proves the whole mechanism end to end: a *real* pytest
process, running the *real* `tests/_skip_guard.py`, turns a deliberately mis-marked
missing-dependency skip into a non-zero session exit — and leaves an ordinary skip alone. It is the
regression guard for issue #37 (arming the gate), so a future refactor that silently breaks the
exit-status flip fails here rather than in a far-off CI job.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

# `tests/` holds `_skip_guard.py`; the spawned session imports the real module from here.
_TESTS_DIR = Path(__file__).resolve().parents[1]

_CONFTEST = textwrap.dedent(
    f"""
    import sys

    sys.path.insert(0, {str(_TESTS_DIR)!r})
    from _skip_guard import is_unexpected_dependency_skip, skip_reason  # the real guard

    _recorded = []

    def pytest_addoption(parser):
        parser.addoption("--strict-extra-skips", action="store_true", default=False)

    def pytest_runtest_logreport(report):
        if is_unexpected_dependency_skip(report):
            _recorded.append(f"{{report.nodeid}} -> {{skip_reason(report)}}")

    def pytest_sessionfinish(session, exitstatus):
        if session.config.getoption("--strict-extra-skips") and _recorded:
            session.exitstatus = 1

    def pytest_terminal_summary(terminalreporter):
        if terminalreporter.config.getoption("--strict-extra-skips") and _recorded:
            for line in _recorded:
                terminalreporter.write_line(line)
    """
)

_SAMPLE = textwrap.dedent(
    """
    import pytest

    def test_missing_dependency():
        pytest.importorskip("totally_absent_module_xyz")  # a genuine dependency skip

    def test_ordinary_skip():
        pytest.skip("not a dependency skip")  # must NOT trip the gate
    """
)


def _make_sandbox(tmp_path: Path) -> None:
    """Write the isolated conftest + sample test into `tmp_path`."""
    (tmp_path / "conftest.py").write_text(_CONFTEST, encoding="utf-8")
    (tmp_path / "test_sample.py").write_text(_SAMPLE, encoding="utf-8")


def _run(tmp_path: Path, *extra: str) -> subprocess.CompletedProcess:
    """Run pytest on the sandbox in a child process (rootdir = `tmp_path`, so the repo conftest is
    not loaded) and return the completed process."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        str(tmp_path),
        *extra,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=tmp_path)


def test_unarmed_session_skips_cleanly(tmp_path: Path) -> None:
    """Without the flag, the missing-dependency skip stays a skip and the session passes."""
    _make_sandbox(tmp_path)
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 skipped" in result.stdout, result.stdout


def test_armed_session_fails_on_a_missing_dependency_skip(tmp_path: Path) -> None:
    """With `--strict-extra-skips`, the dependency skip flips the session to a failure exit."""
    _make_sandbox(tmp_path)
    result = _run(tmp_path, "--strict-extra-skips")
    assert result.returncode != 0, (
        "armed session should fail on a dependency skip:\n" + result.stdout
    )
    # The test still *skips* (the gate acts at session finish, not on the test outcome).
    assert "2 skipped" in result.stdout, result.stdout
    assert "totally_absent_module_xyz" in result.stdout, result.stdout


def test_armed_session_ignores_a_plain_skip(tmp_path: Path) -> None:
    """An ordinary (non-dependency) skip must not trip the armed gate."""
    (tmp_path / "conftest.py").write_text(_CONFTEST, encoding="utf-8")
    (tmp_path / "test_sample.py").write_text(
        textwrap.dedent(
            """
            import pytest

            def test_ordinary_skip():
                pytest.skip("not a dependency skip")
            """
        ),
        encoding="utf-8",
    )
    result = _run(tmp_path, "--strict-extra-skips")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 skipped" in result.stdout, result.stdout

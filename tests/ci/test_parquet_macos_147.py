"""Tests for the #147 addition: `verify.check_pyarrow_local_files`.

serapeum-org/pyramids-lazy#147 is the macOS failure where `import pyarrow` succeeds but every
local Parquet read or write afterwards raises `ArrowKeyError: Attempted to register factory for
scheme 'file' but that scheme is already registered.` -- the bundled Arrow and pyarrow's own share
Arrow's weak `FileSystemFactoryRegistry` symbol, which dyld coalesces process-wide whatever the
libraries are named. Assertion 5 (`check_pyarrow_coexists`) stays green through it because it only
imports, so assertion 7 opens a file.

The real failure needs two Arrow copies in one macOS process and is reproducible only in the macOS
verify legs. These tests stub the import machinery and the two pyarrow calls the probe makes, so
they assert the branch each state takes -- exactly as `test_parquet_windows_125.py` does for #125.

The scripts live under `ci/parquet-plugin/`, which is not an importable package (its directory name
has a hyphen), so they are loaded from their paths.
"""

from __future__ import annotations

import builtins
import importlib.util
import inspect
import sys
import types
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.core

CI_DIR = Path(__file__).resolve().parents[2] / "ci" / "parquet-plugin"

#: The exact message Arrow 26.0.1 raises from `RegisterFactory` when the scheme is already taken,
#: as it appeared in the pyramids-core macOS run this issue was filed from.
ARROW_KEY_ERROR = "Attempted to register factory for scheme 'file' but that scheme is already registered."


def _load(name: str) -> ModuleType:
    """Import one of the ci scripts from its path under a prefixed, non-shadowing key.

    Args:
        name: File name, e.g. `"verify.py"`.

    Returns:
        The loaded module.
    """
    path = CI_DIR / name
    key = f"_ci_parquet_plugin_{path.stem}"
    spec = importlib.util.spec_from_file_location(key, path)
    assert spec is not None and spec.loader is not None, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


verify = _load("verify.py")


class _FakeTable:
    """Stand-in for a `pyarrow.Table`, carrying only what the assertion reads."""

    num_rows = 3


def _fake_pyarrow(
    monkeypatch,
    *,
    missing: bool = False,
    fs_exc: Exception | None = None,
    write_exc: Exception | None = None,
) -> dict:
    """Install a fake `pyarrow` exposing `fs`, `parquet` and `table`.

    Args:
        monkeypatch: pytest fixture.
        missing: Raise `ModuleNotFoundError` for every `pyarrow` import.
        fs_exc: Raised by `pyarrow.fs.LocalFileSystem()` when given.
        write_exc: Raised by `pyarrow.parquet.write_table` when given.

    Returns:
        dict: Records what the probe did -- `written` is the path it wrote, `read` the path it
        read back, `fs` the number of `LocalFileSystem()` constructions.
    """
    seen: dict = {"written": None, "read": None, "fs": 0}

    def local_filesystem(*args, **kwargs):
        seen["fs"] += 1
        if fs_exc is not None:
            raise fs_exc
        return object()

    def write_table(table, where, *args, **kwargs):
        if write_exc is not None:
            raise write_exc
        seen["written"] = Path(where)
        Path(where).write_bytes(b"PAR1")

    def read_table(where, *args, **kwargs):
        seen["read"] = Path(where)
        assert Path(where).is_file(), "read_table must be given a file the probe wrote"
        return _FakeTable()

    fake = types.SimpleNamespace(
        __version__="26.0.1",
        table=lambda data: _FakeTable(),
        fs=types.SimpleNamespace(LocalFileSystem=local_filesystem),
        parquet=types.SimpleNamespace(write_table=write_table, read_table=read_table),
    )
    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002
        if name.split(".")[0] == "pyarrow":
            if missing:
                raise ModuleNotFoundError("No module named 'pyarrow'")
            return fake
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    return seen


class TestCheckPyarrowLocalFiles:
    """verify.py assertion 7: pyarrow must still open a local file after the driver has loaded."""

    def test_healthy_pyarrow_reports_ok(self, monkeypatch, capsys) -> None:
        """A working pyarrow round-trips and reports OK with the row count.

        Test scenario:
            Both call sites succeed, so the assertion passes and prints the rows it read back.
        """
        _fake_pyarrow(monkeypatch)

        verify.check_pyarrow_local_files()

        out = capsys.readouterr().out
        assert "OK" in out and "3 rows" in out, (
            f"expected an OK line with the rows, got: {out!r}"
        )

    def test_it_actually_opens_a_file(self, monkeypatch) -> None:
        """The probe constructs a LocalFileSystem AND writes then reads a real file.

        Test scenario:
            Assertion 5 never touches the filesystem, which is why it cannot see #147. This pins
            that assertion 7 does: one `LocalFileSystem()` plus a written file that is read back.
        """
        seen = _fake_pyarrow(monkeypatch)

        verify.check_pyarrow_local_files()

        assert seen["fs"] == 1, (
            "LocalFileSystem() is the call #147's repro script makes directly"
        )
        assert seen["written"] is not None, "the probe must write a real Parquet file"
        assert seen["read"] == seen["written"], "it must read back the file it wrote"

    def test_absent_pyarrow_is_skipped(self, monkeypatch, capsys) -> None:
        """With no pyarrow there is no second Arrow copy, so the assertion is skipped.

        Test scenario:
            `import pyarrow` raises `ModuleNotFoundError` (the pip-layout verify leg); the
            function must skip rather than fail.
        """
        _fake_pyarrow(monkeypatch, missing=True)

        verify.check_pyarrow_local_files()

        assert "skipped" in capsys.readouterr().out, "missing pyarrow should be skipped"

    @pytest.mark.parametrize("site", ["fs", "write"])
    def test_arrow_key_error_at_either_call_site_exits_citing_147(
        self, monkeypatch, site
    ) -> None:
        """Either probe call raising the registry ArrowKeyError fails the assertion, naming #147.

        Test scenario:
            The probe makes two calls: `LocalFileSystem()` directly, which is #147's repro script
            and what both of the traceback's branches end in, and the Parquet round-trip, which
            walks the `pyarrow/fs.py:160` path. Both must be fatal and both must cite the issue.
        """
        exc = RuntimeError(ARROW_KEY_ERROR)
        _fake_pyarrow(
            monkeypatch,
            fs_exc=exc if site == "fs" else None,
            write_exc=exc if site == "write" else None,
        )

        with pytest.raises(SystemExit) as raised:
            verify.check_pyarrow_local_files()

        message = str(raised.value)
        assert "#147" in message, f"the diagnosis must cite #147, got: {message}"
        assert "already registered" in message, (
            f"the diagnosis must quote Arrow's own error, got: {message}"
        )

    def test_main_runs_the_assertion(self) -> None:
        """`main` calls the new assertion, so a passing verify leg has actually run it.

        Test scenario:
            Defining the function without wiring it into `main` would leave every verify leg
            green and the bug unguarded, which is the #147 state before this change.
        """
        body = inspect.getsource(verify.main)
        assert "check_pyarrow_local_files()" in body, (
            "main must run assertion 7, not merely define it"
        )

    def test_the_assertion_runs_after_the_driver_loaded(self) -> None:
        """`main` probes local files only once `check_driver` has made the driver's Arrow resident.

        Test scenario:
            #147 needs TWO Arrow copies in one process to reproduce -- pyarrow's own and the one
            `check_driver` pulls in by registering the plugin. Called before it, the probe would open
            a file with only pyarrow loaded, pass on every leg, and leave the bug unguarded: the same
            silent-green outcome `test_main_runs_the_assertion` rules out for a missing call. Where
            the call sits is therefore part of the assertion, not a detail of `main`'s layout.
        """
        body = inspect.getsource(verify.main)
        driver = body.index("check_driver(")
        local_files = body.index("check_pyarrow_local_files()")

        assert driver < local_files, (
            "main must call check_pyarrow_local_files() after check_driver(), or the probe runs "
            "before the driver's Arrow is resident and cannot see #147"
        )

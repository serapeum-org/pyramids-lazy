"""Tests for the Windows #125 additions: ``repair-windows.py`` and ``verify.check_pyarrow_coexists``.

Both guard the fix for serapeum-org/pyramids-lazy#125 (the bundled Arrow DLLs shadowing pyarrow's on
Windows). The helpers here are pure Python and run on every OS; the delvewheel invocation, the real
wheel repair and the actual driver load are CI-only and are deliberately NOT exercised — these tests
assert the argv that is built, the exclude list that is read, and the branch each platform/pyarrow
state takes, with ``subprocess`` and the import machinery stubbed.

The scripts live under ``ci/parquet-plugin/``, which is not an importable package (its directory name
has a hyphen), so they are loaded from their paths, as ``test_parquet_plugin_scripts.py`` does.
"""

from __future__ import annotations

import builtins
import importlib.util
import sys
import types
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.core

CI_DIR = Path(__file__).resolve().parents[2] / "ci" / "parquet-plugin"


def _load(name: str) -> ModuleType:
    """Import one of the ci scripts from its path under a prefixed, non-shadowing key.

    Args:
        name: File name, e.g. ``"repair-windows.py"``.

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


repair = _load("repair-windows.py")
verify = _load("verify.py")


class TestExcludes:
    """``excludes()`` reads core's recorded GDAL DLL name and always appends the libgdal alias."""

    def test_includes_recorded_core_gdal_name_first(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """A recorded hashed name is excluded first, before the defensive libgdal alias.

        Test scenario:
            build-windows.ps1 writes ``gdal-<hash>.dll`` to the sentinel file; the recorded name must
            lead the list (it is the real exclusion) with ``libgdal`` as a fallback alias.
        """
        name_file = tmp_path / "core-gdal-dll-name.txt"
        name_file.write_text("gdal-2c0038e2.dll", encoding="utf-8")
        monkeypatch.setattr(repair, "_CORE_GDAL_NAME_FILE", name_file)

        result = repair.excludes()

        assert result == ["gdal-2c0038e2.dll", "libgdal"], (
            f"unexpected excludes: {result}"
        )

    def test_falls_back_to_libgdal_alias_when_file_absent(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """With no recorded name (absent sentinel), only the libgdal alias is excluded.

        Test scenario:
            A missing sentinel file (e.g. a source checkout) must not crash and must still exclude the
            defensive ``libgdal`` alias.
        """
        monkeypatch.setattr(repair, "_CORE_GDAL_NAME_FILE", tmp_path / "missing.txt")

        result = repair.excludes()

        assert result == ["libgdal"], f"unexpected excludes: {result}"

    def test_ignores_a_blank_recorded_name(self, tmp_path: Path, monkeypatch) -> None:
        """A whitespace-only record is treated as absent so no empty ``--exclude`` token is produced.

        Test scenario:
            An empty/whitespace sentinel must not yield an ``""`` entry that would make delvewheel
            exclude everything or error.
        """
        name_file = tmp_path / "core-gdal-dll-name.txt"
        name_file.write_text("  \n", encoding="utf-8")
        monkeypatch.setattr(repair, "_CORE_GDAL_NAME_FILE", name_file)

        result = repair.excludes()

        assert result == ["libgdal"], f"blank record should be ignored, got: {result}"


class TestBuildCommand:
    """``build_command()`` assembles the delvewheel argv that vendors + mangles the Arrow runtime."""

    def test_assembles_analyze_existing_repair_argv(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """The argv carries --analyze-existing, the arrow-vendor add-path, the excludes, -w and wheel.

        Test scenario:
            With a recorded core GDAL name, the command excludes ``<name>;libgdal`` (os.pathsep-joined),
            points --add-path at the staged Arrow dir, and ends with the destination and wheel.
        """
        name_file = tmp_path / "core-gdal-dll-name.txt"
        name_file.write_text("gdal-abc123.dll", encoding="utf-8")
        monkeypatch.setattr(repair, "_CORE_GDAL_NAME_FILE", name_file)

        argv = repair.build_command("dist/x.whl", "out")

        assert argv[:4] == [sys.executable, "-m", "delvewheel", "repair"], (
            f"bad prefix: {argv[:4]}"
        )
        assert "--analyze-existing" in argv, (
            "must analyse the non-extension ogr_Parquet.dll"
        )
        assert argv[argv.index("--add-path") + 1] == str(repair._ARROW_VENDOR), (
            "wrong add-path"
        )
        assert argv[argv.index("--exclude") + 1] == "gdal-abc123.dll;libgdal", (
            "wrong exclude list"
        )
        assert argv[argv.index("-w") + 1] == "out", "wrong dest_dir"
        assert argv[-1] == "dist/x.whl", f"wheel must be the final arg, got: {argv[-1]}"


class TestMain:
    """``main()`` validates its arguments and propagates delvewheel's exit code."""

    def test_rejects_wrong_argument_count(self) -> None:
        """Without exactly ``<wheel> <dest_dir>`` it exits with a usage message, not a delvewheel run.

        Test scenario:
            A single positional argument must raise ``SystemExit`` mentioning usage before any shell-out.
        """
        with pytest.raises(SystemExit) as exc:
            repair.main(["repair-windows.py", "only-one"])
        assert "usage" in str(exc.value), f"expected a usage message, got: {exc.value}"

    def test_runs_delvewheel_and_returns_its_exit_code(
        self, monkeypatch, capsys
    ) -> None:
        """It shells out via ``subprocess.call`` and returns whatever delvewheel returns.

        Test scenario:
            ``subprocess.call`` is stubbed to return 7; ``main`` must return 7 and log the command it ran.
        """
        seen: dict[str, list[str]] = {}

        def fake_call(cmd: list[str]) -> int:
            seen["cmd"] = cmd
            return 7

        monkeypatch.setattr(repair.subprocess, "call", fake_call)

        rc = repair.main(["repair-windows.py", "w.whl", "dest"])

        assert rc == 7, f"exit code must propagate, got: {rc}"
        assert seen["cmd"][:4] == [sys.executable, "-m", "delvewheel", "repair"], (
            "wrong command"
        )
        assert seen["cmd"][-1] == "w.whl", "wheel must be the final arg"
        assert "repair-windows:" in capsys.readouterr().out, (
            "the command should be logged"
        )


def _fake_import(
    monkeypatch,
    *,
    pyarrow_missing: bool = False,
    pyarrow_exc: Exception | None = None,
    dataset_exc: Exception | None = None,
):
    """Install a ``builtins.__import__`` that simulates pyarrow's state, delegating everything else.

    Args:
        monkeypatch: pytest's monkeypatch fixture.
        pyarrow_missing: When true, ``import pyarrow`` raises ``ModuleNotFoundError`` (truly absent).
        pyarrow_exc: When set, ``import pyarrow`` raises it. The #137 macOS shape is an ``ImportError``
            for a missing symbol (`OpaqueType`) because the resident driver's `libarrow` was loaded first.
        dataset_exc: When set, ``import pyarrow.dataset`` raises it (the #125 Windows shape is an
            ``ImportError`` for a failed ``_dataset`` DLL load).

    Returns:
        The fake ``pyarrow`` namespace (carrying ``__version__``) the stub hands back.
    """
    fake_pa = types.SimpleNamespace(__version__="26.0.1")
    real_import = builtins.__import__

    def fake(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002 - shadows builtins by design
        if name == "pyarrow":
            if pyarrow_missing:
                raise ModuleNotFoundError("No module named 'pyarrow'")
            if pyarrow_exc is not None:
                raise pyarrow_exc
            return fake_pa
        if name == "pyarrow.dataset":
            if dataset_exc is not None:
                raise dataset_exc
            return fake_pa
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake)
    return fake_pa


class TestCheckPyarrowCoexists:
    """verify.py assertion 5: ``pyarrow`` must still import after the driver loads (win/macOS/Linux).

    The bundled Arrow runtime clashes with pyarrow's own on every platform the wheel targets -- by DLL
    leaf name on Windows (#125) and by shared install name / soname on macOS and Linux (#137) -- so the
    check runs everywhere, not just Windows.
    """

    @pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
    def test_runs_on_every_platform_not_just_windows(
        self, monkeypatch, capsys, platform
    ) -> None:
        """The check no longer short-circuits off Windows: with pyarrow healthy it reports OK, never n/a.

        Test scenario:
            With ``sys.platform`` forced to each target and a healthy pyarrow, the function imports it
            and prints OK -- proving the macOS/Linux clash (#137) is now exercised, not skipped as n/a.
        """
        monkeypatch.setattr(verify.sys, "platform", platform)
        _fake_import(monkeypatch)

        verify.check_pyarrow_coexists()

        out = capsys.readouterr().out
        assert "OK" in out and "n/a" not in out, (
            f"{platform} must run the check, got: {out!r}"
        )

    def test_absent_pyarrow_is_skipped(self, monkeypatch, capsys) -> None:
        """With no pyarrow there is nothing to clash with, so the check is skipped (any platform).

        Test scenario:
            ``import pyarrow`` raises ``ModuleNotFoundError``; the function must skip, not fail.
        """
        monkeypatch.setattr(verify.sys, "platform", "darwin")
        _fake_import(monkeypatch, pyarrow_missing=True)

        verify.check_pyarrow_coexists()

        assert "skipped" in capsys.readouterr().out, "missing pyarrow should be skipped"

    def test_macos_pyarrow_import_failure_raises(self, monkeypatch) -> None:
        """On macOS a failing ``import pyarrow`` (missing symbol) is the #137 regression and exits.

        Test scenario:
            ``import pyarrow`` raises ``ImportError`` for a missing ``OpaqueType`` symbol -- pyarrow
            bound to the driver's resident ``libarrow`` -- so the function must raise ``SystemExit``.
        """
        monkeypatch.setattr(verify.sys, "platform", "darwin")
        _fake_import(
            monkeypatch,
            pyarrow_exc=ImportError(
                "Symbol not found: __ZTVN5arrow9extension10OpaqueTypeE"
            ),
        )

        with pytest.raises(SystemExit) as exc:
            verify.check_pyarrow_coexists()
        assert "#137" in str(exc.value), (
            f"the diagnosis must cite #137, got: {exc.value}"
        )

    def test_windows_dataset_import_failure_raises_125(self, monkeypatch) -> None:
        """On Windows a failing ``import pyarrow.dataset`` is the #125 regression and exits non-zero.

        Test scenario:
            pyarrow imports but ``pyarrow.dataset`` raises ``ImportError`` (the DLL-shadowing symptom);
            the function must raise ``SystemExit`` naming #125.
        """
        monkeypatch.setattr(verify.sys, "platform", "win32")
        _fake_import(
            monkeypatch,
            dataset_exc=ImportError("DLL load failed while importing _dataset"),
        )

        with pytest.raises(SystemExit) as exc:
            verify.check_pyarrow_coexists()
        assert "#125" in str(exc.value), (
            f"the diagnosis must cite #125, got: {exc.value}"
        )

    def test_success_reports_ok_with_version(self, monkeypatch, capsys) -> None:
        """When both imports succeed it prints OK with pyarrow's version.

        Test scenario:
            pyarrow and pyarrow.dataset both import; the function reports OK and the version string.
        """
        monkeypatch.setattr(verify.sys, "platform", "darwin")
        _fake_import(monkeypatch)

        verify.check_pyarrow_coexists()

        out = capsys.readouterr().out
        assert "OK" in out and "26.0.1" in out, (
            f"success should report OK + version, got: {out!r}"
        )

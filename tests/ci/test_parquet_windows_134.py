"""Tests for the Windows #134 additions: the wheel relocation and ``verify.check_core_only_load``.

Both guard the fix for serapeum-org/pyramids-lazy#134 (the Windows Parquet driver failing with
``WinError 126`` on ``import pyramids`` alone, because #126 put the mangled Arrow DLLs in
``pyramids_lazy.libs/`` rather than beside the plugin). The helpers here are pure Python and run on
every OS: the relocation is exercised against a synthetic in-memory wheel built with ``zipfile`` (no
``delvewheel``, no download), and ``check_core_only_load`` runs with ``sys.platform`` and
``subprocess.run`` stubbed, so no real GDAL load happens.

The scripts live under ``ci/parquet-plugin/`` (a non-importable directory name with a hyphen), so they
are loaded from their paths like ``test_parquet_windows_125.py`` does.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
import sys
import zipfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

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

_PLUGIN_DIR = "pkg-1.0.data/purelib/pyramids_lazy/gdalplugins"
_LIBS_DIR = "pyramids_lazy.libs"


def _synthetic_wheel(
    path: Path, *, with_libs: bool = True, with_plugin: bool = True
) -> Path:
    """Write a minimal wheel mirroring the native layout and return its path.

    Args:
        path: The ``.whl`` path to write.
        with_libs: Include a ``pyramids_lazy.libs`` dir holding a mangled DLL + a ``.load-order`` file.
        with_plugin: Include ``gdalplugins/ogr_Parquet.dll`` (the relocation target).

    Returns:
        ``path``, now a valid wheel zip with a consistent ``RECORD``.
    """
    entries: list[tuple[str, bytes]] = [
        (
            "pkg-1.0.dist-info/WHEEL",
            b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: false\nTag: py3-none-win_amd64\n",
        ),
        (
            "pkg-1.0.dist-info/METADATA",
            b"Metadata-Version: 2.1\nName: pkg\nVersion: 1.0\n",
        ),
    ]
    if with_plugin:
        entries.append((f"{_PLUGIN_DIR}/ogr_Parquet.dll", b"PLUGIN-BYTES"))
    if with_libs:
        entries.append((f"{_LIBS_DIR}/arrow-deadbeef.dll", b"ARROW-BYTES"))
        entries.append((f"{_LIBS_DIR}/.load-order-pkg-1.0", b"arrow-deadbeef.dll\n"))
    record = "".join(
        f"{a},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}\n"
        for a, d in entries
    )
    record += "pkg-1.0.dist-info/RECORD,,\n"
    entries.append(("pkg-1.0.dist-info/RECORD", record.encode("utf-8")))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for arcname, data in entries:
            zf.writestr(arcname, data)
    return path


class TestRecordLine:
    """``_record_line`` renders a wheel ``RECORD`` row with a padding-stripped urlsafe-b64 sha256."""

    def test_matches_the_wheel_record_format(self) -> None:
        """The line is ``path,sha256=<urlsafe-b64-nopad>,<size>`` for the given bytes."""
        data = b"hello world"
        want = (
            base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            .rstrip(b"=")
            .decode()
        )

        line = repair._record_line("pkg/x.dll", data)

        assert line == f"pkg/x.dll,sha256={want},{len(data)}", (
            f"bad RECORD line: {line}"
        )
        assert "=" not in line.split("sha256=")[1].split(",")[0], (
            "the base64 digest must be unpadded"
        )


class TestRelocateVendoredDllsIntoGdalplugins:
    """``relocate_vendored_dlls_into_gdalplugins`` moves ``*.libs`` DLLs beside the plugin."""

    def test_moves_libs_dlls_into_gdalplugins_and_drops_libs(
        self, tmp_path: Path
    ) -> None:
        """Every ``*.libs`` DLL lands in gdalplugins beside the plugin and no ``.libs`` entry remains.

        Test scenario:
            A synthetic wheel with ``pyramids_lazy.libs/arrow-deadbeef.dll`` + a ``.load-order`` file is
            relocated; the arrow DLL moves next to ``ogr_Parquet.dll`` and the ``.libs`` dir disappears.
        """
        wheel = _synthetic_wheel(tmp_path / "pkg-1.0-py3-none-win_amd64.whl")
        out = repair.relocate_vendored_dlls_into_gdalplugins(wheel, tmp_path / "out")

        names = zipfile.ZipFile(out).namelist()
        assert not any(n.split("/", 1)[0].endswith(".libs") for n in names), (
            f"left a .libs entry: {names}"
        )
        assert f"{_PLUGIN_DIR}/arrow-deadbeef.dll" in names, (
            "the arrow DLL must move beside the plugin"
        )
        assert f"{_PLUGIN_DIR}/ogr_Parquet.dll" in names, (
            "the plugin itself must survive"
        )

    def test_output_wheel_is_valid_with_consistent_record_and_preserved_tag(
        self, tmp_path: Path
    ) -> None:
        """The repacked wheel is a valid zip, its RECORD hashes verify, and the platform tag survives.

        Test scenario:
            After relocation the moved DLL's bytes are intact (same sha256 under the new path), RECORD
            lists no ``.libs`` path, and the ``WHEEL`` tag is still ``py3-none-win_amd64``.
        """
        wheel = _synthetic_wheel(tmp_path / "pkg-1.0-py3-none-win_amd64.whl")
        out = repair.relocate_vendored_dlls_into_gdalplugins(wheel, tmp_path / "out")

        zf = zipfile.ZipFile(out)
        assert zf.testzip() is None, "the repacked wheel is a corrupt zip"
        record = zf.read("pkg-1.0.dist-info/RECORD").decode()
        assert ".libs/" not in record, "RECORD still references the dropped .libs"
        for line in record.splitlines():
            arc, hashfield, _size = line.rsplit(",", 2)
            if arc.endswith("RECORD") or not hashfield:
                continue
            got = (
                base64.urlsafe_b64encode(hashlib.sha256(zf.read(arc)).digest())
                .rstrip(b"=")
                .decode()
            )
            assert hashfield == f"sha256={got}", f"RECORD hash mismatch for {arc}"
        tag = [
            ln
            for ln in zf.read("pkg-1.0.dist-info/WHEEL").decode().splitlines()
            if ln.startswith("Tag:")
        ]
        assert tag == ["Tag: py3-none-win_amd64"], f"platform tag not preserved: {tag}"

    def test_moved_dll_keeps_its_bytes(self, tmp_path: Path) -> None:
        """The relocation copies the DLL content verbatim, only changing its archive path."""
        wheel = _synthetic_wheel(tmp_path / "pkg-1.0-py3-none-win_amd64.whl")
        out = repair.relocate_vendored_dlls_into_gdalplugins(wheel, tmp_path / "out")

        moved = zipfile.ZipFile(out).read(f"{_PLUGIN_DIR}/arrow-deadbeef.dll")
        assert moved == b"ARROW-BYTES", "the moved DLL's bytes changed"

    def test_wheel_without_libs_is_passed_through(self, tmp_path: Path) -> None:
        """A wheel with no ``*.libs`` dir (nothing vendored) is written out unchanged in content."""
        wheel = _synthetic_wheel(
            tmp_path / "pkg-1.0-py3-none-win_amd64.whl", with_libs=False
        )
        out = repair.relocate_vendored_dlls_into_gdalplugins(wheel, tmp_path / "out")

        names = set(zipfile.ZipFile(out).namelist())
        assert f"{_PLUGIN_DIR}/ogr_Parquet.dll" in names, (
            "the plugin must still be present"
        )
        assert not any(n.split("/", 1)[0].endswith(".libs") for n in names), (
            "no .libs should appear"
        )

    def test_missing_record_raises(self, tmp_path: Path) -> None:
        """A wheel lacking a ``.dist-info/RECORD`` is a hard error, not a silently malformed repack."""
        bad = tmp_path / "pkg-1.0-py3-none-win_amd64.whl"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr(f"{_LIBS_DIR}/arrow-deadbeef.dll", b"X")
        with pytest.raises(RuntimeError, match="RECORD"):
            repair.relocate_vendored_dlls_into_gdalplugins(bad, tmp_path / "out")

    def test_libs_without_plugin_dir_raises(self, tmp_path: Path) -> None:
        """A wheel with ``*.libs`` DLLs but no gdalplugins to move them into is a hard error."""
        wheel = _synthetic_wheel(
            tmp_path / "pkg-1.0-py3-none-win_amd64.whl", with_plugin=False
        )
        with pytest.raises(RuntimeError, match="gdalplugins"):
            repair.relocate_vendored_dlls_into_gdalplugins(wheel, tmp_path / "out")


class TestCheckCoreOnlyLoad:
    """verify.py assertion 6: the driver must load in a process importing pyramids but not pyramids_lazy."""

    def test_non_windows_is_not_applicable(self, monkeypatch, capsys) -> None:
        """Off Windows the search-path mechanics do not apply, so it prints n/a and spawns nothing."""
        monkeypatch.setattr(verify.sys, "platform", "linux")
        monkeypatch.setattr(
            verify.subprocess,
            "run",
            lambda *a, **k: pytest.fail(
                "subprocess.run must not be called off Windows"
            ),
        )

        verify.check_core_only_load(Path("site/pyramids_lazy/gdalplugins"))

        assert "n/a" in capsys.readouterr().out, "non-Windows should report n/a"

    def test_windows_success_reports_ok_and_strips_lazy_libs_from_path(
        self, monkeypatch, capsys
    ) -> None:
        """On Windows a 0 exit reports OK, and the subprocess env drops the pyramids_lazy.libs PATH entry.

        Test scenario:
            The plugin dir is ``site/pyramids_lazy/gdalplugins``; its sibling ``site/pyramids_lazy.libs``
            must be absent from the subprocess ``PATH`` so the check reproduces the core-only load.
        """
        monkeypatch.setattr(verify.sys, "platform", "win32")
        plugins = Path("site/pyramids_lazy/gdalplugins")
        lazy_libs = str(plugins.parent.parent / "pyramids_lazy.libs")
        monkeypatch.setenv("PATH", lazy_libs + os.pathsep + r"C:\Windows\System32")
        captured: dict[str, object] = {}

        def fake_run(cmd, env=None, capture_output=None, text=None):
            captured["env"] = env
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        monkeypatch.setattr(verify.subprocess, "run", fake_run)

        verify.check_core_only_load(plugins)

        out_path = captured["env"]["PATH"].split(os.pathsep)
        assert all(
            os.path.normcase(p.rstrip("\\/")) != os.path.normcase(lazy_libs)
            for p in out_path
        ), f"pyramids_lazy.libs was not stripped from PATH: {out_path}"
        assert "OK" in capsys.readouterr().out, "a zero exit should report OK"

    def test_windows_failure_raises_134(self, monkeypatch) -> None:
        """On Windows a non-zero exit is the #134 regression and raises SystemExit naming it."""
        monkeypatch.setattr(verify.sys, "platform", "win32")
        monkeypatch.setattr(
            verify.subprocess,
            "run",
            lambda *a, **k: SimpleNamespace(
                returncode=1, stdout="", stderr="126: module not found"
            ),
        )

        with pytest.raises(SystemExit) as exc:
            verify.check_core_only_load(Path("site/pyramids_lazy/gdalplugins"))
        assert "#134" in str(exc.value), (
            f"the diagnosis must cite #134, got: {exc.value}"
        )

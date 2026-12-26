"""Repair the Windows plugin wheel: vendor, *mangle*, and place the Arrow DLLs beside the plugin.

cibuildwheel calls this as the Windows ``repair-wheel-command``. It runs in two stages:

1. ``delvewheel repair --analyze-existing`` analyses ``ogr_Parquet.dll`` (a plain ``.dll``, not a Python
   extension module, which plain ``delvewheel repair`` would skip), vendors its Arrow dependencies with
   **hashed** names into ``pyramids_lazy.libs/``, and rewrites the plugin's import table to the hashed
   names so they can no longer collide with a separately-installed pyarrow's identically-named DLLs
   (serapeum-org/pyramids-lazy#125). ``build-windows.ps1`` stages those Arrow DLLs into
   ``build/arrow-vendor`` (NOT the package, where delvewheel would leave in-wheel DLLs untouched) and
   records core's vendored ``gdal-<hash>.dll`` name; the plugin only *delay-loads* and host-resolves that
   GDAL (#99), so it is excluded by its exact name.

2. :func:`relocate_vendored_dlls_into_gdalplugins` then **moves** the mangled DLLs from
   ``pyramids_lazy.libs/`` into ``pyramids_lazy/gdalplugins/``, beside ``ogr_Parquet.dll``, and drops the
   now-empty ``.libs``. This is what fixes serapeum-org/pyramids-lazy#134: core loads the plugin with a
   plain ``LoadLibrary`` **without importing** ``pyramids_lazy``, so ``win_dll.py``'s ``%PATH%`` setup
   never runs and nothing points at ``pyramids_lazy.libs`` — the plugin then fails with ``WinError 126``
   on ``import pyramids`` alone. With the mangled DLLs sitting beside the plugin, Windows resolves the
   plugin's imports from the loaded module's own directory, with no dependence on ``%PATH%`` or on which
   package was imported, and #125 stays fixed because the names are still hashed. delvewheel for this
   wheel injects no ``__init__`` loader patch (only the inert ``.load-order`` file), so moving the DLLs is
   safe; ``win_dll.plugin_dll_search_dirs`` guards ``pyramids_lazy.libs`` with ``is_dir()`` and simply
   skips it once it is gone.

Usage (as cibuildwheel substitutes the placeholders):
    python ci/parquet-plugin/repair-windows.py <wheel> <dest_dir>
"""

from __future__ import annotations

import base64
import hashlib
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
#: Repo root is two levels up from ci/parquet-plugin/.
_REPO_ROOT = _SCRIPT_DIR.parent.parent
#: Where build-windows.ps1 stages the freshly built Arrow DLLs for delvewheel to vendor (gitignored).
_ARROW_VENDOR = _REPO_ROOT / "build" / "arrow-vendor"
#: build-windows.ps1 writes core's hashed GDAL DLL name here so we can exclude it by exact name.
_CORE_GDAL_NAME_FILE = _ARROW_VENDOR / "core-gdal-dll-name.txt"


def excludes() -> list[str]:
    """Return the DLL names delvewheel must not vendor.

    Core's GDAL core DLL (``gdal-<hash>.dll``) is delay-loaded and host-resolved by the preload hook
    (#99); it comes from the installed pyramids-core, never from this wheel, so it is excluded by the
    exact hashed name ``build-windows.ps1`` recorded. ``libgdal`` is kept as a defensive alias in case
    a future core build uses the ``lib``-prefixed name.

    Returns:
        The DLL names to pass to ``delvewheel --exclude`` (the recorded core GDAL name first when
        present, then the ``libgdal`` alias).
    """
    names: list[str] = []
    if _CORE_GDAL_NAME_FILE.is_file():
        recorded = _CORE_GDAL_NAME_FILE.read_text(encoding="utf-8").strip()
        if recorded:
            names.append(recorded)
    names.append("libgdal")
    return names


def build_command(wheel: str, dest_dir: str) -> list[str]:
    """Return the ``delvewheel repair`` argv that vendors + mangles the Arrow runtime.

    Args:
        wheel: Path to the freshly built wheel cibuildwheel passes as ``{wheel}``.
        dest_dir: Directory delvewheel writes the repaired wheel to (a temp dir; the mangled DLLs are
            relocated out of it by :func:`relocate_vendored_dlls_into_gdalplugins` before the final
            wheel reaches cibuildwheel's ``{dest_dir}``).

    Returns:
        The full argv, invoking delvewheel through the current interpreter so it resolves from the
        ``before-build`` install rather than relying on a console script on ``%PATH%``.
    """
    return [
        sys.executable,
        "-m",
        "delvewheel",
        "repair",
        # Analyse ogr_Parquet.dll even though it is not a Python extension module, so its Arrow
        # dependencies get vendored + name-mangled rather than left to collide with pyarrow's.
        "--analyze-existing",
        "--add-path",
        str(_ARROW_VENDOR),
        "--exclude",
        # delvewheel delimits --exclude by os.pathsep (';' on Windows).
        ";".join(excludes()),
        "-w",
        dest_dir,
        wheel,
    ]


def _record_line(arcname: str, data: bytes) -> str:
    """Return the ``RECORD`` line for one wheel entry: ``path,sha256=<b64url-nopad>,<size>``."""
    digest = (
        base64.urlsafe_b64encode(hashlib.sha256(data).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return f"{arcname},sha256={digest},{len(data)}"


def relocate_vendored_dlls_into_gdalplugins(wheel: Path, dest_dir: Path) -> Path:
    """Move delvewheel's mangled ``*.libs`` DLLs beside the plugin, and write the wheel to ``dest_dir``.

    delvewheel vendors the Arrow runtime into ``<distribution>.libs`` (a directory reached at runtime
    only through ``win_dll.py``'s ``%PATH%`` setup, which runs solely on ``import pyramids_lazy``). Core
    loads the plugin without that import (#134), so every ``*.libs`` DLL is rewritten to sit in
    ``pyramids_lazy/gdalplugins`` beside ``ogr_Parquet.dll``, where the Windows loader resolves the
    plugin's imports from its own directory with no dependence on ``%PATH%``. The ``.libs`` directory
    (including its inert ``.load-order`` file) is dropped, and ``RECORD`` is regenerated from the entries
    actually written — done with ``zipfile`` directly rather than ``python -m wheel`` so the step needs
    no extra tooling.

    Args:
        wheel: The repaired wheel delvewheel produced (its ``*.libs`` holds the mangled DLLs).
        dest_dir: cibuildwheel's ``{dest_dir}`` — where the final, relocated wheel is written under the
            same file name as ``wheel``.

    Returns:
        The path of the wheel written into ``dest_dir``.

    Raises:
        RuntimeError: If the wheel carries ``*.libs`` DLLs but no ``pyramids_lazy/gdalplugins`` directory
            to move them into, or no ``RECORD``.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_path = dest_dir / wheel.name
    with zipfile.ZipFile(wheel) as src:
        names = src.namelist()
        plugin_entry = next(
            (
                n
                for n in names
                if n.endswith("pyramids_lazy/gdalplugins/ogr_Parquet.dll")
            ),
            None,
        )
        record_entry = next((n for n in names if n.endswith(".dist-info/RECORD")), None)
        if record_entry is None:
            raise RuntimeError("wheel has no .dist-info/RECORD")
        libs_dll = [
            n
            for n in names
            if n.split("/", 1)[0].endswith(".libs") and n.endswith(".dll")
        ]
        if libs_dll and plugin_entry is None:
            raise RuntimeError(
                "wheel has .libs DLLs but no pyramids_lazy/gdalplugins to relocate into"
            )
        plugin_prefix = (
            plugin_entry[: plugin_entry.rfind("/") + 1] if plugin_entry else ""
        )

        emitted: list[tuple[str, bytes]] = []
        for name in names:
            top = name.split("/", 1)[0]
            if top.endswith(".libs"):
                # Rewrite each mangled DLL to sit beside the plugin; drop everything else in .libs
                # (the .load-order file is inert once the DLLs are no longer read from here).
                if name.endswith(".dll"):
                    emitted.append(
                        (plugin_prefix + name.rsplit("/", 1)[-1], src.read(name))
                    )
                continue
            if name == record_entry:
                continue  # regenerated below from what is actually emitted
            emitted.append((name, src.read(name)))

        record_body = "".join(f"{_record_line(a, d)}\n" for a, d in emitted)
        record_body += f"{record_entry},,\n"
        emitted.append((record_entry, record_body.encode("utf-8")))

    # Stage inside dest_dir (not the system temp) so the final replace() is same-volume: os.replace
    # has no cross-drive fallback on Windows, and a GitHub runner's %TEMP% can sit on a different
    # drive from dest_dir, which would fail the repair with WinError 18.
    with tempfile.TemporaryDirectory(dir=dest_dir) as tmp:
        staged = Path(tmp) / wheel.name
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as out:
            for arcname, data in emitted:
                out.writestr(arcname, data)
        staged.replace(out_path)
    return out_path


def main(argv: list[str]) -> int:
    """Repair the wheel (delvewheel) then relocate the mangled DLLs beside the plugin.

    Args:
        argv: Process argv; ``argv[1]`` is the wheel and ``argv[2]`` the destination directory.

    Returns:
        ``0`` on success (delvewheel's non-zero exit is propagated before relocation runs).

    Raises:
        SystemExit: With a usage message when the two positional arguments are not both given.
    """
    if len(argv) != 3:
        raise SystemExit(f"usage: {Path(argv[0]).name} <wheel> <dest_dir>")
    wheel, dest_dir = argv[1], argv[2]
    with tempfile.TemporaryDirectory() as repaired_dir:
        command = build_command(wheel, repaired_dir)
        print("repair-windows:", " ".join(command))
        code = subprocess.call(command)
        if code != 0:
            return code
        repaired = next(Path(repaired_dir).glob("*.whl"))
        final = relocate_vendored_dlls_into_gdalplugins(repaired, Path(dest_dir))
        print("repair-windows: relocated vendored DLLs into gdalplugins ->", final.name)
    return 0


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(main(sys.argv))

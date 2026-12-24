"""Repair the Windows plugin wheel: vendor and *mangle* the bundled Arrow DLLs.

cibuildwheel calls this as the Windows ``repair-wheel-command``. Unlike the Linux/macOS legs, the Arrow
runtime cannot simply sit beside ``ogr_Parquet.dll`` in ``gdalplugins/``: Windows resolves an implicit
DLL import by leaf name against whatever module of that name is already resident, so the driver's
``arrow_dataset.dll`` / ``parquet.dll`` would shadow a separately-installed pyarrow's identically-named
DLLs and break ``import pyarrow.dataset`` (serapeum-org/pyramids-lazy#125).

``delvewheel repair --analyze-existing`` analyses ``ogr_Parquet.dll`` (a plain ``.dll``, not a Python
extension module, which plain ``delvewheel repair`` would skip), vendors its Arrow dependencies into
``pyramids_lazy.libs/`` with **hashed** names, and rewrites the import tables so the names can no longer
collide with pyarrow's. ``build-windows.ps1`` stages those Arrow DLLs into ``build/arrow-vendor`` (NOT
the package, where delvewheel would leave in-wheel DLLs untouched) and records core's vendored
``gdal-<hash>.dll`` name. The plugin only *delay-loads* and host-resolves that GDAL (#99), so it is
excluded by its exact name — delvewheel's delay-load handling is limited, and we never want it to try to
vendor core's GDAL regardless of whether it follows the delay-import directory.

``pyramids_lazy._bootstrap.win_dll`` prepends ``pyramids_lazy.libs`` to ``%PATH%`` at import, so GDAL's
plain ``LoadLibrary`` of the plugin finds the mangled Arrow DLLs at load time (``add_dll_directory``
alone is not consulted by that load — the same lesson as #61).

Usage (as cibuildwheel substitutes the placeholders):
    python ci/parquet-plugin/repair-windows.py <wheel> <dest_dir>
"""

from __future__ import annotations

import subprocess
import sys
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
        dest_dir: The ``{dest_dir}`` cibuildwheel wants the repaired wheel written to.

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


def main(argv: list[str]) -> int:
    """Run the repair and propagate delvewheel's exit code.

    Args:
        argv: Process argv; ``argv[1]`` is the wheel and ``argv[2]`` the destination directory.

    Returns:
        delvewheel's exit code (``0`` on success).

    Raises:
        SystemExit: With a usage message when the two positional arguments are not both given.
    """
    if len(argv) != 3:
        raise SystemExit(f"usage: {Path(argv[0]).name} <wheel> <dest_dir>")
    command = build_command(argv[1], argv[2])
    print("repair-windows:", " ".join(command))
    return subprocess.call(command)


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(main(sys.argv))

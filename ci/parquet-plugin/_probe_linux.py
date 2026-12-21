"""TEMPORARY diagnostic (serapeum-org/pyramids-lazy#100) -- do not ship.

Pins the exact reason the Linux pip-wheel plugin fails to load after core's
``promote_gdal_symbols()`` reports success. Never imports ``pyramids_lazy`` (its ``__init__``
auto-runs ``gdal_register`` and crashes); it locates the plugin via ``find_spec`` without
executing the package, then reproduces the promote + direct ``dlopen`` by hand and ALWAYS
exits 0 so it cannot block the leg it runs in.
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import sys
from pathlib import Path

MANGLED_SETMETADATA = "_ZN14GDALPamDataset11SetMetadataEPKPKcS1_"


def libgdals_in_maps() -> list[str]:
    """Return the distinct libgdal* paths currently mapped into this process."""
    seen: list[str] = []
    try:
        with open("/proc/self/maps", encoding="utf-8") as handle:
            for line in handle:
                path = line.rstrip("\n").partition(" /")[2]
                if not path:
                    continue
                full = "/" + path
                if full.rsplit("/", 1)[-1].startswith("libgdal") and full not in seen:
                    seen.append(full)
    except OSError as exc:  # pragma: no cover - diagnostic only
        print(f"PROBE maps-read-error: {exc}")
    return seen


def main() -> int:
    """Print the discriminating evidence for #100 and return 0 regardless."""
    print(f"PROBE py {sys.version.split()[0]} platform={sys.platform}")
    print(f"PROBE maps-libgdal pre-import: {libgdals_in_maps()}")

    import pyramids  # noqa: PLC0415 - loads core's vendored libgdal (RTLD_LOCAL dependency)

    print(f"PROBE pyramids {getattr(pyramids, '__version__', '?')}")
    print(f"PROBE maps-libgdal post-import-pyramids: {libgdals_in_maps()}")

    from pyramids.base import _bootstrap  # noqa: PLC0415

    print(f"PROBE host_managed: {_bootstrap.gdal_env_is_host_managed()}")
    print(f"PROBE resident_libgdal_path: {_bootstrap._resident_libgdal_path()}")

    main_handle = ctypes.CDLL(None)
    print(
        "PROBE CDLL(None) pre-promote "
        f"GDALAllRegister={hasattr(main_handle, 'GDALAllRegister')} "
        f"SetMetadata={hasattr(main_handle, MANGLED_SETMETADATA)}"
    )

    promoted = _bootstrap.promote_gdal_symbols()
    print(f"PROBE promote_gdal_symbols() returned: {promoted}")

    main_handle2 = ctypes.CDLL(None)
    print(
        "PROBE CDLL(None) post-promote "
        f"GDALAllRegister={hasattr(main_handle2, 'GDALAllRegister')} "
        f"SetMetadata={hasattr(main_handle2, MANGLED_SETMETADATA)}"
    )
    print(f"PROBE maps-libgdal post-promote: {libgdals_in_maps()}")

    # Locate the plugin WITHOUT importing pyramids_lazy (its __init__ auto-crashes).
    spec = importlib.util.find_spec("pyramids_lazy")
    if spec is None or not spec.submodule_search_locations:
        print("PROBE plugin: pyramids_lazy spec not found")
        return 0
    pkg_dir = Path(next(iter(spec.submodule_search_locations)))
    plugin = pkg_dir / "gdalplugins" / "ogr_Parquet.so"
    print(f"PROBE plugin path: {plugin} exists={plugin.is_file()}")

    for mode_name, mode in (
        ("RTLD_NOW|RTLD_GLOBAL", os.RTLD_NOW | os.RTLD_GLOBAL),
        ("RTLD_NOW|RTLD_LOCAL", os.RTLD_NOW | os.RTLD_LOCAL),
    ):
        try:
            ctypes.CDLL(str(plugin), mode=mode)
        except OSError as exc:
            print(f"PROBE direct-dlopen[{mode_name}] FAILED: {exc}")
        else:
            print(f"PROBE direct-dlopen[{mode_name}] OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

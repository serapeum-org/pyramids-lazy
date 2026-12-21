"""TEMPORARY diagnostic (serapeum-org/pyramids-lazy#100) -- do not ship.

Round 3: rounds 1-2 proved promote works and the gdal_register logic succeeds in isolation, yet the
real ``import pyramids_lazy`` still crashes. Hypothesis: core's import-time AllRegister dlopens the
companion plugin BEFORE promotion, leaving a poisoned (symbol-unresolved) handle cached in the loader
that the post-promote re-AllRegister reuses. This traces whether ``ogr_Parquet.so`` is already mapped
right after ``import pyramids`` under each import trigger. Always exits 0.
"""

from __future__ import annotations

import subprocess
import sys

# D -- the real trigger: import pyramids_lazy (via its facade path) and trace the plugin's presence in
# /proc/self/maps and the driver path at each stage. Catches the crash so we see the full trace.
SCENARIO_D = r"""
import os
def mapped(name):
    try:
        return any(name in l for l in open('/proc/self/maps'))
    except OSError:
        return None
print("D-0 plugin mapped:", mapped('ogr_Parquet.so'))
import pyramids
print("D-1 after import pyramids: plugin mapped:", mapped('ogr_Parquet.so'),
      "| env GDAL_DRIVER_PATH:", os.environ.get('GDAL_DRIVER_PATH'))
from osgeo import gdal
print("D-1b gdal config GDAL_DRIVER_PATH:", gdal.GetConfigOption('GDAL_DRIVER_PATH',''))
try:
    import pyramids_lazy
    print("D-3 import pyramids_lazy OK")
except Exception as exc:
    print("D-3 import pyramids_lazy RAISED:", type(exc).__name__, str(exc).splitlines()[0])
print("D-4 plugin mapped:", mapped('ogr_Parquet.so'))
"""

# E -- the bare trigger that round-2 scenario A proved succeeds: import pyramids only, trace the same.
SCENARIO_E = r"""
import os, importlib.util
from pathlib import Path
def mapped(name):
    try:
        return any(name in l for l in open('/proc/self/maps'))
    except OSError:
        return None
print("E-0 plugin mapped:", mapped('ogr_Parquet.so'))
import pyramids
print("E-1 after import pyramids: plugin mapped:", mapped('ogr_Parquet.so'),
      "| env GDAL_DRIVER_PATH:", os.environ.get('GDAL_DRIVER_PATH'))
from osgeo import gdal
print("E-1b gdal config GDAL_DRIVER_PATH:", gdal.GetConfigOption('GDAL_DRIVER_PATH',''))
from pyramids.base import _bootstrap
print("E-2 promote:", _bootstrap.promote_gdal_symbols())
spec = importlib.util.find_spec('pyramids_lazy')
target = str(Path(next(iter(spec.submodule_search_locations))) / 'gdalplugins')
cur = gdal.GetConfigOption('GDAL_DRIVER_PATH','') or os.environ.get('GDAL_DRIVER_PATH','')
composed = os.pathsep.join([target] + [p for p in cur.split(os.pathsep) if p and p != target])
os.environ['GDAL_DRIVER_PATH'] = composed; gdal.SetConfigOption('GDAL_DRIVER_PATH', composed)
gdal.UseExceptions()
try:
    gdal.AllRegister()
    print("E-3 AllRegister OK; Parquet:", gdal.GetDriverByName('Parquet') is not None)
except Exception as exc:
    print("E-3 AllRegister RAISED:", type(exc).__name__, str(exc).splitlines()[0])
"""

# F -- candidate IN-REPO FIX: real import, but if poisoned, force a fresh load by promoting then
# dlclose-ing any cached handle is not exposed; instead test dlopen with RTLD_NOLOAD to see if the
# plugin is already resident (cached) after the contained first failure, within the real flow.
SCENARIO_F = r"""
import os, ctypes, importlib.util
from pathlib import Path
import pyramids
from osgeo import gdal
from pyramids.base import _bootstrap
spec = importlib.util.find_spec('pyramids_lazy')
plugin = str(Path(next(iter(spec.submodule_search_locations))) / 'gdalplugins' / 'ogr_Parquet.so')
# Is the plugin already cached by the loader BEFORE we promote? RTLD_NOLOAD returns a handle only if so.
try:
    ctypes.CDLL(plugin, mode=os.RTLD_NOLOAD | os.RTLD_NOW)
    print("F-1 plugin already loader-cached after import pyramids: True")
except OSError:
    print("F-1 plugin already loader-cached after import pyramids: False")
print("F-2 promote:", _bootstrap.promote_gdal_symbols())
"""


def run(tag: str, code: str) -> None:
    """Run one scenario in a fresh interpreter and echo its PROBE-relevant lines."""
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    for line in (proc.stdout + proc.stderr).splitlines():
        if line[:2] in ("D-", "E-", "F-") or "Error" in line:
            print(f"[{tag}] {line}")
    print(f"[{tag}] exit={proc.returncode}")


def main() -> int:
    """Run scenarios D/E/F, each isolated, and return 0 regardless."""
    print(f"PROBE3 py {sys.version.split()[0]} platform={sys.platform}")
    run("D", SCENARIO_D)
    run("E", SCENARIO_E)
    run("F", SCENARIO_F)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""TEMPORARY diagnostic (serapeum-org/pyramids-lazy#100) -- do not ship.

Round 2: the first probe proved promote_gdal_symbols() publishes libgdal to the global scope and a
direct ctypes.CDLL(plugin) then loads fine -- yet gdal.AllRegister() on the same plugin fails with
``undefined symbol``. This isolates that discrepancy and tests a candidate fix (pre-dlopen the plugin
ourselves before AllRegister), each scenario in its OWN subprocess so loader state never leaks.
Always exits 0 so it cannot block the leg it runs in.
"""

from __future__ import annotations

import subprocess
import sys

PREAMBLE = r"""
import ctypes, os, importlib.util
from pathlib import Path
import pyramids
from pyramids.base import _bootstrap
assert _bootstrap.promote_gdal_symbols() is True, "promote must report True on this leg"
spec = importlib.util.find_spec("pyramids_lazy")
plugin = str(Path(next(iter(spec.submodule_search_locations))) / "gdalplugins" / "ogr_Parquet.so")
from osgeo import gdal
gdal.UseExceptions()
target = plugin.rsplit("/", 1)[0]
cur = gdal.GetConfigOption("GDAL_DRIVER_PATH", "") or os.environ.get("GDAL_DRIVER_PATH", "")
composed = os.pathsep.join([target] + [p for p in cur.split(os.pathsep) if p and p != target])
os.environ["GDAL_DRIVER_PATH"] = composed
gdal.SetConfigOption("GDAL_DRIVER_PATH", composed)
"""

# Scenario A -- reproduce the real failure: promote, re-add path, AllRegister (no pre-dlopen).
SCENARIO_A = PREAMBLE + r"""
try:
    gdal.AllRegister()
except Exception as exc:
    print("PROBE-A AllRegister RAISED:", type(exc).__name__, str(exc).splitlines()[0])
else:
    drv = gdal.GetDriverByName("Parquet")
    print("PROBE-A AllRegister OK; Parquet driver:", drv is not None)
"""

# Scenario B -- candidate fix: pre-dlopen the plugin ourselves (RTLD_GLOBAL) THEN AllRegister.
SCENARIO_B = PREAMBLE + r"""
try:
    ctypes.CDLL(plugin, mode=os.RTLD_NOW | os.RTLD_GLOBAL)
    print("PROBE-B pre-dlopen OK")
except OSError as exc:
    print("PROBE-B pre-dlopen FAILED:", exc)
try:
    gdal.AllRegister()
except Exception as exc:
    print("PROBE-B AllRegister RAISED:", type(exc).__name__, str(exc).splitlines()[0])
else:
    drv = gdal.GetDriverByName("Parquet")
    print("PROBE-B AllRegister OK; Parquet driver:", drv is not None)
"""

# Scenario C -- does GDAL dlopen plugins RTLD_LOCAL? Pre-dlopen RTLD_LOCAL then AllRegister, to tell
# whether the fix needs GLOBAL specifically (i.e. whether it is a scope-visibility effect).
SCENARIO_C = PREAMBLE + r"""
try:
    ctypes.CDLL(plugin, mode=os.RTLD_NOW | os.RTLD_LOCAL)
    print("PROBE-C pre-dlopen(LOCAL) OK")
except OSError as exc:
    print("PROBE-C pre-dlopen(LOCAL) FAILED:", exc)
try:
    gdal.AllRegister()
except Exception as exc:
    print("PROBE-C AllRegister RAISED:", type(exc).__name__, str(exc).splitlines()[0])
else:
    drv = gdal.GetDriverByName("Parquet")
    print("PROBE-C AllRegister OK; Parquet driver:", drv is not None)
"""


def run(tag: str, code: str) -> None:
    """Run one scenario in a fresh interpreter and echo its PROBE lines (never raising)."""
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    for line in (proc.stdout + proc.stderr).splitlines():
        if line.startswith("PROBE") or "Error" in line or "error" in line:
            print(f"[{tag}] {line}")
    print(f"[{tag}] exit={proc.returncode}")


def main() -> int:
    """Run scenarios A/B/C, each isolated, and return 0 regardless."""
    print(f"PROBE2 py {sys.version.split()[0]} platform={sys.platform}")
    run("A", SCENARIO_A)
    run("B", SCENARIO_B)
    run("C", SCENARIO_C)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""TEMPORARY diagnostic (serapeum-org/pyramids-lazy#100) -- do not ship.

Round 4: the gdal_register logic succeeds standalone (round-2 scenario A/E) but the real
``import pyramids_lazy`` fails. __init__ imports win_dll -> _seam (imports pyramids.lazy_support,
which per the module comment triggers a GDAL AllRegister/plugin auto-scan) -> gdal_register. This
isolates whether the _seam-triggered pre-promote AllRegister is what poisons gdal_register's
post-promote AllRegister, and whether a prior failed AllRegister alone reproduces it. Always exits 0.
"""

from __future__ import annotations

import subprocess
import sys

# G -- gdal_register's EXACT logic, standalone, WITHOUT importing _seam. If this succeeds, the poison
# comes from _seam / importing pyramids.lazy_support, not from gdal_register's own code.
SCENARIO_G = r"""
import os
import pyramids
from pyramids_lazy._bootstrap.win_dll import bundled_plugin_dir
plugin_dir = bundled_plugin_dir()
from pyramids.lazy_support import promote_gdal_symbols
ok = promote_gdal_symbols()
from osgeo import gdal
gdal.UseExceptions()
target = str(plugin_dir)
existing = gdal.GetConfigOption("GDAL_DRIVER_PATH", "") or os.environ.get("GDAL_DRIVER_PATH", "")
composed = os.pathsep.join([target] + [p for p in existing.split(os.pathsep) if p and p != target])
os.environ["GDAL_DRIVER_PATH"] = composed
gdal.SetConfigOption("GDAL_DRIVER_PATH", composed)
try:
    gdal.AllRegister()
    print("G promote=%s AllRegister OK; Parquet=%s" % (ok, gdal.GetDriverByName("Parquet") is not None))
except Exception as exc:
    print("G promote=%s AllRegister RAISED: %s" % (ok, str(exc).splitlines()[0]))
"""

# N -- step through __init__'s real import order, tracing path + plugin mapping after each step.
SCENARIO_N = r"""
import os
def mapped(n):
    try:
        return any(n in l for l in open('/proc/self/maps'))
    except OSError:
        return None
def path():
    return os.environ.get('GDAL_DRIVER_PATH')
import pyramids
print("N-1 import pyramids: path=%r mapped=%s" % (path(), mapped('ogr_Parquet.so')))
import pyramids_lazy._bootstrap.win_dll
print("N-2 win_dll: path=%r mapped=%s" % (path(), mapped('ogr_Parquet.so')))
import pyramids_lazy._bootstrap.seam
print("N-3 seam: path=%r mapped=%s" % (path(), mapped('ogr_Parquet.so')))
from pyramids.lazy_support import promote_gdal_symbols
ok = promote_gdal_symbols()
from osgeo import gdal
gdal.UseExceptions()
from pyramids_lazy._bootstrap.win_dll import bundled_plugin_dir
target = str(bundled_plugin_dir())
cur = gdal.GetConfigOption('GDAL_DRIVER_PATH','') or os.environ.get('GDAL_DRIVER_PATH','')
composed = os.pathsep.join([target] + [p for p in cur.split(os.pathsep) if p and p != target])
os.environ['GDAL_DRIVER_PATH'] = composed
gdal.SetConfigOption('GDAL_DRIVER_PATH', composed)
try:
    gdal.AllRegister()
    print("N-5 promote=%s AllRegister OK; Parquet=%s" % (ok, gdal.GetDriverByName('Parquet') is not None))
except Exception as exc:
    print("N-5 promote=%s AllRegister RAISED: %s" % (ok, str(exc).splitlines()[0]))
"""

# K -- does ONE failed pre-promote AllRegister poison a later promote+AllRegister? Force the first
# attempt by hand (path set, no promote), swallow it, then promote and retry.
SCENARIO_K = r"""
import os, importlib.util
from pathlib import Path
import pyramids
from osgeo import gdal
gdal.UseExceptions()
spec = importlib.util.find_spec('pyramids_lazy')
target = str(Path(next(iter(spec.submodule_search_locations))) / 'gdalplugins')
os.environ['GDAL_DRIVER_PATH'] = target
gdal.SetConfigOption('GDAL_DRIVER_PATH', target)
try:
    gdal.AllRegister()
    print("K-1 first AllRegister OK (unexpected); Parquet=%s" % (gdal.GetDriverByName('Parquet') is not None))
except Exception as exc:
    print("K-1 first AllRegister RAISED (pre-promote, expected): %s" % str(exc).splitlines()[0])
from pyramids.base import _bootstrap
ok = _bootstrap.promote_gdal_symbols()
try:
    gdal.AllRegister()
    print("K-2 promote=%s retry AllRegister OK; Parquet=%s" % (ok, gdal.GetDriverByName('Parquet') is not None))
except Exception as exc:
    print("K-2 promote=%s retry AllRegister RAISED: %s" % (ok, str(exc).splitlines()[0]))
"""


def run(tag: str, code: str) -> None:
    """Run one scenario in a fresh interpreter and echo its result lines."""
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    for line in (proc.stdout + proc.stderr).splitlines():
        if line[:2] in ("G ", "N-", "K-") or "Error" in line:
            print(f"[{tag}] {line}")
    print(f"[{tag}] exit={proc.returncode}")


def main() -> int:
    """Run scenarios G/N/K, each isolated, and return 0 regardless."""
    print(f"PROBE4 py {sys.version.split()[0]} platform={sys.platform}")
    run("G", SCENARIO_G)
    run("N", SCENARIO_N)
    run("K", SCENARIO_K)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

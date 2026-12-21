"""TEMPORARY diagnostic (serapeum-org/pyramids-lazy#100) -- do not ship.

Round 5 (final): round 4 proved importing ``pyramids.lazy_support`` is the poison -- gdal_register's
logic succeeds when promote is reached via ``pyramids.base._bootstrap`` but fails when the facade is
imported first (which _seam always does). P diagnoses the mechanism (second libgdal? wrong promote
target? direct dlopen broken?). Q tests the candidate in-repo fix (pre-dlopen the plugin after promote,
with the facade imported -- the real condition). Always exits 0.
"""

from __future__ import annotations

import subprocess
import sys

MANGLED = "_ZN14GDALPamDataset11SetMetadataEPKPKcS1_"

# P -- mechanism: import the facade (the poison), then inspect libgdal residency, the promote target,
# global-scope symbol visibility, and whether a plain direct dlopen of the plugin still works.
SCENARIO_P = r"""
import ctypes, importlib.util
from pathlib import Path
def libgdals():
    seen = []
    for line in open('/proc/self/maps'):
        p = line.rstrip().partition(' /')[2]
        if p:
            f = '/' + p
            if f.rsplit('/',1)[-1].startswith('libgdal') and f not in seen:
                seen.append(f)
    return seen
import pyramids
print("P-1 libgdal after import pyramids:", libgdals())
import pyramids.lazy_support
print("P-2 libgdal after import lazy_support:", libgdals())
from pyramids.base import _bootstrap
print("P-3 resident_libgdal_path:", _bootstrap._resident_libgdal_path())
ok = _bootstrap.promote_gdal_symbols()
print("P-4 promote:", ok)
m = ctypes.CDLL(None)
print("P-5 CDLL(None) GDALAllRegister=%s SetMetadata=%s" % (hasattr(m,'GDALAllRegister'), hasattr(m,'MANGLED_')))
spec = importlib.util.find_spec('pyramids_lazy')
plugin = str(Path(next(iter(spec.submodule_search_locations))) / 'gdalplugins' / 'ogr_Parquet.so')
import os as _os
try:
    ctypes.CDLL(plugin, mode=_os.RTLD_NOW | _os.RTLD_GLOBAL)
    print("P-6 direct dlopen(GLOBAL) OK")
except OSError as exc:
    print("P-6 direct dlopen(GLOBAL) FAILED:", exc)
""".replace("'MANGLED_'", repr(MANGLED))

# Q -- candidate in-repo fix: facade imported (real condition), promote, then PRE-DLOPEN the plugin
# ourselves (RTLD_GLOBAL) before re-AllRegister. If this registers Parquet, the fix lives in lazy.
SCENARIO_Q = r"""
import os, ctypes, importlib.util
from pathlib import Path
import pyramids, pyramids.lazy_support
from pyramids.base import _bootstrap
ok = _bootstrap.promote_gdal_symbols()
spec = importlib.util.find_spec('pyramids_lazy')
plugindir = Path(next(iter(spec.submodule_search_locations))) / 'gdalplugins'
plugin = str(plugindir / 'ogr_Parquet.so')
from osgeo import gdal
gdal.UseExceptions()
try:
    ctypes.CDLL(plugin, mode=os.RTLD_NOW | os.RTLD_GLOBAL)
    print("Q-1 pre-dlopen(GLOBAL) OK")
except OSError as exc:
    print("Q-1 pre-dlopen(GLOBAL) FAILED:", exc)
target = str(plugindir)
cur = gdal.GetConfigOption('GDAL_DRIVER_PATH','') or os.environ.get('GDAL_DRIVER_PATH','')
composed = os.pathsep.join([target] + [p for p in cur.split(os.pathsep) if p and p != target])
os.environ['GDAL_DRIVER_PATH'] = composed
gdal.SetConfigOption('GDAL_DRIVER_PATH', composed)
try:
    gdal.AllRegister()
    print("Q-2 promote=%s AllRegister OK; Parquet=%s" % (ok, gdal.GetDriverByName('Parquet') is not None))
except Exception as exc:
    print("Q-2 promote=%s AllRegister RAISED: %s" % (ok, str(exc).splitlines()[0]))
"""


def run(tag: str, code: str) -> None:
    """Run one scenario in a fresh interpreter and echo its result lines."""
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    for line in (proc.stdout + proc.stderr).splitlines():
        if line[:2] in ("P-", "Q-") or "Error" in line:
            print(f"[{tag}] {line}")
    print(f"[{tag}] exit={proc.returncode}")


def main() -> int:
    """Run scenarios P and Q, each isolated, and return 0 regardless."""
    print(f"PROBE5 py {sys.version.split()[0]} platform={sys.platform}")
    run("P", SCENARIO_P)
    run("Q", SCENARIO_Q)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

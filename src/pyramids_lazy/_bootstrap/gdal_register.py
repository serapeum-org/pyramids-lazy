"""Linux: publish the resident libgdal's symbols, then re-register the bundled OGR-Parquet plugin.

On Linux the native wheel's `gdalplugins/ogr_Parquet.so` carries **no** libgdal `DT_NEEDED` of
its own (serapeum-org/pyramids-lazy#100): it is `dlopen`-ed by libgdal into a process where libgdal
is already resident and resolves `_ZTI8OGRLayer` and friends from the host. ELF has no
flat-namespace lookup and CPython loads `osgeo._gdal` with `RTLD_LOCAL`, so those symbols are not
visible to the plugin's load until the resident libgdal is published to the process-global scope.

Core ships `pyramids.lazy_support.promote_gdal_symbols()` for exactly this
(serapeum-org/pyramids-core#1831, shipped in 0.90.0). From 0.91.0 it publishes the libgdal core itself
is bound to; 0.90.0 could pick the older copy `pyogrio` vendors, which lacks symbols the plugin
needs (serapeum-org/pyramids-core#1873). It deliberately does **not** run at
`import pyramids` -- promoting during core's own import re-binds `pyproj` / `shapely` /
`pyogrio`'s vendored libgdal copies and broke cross-CRS transforms (`nan`) -- so pyramids-lazy is
the designated caller and invokes it here, at **its own** import.

Timing and reach. Core never imports `pyramids_lazy` during its own import (the one-directional
coupling `_seam` documents), so this runs when pyramids-lazy is imported -- i.e. when core resolves
the lazy compute backend, the point at which the plugin is actually needed -- not on a bare
`import pyramids`. At that bare import, core's `AllRegister` auto-scan `dlopen`s the still-
unpromoted plugin, fails with `undefined symbol`, and core's #1810 containment drops the companion
directory from `GDAL_DRIVER_PATH` so the import survives with the driver merely unavailable. This
module therefore both re-adds the plugin directory and re-runs `AllRegister` after promoting, so
the now-resolvable driver registers.

`promote_gdal_symbols()` returns `False` off Linux and when the GDAL environment is host-managed;
in both cases this is a no-op, because macOS (#97) and Windows (#99) host-resolve plugin-side and
need no promotion.

Load order: `rasterio`, `fiona` and `h5py` first. The promotion publishes libgdal and every library it
depends on, `libproj`, `libgeos` and `libhdf5` included, and from then on a library loaded into the
process resolves its symbols against those copies before its own. A PyPI wheel that bundles the same
libraries, and is loaded after the promotion, therefore runs on core's:

- `rasterio` bundles a GDAL stack (serapeum-org/pyramids-lazy#150). The static objects of its `libproj`
  are set up by core's code on core's storage, both copies destroy them at exit, and the interpreter
  ends in a corrupted heap (`corrupted size vs. prev_size` or a segmentation fault) although every
  result before that was correct.
- `fiona` bundles a GDAL stack too (#153) and does not survive its own import: `std::bad_alloc`.
- `h5py` bundles HDF5 (#154) and runs on core's version instead of the one it was built for. It warns
  that this may cause problems; no wrong result is known.

CPython loads an extension module with `RTLD_NOW`, so a library loaded before the promotion is bound
to its own copies for good and the promotion cannot re-bind it. This module therefore imports each of
them, when it is installed, and every compiled module in it, just before promoting. Importing the
package alone is not enough: `import rasterio` leaves `rasterio.shutil` and three others to be loaded on
first use, and `import fiona` leaves `fiona._transform`. Loaded after the promotion, `rasterio.shutil`
binds to core's GDAL while the rest of `rasterio` is on its own, and `rasterio.shutil.copy(dataset,
path)` crashes inside the call.

`pyproj`, `shapely` and `pyogrio` bundle native libraries too, but need no such step:
`import pyramids.lazy_support`, which always runs before the promotion, loads all of their compiled
modules. A bare `import pyramids` loads none.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import pkgutil
import sys
from importlib.machinery import ExtensionFileLoader

from pyramids_lazy._bootstrap.win_dll import bundled_plugin_dir

logger = logging.getLogger(__name__)


#: The packages to load before the promotion, because their PyPI wheels bundle libraries that it
#: publishes from core and they misbehave on core's copies (see the module docstring).
_LOAD_BEFORE_PROMOTION = ("rasterio", "fiona", "h5py")


def _load_with_compiled_modules(package: str) -> None:
    """Import `package` and its compiled modules, if installed, while core's libgdal is still private.

    Called just before the promotion so that all of the package binds to the libraries its own wheel
    bundles. The compiled modules are found in the package, not listed by name, so one that another
    release adds or drops needs no change here.

    A package that is absent or cannot be imported is not an error here: it leaves nothing to
    protect, and a broken install is the user's to see at their own import of it, not a reason for
    `import pyramids_lazy` to fail. Any exception is therefore logged at debug level and dropped --
    `Exception` and not only `ImportError`, because an extension built against another numpy ABI
    raises `ValueError` on import. A compiled module that fails does not stop the others.

    Args:
        package: Import name of the package, one of `_LOAD_BEFORE_PROMOTION`.
    """
    try:
        loaded = importlib.import_module(package)
    except Exception as exc:
        logger.debug("%s was not loaded before the libgdal promotion: %s", package, exc)
        return
    for module in pkgutil.iter_modules(loaded.__path__, f"{package}."):
        try:
            spec = importlib.util.find_spec(module.name)
            if spec is not None and isinstance(spec.loader, ExtensionFileLoader):
                importlib.import_module(module.name)
        except Exception as exc:
            logger.debug(
                "%s was not loaded before the libgdal promotion: %s", module.name, exc
            )


def promote_and_register() -> None:
    """Promote the resident libgdal, re-add the plugin directory, and re-register drivers.

    A no-op unless a bundled `gdalplugins/` directory is present (the native wheel) AND core's
    facade publishes `promote_gdal_symbols` (pyramids-core >= 0.90.0) AND the call reports it
    promoted -- i.e. Linux with a pyramids-managed GDAL. The plugin-directory check comes first and
    on purpose: with no bundled plugin (a source / sdist / editable install) it returns without
    promoting, so it never widens libgdal's symbol scope where nothing needs it. Off Linux, on a
    host-managed GDAL environment, or on an older core it also returns early, so macOS/Windows and
    source installs are unaffected.

    On Linux `rasterio`, `fiona` and `h5py` are imported with their compiled modules, when installed,
    right before the promotion, so that each keeps the libraries of its own wheel (#150, #153, #154).
    Nothing is imported on the other platforms or on a source install, where nothing is promoted.

    If GDAL cannot load the plugin, the driver path is put back and a warning is logged: only the
    Parquet driver is lost.
    """
    plugin_dir = bundled_plugin_dir()
    if not plugin_dir.is_dir():
        # A source / sdist / editable install stages no gdalplugins/ directory: there is no bundled
        # plugin to make resolvable. Return BEFORE promoting -- widening libgdal's symbol scope
        # process-globally is only safe to pay for when a plugin actually needs it, and doing it
        # here would re-bind a later-imported pyproj/shapely/pyogrio's own libgdal for no benefit
        # (the hazard promote_gdal_symbols' docstring describes). Only the native wheel reaches on.
        return
    try:
        from pyramids.lazy_support import promote_gdal_symbols
    except ImportError:
        # Core < 0.90.0 does not re-export the primitive on the facade. The published runtime floor
        # is >= 0.91.0, so this only guards an under-floor editable/PYTHONPATH install beside a
        # native wheel: leave the driver unavailable rather than crash a plain `import pyramids_lazy`.
        return
    if sys.platform.startswith("linux"):
        # Before the promotion, never after it. Only on Linux: the promotion does nothing anywhere
        # else, so loading the packages there would cost their import time and protect nothing.
        for package in _LOAD_BEFORE_PROMOTION:
            _load_with_compiled_modules(package)
    if not promote_gdal_symbols():
        return
    from osgeo import gdal

    # Core's #1810 containment drops a companion that failed its first dlopen from
    # GDAL_DRIVER_PATH -- on Linux that is exactly this plugin before its symbols were promoted.
    # Re-add our own directory (first, deduplicated), then AllRegister now that libgdal is global.
    # Only the config option is set, never `os.environ`: a child process inherits the environment
    # but not the promotion, and core loads an inherited directory during `import pyramids`, so the
    # child could not import pyramids at all.
    target = str(plugin_dir)
    existing = gdal.GetConfigOption("GDAL_DRIVER_PATH", "") or os.environ.get(
        "GDAL_DRIVER_PATH", ""
    )
    entries = [target] + [
        entry for entry in existing.split(os.pathsep) if entry and entry != target
    ]
    gdal.SetConfigOption("GDAL_DRIVER_PATH", os.pathsep.join(entries))
    try:
        gdal.AllRegister()
    except RuntimeError as exc:
        # The plugin is optional: losing its driver must not make the whole backend unimportable.
        gdal.SetConfigOption("GDAL_DRIVER_PATH", existing or None)
        logger.warning(
            "the bundled OGR Parquet driver is unavailable, GDAL could not load it from %s: %s",
            target,
            exc,
        )


promote_and_register()

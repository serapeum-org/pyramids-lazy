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
"""

from __future__ import annotations

import logging
import os

from pyramids_lazy._bootstrap.win_dll import bundled_plugin_dir

logger = logging.getLogger(__name__)


def promote_and_register() -> None:
    """Promote the resident libgdal, re-add the plugin directory, and re-register drivers.

    A no-op unless a bundled `gdalplugins/` directory is present (the native wheel) AND core's
    facade publishes `promote_gdal_symbols` (pyramids-core >= 0.90.0) AND the call reports it
    promoted -- i.e. Linux with a pyramids-managed GDAL. The plugin-directory check comes first and
    on purpose: with no bundled plugin (a source / sdist / editable install) it returns without
    promoting, so it never widens libgdal's symbol scope where nothing needs it. Off Linux, on a
    host-managed GDAL environment, or on an older core it also returns early, so macOS/Windows and
    source installs are unaffected.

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

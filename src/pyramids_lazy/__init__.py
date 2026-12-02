"""pyramids-lazy: the lazy / dask compute backend for pyramids.

This package implements the ``ComputeBackend`` contract published by ``pyramids-core`` and registers
it under the ``pyramids.compute_backend`` entry-point group. Installing ``pyramids-lazy`` alongside
``pyramids-core`` turns on every lazy/dask operation (raster, raster-cube and vector) without the
dask/zarr stack ever being pulled into a bare ``pyramids-core`` install.

Discovery works two ways, both resolving to the same singleton :data:`backend`:

* the ``pyramids.compute_backend`` entry point (``pyramids_lazy.backend:backend``), the path core
  prefers; and
* :func:`get_compute_backend`, the first-party fallback core calls by name when no entry point is
  registered (e.g. an editable checkout on ``PYTHONPATH`` with no installed metadata).

The lazy view classes are public here so core can forward its public names (and their ``isinstance``
checks) to them: today core forwards ``pyramids.netcdf.LazyNetCDF`` and
``pyramids.feature.LazyFeatureCollection``. :class:`LazyMeshDataset` is exposed on the same footing so
core *can* forward a ``pyramids.netcdf.ugrid.LazyMeshDataset`` name once its mesh half ships -- the
core-side ``MeshDataset.open_mfdataset(chunks=...)`` forwarder (serapeum-org/pyramids-core#1458) is not
released yet, so no shipped core forwards this one today. :class:`LazyNetCDF` and
:class:`LazyMeshDataset` import eagerly (they need only dask at call time); ``LazyFeatureCollection``
is resolved lazily via module ``__getattr__`` because its module hard-imports ``dask_geopandas`` (the
``[parquet]`` extra).
"""

import os
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _get_version
from pathlib import Path
from typing import Any

# Importing `_seam` runs the core-contract check, and a straight `import` sorts ahead of the
# `from` imports below — so the check happens before any submodule reaches
# `pyramids.lazy_support`, with no statement between the imports and nothing to silence.
import pyramids_lazy._seam as _seam
from pyramids_lazy._lazy_cube import LazyNetCDF
from pyramids_lazy._mesh_mfdataset import LazyMeshDataset
from pyramids_lazy.backend import LazyComputeBackend, backend

# On Windows the bundled GDAL plugin (gdalplugins/ogr_Parquet.dll) links self-vendored Arrow DLLs
# that sit beside it. Windows has no $ORIGIN/@loader_path, so GDAL cannot find those dependencies
# when it loads the plugin unless their directory is on the DLL search path — importing this
# package is what puts it there. PATH is the lever that works: GDAL loads the plugin with a plain
# LoadLibrary whose standard search consults %PATH%, but NOT the directories add_dll_directory
# registers (those need the LOAD_LIBRARY_SEARCH_USER_DIRS flag GDAL does not pass), so prepending
# to PATH is what actually resolves the Arrow DLLs; add_dll_directory is kept for ctypes-style
# loads. This mirrors what osgeo's own __init__ does for its DLLs. Only the native (platform)
# wheels ship gdalplugins/, so on a source install the directory is absent and this is a no-op;
# Linux and macOS bake the directory into the plugin via rpath and need nothing here.
if (
    sys.platform == "win32"
):  # pragma: no cover - the path matters only on the Windows wheel
    _plugin_dir = Path(__file__).parent / "gdalplugins"
    if _plugin_dir.is_dir():
        os.add_dll_directory(str(_plugin_dir))
        os.environ["PATH"] = str(_plugin_dir) + os.pathsep + os.environ.get("PATH", "")

#: The `pyramids.lazy_support` contract this build requires, re-exported for diagnostics.
REQUIRED_LAZY_SUPPORT_API_VERSION = _seam.REQUIRED_LAZY_SUPPORT_API_VERSION

__all__ = [
    "REQUIRED_LAZY_SUPPORT_API_VERSION",
    "LazyComputeBackend",
    "LazyFeatureCollection",
    "LazyMeshDataset",
    "LazyNetCDF",
    "backend",
    "get_compute_backend",
]


def _resolve_version() -> str:
    """Return the installed distribution version, or ``"0.0.0"`` on a source checkout without metadata.

    Reading the version from ``importlib.metadata`` makes `__version__` track the release tag /
    commitizen bump automatically, so it cannot drift from the published distribution.
    """
    try:
        return _get_version("pyramids-lazy")
    except PackageNotFoundError:
        # editable / source checkout with no installed distribution metadata
        return "0.0.0"


#: Installed distribution version, read from package metadata so it tracks the release tag /
#: commitizen bump automatically; ``"0.0.0"`` on a source checkout with no installed metadata.
__version__ = _resolve_version()


def get_compute_backend() -> LazyComputeBackend:
    """Return the singleton compute backend (core's first-party fallback entry point).

    ``pyramids.base._compute_backend.require_compute_backend`` calls this by name when no backend is
    registered on the ``pyramids.compute_backend`` entry-point group, so the plugin is usable from a
    bare checkout on ``PYTHONPATH`` as well as from an installed distribution.
    """
    return backend


def __getattr__(name: str) -> Any:
    """Resolve ``LazyFeatureCollection`` lazily (its module needs the ``[parquet]`` dask-geopandas)."""
    if name == "LazyFeatureCollection":
        from pyramids_lazy._lazy_collection import LazyFeatureCollection

        return LazyFeatureCollection
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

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

:func:`gateway_cluster` is also public here: a thin context manager that provisions a dask-gateway
cluster and makes its client the default scheduler for the (scheduler-agnostic) compute path. It
imports eagerly because its module defers the optional ``dask-gateway`` import (the ``[gateway]``
extra) to call time.
"""

# isort: off
# Import order is load-bearing here and pinned against isort's regrouping.
#
# `_bootstrap.win_dll` MUST be imported before `_bootstrap.seam`. On the native Windows wheel it
# configures the DLL search path for the bundled GDAL plugin (gdalplugins/ogr_Parquet.dll) as an
# import-time side effect; `_bootstrap.seam` then imports `pyramids.lazy_support`, which triggers
# GDAL's driver AllRegister / plugin auto-scan. If the search path is not set up first, GDAL's plain
# LoadLibrary of the plugin cannot resolve its self-vendored Arrow DLLs or core's vendored GDAL core
# DLL and prints `ERROR 1 ... ogr_Parquet.dll / 126` on every import (serapeum-org/pyramids-lazy#61).
# Off the Windows wheel (source install, Linux, macOS) importing `_bootstrap.win_dll` is a no-op. The stdlib
# `importlib.metadata` and `typing` imports sort first only because they have no side effects and
# no bearing on the DLL bootstrap.
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _get_version
from typing import Any

import pyramids_lazy._bootstrap.win_dll  # noqa: F401 - imported first for its import-time DLL-path side effect
import pyramids_lazy._bootstrap.seam as _seam
from pyramids_lazy.scheduler.gateway import gateway_cluster
from pyramids_lazy.netcdf.cube import LazyNetCDF
from pyramids_lazy.mesh.mfdataset import LazyMeshDataset
from pyramids_lazy.backend import LazyComputeBackend, backend

# isort: on

#: The `pyramids.lazy_support` contract this build requires, re-exported for diagnostics.
REQUIRED_LAZY_SUPPORT_API_VERSION = _seam.REQUIRED_LAZY_SUPPORT_API_VERSION

__all__ = [
    "REQUIRED_LAZY_SUPPORT_API_VERSION",
    "LazyComputeBackend",
    "LazyFeatureCollection",
    "LazyMeshDataset",
    "LazyNetCDF",
    "backend",
    "gateway_cluster",
    "get_compute_backend",
]


try:
    __version__ = _get_version("pyramids-lazy")
except PackageNotFoundError:  # pragma: no cover
    __version__ = "unknown"


def get_compute_backend() -> LazyComputeBackend:
    """Return the singleton compute backend (core's first-party fallback entry point).

    ``pyramids.base._compute_backend.require_compute_backend`` calls this by name when no backend is
    registered on the ``pyramids.compute_backend`` entry-point group, so the plugin is usable from a
    bare checkout on ``PYTHONPATH`` as well as from an installed distribution.
    """
    return backend


def __getattr__(name: str) -> Any:
    """Resolve lazily: ``LazyFeatureCollection`` and the ``_vector_read`` back-compat alias.

    Both reach ``pyramids_lazy.vector`` modules that hard-import ``dask_geopandas`` (the ``[parquet]``
    extra), so they resolve on demand rather than at package import.
    """
    if name == "LazyFeatureCollection":
        from pyramids_lazy.vector.collection import LazyFeatureCollection

        return LazyFeatureCollection
    if name == "_vector_read":
        # Back-compat: pyramids-core (<= 0.87.0) sets the lazy-vector partition knob via
        # `from pyramids_lazy import _vector_read` (pyramids/base/_configure.py), reaching the pre-#85
        # module path instead of going through `backend`. Alias it to the relocated module so the
        # assignment lands on the live `vector.read`. TEMPORARY: drop once core sets the knob through
        # the backend (core follow-up); tests/test_package_layout.py::TestCoreCompatShim fails loudly
        # if this is removed while core still needs it.
        from pyramids_lazy.vector import read

        return read
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

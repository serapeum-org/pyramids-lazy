"""Package layout: domain subpackages, with the public surface re-exported from the top level.

These assertions pin issue #85's reorganization. They fail on the old flat layout (every op module
was ``pyramids_lazy._*``) and pass once each module lives under a domain package while the top-level
public names are unchanged. No behaviour is exercised here -- the comprehensive suites cover that;
this only guards the structure and the import boundary.
"""

from __future__ import annotations

import importlib
import importlib.util
import pathlib

import pytest

import pyramids_lazy

pytestmark = pytest.mark.core

_PUBLIC = [
    "backend",
    "LazyComputeBackend",
    "LazyNetCDF",
    "LazyMeshDataset",
    "gateway_cluster",
    "get_compute_backend",
    "REQUIRED_LAZY_SUPPORT_API_VERSION",
]

_DOMAIN_MODULES = [
    "pyramids_lazy._bootstrap.optional",
    "pyramids_lazy._bootstrap.seam",
    "pyramids_lazy._bootstrap.win_dll",
    "pyramids_lazy._bootstrap.gdal_register",
    "pyramids_lazy._bootstrap.deferred",
    "pyramids_lazy.raster.read",
    "pyramids_lazy.raster.focal",
    "pyramids_lazy.raster.zarr",
    "pyramids_lazy.netcdf.array",
    "pyramids_lazy.netcdf.cube",
    "pyramids_lazy.netcdf.dataframe",
    "pyramids_lazy.netcdf.mfdataset",
    "pyramids_lazy.netcdf.kerchunk.facade",
    "pyramids_lazy.netcdf.kerchunk.builder",
    "pyramids_lazy.mesh.mfdataset",
    "pyramids_lazy.collection.zarr",
    "pyramids_lazy.collection.cube",
    "pyramids_lazy.collection.reduce",
    "pyramids_lazy.scheduler.gateway",
]

_OLD_FLAT = [
    "pyramids_lazy._lazy_cube",
    "pyramids_lazy._zarr",
    "pyramids_lazy._optional",
    "pyramids_lazy._gateway",
    "pyramids_lazy._mesh_mfdataset",
]


class TestPublicSurfaceUnchanged:
    """The top-level names core and users import must survive the move."""

    @pytest.mark.parametrize("name", _PUBLIC)
    def test_public_name_is_exported(self, name):
        """Each documented top-level name is still an attribute of the package."""
        assert hasattr(pyramids_lazy, name)

    def test_all_lists_the_public_names(self):
        """`__all__` still advertises the full public surface."""
        assert set(_PUBLIC) <= set(pyramids_lazy.__all__)


class TestDomainLayout:
    """Every op module now lives under a domain package; the flat names are gone."""

    @pytest.mark.parametrize("module", _DOMAIN_MODULES)
    def test_domain_module_importable(self, module):
        """The relocated module imports under its new domain path."""
        assert importlib.import_module(module) is not None

    @pytest.mark.parametrize("old", _OLD_FLAT)
    def test_old_flat_path_is_gone(self, old):
        """The pre-#85 flat module path no longer resolves."""
        assert importlib.util.find_spec(old) is None

    def test_top_level_holds_no_underscore_modules(self):
        """Only `__init__.py` and `backend.py` remain directly under the package root.

        Every op module moved into a domain package, so no top-level underscore module survives.
        """
        root = pathlib.Path(pyramids_lazy.__file__).parent
        flat = sorted(p.name for p in root.glob("_*.py") if not p.name.startswith("__"))
        assert flat == [], flat

    def test_vector_read_alias_is_gone(self):
        """The temporary `_vector_read` back-compat alias no longer resolves (#93).

        pyramids-core >= 0.88.0 sets the lazy-vector partition knob through
        `backend.set_lazy_vector_partition_bytes`, so core no longer imports the private path. The
        alias that bridged core <= 0.87.0 is removed: accessing it must now raise, not alias
        `vector.read`.
        """
        with pytest.raises(AttributeError):
            _ = pyramids_lazy._vector_read


@pytest.mark.parquet
class TestVectorLayout:
    """The vector domain hard-imports dask-geopandas (the [parquet] extra), so pin it separately."""

    def test_lazy_feature_collection_resolves(self):
        """`pyramids_lazy.LazyFeatureCollection` resolves via the module `__getattr__`."""
        assert pyramids_lazy.LazyFeatureCollection is not None

    def test_vector_collection_module_importable(self):
        """The relocated `vector/collection` module imports under its new path."""
        assert importlib.import_module("pyramids_lazy.vector.collection") is not None

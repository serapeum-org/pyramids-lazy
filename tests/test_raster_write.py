"""write_raster_array_lazy: store a dask array into a raster window (#79).

Pins the write counterpart to `read_raster_array_lazy` against core >= 0.88.0's `WriteTarget`
(serapeum-org/pyramids-core#1774): a whole-raster write, a windowed `region` write, `compute=False`
deferral, the end-to-end routing through `Dataset.io.write_array` when handed a dask array, concurrency
under the threaded scheduler, and that core can reach the capability duck-typed via
`require_backend_method`. Needs core's GDAL `Dataset` + dask; no parquet.
"""

from __future__ import annotations

import numpy as np
import pytest

# isort: off
import pyramids  # noqa: F401 - vendored-GDAL bootstrap must run before osgeo/dask.array
import dask
import dask.array as da

from pyramids.dataset import Dataset, GeoReference, Window

# isort: on
from pyramids_lazy.backend import backend

pytestmark = pytest.mark.core

_GEO = dict(top_left_corner=(0.0, 0.0), cell_size=1.0, epsg=4326)


def _raster(tmp_path, rows=4, cols=4, fill=-9999.0, name="out.tif"):
    """A fresh single-band float32 raster opened for writing."""
    return Dataset.create(
        rows,
        cols,
        dtype="float32",
        geo_ref=GeoReference(**_GEO),
        no_data_value=fill,
        path=str(tmp_path / name),
    )


class TestBackendWriteRasterArrayLazy:
    """`backend.write_raster_array_lazy` drives dask.array.store into a WriteTarget."""

    def test_writes_a_dask_array_into_the_whole_raster(self, tmp_path):
        """A whole-raster write (region=None) lands every cell; read-back equals the array."""
        ds = _raster(tmp_path)
        target = ds.io.write_target(band=0, lock=False)
        result = backend.write_raster_array_lazy(
            da.ones((4, 4), dtype="float32", chunks=(2, 2)), target
        )
        assert result is None  # compute=True returns nothing
        assert np.array_equal(
            np.asarray(ds.io.read_array()), np.ones((4, 4), dtype="float32")
        )

    def test_writes_into_an_absolute_window_region(self, tmp_path):
        """A `region` of absolute (row_slice, col_slice) offsets writes only that window."""
        ds = _raster(tmp_path, rows=8, cols=8)
        target = ds.io.write_target(band=0, lock=False)
        backend.write_raster_array_lazy(
            da.full((4, 4), 5.0, dtype="float32", chunks=(2, 2)),
            target,
            region=(slice(2, 6), slice(1, 5)),
            lock=ds.io.write_lock(),
        )
        got = np.asarray(ds.io.read_array())
        assert np.array_equal(got[2:6, 1:5], np.full((4, 4), 5.0, dtype="float32"))
        assert got[0, 0] == pytest.approx(
            -9999.0
        )  # outside the window: untouched no-data

    def test_compute_false_returns_a_lazy_graph_that_performs_the_write(self, tmp_path):
        """compute=False returns a lazy dask collection; the write happens only when it is computed."""
        ds = _raster(tmp_path)
        target = ds.io.write_target(band=0, lock=False)
        deferred = backend.write_raster_array_lazy(
            da.ones((4, 4), dtype="float32", chunks=(2, 2)), target, compute=False
        )
        assert dask.is_dask_collection(
            deferred
        )  # foldable into a larger graph, not yet run
        assert not np.array_equal(
            np.asarray(ds.io.read_array()), np.ones((4, 4))
        )  # not yet written
        deferred.compute()
        assert np.array_equal(
            np.asarray(ds.io.read_array()), np.ones((4, 4), dtype="float32")
        )


class TestEndToEndThroughCore:
    """core >= 0.88.0 routes a dask-backed `write_array` through this backend."""

    def test_write_array_with_a_dask_array_routes_here(self, tmp_path):
        """`Dataset.io.write_array(dask_array, window=...)` writes via the backend, no .compute()."""
        ds = _raster(tmp_path, rows=8, cols=8)
        ds.io.write_array(
            da.ones((4, 4), dtype="float32", chunks=(2, 2)),
            window=Window(col_off=0, row_off=0, cols=4, rows=4),
        )
        assert np.array_equal(
            np.asarray(ds.io.read_array())[0:4, 0:4], np.ones((4, 4), dtype="float32")
        )

    def test_capability_is_reachable_via_require_backend_method(self):
        """Core can resolve the write capability duck-typed (the positive side of the branded guard)."""
        from pyramids.base._compute_backend import require_backend_method

        resolved = require_backend_method(
            "write_raster_array_lazy", "write_array(dask array)"
        )
        assert callable(resolved)


class TestConcurrency:
    """Serialised block writes to one GDAL handle do not tear under the threaded scheduler."""

    def test_no_torn_pixels_under_threads(self, tmp_path):
        """100 threaded writes of a 16-block pattern each read back exactly (no racing writes)."""
        ds = _raster(tmp_path, rows=8, cols=8)
        pattern = np.arange(64, dtype="float32").reshape(8, 8)
        for _ in range(100):
            target = ds.io.write_target(band=0, lock=False)
            with dask.config.set(scheduler="threads", num_workers=4):
                backend.write_raster_array_lazy(
                    da.from_array(pattern, chunks=(2, 2)),
                    target,
                    lock=ds.io.write_lock(),
                )
            assert np.array_equal(np.asarray(ds.io.read_array()), pattern)

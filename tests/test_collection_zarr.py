"""Zarr read/write for DatasetCollection, exercised through the compute backend.

Covers the cube operations moved out of pyramids-core (``DatasetCollection.to_zarr`` /
``from_zarr``): the backend's ``write_collection_to_zarr`` / ``read_collection_from_zarr`` must
round-trip a multi-timestep cube and preserve its geobox and time length.
"""

from pathlib import Path

import numpy as np
import pytest

zarr = pytest.importorskip("zarr")
pytest.importorskip("dask")

from pyramids.dataset import Dataset, DatasetCollection, GeoReference  # noqa: E402
from pyramids.netcdf import NetCDF  # noqa: E402

from pyramids_lazy import backend  # noqa: E402

_CUBE_NC = Path(__file__).parent / "data" / "netcdf" / "cf__5v__1d4-4d1__y-asc.nc"


@pytest.fixture
def three_files_ramp(tmp_path):
    """Three GeoTIFFs filled with 1, 2, 3 (shape 3x4), as core's own cube tests use."""
    paths = []
    for i in range(3):
        ds = Dataset.from_array(
            np.full((3, 4), float(i + 1), dtype=np.float32),
            geo_ref=GeoReference(top_left_corner=(0.0, 3.0), cell_size=1.0, epsg=4326),
        )
        p = str(tmp_path / f"f{i}.tif")
        ds.io.to_file(p)
        paths.append(p)
    return paths


def test_collection_zarr_round_trip(three_files_ramp, tmp_path):
    """A cube written then read back through the backend preserves shape, time and values."""
    collection = DatasetCollection.from_files(three_files_ramp)
    store = str(tmp_path / "cube.zarr")

    result = backend.write_collection_to_zarr(
        collection,
        store,
        compute=True,
        mode="w",
        storage_options=None,
        compressor="auto",
        append_dim=None,
        region=None,
    )
    assert result is None

    recovered = backend.read_collection_from_zarr(
        DatasetCollection, store, storage_options=None
    )
    assert recovered.time_length == 3
    cube = np.asarray(recovered.data)
    assert cube.shape == (3, 1, 3, 4)
    # Each timestep is a constant ramp 1, 2, 3.
    assert [float(cube[t].flat[0]) for t in range(3)] == [1.0, 2.0, 3.0]


def test_collection_zarr_deferred_write_returns_delayed(three_files_ramp, tmp_path):
    """compute=False returns a dask Delayed that writes on compute()."""
    pytest.importorskip("dask")
    from dask.delayed import Delayed

    collection = DatasetCollection.from_files(three_files_ramp)
    store = str(tmp_path / "lazy.zarr")
    delayed = backend.write_collection_to_zarr(
        collection,
        store,
        compute=False,
        mode="w",
        storage_options=None,
        compressor="auto",
        append_dim=None,
        region=None,
    )
    assert isinstance(delayed, Delayed)
    delayed.compute()
    recovered = backend.read_collection_from_zarr(
        DatasetCollection, store, storage_options=None
    )
    assert recovered.time_length == 3


@pytest.mark.parametrize("compute", [True, False])
@pytest.mark.parametrize(
    "first, second",
    [((2, 8), (2, 16)), ((2, 16), (2, 8)), ((2, 8), (3, 8))],
    ids=["larger", "smaller", "more-timesteps"],
)
def test_overwriting_a_cube_stores_the_second_cube(tmp_path, first, second, compute):
    """A cube of another size replaces the stored one completely (#118)."""

    def _cube(steps, size, start):
        paths = []
        for step in range(steps):
            path = str(tmp_path / f"{size}-{start + step}.tif")
            Dataset.from_array(
                np.full((size, size), start + step, dtype="float32"),
                geo_ref=GeoReference(
                    top_left_corner=(0.0, 16.0), cell_size=1.0, epsg=4326
                ),
            ).io.to_file(path)
            paths.append(path)
        return DatasetCollection.from_files(paths)

    store = str(tmp_path / "cube.zarr")
    _cube(*first, start=1).to_zarr(store)
    source = _cube(*second, start=10)

    delayed = source.to_zarr(store, compute=compute)
    if not compute:
        delayed.compute()

    recovered = DatasetCollection.from_zarr(store)
    np.testing.assert_array_equal(np.asarray(recovered.data), np.asarray(source.data))


def test_a_cube_replaces_a_raster_with_overviews(three_files_ramp, tmp_path):
    """The raster's shape and overview levels do not survive the cube write (#118)."""
    store = str(tmp_path / "ds.zarr")
    Dataset.read_file(three_files_ramp[0]).io.to_zarr(store, overview_factors=[2])
    source = DatasetCollection.from_files(three_files_ramp)

    source.to_zarr(store)

    recovered = DatasetCollection.from_zarr(store)
    np.testing.assert_array_equal(np.asarray(recovered.data), np.asarray(source.data))
    assert "data_2" not in zarr.open_group(store, mode="r")


def test_a_4d_variable_replaces_a_cube_with_more_timesteps(three_files_ramp, tmp_path):
    """The replaced cube's time length is not used for the new store (#118)."""
    store = str(tmp_path / "cube.zarr")
    DatasetCollection.from_files(three_files_ramp * 2).to_zarr(store)
    variable = NetCDF.read_file(_CUBE_NC).get_variable("temperature")

    variable.io.to_zarr(store)

    recovered = DatasetCollection.from_zarr(store)
    assert recovered.time_length == 4
    assert recovered.data.shape == (4, 3, 5, 6)
    root = zarr.open_group(store, mode="r")
    assert "pyramids_file_list" not in root.attrs

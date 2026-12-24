"""Zarr read/write for Dataset, exercised through the compute backend.

These cover the operations moved out of pyramids-core (``Dataset.to_zarr`` / ``Dataset.from_zarr``):
the backend's ``write_dataset_to_zarr`` / ``read_dataset_from_zarr`` must round-trip a raster and
preserve geo-metadata, driven exactly as core will dispatch to them.
"""

from pathlib import Path

import numpy as np
import pytest

zarr = pytest.importorskip("zarr")
pytest.importorskip("dask")

from pyramids.dataset import (  # noqa: E402
    Dataset,
    DatasetCollection,
    GeoReference,
)
from pyramids.netcdf import NetCDF  # noqa: E402

from pyramids_lazy import backend  # noqa: E402

_NETCDF = Path(__file__).parent / "data" / "netcdf"


@pytest.fixture
def source_tif(tmp_path):
    """A small file-backed 4x4 float32 Dataset (to_zarr reopens the source by path)."""
    tif = tmp_path / "src.tif"
    Dataset.from_array(
        np.arange(16, dtype="float32").reshape(4, 4),
        geo_ref=GeoReference(top_left_corner=(0.0, 4.0), cell_size=1.0, epsg=4326),
        path=str(tif),
    ).close()
    return Dataset.read_file(str(tif))


def test_dataset_zarr_round_trip(source_tif, tmp_path):
    """A raster written then read back through the backend preserves values and geobox."""
    store = str(tmp_path / "ds.zarr")
    result = backend.write_dataset_to_zarr(
        source_tif,
        store,
        compute=True,
        mode="w",
        chunks="auto",
        storage_options=None,
        compressor="auto",
        overview_factors=None,
        overview_resampling="average",
    )
    assert result is None  # compute=True writes immediately
    recovered = backend.read_dataset_from_zarr(
        store, chunks=None, storage_options=None, level=1, data_name=None
    )
    assert (recovered.rows, recovered.columns) == (4, 4)
    assert recovered.epsg == 4326
    assert np.array_equal(
        np.asarray(recovered.io.read_array()),
        np.arange(16, dtype="float32").reshape(4, 4),
    )


def test_overview_levels_round_trip(source_tif, tmp_path):
    """to_zarr(overview_factors=...) writes decimated levels read back via level=."""
    store = str(tmp_path / "ov.zarr")
    backend.write_dataset_to_zarr(
        source_tif,
        store,
        compute=True,
        mode="w",
        chunks="auto",
        storage_options=None,
        compressor="auto",
        overview_factors=[2],
        overview_resampling="average",
    )
    level2 = backend.read_dataset_from_zarr(
        store, chunks=None, storage_options=None, level=2, data_name=None
    )
    assert (level2.rows, level2.columns) == (2, 2)


@pytest.fixture(params=["removed", "deprecated"])
def flat_read_array(request, monkeypatch):
    """Give ``Dataset`` each shape of the flat ``read_array`` the supported cores ship.

    pyramids-core 0.90.0 removed it; earlier cores keep a deprecated forwarder. The locked core has only
    one of the two, so both are forced here. The forwarder raises, because the writer must not use it.
    """
    if request.param == "removed":
        # The abstract base declares it too, so removing it from Dataset alone would leave it inherited.
        for cls in Dataset.__mro__:
            if "read_array" in vars(cls):
                monkeypatch.delattr(cls, "read_array")
    else:

        def deprecated(self, *args, **kwargs):
            raise AssertionError("the deprecated Dataset.read_array was called")

        monkeypatch.setattr(Dataset, "read_array", deprecated, raising=False)


@pytest.mark.usefixtures("flat_read_array")
def test_dataset_to_zarr_with_and_without_flat_read_array(source_tif, tmp_path):
    """``Dataset.io.to_zarr`` reads through the ``io`` accessor on every supported core (#108)."""
    store = str(tmp_path / "ds.zarr")
    source_tif.io.to_zarr(store)
    np.testing.assert_array_equal(
        Dataset.from_zarr(store).io.read_array(),
        np.arange(16, dtype="float32").reshape(4, 4),
    )


@pytest.mark.usefixtures("flat_read_array")
@pytest.mark.parametrize(
    ("filename", "variable"),
    [
        ("cf__12v__1d4-2d5-3d2-4d1__y-asc.nc", "area"),
        ("cf__12v__1d4-2d5-3d2-4d1__y-asc.nc", "tas"),
        ("cf__5v__1d4-4d1__y-asc.nc", "temperature"),
    ],
    ids=["2d", "3d", "4d"],
)
def test_netcdf_variable_to_zarr_with_and_without_flat_read_array(
    filename, variable, tmp_path
):
    """``io.to_zarr`` on a NetCDF variable stores its values on every supported core (#108)."""
    zarr = pytest.importorskip("zarr")
    store = str(tmp_path / "var.zarr")
    var = NetCDF.read_file(_NETCDF / filename).get_variable(variable)
    var.io.to_zarr(store)
    written = zarr.open_group(store, mode="r")["data"][...]
    np.testing.assert_array_equal(np.squeeze(written), np.squeeze(var.read_array()))


@pytest.mark.usefixtures("flat_read_array")
def test_netcdf_container_to_zarr_points_to_get_variable(tmp_path):
    """A container is read through its own ``read_array``, whose error names ``get_variable``."""
    container = NetCDF.read_file(_NETCDF / "cf__5v__1d4-4d1__y-asc.nc")
    with pytest.raises(ValueError, match="get_variable"):
        container.io.to_zarr(str(tmp_path / "container.zarr"))


@pytest.mark.parametrize(
    ("filename", "variable", "multidimensional", "stored", "bands"),
    [
        (
            "cf__5v__1d4-4d1__y-asc.nc",
            "temperature",
            True,
            (4, 3, 5, 6),
            (12, 5, 6),
        ),
        (
            "cf__48v__1d17-3d21-4d10__y-asc.nc",
            "U",
            False,
            (1, 64, 6, 128),
            (64, 6, 128),
        ),
    ],
    ids=["default-mode", "classic-mode"],
)
@pytest.mark.parametrize("chunks", [None, "auto", (4, 5, 6)])
def test_from_zarr_reads_a_4d_variable_as_bands(
    filename, variable, multidimensional, stored, bands, chunks, tmp_path
):
    """``Dataset.from_zarr`` returns the bands; the store keeps its 4-D layout (#114)."""
    source = NetCDF.read_file(
        _NETCDF / filename, open_as_multi_dimensional=multidimensional
    ).get_variable(variable)
    store = str(tmp_path / "var.zarr")
    source.io.to_zarr(store)

    recovered = Dataset.from_zarr(store, chunks=chunks)

    assert recovered.shape == bands
    np.testing.assert_array_equal(recovered.io.read_array(), source.io.read_array())
    assert list(recovered.no_data_value) == list(source.no_data_value)
    assert list(recovered.band_names) == list(source.band_names)
    assert DatasetCollection.from_zarr(store).data.shape == stored


def test_from_zarr_does_not_flatten_a_collection_cube(source_tif, tmp_path):
    """A collection's cube is refused: flattening it would drop its no-data value (#114)."""
    store = str(tmp_path / "cube.zarr")
    path = str(tmp_path / "src.tif")
    DatasetCollection.from_files([path, path]).to_zarr(store)
    with pytest.raises(ValueError):
        Dataset.from_zarr(store)


def test_classic_mode_file_round_trips(tmp_path):
    """A classic-mode file that holds bands itself is written as a raster (#114)."""
    source = NetCDF.read_file(
        _NETCDF / "cf__5v__1d4-4d1__y-asc.nc", open_as_multi_dimensional=False
    )
    store = str(tmp_path / "classic.zarr")
    source.io.to_zarr(store)
    recovered = Dataset.from_zarr(store)
    assert recovered.shape == (12, 5, 6)
    np.testing.assert_array_equal(recovered.io.read_array(), source.io.read_array())


def test_collection_keeps_the_no_data_value_of_a_4d_variable(tmp_path):
    """``DatasetCollection.from_zarr`` carries over a variable's no-data value (#114)."""
    source = NetCDF.read_file(
        _NETCDF / "cf__8v__1d3-2d3-3d1-4d1__curv-stag.nc"
    ).get_variable("salt")
    store = str(tmp_path / "salt.zarr")
    source.io.to_zarr(store)

    collection = DatasetCollection.from_zarr(store)

    assert source.no_data_value[0] is not None
    assert set(collection.base.no_data_value) == {source.no_data_value[0]}


def test_collection_cube_without_a_no_data_value_stays_without_one(tmp_path):
    """A cube whose bands have no no-data value is not given one on read."""
    path = str(tmp_path / "plain.tif")
    Dataset.from_array(
        np.ones((2, 2), dtype="float32"),
        no_data_value=None,
        geo_ref=GeoReference(top_left_corner=(0.0, 2.0), cell_size=1.0, epsg=4326),
    ).io.to_file(path)
    store = str(tmp_path / "plain.zarr")
    DatasetCollection.from_files([path, path]).to_zarr(store)
    assert DatasetCollection.from_zarr(store).base.no_data_value == (None,)


@pytest.fixture
def raster(tmp_path):
    """Build a file-backed ``size`` x ``size`` raster filled with ``value``."""

    def _build(size, value, *, dtype="float32", no_data=-9999.0):
        path = str(tmp_path / f"{size}-{value}-{dtype}.tif")
        Dataset.from_array(
            np.full((size, size), value, dtype=dtype),
            no_data_value=no_data,
            geo_ref=GeoReference(top_left_corner=(0.0, 16.0), cell_size=1.0, epsg=4326),
        ).io.to_file(path)
        return Dataset.read_file(path)

    return _build


@pytest.mark.parametrize("compute", [True, False])
@pytest.mark.parametrize(
    "first, second, first_kwargs, second_kwargs",
    [
        ((8, 1), (16, 2), {"chunks": (1, 4, 4)}, {"chunks": (1, 4, 4)}),
        ((16, 1), (8, 2), {"chunks": (1, 4, 4)}, {"chunks": (1, 4, 4)}),
        ((8, 1), (16, 2), {}, {}),
        ((8, 1), (8, 2), {"chunks": (1, 4, 4)}, {"chunks": (1, 8, 8)}),
        ((8, 1), (8, 2), {}, {"compressor": None}),
    ],
    ids=["larger", "smaller", "larger-auto-chunks", "chunks", "compressor"],
)
def test_overwriting_a_store_stores_the_second_raster(
    raster, tmp_path, first, second, first_kwargs, second_kwargs, compute
):
    """The replaced array's shape, chunks and codec are not put back (#118)."""
    store = str(tmp_path / "ds.zarr")
    raster(*first).io.to_zarr(store, **first_kwargs)
    source = raster(*second)

    delayed = source.io.to_zarr(store, compute=compute, **second_kwargs)
    if not compute:
        delayed.compute()

    recovered = Dataset.from_zarr(store)
    np.testing.assert_array_equal(recovered.io.read_array(), source.io.read_array())


def test_overwriting_a_store_replaces_its_type_and_no_data_value(raster, tmp_path):
    """The second raster's dtype is stored, without the first one's no-data (#118)."""
    store = str(tmp_path / "ds.zarr")
    raster(8, 1).io.to_zarr(store)
    raster(8, 2, dtype="int16", no_data=None).io.to_zarr(store)

    data = zarr.open_group(store, mode="r")["data"]
    assert data.dtype == np.dtype("int16")
    assert data.fill_value == 0
    assert "_FillValue" not in data.attrs
    assert (Dataset.from_zarr(store).io.read_array() == 2).all()


def test_overwriting_a_store_drops_its_old_overviews(raster, tmp_path):
    """Levels of the replaced raster go, other arrays in the group stay (#118)."""
    store = str(tmp_path / "ds.zarr")
    raster(8, 1).io.to_zarr(store, overview_factors=[2, 4])
    group = zarr.open_group(store, mode="a", use_consolidated=False)
    group.create_array("data_quality", shape=(3,), dtype="i4")

    raster(8, 2).io.to_zarr(store, overview_factors=[2])
    assert (Dataset.from_zarr(store, level=2).io.read_array() == 2).all()
    with pytest.raises(KeyError, match="overview level 4"):
        Dataset.from_zarr(store, level=4)

    raster(8, 3).io.to_zarr(store)
    with pytest.raises(KeyError, match="overview level 2"):
        Dataset.from_zarr(store, level=2)
    group = zarr.open_group(store, mode="r")
    assert "multiscales" not in group.attrs
    assert "data_quality" in group


@pytest.mark.parametrize(
    "bands, chunks", [(1, (1, 4, 4)), (3, (1, 4, 4)), (3, (2, 4, 4))]
)
def test_to_zarr_applies_a_band_chunk_tuple_to_a_geotiff(tmp_path, bands, chunks):
    """A `(bands, rows, cols)` tuple sets the stored chunks whatever the number of bands (#116)."""
    values = np.arange(bands * 64, dtype="float32").reshape(bands, 8, 8)
    tif, store = tmp_path / "src.tif", str(tmp_path / "ds.zarr")
    Dataset.from_array(
        values if bands > 1 else values[0],
        geo_ref=GeoReference(top_left_corner=(0.0, 8.0), cell_size=1.0, epsg=4326),
        path=str(tif),
    ).close()

    Dataset.read_file(str(tif)).io.to_zarr(store, chunks=chunks)

    data = zarr.open_group(store, mode="r")["data"]
    assert data.chunks == chunks
    np.testing.assert_array_equal(data[:], values)


@pytest.mark.parametrize("name", ["area", "tas"])
def test_to_zarr_applies_a_band_chunk_tuple_to_a_netcdf_variable(tmp_path, name):
    """The same tuple works with a time axis (`tas`) and without one (`area`) (#116)."""
    container = NetCDF.read_file(_NETCDF / "cf__12v__1d4-2d5-3d2-4d1__y-asc.nc")
    variable = container.get_variable(name)
    store = str(tmp_path / "ds.zarr")

    variable.io.to_zarr(store, chunks=(1, 32, 64))

    data = zarr.open_group(store, mode="r")["data"]
    assert data.chunks == (1, 32, 64)
    np.testing.assert_array_equal(
        data[:].reshape(128, 256), variable.read_array().squeeze()
    )

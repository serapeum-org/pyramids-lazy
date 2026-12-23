# Zarr — Dataset

Backs `Dataset.io.to_zarr()`, `Dataset.from_zarr()` and the GeoZarr routing `read_file` uses to
recognise a Zarr store.

| | |
|---|---|
| Backend methods | `write_dataset_to_zarr`, `read_dataset_from_zarr`, `classify_zarr_store` |
| Module | `pyramids_lazy.raster.zarr` |
| Returns | a `Dataset` on read; `None` on write, or a `dask.delayed.Delayed` when `compute=False` |

```python
from pyramids.dataset import Dataset

ds = Dataset.read_file("dem.tif")
ds.io.to_zarr("dem.zarr")
back = Dataset.from_zarr("dem.zarr")
```

## 4-D NetCDF variables

A 4-D variable such as `(time, level, y, x)` is stored with its four dimensions. `Dataset.from_zarr` returns
it as bands, and `DatasetCollection.from_zarr` returns all four dimensions. `Dataset.read_file` refuses such a
store and points to `DatasetCollection.from_zarr`.

## Writing to an existing store

With the default `mode="w"`, writing to a path that already holds a store replaces its raster or cube, including the
overview levels. Any other array in the store is kept.

## The only fully-parallel raster write

Zarr is the one raster output format where pyramids can write in parallel: each dask chunk lands in
an independent Zarr chunk file, so there is no single writer serialising the output and no GDAL
dataset handle to share. The geobox travels as a standard `crs_wkt` / `GeoTransform` attribute
convention, so the result round-trips through other Zarr raster readers rather than needing bespoke
glue.

Overview levels are written as their own arrays, with the geotransform scaled per level.

## No-data sentinel agreement

A `Dataset` carries one no-data value per band, while a Zarr array carries a single `fill_value`.
Writing therefore has to decide whether the bands agree. The logic here treats NaN as equal to
itself, checks that the candidate sentinel is representable in the array's dtype, and only then
commits it as the store's `fill_value`; disagreeing bands leave it unset rather than silently
adopting the first band's value.

## API

::: pyramids_lazy.raster.zarr.write_dataset_to_zarr
    options:
        show_root_heading: true
        show_source: true
        heading_level: 3

::: pyramids_lazy.raster.zarr.read_dataset_from_zarr
    options:
        show_root_heading: true
        show_source: true
        heading_level: 3

::: pyramids_lazy.raster.zarr.classify_zarr_store
    options:
        show_root_heading: true
        show_source: true
        heading_level: 3

::: pyramids_lazy.raster.zarr.is_cube_store
    options:
        show_root_heading: true
        show_source: true
        heading_level: 3

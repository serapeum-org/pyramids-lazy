"""Zarr read / write for :class:`~pyramids.dataset.Dataset`.

Zarr is the only raster output format where pyramids can do
fully-parallel writes — each dask chunk lands in an independent Zarr
chunk file. This module provides two helpers wrapped by
:meth:`Dataset.to_zarr` and :meth:`Dataset.from_zarr`:

* :func:`write_dataset_to_zarr` — serialises a :class:`Dataset` (eager
  or dask-backed) to a Zarr store using a standard `crs_wkt` /
  `GeoTransform` geobox-metadata convention, so the output round-trips
  through standard Zarr raster readers without bespoke glue.
* :func:`read_dataset_from_zarr` — opens a Zarr store and constructs a
  :class:`Dataset` with the recovered geobox.

Zarr and fsspec are imported lazily inside the helpers — pyramids'
core import stays free of both even when zarr and fsspec are not
installed.

The no-data sentinel is written three times, in spellings that are not
redundant. `no_data_value` in the attributes is pyramids' own per-band list;
:func:`read_dataset_from_zarr` recovers the whole list from it and nothing
else reads it. `_FillValue` in the attributes is the CF / GeoZarr spelling,
for xarray and other CF-aware readers. Neither is what GDAL reads: its Zarr
driver takes the no-data from the array metadata's own `fill_value` field, and
that field is what the two attributes are mirrored into. Zarr defaults
`fill_value` to 0, so leaving it unset had a store opened through
:meth:`Dataset.read_file` report a no-data of `0.0`, an ordinary value of every
numeric type, and masking a read taken that way blanked every genuinely-zero
cell. One Zarr array holds every band, so `fill_value` can only describe a
sentinel the bands agree on; where they differ it is left off -- which leaves
GDAL reading 0.0 again, so the choice is between one wrong answer and another
and the honest one is not to claim a shared sentinel. The per-band list
survives in `no_data_value` either way, and `from_zarr` reads it.
"""

from __future__ import annotations

import logging
import math
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

# Every core primitive is imported through the pyramids.lazy_support facade -- the one stable
# contract an out-of-tree lazy backend imports from pyramids-core -- never from core's private
# modules directly. _resolve_store and the _geobox_zarr helpers live in (and are shared with) core;
# the facade re-exports them so this moved body keeps using the identical objects.
from pyramids.lazy_support import (
    ZARR_SCHEMA_VERSION,
    GeoReference,
    GeoTransform,
    OverviewTargetError,
    _is_identity_packing,
    _resolve_store,
    apply_unpack,
    as_numpy,
    detect_data_var,
    finalize_zarr_metadata,
    geobox_crs,
    import_dask,
    import_zarr,
    is_lazy,
    normalize_compressors,
    read_geobox,
    sr_from_epsg,
)

from pyramids_lazy._bootstrap.optional import lazy_hint

if TYPE_CHECKING:
    from pyramids.dataset import Dataset

logger = logging.getLogger(__name__)


# Split per missing library so each guard names only the dependency it needs: the zarr guard
# (import_zarr) must not tell a user whose dask is fine to reinstall it, and vice versa.
_ZARR_MISSING = lazy_hint("Zarr IO requires the 'zarr' dependency.", "zarr")
_DASK_MISSING = lazy_hint("Lazy Zarr IO requires the 'dask' dependency.", "dask")


def _require_zarr() -> Any:
    """Lazy-import zarr, raising the package-wide OptionalPackageDoesNotExist.

    Delegates the presence check to :func:`pyramids.base._utils.import_zarr`
    so `Dataset.to_zarr` and `DatasetCollection.to_zarr` raise the same
    exception type for a missing optional dependency.
    """
    import_zarr(_ZARR_MISSING)
    import zarr

    return zarr


def _agreed_sentinel(no_data_list: list) -> float | None:
    """The one no-data every band declares, or `None` when they do not agree.

    One zarr array holds every band, so `fill_value` can only describe a
    sentinel the bands share. Two ways of getting that wrong were both live:

    * Filtering `None` out before comparing made `(5.0, None)` look unanimous.
      GDAL then reported `5.0` as band 2's no-data, and masking a read of the
      store blanked every genuine `5.0` in a band with no sentinel at all --
      the exact failure declaring a shared sentinel is meant to avoid.
    * Comparing through a `set` made NaN's answer depend on object identity.
      `float("nan") != float("nan")`, but a `set` short-circuits on identity, so
      one band's sentinel deduped to a single element and two *distinct* NaN
      objects did not. A NaN sentinel survived on a one-band raster and vanished
      on a two-band one.

    Args:
        no_data_list: One entry per band -- a float, or `None` for a band that
            declares no sentinel.

    Returns:
        float | None: The shared sentinel, or `None` when the bands disagree,
            when any band has none, or when there are no bands.

    Examples:
        - Bands that agree yield the value:
            ```python
            >>> from pyramids_lazy.raster.zarr import _agreed_sentinel
            >>> _agreed_sentinel([-9999.0, -9999.0, -9999.0])
            -9999.0

            ```
        - A band with no sentinel means no agreement, whatever the others say:
            ```python
            >>> from pyramids_lazy.raster.zarr import _agreed_sentinel
            >>> print(_agreed_sentinel([5.0, None]))
            None

            ```
        - NaN agrees with NaN, however the two were built:
            ```python
            >>> from pyramids_lazy.raster.zarr import _agreed_sentinel
            >>> import math
            >>> math.isnan(_agreed_sentinel([float("nan"), float("nan")]))
            True

            ```
        - And disagrees with a number:
            ```python
            >>> from pyramids_lazy.raster.zarr import _agreed_sentinel
            >>> print(_agreed_sentinel([float("nan"), 5.0]))
            None

            ```
    """
    agreed: float | None = None
    if no_data_list and None not in no_data_list:
        first = no_data_list[0]
        if all(_same_sentinel(first, other) for other in no_data_list[1:]):
            agreed = first
    return agreed


def _same_sentinel(left: float, right: float) -> bool:
    """True when two no-data values mean the same thing, NaN included.

    Args:
        left: One band's sentinel.
        right: Another band's sentinel.

    Returns:
        bool: True when they agree. Two NaNs agree, which `==` denies and a
            `set` answers only when they happen to be the same object.

    Examples:
        - Equal numbers agree, different ones do not:
            ```python
            >>> from pyramids_lazy.raster.zarr import _same_sentinel
            >>> _same_sentinel(-9999.0, -9999.0), _same_sentinel(-9999.0, 0.0)
            (True, False)

            ```
        - Two separately built NaNs agree, where `==` would say otherwise:
            ```python
            >>> from pyramids_lazy.raster.zarr import _same_sentinel
            >>> _same_sentinel(float("nan"), float("nan"))
            True

            ```
    """
    both_nan = _is_nan(left) and _is_nan(right)
    return both_nan or left == right


def _is_nan(value: float) -> bool:
    """True when `value` is a float NaN, without raising on anything else.

    Args:
        value: Any no-data value.

    Returns:
        bool: True only for a float NaN.

    Examples:
        - NaN is, a number and `None` are not:
            ```python
            >>> from pyramids_lazy.raster.zarr import _is_nan
            >>> _is_nan(float("nan")), _is_nan(0.0), _is_nan(None)
            (True, False, False)

            ```
    """
    return isinstance(value, float) and math.isnan(value)


def _representable(sentinel: float, dtype: str) -> bool:
    """True when `sentinel` survives the round trip into `dtype`.

    A value the band's dtype cannot hold must not be declared as its no-data.
    The limits are where that began: `_metadata_dict` used to carry the sentinel
    as a `float`, and `float(2**63 - 1)` rounds *up* to `2**63`, which `int64`
    cannot hold -- promoting it into zarr's `fill_value` raised `OverflowError`
    and a store that used to be writable could not be written at all.

    :func:`_json_sentinel` now keeps such a value an exact `int` instead of
    rounding it, so the int64 limit reaches `fill_value` intact and this is no
    longer the guard that catches it. What remains for it is a sentinel that
    genuinely does not fit -- fractional on an integer band, or out of its range
    -- including a `float` that arrives already rounded.

    Args:
        sentinel: The candidate no-data, as :func:`_json_sentinel` wrote it: a
            `float`, or an `int` where `float` would have rounded.
        dtype: The band's numpy dtype name.

    Returns:
        bool: True when the value can be stored in `dtype` unchanged, so it is
            safe to declare as `fill_value`. False means the attribute still
            carries it and only the zarr field is left off -- `from_zarr` reads
            the attribute, so nothing is lost for pyramids' own reader.

    Examples:
        - An ordinary sentinel on a float band round-trips:
            ```python
            >>> from pyramids_lazy.raster.zarr import _representable
            >>> _representable(-9999.0, "float32")
            True

            ```
        - An already-rounded int64 maximum does not: the rounded value is out
          of range:
            ```python
            >>> from pyramids_lazy.raster.zarr import _representable
            >>> _representable(float(2**63 - 1), "int64")
            False

            ```
        - The same limit kept exact does, which is how `_json_sentinel` hands
          it over:
            ```python
            >>> from pyramids_lazy.raster.zarr import _representable
            >>> _representable(2**63 - 1, "int64")
            True

            ```
        - A sentinel an integer band can hold is fine:
            ```python
            >>> from pyramids_lazy.raster.zarr import _representable
            >>> _representable(-9999.0, "int32")
            True

            ```
    """
    representable = True
    try:
        as_dtype = np.dtype(dtype)
    except TypeError:
        as_dtype = None
    if as_dtype is not None and np.issubdtype(as_dtype, np.integer):
        info = np.iinfo(as_dtype)
        representable = (
            float(sentinel).is_integer()
            and info.min <= sentinel <= info.max
            and int(sentinel) == sentinel
        )
    return representable


def _json_sentinel(value: float) -> float | int:
    """The sentinel as a JSON number, exact even where `float` cannot hold it.

    The attributes are JSON, so the sentinel used to be coerced with `float()`
    on the way in. Above 2**53 that is lossy for a 64-bit integer band, and the
    coerced value is no longer only the attribute's: it is what reaches zarr's
    own `fill_value`, which is what GDAL reads. An int64 sentinel of
    `9007199254740993` therefore reached disk as `9007199254740992`, so every
    reader -- GDAL, `from_zarr`, any CF-aware one -- was told the store's
    no-data is a number one away from the one the source declares. Masking a
    read of it blanks the genuine `9007199254740992` cells and leaves the real
    sentinel unmasked.

    JSON numbers are not floats, so an integer sentinel needs no coercion at
    all. `float()` is still applied wherever it is lossless, which leaves every
    ordinary sentinel (`-9999`, `255`, `65535`) spelled exactly as before; only
    a value `float` would round is kept as an `int`.

    Args:
        value: One band's no-data, as `Dataset.no_data_value` reports it -- a
            Python/NumPy integer for an integer band, a float otherwise.

    Returns:
        float | int: The same number, written the way JSON can hold it exactly.

    Examples:
        - An ordinary sentinel is a float, whichever type it arrived as:
            ```python
            >>> from pyramids_lazy.raster.zarr import _json_sentinel
            >>> _json_sentinel(-9999), _json_sentinel(-9999.0)
            (-9999.0, -9999.0)

            ```
        - One `float` cannot hold stays an exact integer:
            ```python
            >>> from pyramids_lazy.raster.zarr import _json_sentinel
            >>> _json_sentinel(9007199254740993)
            9007199254740993

            ```
        - Including the int64 maximum, which `float` rounds up out of range:
            ```python
            >>> import numpy as np
            >>> from pyramids_lazy.raster.zarr import _json_sentinel
            >>> _json_sentinel(np.int64(2**63 - 1)) == 2**63 - 1
            True

            ```
    """
    coerced: float | int = float(value)
    if isinstance(value, (int, np.integer)) and int(coerced) != int(value):
        coerced = int(value)
    return coerced


def _metadata_dict(ds: Dataset) -> dict[str, Any]:
    """Return the standard CRS / GeoTransform geobox attr dict for the store.

    The attributes describe the array that is actually written, not the source's
    storage. `write_dataset_to_zarr` writes the physical values `read_array`
    returns, and this metadata has no `scale_factor` / `add_offset`, so a source
    with any CF-packed band is recorded materialised: `dtype` is `float64` and
    every band's no-data is its sentinel in physical units
    (`Analysis._physical_no_data`), the number the written gaps really hold. An
    unpacked source is described as it is stored.

    Args:
        ds: The dataset about to be serialised, read for its CRS, geotransform,
            per-band no-data, packing, band names, dtype and shape.

    Returns:
        dict[str, Any]: The attributes to stamp on the store's root group and
            on its `data` array. `spatial_ref`, `GeoTransform` and `epsg` place
            the raster; `band_names`, `dtype` (the written one) and `shape`
            describe it; and the no-data appears in up to two spellings, in the
            units of the written values. `no_data_value` is always
            present and always the full per-band list — pyramids' own key, and
            what `from_zarr` reads back. `_FillValue` is the CF / GeoZarr key,
            read by xarray and other CF-aware readers, and it is also what
            :func:`write_dataset_to_zarr` copies into the array's own
            `fill_value` — the field GDAL's Zarr driver actually reads. It is
            added only when every band names the same sentinel, because one
            Zarr array holds them all and a single value cannot honestly stand
            for two. Where the bands disagree it is omitted, which leaves
            `fill_value` at zarr's default of 0 and GDAL reporting `0.0`: not a
            store with no no-data, but one whose no-data is a value the bands
            never agreed on. `from_zarr` reads the per-band list regardless.

    Examples:
        - Bands that agree carry both spellings, so pyramids and GDAL read the
          same sentinel out of the store:
            ```python
            >>> import numpy as np
            >>> from pyramids.base.georeference import GeoReference
            >>> from pyramids.dataset import Dataset
            >>> from pyramids_lazy.raster.zarr import _metadata_dict
            >>> geo_ref = GeoReference(top_left_corner=(0, 0), cell_size=0.1, epsg=4326)
            >>> agreed = Dataset.from_array(
            ...     np.zeros((2, 4, 4), "float32"), geo_ref=geo_ref, no_data_value=-9999.0
            ... )
            >>> meta = _metadata_dict(agreed)
            >>> meta["no_data_value"], meta["_FillValue"]
            ([-9999.0, -9999.0], -9999.0)

            ```
        - Bands that disagree keep the per-band list and drop the single-valued
          key, rather than promoting one band's sentinel over the other's:
            ```python
            >>> import numpy as np
            >>> from pyramids.base.georeference import GeoReference
            >>> from pyramids.dataset import Dataset
            >>> from pyramids_lazy.raster.zarr import _metadata_dict
            >>> geo_ref = GeoReference(top_left_corner=(0, 0), cell_size=0.1, epsg=4326)
            >>> mixed = Dataset.from_array(
            ...     np.zeros((2, 4, 4), "float32"), geo_ref=geo_ref, no_data_value=[-9999.0, 0.0]
            ... )
            >>> _metadata_dict(mixed)["no_data_value"]
            [-9999.0, 0.0]
            >>> "_FillValue" in _metadata_dict(mixed)
            False

            ```
        - A packed source is described as the physical `float64` array written for
          it, its sentinel in the same units:
            ```python
            >>> import numpy as np
            >>> from pyramids.base.georeference import GeoReference
            >>> from pyramids.dataset import Dataset
            >>> from pyramids_lazy.raster.zarr import _metadata_dict
            >>> geo_ref = GeoReference(top_left_corner=(0, 0), cell_size=0.1, epsg=4326)
            >>> packed = Dataset.from_array(
            ...     np.array([[100, -9999]], dtype="int16"), geo_ref=geo_ref, no_data_value=-9999
            ... )
            >>> packed.bands.scale = [0.5]
            >>> meta = _metadata_dict(packed)
            >>> meta["dtype"], meta["no_data_value"], meta["_FillValue"]
            ('float64', [-4999.5], -4999.5)

            ```
    """
    # A geostationary (and other no-EPSG) CRS has `.epsg is None`; carry it
    # through the WKT `spatial_ref` and record epsg 0 (the geobox convention for
    # "no authority code") so `to_zarr` does not crash on `int(None)` (#706).
    epsg_code = int(ds.epsg) if ds.epsg else 0
    # For an EPSG-coded dataset, emit the canonical EPSG WKT (derived from the code); a no-EPSG CRS
    # (e.g. geostationary) carries its own `.crs` WKT so its `spatial_ref` is preserved.
    crs_wkt = sr_from_epsg(epsg_code).ExportToWkt() if ds.epsg else (ds.crs or "")
    # Describe what is actually written, not what the source stores. `to_zarr` writes
    # the physical values `read_array` returns, and pyramids' Zarr metadata has no
    # channel for `scale_factor` / `add_offset` -- so a packed source is materialised
    # (rule 2): its sentinel and its dtype are the ones the array really holds. Recording
    # the stored `-9999` over an array whose gaps hold `-98.49` made the gap read back
    # as data, and recording `int16` over a `float64` array misdescribed every value.
    packed = any(
        not _is_identity_packing(*ds._effective_packing(index))
        for index in range(ds.band_count)
    )
    nodata_tuple = (
        tuple(ds.analysis._physical_no_data(index) for index in range(ds.band_count))
        if packed
        else ds.no_data_value
    )
    written_dtype = np.dtype("float64") if packed else np.dtype(ds.numpy_dtype[0])
    # Written the way JSON can hold it exactly: `float` for everything it can
    # represent, an `int` only where it would round. A plain `float()` here cost
    # an int64 sentinel above 2**53 its last digit, and since this value is also
    # what reaches zarr's `fill_value`, that rounded number became the one GDAL
    # reports. `_representable` below is the remaining guard, for a sentinel the
    # band's dtype genuinely cannot hold.
    no_data_list = [None if v is None else _json_sentinel(v) for v in nodata_tuple]
    # `no_data_value` is pyramids' own per-band list and only pyramids reads it.
    # `_FillValue` is the CF/GeoZarr spelling, for xarray and other CF-aware
    # readers -- GDAL's Zarr driver ignores the attribute and reads the array
    # metadata's own `fill_value`, which `write_dataset_to_zarr` sets from this
    # key. Without it that field keeps zarr's default of 0, so
    # `Dataset.read_file(store.zarr)` reported **0.0** -- an ordinary value of
    # every numeric type -- and masking a store read that way blanked every
    # genuinely-zero cell. One array holds every band, so a single sentinel can
    # only describe one the bands agree on; where they differ it is left off,
    # and `from_zarr` still recovers the full list from `no_data_value`.
    agreed = _agreed_sentinel(no_data_list)
    metadata = {
        "spatial_ref": crs_wkt,
        "GeoTransform": " ".join(str(v) for v in ds.geotransform),
        "epsg": epsg_code,
        "no_data_value": no_data_list,
        "band_names": list(ds.band_names) if ds.band_names else [],
        "dtype": str(written_dtype),
        "shape": [int(ds.band_count), int(ds.rows), int(ds.columns)],
    }
    if agreed is not None and _representable(agreed, str(written_dtype)):
        metadata["_FillValue"] = agreed
    return metadata


def _read_array_lazily(ds: Any, read_chunks: Any) -> Any:
    """Read `ds` as a chunked array, honouring a subclass that overrides ``read_array``.

    A plain ``Dataset`` is read through ``ds.io.read_array``: core 0.83.0 deprecated the flat
    ``Dataset.read_array`` (pyramids-core#1647) and core 0.90.0 removed it (pyramids-core#1838). Both
    lookups below tolerate the missing method, because the supported cores span the removal.

    ``NetCDF`` *overrides* ``read_array``, and that override is neither deprecated nor removed, so a
    ``NetCDF`` object keeps its own method. The two are not interchangeable: on a container opened in
    the default multidimensional mode the override raises an error that points to ``get_variable``,
    where the accessor raises a bare ``IndexError``, and for a file opened in classic mode the two can
    return a variable in different shapes. The exception is a classic-mode file that holds bands
    itself: it is a raster with no variable to name, which the override's lazy read requires, so it is
    read through the accessor.

    Args:
        ds: The ``Dataset`` (or ``NetCDF`` variable) to read.
        read_chunks: The chunk spec to pass through to ``read_array``.

    Returns:
        Any: The array ``read_array`` returned, lazy when the backing reader is.
    """
    from pyramids.dataset import Dataset

    inherits_core_read_array = getattr(type(ds), "read_array", None) is getattr(
        Dataset, "read_array", None
    )
    reads_as_raster = inherits_core_read_array or (
        ds.band_count > 0 and not ds.is_subset
    )
    reader = ds.io.read_array if reads_as_raster else ds.read_array
    return reader(chunks=read_chunks)


def _build_dask_array(ds: Dataset, chunks: Any) -> Any:
    """Wrap `ds` as the `dask.array.Array` to store, normally `(bands, rows, cols)`.

    A 2-D read gets a leading axis of length 1, added lazily via
    :meth:`dask.array.Array.reshape`, so :func:`read_dataset_from_zarr` can
    reconstruct without a branch on single- vs multi-band. A 4-D NetCDF
    variable keeps its own dimensions, so the store does not lose how the bands
    split over them; the reader folds them back into bands.
    """
    import_dask(_DASK_MISSING)
    import dask.array as da

    is_band_tuple = isinstance(chunks, tuple) and len(chunks) == 3
    read_chunks: Any = "auto" if chunks is None else chunks
    if is_band_tuple:
        # The read takes one entry per axis, and a single band can come back without a band axis.
        read_chunks = chunks[-_read_array_lazily(ds, "auto").ndim :]

    arr = _read_array_lazily(ds, read_chunks)
    if not is_lazy(arr):
        arr = da.from_array(np.asarray(arr), chunks="auto")
    if arr.ndim == 2:
        arr = arr.reshape((1, *arr.shape))
    if is_band_tuple:
        arr = arr.rechunk(chunks)
    return arr


def write_dataset_to_zarr(
    ds: Dataset,
    store: str | Path | Any,
    *,
    compute: bool = True,
    mode: str = "w",
    chunks: Any = "auto",
    storage_options: dict[str, Any] | None = None,
    compressor: Any = "auto",
    overview_factors: list[int] | None = None,
    overview_resampling: str = "average",
) -> Any:
    """Serialise `ds` to a Zarr store.

    Writes the `(bands, rows, cols)` dask array to `<store>/data`
    (a 4-D NetCDF variable keeps its four dimensions) and persists the
    pyramids geobox metadata as attributes on both the root group and the
    array. On `compute=False` the data write
    and the attribute write are bundled into a single
    :class:`dask.delayed.Delayed` so calling `.compute()` finalizes
    everything atomically.

    The `data` array is read with `read_array(chunks=...)`, so it holds
    physical values: a CF-packed band is unpacked. The store has no channel for
    `scale_factor` / `add_offset`, so such a source is written materialised --
    `float64` values, and a no-data (`no_data_value`, `_FillValue` and the
    array's `fill_value`) in the same physical units; see :func:`_metadata_dict`.

    Args:
        ds: Source :class:`~pyramids.dataset.Dataset`.
        store: Target store — a path, a fsspec URL (`s3://...`), or
            any :class:`zarr.storage.Store` instance.
        compute: `True` (default) triggers the write immediately and
            returns `None`. `False` returns a
            :class:`dask.delayed.Delayed`.
        mode: Zarr open mode. `"w"` (default) replaces the raster already in the
            store, including its overview levels, and keeps any other array;
            `"a"` raises if the store already has a `data` array.
        chunks: Chunk shape of the `data` array. A `(bands, rows, cols)` tuple
            works for any source except a 4-D NetCDF variable. `"auto"`
            (default) respects the on-disk block shape; any other form is
            forwarded to `read_array`.
        storage_options: fsspec options for cloud stores.
        compressor: Zarr codec(s) for the `data` array. `"auto"` (default) keeps
            zarr's default codec; pass a zarr-v3 codec / list to override, or
            `None` for an uncompressed array.
        overview_factors: Downsample factors (e.g. `[2, 4, 8]`) written as extra
            `data_<factor>` arrays plus a `multiscales` attribute. Built through
            `Dataset.create_overviews`, so they need `compute=True` and a dataset
            that can hold overviews.
        overview_resampling: GDAL resampling for those levels, `"average"` by
            default.

    Returns:
        `None` on `compute=True`; a :class:`dask.delayed.Delayed`
        on `compute=False`.

    Raises:
        OverviewTargetError: `overview_factors` was given and `ds` cannot hold
            overviews — a plain VRT whose description is not a path. Taken pre-flight,
            so nothing is written, and ahead of the `compute` check, so the target the
            caller cannot fix is reported before the argument they can.
        ValueError: `overview_factors` was given with `compute=False`.

    Examples:
        - Round-trip a small Dataset through Zarr (requires zarr + dask,
          pyramids-lazy dependencies):
            ```python
            >>> import tempfile  # doctest: +SKIP
            >>> from pathlib import Path  # doctest: +SKIP
            >>> import numpy as np  # doctest: +SKIP
            >>> from pyramids.dataset import Dataset, GeoReference  # doctest: +SKIP
            >>> from pyramids_lazy.raster.zarr import write_dataset_to_zarr  # doctest: +SKIP
            >>> arr = np.arange(16, dtype=np.float32).reshape(4, 4)  # doctest: +SKIP
            >>> ds = Dataset.from_array(
            ...     arr,
            ...     geo_ref=GeoReference(
            ...         top_left_corner=(0.0, 4.0), cell_size=1.0, epsg=4326
            ...     ),
            ... )  # doctest: +SKIP
            >>> store = Path(tempfile.mkdtemp()) / "ds.zarr"  # doctest: +SKIP
            >>> write_dataset_to_zarr(ds, str(store)) is None  # doctest: +SKIP
            True

            ```
    """
    _require_zarr()
    if overview_factors and ds.io._has_nowhere_for_an_overview_sidecar():
        # Refuse before writing anything. The pyramid is built after the base array and
        # the metadata are committed, so letting this surface from `_write_overview_levels`
        # would leave a store that looks written but carries no `multiscales`.
        #
        # Ahead of the `compute` check for the same reason `recreate_overviews` puts its
        # target check ahead of the argument validation: passing `compute=True` still
        # leaves this dataset refused, so reporting the fixable argument first would send
        # the caller round a loop that cannot end in a written pyramid.
        raise OverviewTargetError(ds.io._no_sidecar_message())
    if overview_factors and not compute:
        raise ValueError("overview_factors requires compute=True")
    arr = _build_dask_array(ds, chunks)
    metadata = _metadata_dict(ds)
    resolved_store = _resolve_store(store, storage_options)

    codec_kwargs = normalize_compressors(compressor)
    # The sentinel goes in the array metadata's own `fill_value`, not only in
    # the attributes. Zarr defaults it to 0, and 0 is an ordinary value of every
    # numeric type -- GDAL's Zarr driver reads that field, so
    # `Dataset.read_file(store.zarr)` reported a no-data of 0.0 and masking such
    # a read blanked every genuinely-zero cell. `no_data_value` in the
    # attributes is pyramids' own spelling and only `from_zarr` reads it.
    fill_kwargs = (
        {"fill_value": metadata["_FillValue"]} if "_FillValue" in metadata else {}
    )
    write_result = arr.to_zarr(
        resolved_store,
        component="data",
        overwrite=(mode == "w"),
        compute=compute,
        **codec_kwargs,
        **fill_kwargs,
    )
    if compute:
        _finalize_metadata(resolved_store, metadata)
        if overview_factors:
            _write_overview_levels(
                ds,
                resolved_store,
                sorted(overview_factors),
                overview_resampling,
                metadata,
            )
        result: Any = None
    else:
        import_dask(_DASK_MISSING)
        import dask

        result = dask.delayed(_finalize_after_write)(
            write_result, resolved_store, metadata
        )
    return result


def _write_overview_levels(
    ds: Dataset,
    resolved_store: Any,
    factors: list[int],
    resampling: str,
    metadata: dict[str, Any],
) -> None:
    """Write decimated pyramid levels + a ``multiscales`` attr (FR-7).

    Builds GDAL overviews on ``ds`` (reusing its resampling), then writes each
    decimated level as a ``data_<factor>`` array in the group and records a root
    ``multiscales`` attribute (OGC / OME-Zarr v0.4) listing every level's path
    and its ``coordinateTransformations`` scale (including the base ``data``
    level with scale ``[1, 1, 1]``). Each level's geobox is the base CRS/origin
    with the cell size scaled by its factor, recoverable on read via
    :func:`read_dataset_from_zarr(level=...)`.
    """
    zarr = _require_zarr()
    ds.io.create_overviews(resampling, list(factors))
    root = zarr.open_group(resolved_store, mode="a")
    band_count = int(ds.band_count)
    datasets_meta: list[dict[str, Any]] = [
        {
            "path": "data",
            "coordinateTransformations": [
                {"type": "scale", "scale": [1.0, 1.0, 1.0]},
            ],
        }
    ]
    for ov_index, factor in enumerate(factors):
        # Each level in the units the base array is in. GDAL builds the overviews from
        # the stored counts, so a packed band's levels come back as counts, while `data`
        # and the metadata beside it describe physical `float64`: a level read back
        # `[45, 65, 85]` where `data` read `[0, 5, 10]`, and the physical fill was cast
        # into the counts' integer type. CF packing is affine, so unpacking the averaged
        # counts equals averaging the physical values.
        levels = [
            np.asarray(
                apply_unpack(
                    np.asarray(
                        ds.raster.GetRasterBand(b + 1)
                        .GetOverview(ov_index)
                        .ReadAsArray()
                    ),
                    *ds._effective_packing(b),
                )
            )
            for b in range(band_count)
        ]
        level_arr = np.stack(levels, axis=0)
        name = f"data_{int(factor)}"
        za = root.create_array(
            name,
            shape=level_arr.shape,
            dtype=level_arr.dtype,
            dimension_names=("band", "y", "x"),
            overwrite=True,
            # Same reason as the base array: a level read through GDAL would
            # otherwise report the zarr default of 0 as its no-data.
            **(
                {"fill_value": metadata["_FillValue"]}
                if "_FillValue" in metadata
                else {}
            ),
        )
        za[...] = level_arr
        za.attrs["_ARRAY_DIMENSIONS"] = ["band", "y", "x"]
        za.attrs["grid_mapping"] = "spatial_ref"
        za.attrs["overview_factor"] = int(factor)
        # Carry the base nodata + band-name lists onto each level so a level
        # read preserves them instead of falling back to defaults (M2).
        if "no_data_value" in metadata:
            za.attrs["no_data_value"] = metadata["no_data_value"]
        if "_FillValue" in metadata:
            za.attrs["_FillValue"] = metadata["_FillValue"]
        if "band_names" in metadata:
            za.attrs["band_names"] = metadata["band_names"]
        datasets_meta.append(
            {
                "path": name,
                "coordinateTransformations": [
                    {"type": "scale", "scale": [1.0, float(factor), float(factor)]}
                ],
            }
        )
    # OGC / OME-Zarr "multiscales" convention — a LIST of multiscale objects,
    # each with `axes` + `datasets[].coordinateTransformations`. GDAL's Zarr v3
    # driver reads this and exposes the lower-resolution datasets as overviews
    # on the base array via GetOverview()/band overview API (H1).
    root.attrs["multiscales"] = [
        {
            "version": "0.4",
            "name": "pyramids",
            "type": resampling,
            "axes": [
                {"name": "band", "type": "channel"},
                {"name": "y", "type": "space"},
                {"name": "x", "type": "space"},
            ],
            "datasets": datasets_meta,
        }
    ]
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="Consolidated metadata is currently not part"
        )
        zarr.consolidate_metadata(resolved_store)


def drop_replaced_metadata(resolved_store: Any) -> None:
    """Remove what a store still records about the raster or cube just overwritten.

    Overwriting replaces only the `data` array. Three things of the old one stay behind:

    - The consolidated metadata, zarr's cached copy of every array's metadata. The
      finalize step opens the group through it, so saving the attributes would also put
      the old shape, dtype, chunks, codec and `fill_value` back on the new array.
    - The `data_<factor>` overview levels, which would be read as levels of the new
      raster. They are recognised by the `overview_factor` attribute that every release
      writes, so other arrays in the group are kept whatever their name.
    - A cube's `time_length` and `pyramids_file_list`, which only a cube write replaces.
      `DatasetCollection.from_zarr` trusts `time_length` over the shape of the array.

    Call it after the `data` array is written and before its metadata is finalized.

    Args:
        resolved_store: The store, as returned by `_resolve_store`.

    Examples:
        - An overview level is removed, another array in the group is kept:
            ```python
            >>> import zarr
            >>> from pyramids_lazy.raster.zarr import drop_replaced_metadata
            >>> store = zarr.storage.MemoryStore()
            >>> root = zarr.create_group(store)
            >>> level = root.create_array("data_2", shape=(1, 4, 4), dtype="float32")
            >>> level.attrs["overview_factor"] = 2
            >>> quality = root.create_array("data_quality", shape=(4,), dtype="int16")
            >>> drop_replaced_metadata(store)
            >>> sorted(zarr.open_group(store, mode="r").array_keys())
            ['data_quality']

            ```
    """
    zarr = _require_zarr()
    root = zarr.open_group(resolved_store, mode="a", use_consolidated=False)
    levels = [name for name, array in root.arrays() if "overview_factor" in array.attrs]
    for name in levels:
        del root[name]
    stale = {"time_length", "pyramids_file_list"}
    if levels:
        stale.add("multiscales")
    # `put`, not `del`: zarr 3.0.5 silently keeps a deleted attribute.
    root.attrs.put({key: val for key, val in root.attrs.items() if key not in stale})
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="Consolidated metadata is currently not part"
        )
        zarr.consolidate_metadata(resolved_store)


def _finalize_metadata(resolved_store: Any, metadata: dict[str, Any]) -> None:
    """Write the geobox + pyramids attrs onto a freshly-written Zarr store.

    Keeps the pyramids round-trip attrs (nodata / band_names / dtype / shape) on
    the ``data`` array, and adds the GeoZarr ``spatial_ref`` grid mapping plus
    1-D ``x`` / ``y`` coords so the store is auto-georeferenced by standard
    GeoZarr readers.
    """
    drop_replaced_metadata(resolved_store)
    _, rows, cols = (int(v) for v in metadata["shape"])
    finalize_zarr_metadata(
        resolved_store,
        root_attrs={"pyramids_zarr_version": ZARR_SCHEMA_VERSION},
        data_attrs=metadata,
        epsg=int(metadata["epsg"]),
        geotransform=tuple(float(v) for v in metadata["GeoTransform"].split()),
        crs_wkt=metadata["spatial_ref"],
        rows=rows,
        cols=cols,
        dims=["band", "y", "x"],
    )


def _finalize_after_write(
    data_result: Any, resolved_store: Any, metadata: dict[str, Any]
) -> None:
    """Run :func:`_finalize_metadata` AFTER the data write completes.

    Wrapping both in one :func:`dask.delayed` makes the dependency explicit:
    the metadata write cannot start until ``data_result`` is materialised, so
    there is no race between the data writer and the attribute writer. Mirrors
    :func:`pyramids.dataset.collection._finalize_after_write`.
    """
    del data_result  # consumed as a dependency only
    _finalize_metadata(resolved_store, metadata)


def _read_data_array(
    resolved_store: Any, zarr_array: Any, chunks: Any, *, component: str = "data"
) -> np.typing.NDArray:
    """Read the ``data`` array — eagerly, or via a parallel chunked dask read.

    With ``chunks=None`` (default) the array is read in one synchronous
    ``zarr_array[:]``. With ``chunks`` given, the read goes through
    :func:`dask.array.from_zarr` so a (possibly remote) store is fetched in
    parallel chunks; the result is still materialised to NumPy because pyramids
    Datasets are GDAL-backed. For lazy, larger-than-RAM block processing call
    :meth:`Dataset.io.read_array(chunks=...)` on the returned dataset.

    A 4-D NetCDF variable is stored in its own dimensions, beside a ``shape``
    attribute that holds its ``(bands, rows, cols)``, and is returned in that
    shape. A :class:`DatasetCollection` cube is 4-D too but has no such
    attribute, so it keeps its shape and :class:`Dataset` refuses it.
    """
    shape = zarr_array.shape
    if len(shape) > 3:
        shape = tuple(zarr_array.attrs.get("shape", shape))
    if chunks is None:
        return np.asarray(zarr_array[:]).reshape(shape)
    import_dask(_DASK_MISSING)
    import dask.array as da

    lazy = da.from_zarr(resolved_store, component=component).reshape(shape)
    if isinstance(chunks, tuple):
        lazy = lazy.rechunk(chunks)
    return as_numpy(lazy)


def _resolve_data_array_name(root: Any, level: int, data_name: str | None) -> str:
    """Resolve which array in the Zarr group to read.

    For ``level != 1`` requires the matching ``data_<level>`` overview to exist
    (FR-7). Otherwise honours an explicit ``data_name`` or falls back to the
    foreign-store auto-detection (FR-8).
    """
    if level != 1:
        resolved = f"data_{int(level)}"
        if resolved not in root:
            raise KeyError(
                f"overview level {level} not found in store (no '{resolved}' "
                f"array); write it with to_zarr(overview_factors=[...])"
            )
        return resolved
    if data_name is None:
        return detect_data_var(root)
    return data_name


def _scale_geotransform(base_gt: tuple, level: int) -> tuple:
    """Scale a base GeoTransform by a pyramid level (origin fixed).

    The level applies equally to both axes, matching the single `scale` written
    per level into the `multiscales` coordinateTransformations by
    `_write_overview_levels`; the two must stay in step.

    Rotation terms scale with their matching axis rather than being zeroed, so a
    skewed grid survives the round-trip.
    """
    if level == 1:
        scaled = base_gt
    else:
        scaled = tuple(GeoTransform(*base_gt).scaled(level, level))
    return scaled


def _normalize_no_data(attrs: dict[str, Any]) -> Any:
    """Round-trip the per-band no-data list, preserving "no no-data set" as ``None``.

    The old code took band 0 only and turned ``None`` into ``-9999``; this helper
    keeps the full list when any band carries a value, else returns ``None``.
    """
    no_data_list = attrs.get("no_data_value")
    if no_data_list and any(v is not None for v in no_data_list):
        return list(no_data_list)
    return None


def read_dataset_from_zarr(
    store: str | Path | Any,
    *,
    chunks: Any = None,
    storage_options: dict[str, Any] | None = None,
    level: int = 1,
    data_name: str | None = None,
) -> Dataset:
    """Open a pyramids-written Zarr store and materialise a :class:`Dataset`.

    A store written from a 4-D NetCDF variable is returned as its bands, e.g.
    ``(12, 5, 6)`` for ``(4, 3, 5, 6)``. To keep the four dimensions, open it
    with :meth:`DatasetCollection.from_zarr`.

    Args:
        store: Input store — path / fsspec URL / :class:`zarr.storage.Store`.
        level: Pyramid downsample factor to read (FR-7). ``1`` (default) reads
            the full-resolution ``data`` array; pass a factor written via
            ``to_zarr(overview_factors=...)`` (e.g. ``2``, ``4``) to read that
            decimated overview level instead, with its cell size scaled by the
            factor.
        data_name: Explicit name of the data array in the group. ``None``
            (default) auto-detects (prefers ``"data"`` then a ``grid_mapping``
            attr then the highest-dim non-coord array); pass a name when reading
            a foreign GeoZarr store that has multiple candidate arrays and the
            auto-detect picks the wrong one.
        chunks: When given (a 3-tuple ``(bands, rows, cols)`` or ``"auto"``),
            the ``data`` array is read through :func:`dask.array.from_zarr` so a
            (possibly remote) store is fetched in **parallel chunks** rather than
            one synchronous read. ``None`` (default) reads eagerly. The returned
            Dataset is GDAL-backed either way; for lazy block processing call
            :meth:`Dataset.io.read_array(chunks=...)` on it.
        storage_options: fsspec storage options.

    Returns:
        Dataset: The reconstructed dataset.

    Examples:
        - Read a store that was written with :func:`write_dataset_to_zarr`
          and check the recovered shape (requires zarr + dask,
          pyramids-lazy dependencies):
            ```python
            >>> import tempfile  # doctest: +SKIP
            >>> from pathlib import Path  # doctest: +SKIP
            >>> import numpy as np  # doctest: +SKIP
            >>> from pyramids.dataset import Dataset, GeoReference  # doctest: +SKIP
            >>> from pyramids_lazy.raster.zarr import (
            ...     read_dataset_from_zarr, write_dataset_to_zarr,
            ... )  # doctest: +SKIP
            >>> arr = np.arange(16, dtype=np.float32).reshape(4, 4)  # doctest: +SKIP
            >>> src = Dataset.from_array(
            ...     arr,
            ...     geo_ref=GeoReference(
            ...         top_left_corner=(0.0, 4.0), cell_size=1.0, epsg=4326
            ...     ),
            ... )  # doctest: +SKIP
            >>> store = Path(tempfile.mkdtemp()) / "ds.zarr"  # doctest: +SKIP
            >>> write_dataset_to_zarr(src, str(store))  # doctest: +SKIP
            >>> recovered = read_dataset_from_zarr(str(store))  # doctest: +SKIP
            >>> (recovered.rows, recovered.columns)  # doctest: +SKIP
            (4, 4)

            ```
    """
    # Local import to avoid a circular dependency at package import time.
    from pyramids.dataset import Dataset

    zarr = _require_zarr()
    resolved_store = _resolve_store(store, storage_options)
    root = zarr.open_group(resolved_store, mode="r")
    data_name = _resolve_data_array_name(root, level, data_name)
    zarr_array = root[data_name]
    arr = _read_data_array(resolved_store, zarr_array, chunks, component=data_name)
    attrs = dict(zarr_array.attrs)
    # CRS / transform come from the GeoZarr grid mapping (default `spatial_ref`);
    # read_geobox derives the transform from x/y when absent and falls back to
    # legacy flat attrs (with a warning). Cell size scales by the pyramid level.
    geobox = read_geobox(root, data_name="data" if "data" in root else data_name)
    geotransform = _scale_geotransform(geobox["geotransform"], level)
    # Dataset.from_array expects 2-D for single-band, 3-D for multi-band;
    # `_read_data_array` returns 3-D for our stores, so squeeze when band_count == 1.
    arr_for_create = arr[0] if (arr.ndim == 3 and arr.shape[0] == 1) else arr
    dataset = Dataset.from_array(
        arr_for_create,
        no_data_value=_normalize_no_data(attrs),
        # The full six-element affine, not a top-left/cell-size pair: that pair
        # cannot express rotation terms or a positive pixel height, so a rotated
        # or south-up store came back silently re-gridded as north-up square.
        geo_ref=GeoReference(
            geo=tuple(float(value) for value in geotransform),
            epsg=geobox_crs(geobox),
        ),
    )
    # Prefer the stored WKT (handles CRSes without an EPSG authority code);
    # the epsg above is only a fallback when no WKT was written (Z-3).
    if geobox["crs_wkt"]:
        dataset.crs = geobox["crs_wkt"]
    dataset.bands.apply_names(attrs.get("band_names"), source="Zarr store")
    return dataset


def classify_zarr_store(
    store: Any, storage_options: dict[str, Any] | None = None
) -> str:
    """Classify a ``.zarr`` store for :meth:`~pyramids.dataset.Dataset.read_file` routing.

    Returns one of:

    - ``"single"`` -- a pyramids-written single-raster GeoZarr store (a 3-D ``data`` array
      beside a ``spatial_ref`` node); route it to
      :meth:`~pyramids.dataset.Dataset.from_zarr`.
    - ``"cube"`` -- a pyramids-written temporal cube (a 4-D ``data`` array beside a
      ``spatial_ref`` node); it is not a single raster.
    - ``"other"`` -- anything else: a foreign / xarray-written store, a plain file that
      merely ends in ``.zarr``, a store that cannot be opened here (e.g. a remote store
      needing credentials this call was not given), or an install without the optional
      ``zarr`` package. The caller should let GDAL handle it.

    This is the backend side of core's ``read_file`` Zarr routing: ``Dataset.read_file`` first
    applies its own cheap, backend-free suffix check and, only for a ``.zarr``, asks the installed
    compute backend to classify it here. Only
    pyramids-written stores are claimed, so a foreign ``.zarr`` GDAL can already read is left to
    GDAL rather than mis-routed. The store is opened read-only for metadata only; any failure to
    open and confirm it -- including the optional ``zarr`` package being absent -- is reported as
    ``"other"`` so the caller falls back to GDAL rather than surfacing an opaque error. This never
    raises for a missing ``zarr``: a zarr-less install reads a ``.zarr`` through GDAL exactly as
    before this routing existed.

    Args:
        store: A ``.zarr`` store -- path / fsspec URL / :class:`zarr.storage.Store`.
        storage_options: fsspec options forwarded to :func:`_resolve_store` for a cloud URL.

    Returns:
        ``"single"``, ``"cube"``, or ``"other"``.

    Examples:
        A pyramids single-raster store classifies as ``"single"`` and a cube as ``"cube"``;
        a foreign or unreadable store as ``"other"`` (all need a real store, so illustrative):

        >>> classify_zarr_store("elevation.zarr")         # doctest: +SKIP
        'single'
        >>> classify_zarr_store("timeseries_cube.zarr")   # doctest: +SKIP
        'cube'
        >>> classify_zarr_store("xarray_export.zarr")      # doctest: +SKIP
        'other'
    """
    try:
        zarr = _require_zarr()
        root = zarr.open_group(_resolve_store(store, storage_options), mode="r")
        # Read the confirming metadata inside the guard too: `.get` / `in` / `.ndim` lazily load
        # child metadata, so a store whose root opens but whose `data` / `spatial_ref` nodes are
        # corrupt or unreadable must also fall back rather than surface an opaque error.
        data = root.get("data", None)
        has_spatial_ref = "spatial_ref" in root
        ndim = getattr(data, "ndim", None)
    except Exception as exc:  # noqa: BLE001
        # Report "other" for any reason the store cannot be opened and confirmed here -- the
        # optional `zarr` package being absent, a plain file, a missing group, credentials this
        # call was not given, or child metadata that raises on access -- so read_file falls back to
        # GDAL (a zarr-less install reads a `.zarr` through GDAL exactly as before this routing
        # existed) rather than surfacing an opaque error. A genuinely corrupted pyramids store also
        # lands here and is handed to GDAL, which raises its own read error; logged for triage.
        logger.debug("classify_zarr_store: %r -> 'other' (%s)", store, exc)
        return "other"
    # A pyramids GeoZarr store always writes the `data` array beside a `spatial_ref` node; a
    # foreign store (other variable names, no spatial_ref) is left for GDAL to read.
    if data is None or not has_spatial_ref:
        return "other"
    if ndim == 4:
        return "cube"
    if ndim == 3:
        return "single"
    return "other"


def is_cube_store(store: Any, storage_options: dict[str, Any] | None = None) -> bool:
    """Whether a pyramids Zarr ``store`` holds a temporal cube rather than a single raster.

    Thin predicate over :func:`classify_zarr_store`: ``True`` only for a pyramids-written 4-D
    ``(time, band, y, x)`` cube (as :meth:`pyramids.dataset.DatasetCollection.to_zarr` writes).
    A single raster, a foreign store, or an unreadable path is ``False``.

    Args:
        store: A ``.zarr`` store -- path / fsspec URL / :class:`zarr.storage.Store`.
        storage_options: fsspec options forwarded to :func:`_resolve_store` for a cloud URL.

    Returns:
        ``True`` for a pyramids cube store; ``False`` otherwise (including a zarr-less install,
        which cannot open the store and so cannot call it a cube).

    Examples:
        A single-raster store is not a cube, while a cube store is (both need a real on-disk
        store, so these are illustrative):

        >>> is_cube_store("single_raster.zarr")      # doctest: +SKIP
        False
        >>> is_cube_store("time_series_cube.zarr")   # doctest: +SKIP
        True

    See Also:
        classify_zarr_store: the three-way classification used for routing.
    """
    return classify_zarr_store(store, storage_options) == "cube"


# Keep the dunder explicit so users importing from the module see the surface.
__all__ = [
    "write_dataset_to_zarr",
    "read_dataset_from_zarr",
    "classify_zarr_store",
    "is_cube_store",
]

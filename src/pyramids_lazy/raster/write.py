"""Store a dask array into a window-addressable raster target (issue #79).

The write counterpart to :func:`pyramids_lazy.raster.read.read_raster_array_lazy`. Core's
``Dataset.io.write_array`` hands a dask-backed array here instead of GDAL (a dask array has no
``.strides``), reaching this through ``require_backend_method`` so a backendless install raises a
branded error rather than leaking GDAL's ``AttributeError`` (serapeum-org/pyramids-core#1774).

The heavy lifting is one :func:`dask.array.store` call driving a
:class:`~pyramids.dataset.engines._write_target.WriteTarget`: dask assigns each computed block into the
target with numpy-style ``__setitem__``, offsetting block positions by ``region``'s absolute cell
offsets. A GDAL dataset handle is not safe for concurrent writes, so the writes are serialised by a
lock -- core passes the dataset's real write mutex (and hands the target itself a ``DummyLock`` so the
two do not self-deadlock); a direct caller that passes ``lock=None`` gets dask's own per-store
serialisation rather than no lock at all.
"""

from __future__ import annotations

from typing import Any

import dask.array as da


def write_raster_array_lazy(
    array: Any,
    target: Any,
    *,
    region: Any = None,
    lock: Any = None,
    compute: bool = True,
) -> Any:
    """Store the dask ``array`` into ``target`` over ``region``.

    Args:
        array: A 2-D dask array (one band). Core refuses a 3-D array before dispatching, since a
            write target addresses a single band.
        target: A window-addressable write view with numpy-style ``__setitem__`` -- core's
            :class:`~pyramids.dataset.engines._write_target.WriteTarget` for one band.
        region: The ``(row_slice, col_slice)`` pair of **absolute** cell offsets into the band to write
            into (singular, unlike :func:`dask.array.store`'s plural ``regions``). ``None`` writes the
            whole array at the band's origin.
        lock: A lock held around every block write. ``None`` lets dask serialise the store with its own
            per-call lock (GDAL handles are not write-concurrent, so writes must never race); core
            passes the dataset's real write mutex here.
        compute: When ``True`` (default) the store runs now and returns ``None``. When ``False`` returns
            the lazy store graph -- a dask collection -- so a caller can fold the write into a larger
            graph and trigger it later with ``.compute()``.

    Returns:
        ``None`` when ``compute=True``; the lazy store graph (a dask collection whose ``.compute()``
        performs the write) when ``compute=False``. Current dask hands back a ``store-map`` array here;
        it is a lazy collection, not a materialised array.
    """
    if region is None:
        region = tuple(slice(0, int(n)) for n in array.shape)
    # `lock=None` -> dask's default per-store serialisation (lock=True); a real lock or `False`
    # passes straight through.
    store_lock = True if lock is None else lock
    return da.store(
        [array], [target], regions=[region], lock=store_lock, compute=compute
    )

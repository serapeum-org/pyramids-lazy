"""The lazy MDArray read lock is keyed by store path, so same-file readers serialise.

Regression guard for the native segfault surfaced by serapeum-org/pyramids-lazy#126's CI (exit 139 in
`osgeo._gdal.OpenMDArray`): `_resolve_lock(None)` used to hand every lazy array a *fresh* `default_lock()`,
so two `CachingFileManager`s opening the same NetCDF/HDF5 store concurrently from dask worker threads (an
unpack graph and a chunked read of the same file) never serialised and raced inside GDAL's non-thread-safe
multidim open. Keying the default lock by path makes same-file readers share one mutex while different files
stay parallel. These assertions are pure (no GDAL, no h5py) and run on every OS.
"""

from __future__ import annotations

import pathlib

import numpy as np
from pyramids.lazy_support import DummyLock, default_lock

from pyramids_lazy.netcdf import array as array_mod
from pyramids_lazy.netcdf.array import _resolve_lock, build_lazy_array


class TestResolveLock:
    """`_resolve_lock` turns the `lock` kwarg plus the store path into a concrete lock object."""

    def test_same_path_shares_one_underlying_mutex(self) -> None:
        """Two default locks for the same path share a mutex, so concurrent opens serialise (#126)."""
        a = _resolve_lock(None, "store/a.nc")
        b = _resolve_lock(None, "store/a.nc")
        assert a.lock is b.lock, (
            "same-path default locks must share one underlying mutex"
        )

    def test_different_paths_do_not_share_a_mutex(self) -> None:
        """Different files get different locks, so reads across files stay parallel."""
        a = _resolve_lock(None, "store/a.nc")
        b = _resolve_lock(None, "store/b.nc")
        assert a.lock is not b.lock, (
            "different-path locks must not serialise against each other"
        )

    def test_a_path_object_is_usable_as_the_key(self) -> None:
        """A `pathlib.Path` works as the key: two default locks for the same Path share a mutex."""
        p = pathlib.Path("store/a.nc")
        a = _resolve_lock(None, p)
        b = _resolve_lock(None, p)
        assert a.lock is b.lock, (
            "a Path key (stringified to the token) must share one mutex"
        )

    def test_no_path_returns_a_fresh_independent_lock(self) -> None:
        """Without a path the pre-fix behaviour holds: each call is an independent lock."""
        assert _resolve_lock(None).lock is not _resolve_lock(None).lock, (
            "no-path locks must be fresh"
        )

    def test_false_disables_locking(self) -> None:
        """`lock=False` is an explicit opt-out: a no-op `DummyLock`, regardless of path."""
        assert isinstance(_resolve_lock(False, "store/a.nc"), DummyLock), (
            "False must yield DummyLock"
        )

    def test_explicit_lock_is_passed_through_unchanged(self) -> None:
        """Any other value is assumed a lock-protocol object and returned as-is, ignoring path."""
        sentinel = object()
        assert _resolve_lock(sentinel, "store/a.nc") is sentinel, (
            "an explicit lock must pass through"
        )


class TestBuildLazyArrayUsesPathKeyedLock:
    """`build_lazy_array` must hand the `CachingFileManager` a lock keyed by the file path.

    Guards the call site `_resolve_lock(lock, path)`: reverting it to `_resolve_lock(lock)` would hand
    the manager a fresh, unkeyed lock — re-opening the #126 segfault — yet leave the `TestResolveLock`
    cases (which call `_resolve_lock` directly) green. This test fails on that revert. The file-opening
    shape probe and the manager are stubbed, so it needs no GDAL/h5py and runs on every OS.
    """

    def test_manager_receives_a_lock_keyed_by_path(self, monkeypatch) -> None:
        """The lock the builder gives the manager shares one mutex with `default_lock(str(path))`."""
        captured: dict[str, object] = {}

        class _SpyManager:
            def __init__(
                self, *args: object, lock: object = None, **kwargs: object
            ) -> None:
                captured["lock"] = lock

        monkeypatch.setattr(
            array_mod,
            "_mdarray_shape_and_dtype",
            lambda path, variable_name: (
                (4, 4),
                np.dtype("float32"),
                (2, 2),
                False,
                False,
            ),
        )
        monkeypatch.setattr(array_mod, "CachingFileManager", _SpyManager)

        build_lazy_array("store/a.nc", "v", chunks=(2, 2), orient=False)

        assert captured["lock"].lock is default_lock("store/a.nc").lock, (
            "build_lazy_array must key the default lock by the store path"
        )

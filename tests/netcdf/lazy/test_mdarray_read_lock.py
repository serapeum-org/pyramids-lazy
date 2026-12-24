"""The lazy MDArray read lock is keyed by store path, so same-file readers serialise.

Regression guard for the native segfault surfaced by serapeum-org/pyramids-lazy#125's CI (exit 139 in
`osgeo._gdal.OpenMDArray`): `_resolve_lock(None)` used to hand every lazy array a *fresh* `default_lock()`,
so two `CachingFileManager`s opening the same NetCDF/HDF5 store concurrently from dask worker threads (an
unpack graph and a chunked read of the same file) never serialised and raced inside GDAL's non-thread-safe
multidim open. Keying the default lock by path makes same-file readers share one mutex while different files
stay parallel. These assertions are pure (no GDAL, no h5py) and run on every OS.
"""

from __future__ import annotations

import pathlib

from pyramids.lazy_support import DummyLock

from pyramids_lazy.netcdf.array import _resolve_lock


class TestResolveLock:
    """`_resolve_lock` turns the `lock` kwarg plus the store path into a concrete lock object."""

    def test_same_path_shares_one_underlying_mutex(self) -> None:
        """Two default locks for the same path share a mutex, so concurrent opens serialise (#125)."""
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
        """Without a path the pre-#125 behaviour holds: each call is an independent lock."""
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

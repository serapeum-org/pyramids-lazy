"""Lazy MDArray chunk reads: which lock they take, and what must happen before they release it.

Regression guard for the native segfault in `osgeo._gdal.OpenMDArray` (exit 139,
serapeum-org/pyramids-lazy#132). All chunks of a lazy array read through one cached GDAL dataset. A chunk
read that destroys its `Group` and `MDArray` after releasing the lock does so while the next thread is
already using that dataset, which can crash the interpreter. The crash depends on timing, so these tests
check the order of events instead: the objects must be gone while the lock is still held.
"""

from __future__ import annotations

import pathlib
import weakref

import numpy as np
import pytest
from pyramids.lazy_support import (
    CachingFileManager,
    DummyLock,
    default_lock,
    gdal_mdarray_open,
)
from pyramids.netcdf import NetCDF

from pyramids_lazy.netcdf import array as array_mod
from pyramids_lazy.netcdf.array import (
    _read_mdarray_chunk,
    _resolve_lock,
    build_lazy_array,
)

NC_PACKED = "tests/data/netcdf/coards__4v__1d2-2d2__scaleoffset__y-asc.nc"


class TestResolveLock:
    """`_resolve_lock` turns the `lock` kwarg plus the store path into a concrete lock object."""

    def test_same_path_shares_one_underlying_mutex(self) -> None:
        """Two default locks for the same path share a mutex, so reads of one file take turns."""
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

    Guards the call site `_resolve_lock(lock, path)`. Reverting it to `_resolve_lock(lock)` would give each
    manager its own lock, and two lazy arrays over one variable would then read one cached dataset under
    different locks. The `TestResolveLock` cases call `_resolve_lock` directly, so they would stay green;
    this test fails on that revert. The file-opening shape probe and the manager are stubbed, so it needs no
    GDAL/h5py and runs on every OS.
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


class _RecordingLock:
    """A context-manager lock that knows whether it is held."""

    def __init__(self) -> None:
        self.held = False

    def __enter__(self) -> _RecordingLock:
        self.held = True
        return self

    def __exit__(self, *exc: object) -> None:
        self.held = False


class TestGdalObjectsAreFreedUnderTheLock:
    """A chunk read destroys its `Group` and `MDArray` before it releases the lock (#132)."""

    @pytest.fixture
    def lock(self) -> _RecordingLock:
        """The lock the reads under test take."""
        return _RecordingLock()

    @pytest.fixture
    def freed_under_lock(self, lock, monkeypatch) -> list[bool]:
        """One entry per GDAL object destroyed: whether the lock was held at that moment."""
        freed: list[bool] = []
        real_open = array_mod.open_mdarray

        def tracking_open(group, name):
            md_arr = real_open(group, name)
            for obj in filter(None, (group, md_arr)):
                weakref.finalize(obj, lambda: freed.append(lock.held))
            return md_arr

        monkeypatch.setattr(array_mod, "open_mdarray", tracking_open)
        return freed

    def test_successful_reads(self, lock, freed_under_lock) -> None:
        """All 7 chunks of a lazy read free both of their objects under the lock."""
        nc = NetCDF.read_file(NC_PACKED)
        try:
            lazy = nc.read_array("z", chunks={"rows": 3}, lock=lock)
            freed_under_lock.clear()  # drop the metadata probe, which uses a private dataset
            lazy.compute(scheduler="synchronous")
        finally:
            nc.close()
        assert freed_under_lock == [True] * 14, (
            f"{freed_under_lock.count(False)} of {len(freed_under_lock)} objects outlived the lock"
        )

    @pytest.mark.parametrize(
        ("name", "start", "error", "message", "opened"),
        [
            ("z", 999, RuntimeError, "arrayStartIdx", 2),
            ("missing", 0, ValueError, "'missing' not found", 1),
        ],
        ids=["read-fails", "variable-not-found"],
    )
    def test_a_read_that_raises(
        self, lock, freed_under_lock, name, start, error, message, opened
    ) -> None:
        """A failed read frees what it opened, even while the caller still holds the exception."""
        manager = CachingFileManager(
            gdal_mdarray_open, NC_PACKED, "read_only", {}, lock=lock
        )
        try:
            with pytest.raises(error, match=message) as excinfo:
                _read_mdarray_chunk(
                    manager, name, [start, 0], [1, 21], np.dtype("float64")
                )
            assert freed_under_lock == [True] * opened, (
                f"the traceback of {excinfo.value!r} kept GDAL objects alive past the lock"
            )
        finally:
            manager.close()

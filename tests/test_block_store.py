"""BlockStore: per-block intermediates across passes of a multi-pass computation (#80).

Pins the three spill policies (``retain`` / ``cache`` / ``evict``), the validation on construction,
the backend factory, and the worker-locality guarantee the issue asks for (a put on one worker and a
get on another under the threaded scheduler). Only numpy and dask are needed, so these run wherever the
backend is installed.
"""

from __future__ import annotations

import dask
import numpy as np
import pytest

from pyramids_lazy.backend import backend
from pyramids_lazy.scheduler.block_store import VALID_MODES, BlockStore

pytestmark = pytest.mark.core


class TestRetain:
    """`retain` keeps per-block arrays in RAM."""

    def test_round_trips_a_block(self):
        """A put then get returns the same array, keyed by the name it was put under."""
        store = BlockStore(mode="retain")
        store.put(0, a=np.array([[1.0, 2.0]]))
        assert store.get(0)["a"].tolist() == [[1.0, 2.0]]

    def test_keeps_multiple_named_arrays_per_block(self):
        """One block can hold several named arrays, each read back independently."""
        store = BlockStore(mode="retain")
        store.put(3, filled=np.array([1.0, 2.0]), labels=np.array([7, 8]))
        got = store.get(3)
        assert got["filled"].tolist() == [1.0, 2.0]
        assert got["labels"].tolist() == [7, 8]

    def test_an_unstored_block_comes_back_empty(self):
        """A block never put returns an empty dict rather than raising."""
        assert BlockStore(mode="retain").get(99) == {}


class TestCache:
    """`cache` spills each array to scratch_dir as a .npy and reads it back."""

    def test_writes_a_npy_per_block_and_reads_back_equal(self, tmp_path):
        """A cached put writes a .npy, and get loads an array equal to the original."""
        store = BlockStore(mode="cache", scratch_dir=tmp_path)
        store.put(0, a=np.array([[1.0, 2.0], [3.0, 4.0]]))
        assert list(tmp_path.glob("block_0_*.npy"))  # a .npy landed on disk
        assert np.array_equal(store.get(0)["a"], np.array([[1.0, 2.0], [3.0, 4.0]]))

    def test_requires_a_scratch_dir(self):
        """`cache` without a scratch_dir raises ValueError at construction."""
        with pytest.raises(ValueError, match="scratch_dir"):
            BlockStore(mode="cache")

    def test_a_missing_block_comes_back_empty(self, tmp_path):
        """A block never written returns an empty dict rather than raising."""
        assert BlockStore(mode="cache", scratch_dir=tmp_path).get(5) == {}

    def test_reput_fully_replaces_the_block_like_retain(self, tmp_path):
        """Re-putting a block with a different name set drops the old names (parity with retain)."""
        store = BlockStore(mode="cache", scratch_dir=tmp_path)
        store.put(0, a=np.array([1.0]), b=np.array([2.0]))
        store.put(0, a=np.array([9.0]))  # no 'b' this time
        got = store.get(0)
        assert set(got) == {"a"}, got  # stale 'b' must not survive the re-put
        assert got["a"].tolist() == [9.0]


class TestEvict:
    """`evict` keeps nothing; get always returns an empty dict."""

    def test_get_returns_empty_dict_after_put(self):
        """Even after a put, evict keeps nothing and get returns an empty dict (no raise)."""
        store = BlockStore(mode="evict")
        store.put(0, a=np.array([[1.0, 2.0]]))
        assert store.get(0) == {}


class TestValidation:
    """Construction rejects an unknown mode."""

    def test_unknown_mode_raises_naming_the_valid_modes(self):
        """An unknown mode raises ValueError naming retain / cache / evict."""
        with pytest.raises(ValueError) as exc:
            BlockStore(mode="hold")
        for valid in VALID_MODES:
            assert valid in str(exc.value)


class TestBackendFactory:
    """`backend.block_store(...)` is the additive, duck-typed entry point."""

    def test_returns_a_block_store(self):
        """The factory builds a BlockStore with the requested mode."""
        store = backend.block_store(mode="retain")
        assert isinstance(store, BlockStore)
        assert store.mode == "retain"


class TestWorkerLocality:
    """A put on one worker is visible to a get on another, under the threaded scheduler."""

    def test_put_then_get_across_threads(self):
        """Phase 1 stores a block; a dependent phase 3 task reads it back under scheduler='threads'."""
        store = backend.block_store(mode="retain")

        def phase1(block_id, block):
            store.put(block_id, filled=block * 2.0)
            return block_id

        def phase3(block_id):
            return store.get(block_id)["filled"]

        produced = dask.delayed(phase1)(0, np.ones((2, 2)))
        consumed = dask.delayed(phase3)(produced)
        result = consumed.compute(scheduler="threads", num_workers=4)
        assert np.array_equal(result, np.full((2, 2), 2.0))

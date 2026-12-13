"""Per-block intermediates across passes of a multi-pass dask computation.

``map_blocks`` and ``map_overlap`` are one pass of one function, so a multi-pass block algorithm -- a
tiled depression fill, a two-pass histogram match, an iterative resample, a connected-component label
join -- has nowhere to park the per-block state phase one produces and phase three consumes.
:class:`BlockStore` is that place. It is a dask-execution concern (where intermediates live between
passes), not a domain one, which is why it sits in the backend rather than in any caller.

Three spill policies:

* ``"retain"`` keeps every block's arrays in RAM;
* ``"cache"`` spills each array to ``scratch_dir`` as a ``.npy`` file and reads it back on demand;
* ``"evict"`` keeps nothing -- :meth:`get` returns an empty dict and the caller recomputes.

Worker locality: the first target is a worker-local store with a shared ``scratch_dir``. Under the
threaded scheduler every worker shares the one in-memory ``retain`` dict; under any scheduler the
``cache`` files are shared through the filesystem. A cluster-wide in-memory store is out of scope.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

#: The spill policies :class:`BlockStore` accepts, named in the error when an unknown one is passed.
VALID_MODES = ("retain", "cache", "evict")


class BlockStore:
    """Stores per-block intermediate arrays so a later pass can read them back.

    Args:
        mode: One of ``"retain"`` (hold in RAM), ``"cache"`` (spill ``.npy`` to ``scratch_dir``) or
            ``"evict"`` (keep nothing). Defaults to ``"evict"``.
        scratch_dir: Directory for spilled ``.npy`` files. Required for ``"cache"`` (it is created if
            absent); ignored by the other modes.

    Raises:
        ValueError: If ``mode`` is not one of :data:`VALID_MODES`, or ``mode="cache"`` is given without
            a ``scratch_dir``.

    Examples:
        >>> import numpy as np
        >>> store = BlockStore(mode="retain")
        >>> store.put(0, filled=np.array([[1.0, 2.0]]))
        >>> store.get(0)["filled"].tolist()
        [[1.0, 2.0]]
        >>> store.get(7)  # a block never stored comes back empty, it does not raise
        {}
    """

    def __init__(
        self, mode: str = "evict", scratch_dir: str | Path | None = None
    ) -> None:
        """Validate ``mode``, prepare the spill location, and ready the store (see class docstring)."""
        if mode not in VALID_MODES:
            raise ValueError(
                f"BlockStore mode must be one of {VALID_MODES}, got {mode!r}"
            )
        if mode == "cache" and scratch_dir is None:
            raise ValueError(
                "BlockStore(mode='cache') requires a scratch_dir to spill .npy files to"
            )
        self.mode = mode
        self.scratch_dir = Path(scratch_dir) if scratch_dir is not None else None
        if self.mode == "cache":
            self._cache_dir().mkdir(parents=True, exist_ok=True)
        self._memory: dict[int, dict[str, np.ndarray]] = {}

    def put(self, block_id: int, **arrays: np.ndarray) -> None:
        """Store one or more named arrays for ``block_id``.

        ``"retain"`` holds them in RAM, ``"cache"`` writes one ``.npy`` per named array under
        ``scratch_dir``, ``"evict"`` discards them. Re-putting a ``block_id`` replaces its arrays.

        Args:
            block_id: The block the arrays belong to.
            **arrays: The arrays to keep, keyed by the name :meth:`get` returns them under.
        """
        if self.mode == "retain":
            self._memory[block_id] = {name: np.asarray(a) for name, a in arrays.items()}
        elif self.mode == "cache":
            # Clear the block's existing files first so a re-put with a different name set fully
            # replaces it, matching `retain` (the modes are interchangeable spill policies) rather
            # than leaving stale names from an earlier put on disk for `get` to read back.
            for stale in self._cache_dir().glob(f"block_{block_id}_*.npy"):
                stale.unlink()
            for name, a in arrays.items():
                np.save(self._cache_path(block_id, name), np.asarray(a))

    def get(self, block_id: int) -> dict[str, np.ndarray]:
        """Return the arrays stored for ``block_id``, keyed by the names they were put under.

        A block that was never stored -- and every block under ``"evict"`` -- comes back as an empty
        dict rather than raising, so a caller can treat "nothing kept" and "recompute" the same way.

        Args:
            block_id: The block to read back.

        Returns:
            dict[str, numpy.ndarray]: The stored arrays, or ``{}`` when none were kept.
        """
        if self.mode == "retain":
            return dict(self._memory.get(block_id, {}))
        if self.mode == "cache":
            prefix = f"block_{block_id}_"
            out: dict[str, np.ndarray] = {}
            for path in sorted(self._cache_dir().glob(f"{prefix}*.npy")):
                name = path.name[len(prefix) : -len(".npy")]
                out[name] = np.load(path)
            return out
        return {}

    def _cache_dir(self) -> Path:
        """Return the scratch directory, which ``__init__`` guarantees is set in ``cache`` mode.

        Narrows ``scratch_dir`` from ``Path | None`` to ``Path`` in one place: every cache-mode path
        goes through here, and the assert documents the ``mode == "cache"`` => ``scratch_dir is not
        None`` invariant ``__init__`` enforces.
        """
        assert self.scratch_dir is not None
        return self.scratch_dir

    def _cache_path(self, block_id: int, name: str) -> Path:
        """Return the ``.npy`` path a cached ``(block_id, name)`` array is written to."""
        return self._cache_dir() / f"block_{block_id}_{name}.npy"

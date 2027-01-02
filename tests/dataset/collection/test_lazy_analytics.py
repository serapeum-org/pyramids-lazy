"""The `DatasetCollection` lazy streaming seam: `rolling` / `diff` / `cumsum` / `cumprod` / `shift`.

pyramids-core 0.85.0 gave these five along-time analytics an opt-in dask path
(serapeum-org/pyramids-core#1733). Each one now reads `_ColSeries._cube(lazy=...)` instead
of the eager `_stacked_cube()`, so with this backend installed the per-pixel reduction
kernels build a deferred, chunk-wise graph over `DatasetCollection.data` and collapse it
only at the result boundary.

Both helpers are reached through the `series` accessor: core 0.92.0 moved its 27 time-axis
analytics off `DatasetCollection` and onto `dc.series`, taking `_cube` and `_stacked_cube`
with them (serapeum-org/pyramids-core#2087). The public calls this module drives --
`dc.cumsum(lazy=True)` and the rest -- still work and forward to `dc.series`. The private
helpers have no such forwarder, and these tests use two of them, which is why `pyproject.toml`
floors pyramids-core at 0.92.0 (serapeum-org/pyramids-lazy#144).

Core cannot exercise that path itself: its `e2e` group is deliberately smoke-only and all
heavy lazy testing lives here, so core's own `tests/dataset/collection/test_lazy_cube.py`
pins the backend-free surface (the `_cube` dispatch, the availability probe, and that the
eager path is unchanged) with monkeypatching standing in for a dask cube. The four
properties below need a real backend and so belong in this repo:

1. the lazy result equals the eager one, step for step;
2. the stack is reduced chunk-wise rather than read as one eager cube;
3. the graph is collapsed in a *single* boundary `compute`, not once per timestep -- a
   per-step collapse is quadratic for `cumsum` / `cumprod`;
4. `lazy=None` auto-selects the dask path when the backend is installed.
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np
import pytest
from pyramids.base.georeference import GeoReference
from pyramids.dataset import Dataset, DatasetCollection
from pyramids.dataset.collection import _ColSeries

pytestmark = pytest.mark.lazy

#: The five members core routed through `series._cube(lazy=...)`, each as a one-argument call so
#: the tests below can drive them uniformly. `rolling` needs a window; the rest take only `lazy=`.
#: The per-cell-solve members (`mann_kendall`, `harmonic`, `polyfit`, `curvefit`, `rank`,
#: `interp`, `rolling_exp`) deliberately stay eager in core -- their kernels do not
#: dask-dispatch -- so they are not part of this seam and are not tested here.
STREAMING_OPS: dict[str, Callable[..., DatasetCollection]] = {
    "rolling": lambda coll, **kwargs: coll.rolling(2, **kwargs),
    "diff": lambda coll, **kwargs: coll.diff(**kwargs),
    "cumsum": lambda coll, **kwargs: coll.cumsum(**kwargs),
    "cumprod": lambda coll, **kwargs: coll.cumprod(**kwargs),
    "shift": lambda coll, **kwargs: coll.shift(**kwargs),
}

GEO = GeoReference(top_left_corner=(0.0, 3.0), cell_size=1.0, epsg=4326)


def _write(tmp_path, arrays: list[np.ndarray], no_data_value: float) -> list[str]:
    """Write `arrays` as one single-file GeoTIFF per timestep and return their paths."""
    paths = []
    for step, array in enumerate(arrays):
        path = str(tmp_path / f"t{step}.tif")
        Dataset.from_array(array, no_data_value=no_data_value, geo_ref=GEO).io.to_file(
            path
        )
        paths.append(path)
    return paths


def _stack(collection: DatasetCollection) -> np.ndarray:
    """Every scene of `collection` read back as one `(steps, [band,] rows, cols)` numpy cube."""
    return np.stack(
        [np.asarray(scene.io.read_array()) for scene in collection.datasets], axis=0
    )


def _assert_same(lazy: DatasetCollection, eager: DatasetCollection, label: str) -> None:
    """Assert two results agree exactly, shape included, counting NaN as equal to NaN."""
    lazy_cube, eager_cube = _stack(lazy), _stack(eager)
    assert lazy_cube.shape == eager_cube.shape, (
        f"{label}: the lazy path changed the result shape, "
        f"{lazy_cube.shape} vs eager {eager_cube.shape}"
    )
    assert np.array_equal(lazy_cube, eager_cube, equal_nan=True), (
        f"{label}: the lazy path is not bit-identical to the eager path"
    )


@pytest.fixture
def ramp_collection(tmp_path) -> DatasetCollection:
    """Six single-band 3x4 steps holding 1.0 .. 6.0, NaN as the gap sentinel."""
    arrays = [np.full((3, 4), float(step + 1), dtype="float32") for step in range(6)]
    return DatasetCollection.from_files(_write(tmp_path, arrays, np.nan))


@pytest.fixture
def gap_collection(tmp_path) -> DatasetCollection:
    """Five single-band steps with a numeric `-9999.0` no-data sentinel in two cells."""
    arrays = [np.full((3, 4), float(step + 1), dtype="float32") for step in range(5)]
    arrays[1][0, 0] = -9999.0
    arrays[3][2, 3] = -9999.0
    return DatasetCollection.from_files(_write(tmp_path, arrays, -9999.0))


@pytest.fixture
def multiband_collection(tmp_path) -> DatasetCollection:
    """Four two-band steps, so the band axis rides through `_cube` alongside time."""
    arrays = [
        np.stack(
            [
                np.full((3, 4), float(step + 1), dtype="float32"),
                np.full((3, 4), float(step + 10), dtype="float32"),
            ]
        )
        for step in range(4)
    ]
    return DatasetCollection.from_files(_write(tmp_path, arrays, np.nan))


def _count_scheduler_calls(monkeypatch) -> list[int]:
    """Count how many times dask actually schedules a graph; returns a one-element counter.

    Wraps `dask.base.get_scheduler`, which every collapse route (`compute`, `__array__`,
    `np.asarray`) goes through to obtain a scheduler, so one entry means one real
    materialisation regardless of which API triggered it.
    """
    import dask.base as dask_base

    calls = [0]
    original = dask_base.get_scheduler

    def counting(*args: Any, **kwargs: Any) -> Any:
        scheduler = original(*args, **kwargs)

        def wrapped(*inner_args: Any, **inner_kwargs: Any) -> Any:
            calls[0] += 1
            return scheduler(*inner_args, **inner_kwargs)

        return wrapped

    monkeypatch.setattr(dask_base, "get_scheduler", counting)
    return calls


class TestLazyMatchesEager:
    """`<op>(lazy=True)` is bit-identical to `<op>(lazy=False)`, the eager path."""

    @pytest.mark.parametrize("name", list(STREAMING_OPS))
    def test_single_band_matches(self, name, ramp_collection):
        """Each member agrees with its own eager result on a plain single-band stack."""
        call = STREAMING_OPS[name]
        _assert_same(
            call(ramp_collection, lazy=True), call(ramp_collection, lazy=False), name
        )

    @pytest.mark.parametrize("name", list(STREAMING_OPS))
    def test_a_numeric_no_data_sentinel_is_handled_identically(
        self, name, gap_collection
    ):
        """Gaps are a per-kernel concern, so a numeric sentinel must survive the dask path."""
        call = STREAMING_OPS[name]
        _assert_same(
            call(gap_collection, lazy=True), call(gap_collection, lazy=False), name
        )

    @pytest.mark.parametrize("name", list(STREAMING_OPS))
    def test_a_multi_band_stack_matches(self, name, multiband_collection):
        """The band axis rides through `_cube`, so a 4-D cube must reduce the same way."""
        call = STREAMING_OPS[name]
        _assert_same(
            call(multiband_collection, lazy=True),
            call(multiband_collection, lazy=False),
            name,
        )

    def test_diff_shortens_the_time_axis_on_both_paths(self, ramp_collection):
        """`diff` is the one length-changing member; both paths must drop the same step."""
        lazy, eager = ramp_collection.diff(lazy=True), ramp_collection.diff(lazy=False)
        assert len(lazy.datasets) == len(ramp_collection.datasets) - 1, (
            "diff must return one fewer step than it was given"
        )
        assert len(lazy.datasets) == len(eager.datasets), (
            "the lazy and eager diff must return the same number of steps"
        )


class TestStreamsChunkWise:
    """The stack is reduced block by block, not read into one eager cube first."""

    def test_the_lazy_cube_is_chunked_one_block_per_timestep(self, ramp_collection):
        """`series._cube(lazy=True)` is a dask array whose time axis is one chunk per file."""
        cube = ramp_collection.series._cube(lazy=True)
        assert hasattr(cube, "dask"), (
            f"the lazy cube must be a dask array, got {type(cube).__name__}"
        )
        assert cube.chunks[0] == (1,) * len(ramp_collection.datasets), (
            "the time axis must carry one chunk per timestep so the stack streams, "
            f"got {cube.chunks[0]}"
        )

    @pytest.mark.parametrize("name", list(STREAMING_OPS))
    def test_lazy_never_falls_back_to_the_eager_stack(
        self, name, ramp_collection, monkeypatch
    ):
        """`lazy=True` must not touch `_stacked_cube`, which reads every file eagerly.

        This is the regression guard: if the seam were wired back to the eager read, the whole
        stack would be materialised as one numpy cube and this call would fire.
        """

        def forbidden(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError(
                f"{name}(lazy=True) read the eager stack via _stacked_cube; it must stream"
            )

        monkeypatch.setattr(_ColSeries, "_stacked_cube", forbidden)
        STREAMING_OPS[name](ramp_collection, lazy=True)

    def test_the_eager_path_does_use_the_stacked_cube(
        self, ramp_collection, monkeypatch
    ):
        """The control for the guard above: `lazy=False` really does read the eager stack.

        Without this, the previous test would still pass if `_stacked_cube` had merely been
        renamed, leaving the guard watching a method nothing calls.
        """
        seen: list[int] = []
        original = _ColSeries._stacked_cube

        def spy(self, *args: Any, **kwargs: Any) -> Any:
            seen.append(1)
            return original(self, *args, **kwargs)

        monkeypatch.setattr(_ColSeries, "_stacked_cube", spy)
        ramp_collection.cumsum(lazy=False)
        assert seen, (
            "lazy=False must read the eager stack, so _stacked_cube must be called"
        )


class TestSingleBoundaryCompute:
    """The lazy cube is collapsed once at the boundary, not once per timestep."""

    @pytest.mark.parametrize("name", list(STREAMING_OPS))
    def test_the_graph_is_scheduled_exactly_once(
        self, name, ramp_collection, monkeypatch
    ):
        """One scheduler invocation per call, however many steps the stack holds.

        `_wrap_series` collapses the cube with a single `np.asarray` and then slices the numpy
        result. A per-step collapse would re-run the graph once per timestep, which is quadratic
        for the cumulative members, so this pins the count at 1 rather than at `len(datasets)`.
        """
        calls = _count_scheduler_calls(monkeypatch)
        result = STREAMING_OPS[name](ramp_collection, lazy=True)
        assert calls[0] == 1, (
            f"{name}(lazy=True) scheduled the graph {calls[0]} times for "
            f"{len(result.datasets)} steps; the boundary collapse must be a single compute"
        )


class TestAutoSelectsTheBackend:
    """With this backend installed, `lazy=None` (the default) takes the dask path."""

    def test_the_availability_probe_reports_the_backend(self):
        """`_lazy_backend_available()` is True here, which is what makes the auto path dask."""
        from pyramids.dataset import collection as collection_module

        assert collection_module._lazy_backend_available() is True, (
            "pyramids-lazy is installed in this environment, so the probe must report it"
        )

    def test_the_auto_cube_is_the_dask_cube(self, ramp_collection):
        """`series._cube()` with no argument resolves to `data`, not to the eager stack."""
        assert hasattr(ramp_collection.series._cube(), "dask"), (
            "with the backend installed the auto cube must be the dask one"
        )

    @pytest.mark.parametrize("name", list(STREAMING_OPS))
    def test_the_default_call_matches_the_eager_result(self, name, ramp_collection):
        """Auto-selecting dask must not change the answer a bare call returns."""
        call = STREAMING_OPS[name]
        _assert_same(
            call(ramp_collection), call(ramp_collection, lazy=False), f"{name} (auto)"
        )

    @pytest.mark.parametrize("name", list(STREAMING_OPS))
    def test_the_default_call_streams(self, name, ramp_collection, monkeypatch):
        """A bare call takes the streaming path, so it must not read the eager stack either."""

        def forbidden(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError(
                f"{name}() auto-selected the eager stack even though the backend is installed"
            )

        monkeypatch.setattr(_ColSeries, "_stacked_cube", forbidden)
        STREAMING_OPS[name](ramp_collection)

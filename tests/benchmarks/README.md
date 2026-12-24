# Performance benchmarks

Micro-benchmarks for pyramids-lazy's hot paths, built on
[`pytest-benchmark`](https://pytest-benchmark.readthedocs.io/). They answer *"did this change make
backend operation X slower?"* — regression detection, not profiling. For *"why is X slow"* reach for
a profiler (`pyinstrument`, `scalene`) instead.

This directory lives under `tests/` but every test carries the **`benchmark` marker** (a module-level
`pytestmark` plus pytest-benchmark's per-test `@pytest.mark.benchmark`), so the tree-wide `test` / `main` /
`test-all` tasks deselect it with `-m "not benchmark"` and never time it — your normal test runtime is
unchanged. Benchmarks are timed only when you ask for them.

## Running

```bash
# the whole suite, with a compact stats table
pixi run -e dev benchmark

# equivalently / with options
pixi run -e dev pytest tests/benchmarks -m benchmark --benchmark-only

# one module or one group
pixi run -e dev pytest tests/benchmarks/test_bench_zarr.py -m benchmark
pixi run -e dev pytest tests/benchmarks -m benchmark --benchmark-only -k zarr
```

## Catching a regression

```bash
# save a baseline on the branch you trust
pixi run -e dev pytest tests/benchmarks -m benchmark --benchmark-autosave

# on a change, compare and fail if the mean regresses > 10%
pixi run -e dev pytest tests/benchmarks -m benchmark --benchmark-compare --benchmark-compare-fail=mean:10%
```

Saved runs live under `.benchmarks/` (git-ignored).

## What is covered

These exercise the backend's lazy paths, plus an eager-core baseline for the eager-vs-lazy comparison.
The Zarr benchmarks call the `backend.*` ops directly; the three lazy NetCDF benchmarks drive the
backend through core's `NetCDF.read_array(chunks=…)` / `NetCDF.chunk` wrappers, while
`test_read_array_eager` (`chunks=None`) stays on core's eager path as the baseline:

- **`test_bench_zarr.py`** — `write_dataset_to_zarr` (plain and with overview levels) and
  `read_dataset_from_zarr`: the only fully-parallel raster Zarr write/read path.
- **`test_bench_netcdf.py`** — `NetCDF.read_array` **eager vs lazy (dask)** (`read_array_lazy` /
  `build_lazy_array`, build-only and build+compute) and `NetCDF.chunk` (`build_lazy_cube`).

The NetCDF read group keeps the eager read alongside the lazy ones in one comparison group, so a run
shows the eager-vs-lazy gap directly. Note that `test_read_array_lazy_build` in that group times only
graph construction (no compute), so its row is a build cost, not a read — read it next to
`test_read_array_lazy_compute`, which is the full build-plus-compute.

## Why this is not a CI gate

Shared GitHub runners are too noisy to compare absolute milliseconds commit-to-commit. The
`benchmarks.yml` workflow runs on a **nightly** schedule (and on demand), stores the raw
`--benchmark-json` as an artifact, and never fails a PR on timing. Compare locally with
`pytest-benchmark compare`, or across nightly artifacts.

Every PR *does* run each benchmark body once, **untimed**, via the `benchmark_smoke` job in `tests.yml`
(`pixi run -e dev benchmark-smoke`, i.e. `-m benchmark --benchmark-disable`). That is a correctness check —
it catches a core↔plugin dispatch break the moment it lands — not a timing gate.

Results land at the
[Benchmarks workflow](https://github.com/serapeum-org/pyramids-lazy/actions/workflows/benchmarks.yml) — each run's
`benchmark-results-<run_id>` artifact holds `benchmark-results.json`. The project
[testing guide](https://serapeum-org.github.io/pyramids-lazy/how-to/testing/#where-to-check-the-benchmark-results)
has the full how-to.

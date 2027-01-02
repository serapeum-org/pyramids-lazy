window.BENCHMARK_DATA = {
  "lastUpdate": 1798888612361,
  "repoUrl": "https://github.com/serapeum-org/pyramids-lazy",
  "entries": {
    "Benchmark": [
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "e51530265497c1a22ce9d88d4501f2a7bfe2809b",
          "message": "ci(benchmarks): publish the trend chart to gh-pages (#27)\n\n- Repoint github-action-benchmark from the dedicated `benchmarks` data\n  branch to gh-pages under `bench/`, so the chart is served at the\n  permanent URL https://serapeum-org.github.io/pyramids-lazy/bench/\n  next to the MkDocs site\n- `bench/` is its own subdir, so mike's `deploy --push` and the\n  benchmark action write disjoint paths and never clobber each other\n- Link the published chart from the testing guide and the README, and\n  drop the now-unneeded orphan-branch setup step\n\nCloses #28",
          "timestamp": "2026-11-15T22:00:32Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/e51530265497c1a22ce9d88d4501f2a7bfe2809b"
        },
        "date": 1794780561780,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6920.710957224487,
            "unit": "iter/sec",
            "range": "stddev: 0.000011186600223684993",
            "extra": "mean: 144.49382529927885 usec\nrounds: 3257"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 748.6675215464965,
            "unit": "iter/sec",
            "range": "stddev: 0.00023320608530066087",
            "extra": "mean: 1.3357063999976049 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 378.72129174260425,
            "unit": "iter/sec",
            "range": "stddev: 0.000185332287005249",
            "extra": "mean: 2.640464166666511 msec\nrounds: 288"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 170.6365481058582,
            "unit": "iter/sec",
            "range": "stddev: 0.00024719709969659207",
            "extra": "mean: 5.860409221239213 msec\nrounds: 113"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.317921192967255,
            "unit": "iter/sec",
            "range": "stddev: 0.007462531915096336",
            "extra": "mean: 69.84254114285703 msec\nrounds: 14"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.328668574175067,
            "unit": "iter/sec",
            "range": "stddev: 0.002462338585171059",
            "extra": "mean: 96.81789988888943 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 88.32779843541238,
            "unit": "iter/sec",
            "range": "stddev: 0.00037816793003302797",
            "extra": "mean: 11.321464111111368 msec\nrounds: 45"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "92841b1872c10c7ba1342192752587a75ff42845",
          "message": "feat(mesh): add lazy dask-backed mesh open_mfdataset (#26)\n\n  Implement the pyramids-lazy half of the lazy/dask-backed mesh                                                      \n  open_mfdataset, the out-of-core counterpart to the eager                                                           \n  MeshDataset.open_mfdataset. A long multi-file mesh run is read                                                     \n  metadata-only at open and one file-block at a time at compute,                                                     \n  instead of materialising the whole run into RAM.                                                                   \n                                                                                                                     \n  - add src/pyramids_lazy/_mesh_mfdataset.py: open_mesh_mfdataset()                                                  \n    plus the LazyMeshDataset wrapper; replicates core's dated-slot                                                   \n    sort, holds each temporal variable as a dask.array concatenated                                                  \n    along its time axis, and rebuilds through core's MeshDataset                                                     \n    ._rebuild so compute() is value-equal to the eager path                                                          \n  - expose open_mesh_mfdataset and lazy_mesh_type on the backend as                                                  \n    additive, duck-typed methods core reaches via getattr, kept off                                                  \n    the runtime_checkable Protocol so released plugins still pass the                                                \n    structural isinstance check; API_VERSION stays 2                                                                 \n  - make LazyMeshDataset public from __init__ so core can forward a                                                  \n    pyramids.netcdf.ugrid.LazyMeshDataset name once its half ships                                                   \n  - forward sort unchanged (sort=False preserves exact caller order,                                                 \n    dated and undated alike) and treat chunks mapping keys as dask                                                   \n    axis indices, matching core's documented convention                                                              \n  - add tests/netcdf/lazy/test_mesh_mfdataset.py (35 tests, 100%                                                     \n    line+branch on _mesh_mfdataset.py) with a committed two-topology                                                 \n    fixture and a capability-gated test that drives core's real                                                      \n    open_mfdataset(chunks=...) forwarder, dormant until core ships                                                   \n                                                                                                                     \n  Closes #24",
          "timestamp": "2026-11-16T01:02:30Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/92841b1872c10c7ba1342192752587a75ff42845"
        },
        "date": 1794832639351,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 21577.74651101021,
            "unit": "iter/sec",
            "range": "stddev: 0.000006860622549923875",
            "extra": "mean: 46.34404243694968 usec\nrounds: 5137"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1092.73614574278,
            "unit": "iter/sec",
            "range": "stddev: 0.00031498371085466237",
            "extra": "mean: 915.1340000016717 usec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 715.8331036136551,
            "unit": "iter/sec",
            "range": "stddev: 0.00023643562133081656",
            "extra": "mean: 1.3969736729858104 msec\nrounds: 422"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 390.70548892683234,
            "unit": "iter/sec",
            "range": "stddev: 0.00011810926964819959",
            "extra": "mean: 2.559472616437366 msec\nrounds: 219"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 3.3237783521635147,
            "unit": "iter/sec",
            "range": "stddev: 0.15370236509705518",
            "extra": "mean: 300.8624204285703 msec\nrounds: 7"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 16.065394011898753,
            "unit": "iter/sec",
            "range": "stddev: 0.0029814040705211198",
            "extra": "mean: 62.24559442858078 msec\nrounds: 14"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 155.06888207434122,
            "unit": "iter/sec",
            "range": "stddev: 0.00024543476497396237",
            "extra": "mean: 6.448747076931864 msec\nrounds: 65"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "d5f797cefd4ce942133d2ca8c21791a7afd4eee8",
          "message": "fix(release): publish the bumped release branch to PyPI, not stale main (#34)\n\npypi-release is triggered by workflow_run and checked out\nworkflow_run.head_branch, which for a dispatch-triggered github-release\nrun is main. In the manual-merge model the version bump lives on the\nrelease/auto-* branch until the release PR is merged, so pypi-release\nrebuilt main's already-published version and PyPI returned HTTP 400.\nworkflow_run carries no custom data and head_branch/head_sha both point\nat the pre-bump main, so the release branch is passed via an artifact.\n\n- github-release: upload the created branch as the release-ref artifact\n- pypi-release: download it by workflow_run.id and check it out; manual\n  dispatch publishes the selected ref\n- gate publishing on both paths: skip if the version is already on PyPI\n  (idempotent), retry transient PyPI errors instead of failing the\n  release, warn on a manual-dispatch skip, keep the draft gate\n- pass the admin-supplied branch via env, not shell interpolation, in\n  all three run blocks (script-injection hardening)\n- pin the artifact actions to the repo-standard upload-artifact v7.0.1\n  and download-artifact v8.0.1; add actions: read for the cross-run\n  download (keep contents: write, needed by the admin check)\n\nCloses #35",
          "timestamp": "2026-11-16T15:57:50Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/d5f797cefd4ce942133d2ca8c21791a7afd4eee8"
        },
        "date": 1794920632869,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6988.1693997866505,
            "unit": "iter/sec",
            "range": "stddev: 0.000012056124794702846",
            "extra": "mean: 143.09899242432934 usec\nrounds: 3168"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 724.6152075857717,
            "unit": "iter/sec",
            "range": "stddev: 0.0002537930537002002",
            "extra": "mean: 1.3800428000010356 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 374.49778068396296,
            "unit": "iter/sec",
            "range": "stddev: 0.00021977695801988944",
            "extra": "mean: 2.6702427933582222 msec\nrounds: 271"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 174.4538989975062,
            "unit": "iter/sec",
            "range": "stddev: 0.00006424107276031974",
            "extra": "mean: 5.732173403669785 msec\nrounds: 109"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 12.839633339104214,
            "unit": "iter/sec",
            "range": "stddev: 0.0042956519807133475",
            "extra": "mean: 77.88384400000065 msec\nrounds: 11"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.497901882012282,
            "unit": "iter/sec",
            "range": "stddev: 0.00899730119856416",
            "extra": "mean: 105.28641087500202 msec\nrounds: 8"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 82.80778065984155,
            "unit": "iter/sec",
            "range": "stddev: 0.00044306589705127763",
            "extra": "mean: 12.076159897435335 msec\nrounds: 39"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "a3b7611b0cff2d4d0e978f2159669609c02db4d8",
          "message": "release: 0.2.0 (#39)",
          "timestamp": "2026-11-17T20:25:15Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/a3b7611b0cff2d4d0e978f2159669609c02db4d8"
        },
        "date": 1795006506118,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 20574.935219702227,
            "unit": "iter/sec",
            "range": "stddev: 0.000009706281636247011",
            "extra": "mean: 48.60282617280933 usec\nrounds: 4562"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1353.5030553957342,
            "unit": "iter/sec",
            "range": "stddev: 0.00031671370780088863",
            "extra": "mean: 738.8236000011261 usec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 674.3467375137144,
            "unit": "iter/sec",
            "range": "stddev: 0.0003519612369648946",
            "extra": "mean: 1.4829166426858595 msec\nrounds: 417"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 381.7808391264293,
            "unit": "iter/sec",
            "range": "stddev: 0.00014653716537830583",
            "extra": "mean: 2.6193037929513356 msec\nrounds: 227"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 5.9840908349372,
            "unit": "iter/sec",
            "range": "stddev: 0.11938513121670424",
            "extra": "mean: 167.1097627999984 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 17.00472575385951,
            "unit": "iter/sec",
            "range": "stddev: 0.0022433119898192335",
            "extra": "mean: 58.80718186666627 msec\nrounds: 15"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 170.2611735160964,
            "unit": "iter/sec",
            "range": "stddev: 0.00018676560999840637",
            "extra": "mean: 5.873329657894438 msec\nrounds: 76"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "3f88a77e21eda0d35797f2999af99ac1fd273847",
          "message": "feat(parquet): build the OGR Parquet driver as a standalone plugin wheel (#40)\n\n  Add the pipeline that compiles GDAL's OGR Parquet driver and packages                                      \n  it as the `pyramids-lazy-parquet` platform wheel, so a pip install can                                     \n  read `.parquet` vector data. It publishes nothing yet: the workflow                                        \n  runs on demand and on pull requests that touch it, so the pipeline can                                     \n  be proven before anything reaches PyPI.                                                                    \n                                                                                                             \n  - Link the driver against the `libgdal` inside a downloaded                                                \n    `pyramids-core` wheel. auditwheel rewrites that library's                                                \n    `DT_SONAME` to a content-hashed name, so compiling against the exact                                     \n    binary that will `dlopen` the plugin makes `DT_NEEDED` carry the                                         \n    right name with no relink step and no ABI gamble.                                                        \n  - Keep it a separate distribution. `pyramids-lazy` is a pure                                               \n    `py3-none-any` wheel and `pure-wheel-test.yml` enforces that on                                          \n    every merge, so publishing platform wheels under the same name would                                     \n    let pip prefer them for every user, Parquet or not.                                                      \n  - Build a minimal Arrow from source instead of vendoring                                                   \n    conda-forge's closure: 5 shared objects and 39.4 MB stripped against                                     \n    104 objects and 139.8 MB, which no 250 MB install budget survives.                                       \n  - Tag the wheel `py3-none-<platform>` and assert that nothing in it                                        \n    links `libpython`, so one wheel serves every interpreter.                                                \n  - Take the two headers GDAL generates, `gdal_version.h` and                                                \n    `cpl_config.h`, from a digest-pinned dev package, and derive the                                         \n    source header directories from the driver's transitive include                                           \n    graph rather than from its own `#include` lines.                                                         \n  - Verify every downloaded source against a pinned SHA-256, and carry                                       \n    GDAL's and Arrow's licence and NOTICE files, which Apache-2.0                                            \n    requires of any redistribution of its binaries.                                                          \n  - Make the wheel reproducible: fixed member timestamps and explicit                                        \n    modes, so two builds of identical inputs are byte-identical.                                             \n  - Route the runtime check through `osgeo` and                                                              \n    `pyramids.feature._ogr.datasource_to_gdf`. The pyogrio-backed                                            \n    readers vendor their own libgdal (soname `.38`) and cannot load a                                        \n    plugin linked against core's (`.39`), so the plugin is served by an                                      \n    osgeo path in core instead.                                                                              \n  - Keep the shell's decisions testable in `ci/parquet-plugin/lib.sh`,                                       \n    and cover the scripts with 178 tests that drive it through a real                                        \n    bash and synthesise ELF objects rather than committing a binary                                          \n    fixture.\n\n Refs: #4",
          "timestamp": "2026-11-19T08:39:23Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/3f88a77e21eda0d35797f2999af99ac1fd273847"
        },
        "date": 1795092496780,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6616.730233172912,
            "unit": "iter/sec",
            "range": "stddev: 0.000011746072194309818",
            "extra": "mean: 151.13204932951774 usec\nrounds: 3061"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 751.9883700395205,
            "unit": "iter/sec",
            "range": "stddev: 0.0002510242533572712",
            "extra": "mean: 1.3298078000161695 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 374.5976466232433,
            "unit": "iter/sec",
            "range": "stddev: 0.0001939116414414276",
            "extra": "mean: 2.6695309194127526 msec\nrounds: 273"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 171.00786188428137,
            "unit": "iter/sec",
            "range": "stddev: 0.0003347922230406962",
            "extra": "mean: 5.847684363638709 msec\nrounds: 110"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.376949327877167,
            "unit": "iter/sec",
            "range": "stddev: 0.002909840305587999",
            "extra": "mean: 69.55578525000305 msec\nrounds: 12"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.969428371277514,
            "unit": "iter/sec",
            "range": "stddev: 0.0025440338883745885",
            "extra": "mean: 100.30665377776889 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 85.71363041793445,
            "unit": "iter/sec",
            "range": "stddev: 0.0004125435527622828",
            "extra": "mean: 11.666755860463041 msec\nrounds: 43"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "6a03a043e06da369b70eefb66082248637cda93f",
          "message": "release: 0.3.0 (#60)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-11-28T14:46:16Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/6a03a043e06da369b70eefb66082248637cda93f"
        },
        "date": 1795957898642,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 12894.426730151858,
            "unit": "iter/sec",
            "range": "stddev: 0.000005838444526400068",
            "extra": "mean: 77.55288551616152 usec\nrounds: 4184"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1016.4562229581071,
            "unit": "iter/sec",
            "range": "stddev: 0.0002576663394754916",
            "extra": "mean: 983.8102000003346 usec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 524.794744372836,
            "unit": "iter/sec",
            "range": "stddev: 0.00016224595488866802",
            "extra": "mean: 1.9055068876405485 msec\nrounds: 356"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 249.30033779778805,
            "unit": "iter/sec",
            "range": "stddev: 0.000038245813845251205",
            "extra": "mean: 4.01122601290303 msec\nrounds: 155"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 17.311008888930427,
            "unit": "iter/sec",
            "range": "stddev: 0.006537429577460952",
            "extra": "mean: 57.766708249999965 msec\nrounds: 16"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 12.033058557420272,
            "unit": "iter/sec",
            "range": "stddev: 0.008016680782659344",
            "extra": "mean: 83.10439072727215 msec\nrounds: 11"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 123.38774840115974,
            "unit": "iter/sec",
            "range": "stddev: 0.0004977518788059815",
            "extra": "mean: 8.104532362068785 msec\nrounds: 58"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "74a61010e18d5d5d53f7eec7c48d203d9a51ad51",
          "message": "fix(release): correct failed-release cleanup, input validation and draft handling (#56)\n\nReworks github-release.yml after a diff against Digital-Earth's mirror of                                          \n  it surfaced defects in both, then three review rounds found more in the                                            \n  fixes themselves. One file; no source or test changes.                                                             \n                                                                                                                     \n  Failed-release cleanup, which could destroy work it was meant to spare:                                            \n                                                                                                                     \n  - The \"an open PR exists, leave the branch\" guard never ran. The job has                                           \n    no checkout and `gh` resolves a repository from --repo, GH_REPO or a                                             \n    git remote, never GITHUB_REPOSITORY, so `gh pr view` exited 1 every                                              \n    time, the error was discarded by 2>&1, and the branch was deleted even                                           \n    under an open release PR. Now `gh pr list --repo --state open`, which                                            \n    also stops a long-closed PR blocking cleanup forever.                                                            \n  - Cleanup fired after the tag was cut, deleting the only branch holding                                            \n    the bump commit while deliberately keeping the tag, so the next                                                  \n    dispatch recomputed the same version and collided. It now asks origin                                            \n    whether the branch tip carries a tag and keeps the branch if so.                                                 \n  - Cancelled runs left the branch behind; `failure()` excludes them.                                                \n  - Branch ownership was inferred from the `release/auto-*` name, so an                                              \n    operator-supplied branch matching it was deleted. Now gated on a                                                 \n    prepare output recording whether this run created the branch.                                                    \n  - The ref delete reported 403/422/5xx as \"already gone\". Measured                                                  \n    against the API: a missing ref returns 422, an unreachable repo 404.                                             \n    Only 422 is benign now; anything else fails the job.                                                             \n                                                                                                                     \n  Release-branch input validation, which accepted what it meant to reject: \n                                                                                                                   \n  - `ls-remote --exit-code --heads origin <name>` tail-matches, so a name                                            \n    that does not exist validated against a prefixed ref and `*` matched                                             \n    everything. Now `check-ref-format` plus the full refs/heads refspec.                                             \n  - `main` and `refs/heads/main` are refused up front, instead of failing                                            \n    mid-release when the ruleset rejects the bump push.                                                              \n  - An unreachable origin is no longer reported as \"branch does not                                                  \n    exist\".                                                                                                          \n                                                                                                                     \n  Handoff integrity:                                                                                                 \n                                                                                                                     \n  - The handoff artifact records the released commit SHA, not the branch                                             \n    name, so it still resolves after the branch is deleted on merge, and                                             \n    is validated as a bare 40-hex SHA. Retention 1 day to 7.                                                         \n  - A new step refuses to record a ref unless HEAD is tagged and the tag                                             \n    matches the declared version. The shared action's `cz bump                                                       \n    --files-only` recovery path creates no commit and no tag yet exits 0,                                            \n    which would otherwise hand the publish the previous version.                                                     \n                                                                                                                     \n  A draft release no longer publishes to PyPI. `draft` only hid the                                                  \n  Release page; the bump and tag were pushed and this workflow still                                                 \n  concluded success, which the publish consumer gates on, so a draft went                                            \n  to PyPI irreversibly. The artifact is now withheld on a draft, tested                                              \n  against both the boolean and string forms of the input, and the                                                    \n  dispatch description says the version is spent.                                                                    \n                                                                                                                     \n  A failed `gh pr create` no longer fails an otherwise complete release,                                             \n  and every failure path in that step emits a warning rather than relying                                            \n  on continue-on-error, which goes green silently under set -e.                                                      \n                                                                                                                     \n  Also removes the merge-commit preflight: it read the repo-level                                                    \n  allow_merge_commit flag, true here, while the ruleset allows squash                                                \n  only, so it passed and the merge was refused anyway.                                                               \n                                                                                                                     \n  Comment corrections throughout, each verified by running the claim                                                 \n  rather than reading the code: the tag is not reachable through a merge                                             \n  commit, pypi-release.yml never reads the artifact, a dispatch of the                                               \n  consumer cannot publish, and admin ruleset bypass leaves the                                                       \n  merge-commit question untested rather than settled.                                                                \n                                                                                                                     \n  Refs: #29                                                                                                          \n  Refs: serapeum-org/Digital-Earth#571",
          "timestamp": "2026-11-29T22:01:27Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/74a61010e18d5d5d53f7eec7c48d203d9a51ad51"
        },
        "date": 1796051445275,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 15209.324039578467,
            "unit": "iter/sec",
            "range": "stddev: 0.000005661219195171862",
            "extra": "mean: 65.74914160535667 usec\nrounds: 3651"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 976.8696797438854,
            "unit": "iter/sec",
            "range": "stddev: 0.00031918212450689226",
            "extra": "mean: 1.023677999978645 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 470.219517029725,
            "unit": "iter/sec",
            "range": "stddev: 0.0002554362898571986",
            "extra": "mean: 2.126666299001759 msec\nrounds: 301"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 279.4572981530114,
            "unit": "iter/sec",
            "range": "stddev: 0.000048860632695172807",
            "extra": "mean: 3.578364231706232 msec\nrounds: 164"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 18.985129065872854,
            "unit": "iter/sec",
            "range": "stddev: 0.002672366891245053",
            "extra": "mean: 52.67280493750093 msec\nrounds: 16"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 13.949492783191724,
            "unit": "iter/sec",
            "range": "stddev: 0.001403081850737003",
            "extra": "mean: 71.68719433332645 msec\nrounds: 12"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 99.3979162517203,
            "unit": "iter/sec",
            "range": "stddev: 0.0005940428551669059",
            "extra": "mean: 10.060573075471217 msec\nrounds: 53"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "74a61010e18d5d5d53f7eec7c48d203d9a51ad51",
          "message": "fix(release): correct failed-release cleanup, input validation and draft handling (#56)\n\nReworks github-release.yml after a diff against Digital-Earth's mirror of                                          \n  it surfaced defects in both, then three review rounds found more in the                                            \n  fixes themselves. One file; no source or test changes.                                                             \n                                                                                                                     \n  Failed-release cleanup, which could destroy work it was meant to spare:                                            \n                                                                                                                     \n  - The \"an open PR exists, leave the branch\" guard never ran. The job has                                           \n    no checkout and `gh` resolves a repository from --repo, GH_REPO or a                                             \n    git remote, never GITHUB_REPOSITORY, so `gh pr view` exited 1 every                                              \n    time, the error was discarded by 2>&1, and the branch was deleted even                                           \n    under an open release PR. Now `gh pr list --repo --state open`, which                                            \n    also stops a long-closed PR blocking cleanup forever.                                                            \n  - Cleanup fired after the tag was cut, deleting the only branch holding                                            \n    the bump commit while deliberately keeping the tag, so the next                                                  \n    dispatch recomputed the same version and collided. It now asks origin                                            \n    whether the branch tip carries a tag and keeps the branch if so.                                                 \n  - Cancelled runs left the branch behind; `failure()` excludes them.                                                \n  - Branch ownership was inferred from the `release/auto-*` name, so an                                              \n    operator-supplied branch matching it was deleted. Now gated on a                                                 \n    prepare output recording whether this run created the branch.                                                    \n  - The ref delete reported 403/422/5xx as \"already gone\". Measured                                                  \n    against the API: a missing ref returns 422, an unreachable repo 404.                                             \n    Only 422 is benign now; anything else fails the job.                                                             \n                                                                                                                     \n  Release-branch input validation, which accepted what it meant to reject: \n                                                                                                                   \n  - `ls-remote --exit-code --heads origin <name>` tail-matches, so a name                                            \n    that does not exist validated against a prefixed ref and `*` matched                                             \n    everything. Now `check-ref-format` plus the full refs/heads refspec.                                             \n  - `main` and `refs/heads/main` are refused up front, instead of failing                                            \n    mid-release when the ruleset rejects the bump push.                                                              \n  - An unreachable origin is no longer reported as \"branch does not                                                  \n    exist\".                                                                                                          \n                                                                                                                     \n  Handoff integrity:                                                                                                 \n                                                                                                                     \n  - The handoff artifact records the released commit SHA, not the branch                                             \n    name, so it still resolves after the branch is deleted on merge, and                                             \n    is validated as a bare 40-hex SHA. Retention 1 day to 7.                                                         \n  - A new step refuses to record a ref unless HEAD is tagged and the tag                                             \n    matches the declared version. The shared action's `cz bump                                                       \n    --files-only` recovery path creates no commit and no tag yet exits 0,                                            \n    which would otherwise hand the publish the previous version.                                                     \n                                                                                                                     \n  A draft release no longer publishes to PyPI. `draft` only hid the                                                  \n  Release page; the bump and tag were pushed and this workflow still                                                 \n  concluded success, which the publish consumer gates on, so a draft went                                            \n  to PyPI irreversibly. The artifact is now withheld on a draft, tested                                              \n  against both the boolean and string forms of the input, and the                                                    \n  dispatch description says the version is spent.                                                                    \n                                                                                                                     \n  A failed `gh pr create` no longer fails an otherwise complete release,                                             \n  and every failure path in that step emits a warning rather than relying                                            \n  on continue-on-error, which goes green silently under set -e.                                                      \n                                                                                                                     \n  Also removes the merge-commit preflight: it read the repo-level                                                    \n  allow_merge_commit flag, true here, while the ruleset allows squash                                                \n  only, so it passed and the merge was refused anyway.                                                               \n                                                                                                                     \n  Comment corrections throughout, each verified by running the claim                                                 \n  rather than reading the code: the tag is not reachable through a merge                                             \n  commit, pypi-release.yml never reads the artifact, a dispatch of the                                               \n  consumer cannot publish, and admin ruleset bypass leaves the                                                       \n  merge-commit question untested rather than settled.                                                                \n                                                                                                                     \n  Refs: #29                                                                                                          \n  Refs: serapeum-org/Digital-Earth#571",
          "timestamp": "2026-11-29T22:01:27Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/74a61010e18d5d5d53f7eec7c48d203d9a51ad51"
        },
        "date": 1796164164627,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6948.010761879154,
            "unit": "iter/sec",
            "range": "stddev: 0.000017952076662111108",
            "extra": "mean: 143.92608679977644 usec\nrounds: 3053"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 807.0609439159215,
            "unit": "iter/sec",
            "range": "stddev: 0.00022713029872631582",
            "extra": "mean: 1.2390637999999399 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 393.48273408162163,
            "unit": "iter/sec",
            "range": "stddev: 0.0001799575677914344",
            "extra": "mean: 2.541407572390625 msec\nrounds: 297"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 182.41193978909808,
            "unit": "iter/sec",
            "range": "stddev: 0.00018502635593284301",
            "extra": "mean: 5.482097285715972 msec\nrounds: 119"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 15.49311842601533,
            "unit": "iter/sec",
            "range": "stddev: 0.0017712817691089408",
            "extra": "mean: 64.54478514285711 msec\nrounds: 14"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.439396604128229,
            "unit": "iter/sec",
            "range": "stddev: 0.0028911014840411696",
            "extra": "mean: 95.79097700000716 msec\nrounds: 10"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 91.1884032812711,
            "unit": "iter/sec",
            "range": "stddev: 0.00046581860405531586",
            "extra": "mean: 10.96630672340533 msec\nrounds: 47"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "79d64d7a4776b9ec259424e5c37d71449e31e6ce",
          "message": "fix(version): derive __version__ from installed metadata (#69)\n\n__version__ was a hardcoded \"0.1.0\" literal that commitizen\n(version_provider = \"pep621\", which bumps only [project].version)\nnever touched, so it drifted from the release tag and reported\n\"0.1.0\" for every release since 0.1.1.\n\n- read the version from importlib.metadata.version(\"pyramids-lazy\")\n  so it always equals the installed distribution and tracks the\n  release tag / commitizen bump automatically\n- fall back to \"unknown\" guarded by # pragma: no cover for an\n  editable/source checkout without metadata, matching pyramids-core\n- add tests/test_version.py pinning __version__ to the installed\n  metadata and guarding against the stale \"0.1.0\" literal returning\n\nCloses #62",
          "timestamp": "2026-12-02T21:00:34Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/79d64d7a4776b9ec259424e5c37d71449e31e6ce"
        },
        "date": 1796269170746,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 11553.28844047688,
            "unit": "iter/sec",
            "range": "stddev: 0.000015967837225017024",
            "extra": "mean: 86.55544308030134 usec\nrounds: 2688"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 781.4969041787233,
            "unit": "iter/sec",
            "range": "stddev: 0.00026394661368335043",
            "extra": "mean: 1.2795955999990838 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 357.01052375529184,
            "unit": "iter/sec",
            "range": "stddev: 0.00036602383485197633",
            "extra": "mean: 2.8010378783271856 msec\nrounds: 263"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 210.6673872009745,
            "unit": "iter/sec",
            "range": "stddev: 0.00023511614164816905",
            "extra": "mean: 4.7468192076926 msec\nrounds: 130"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 10.338265140688987,
            "unit": "iter/sec",
            "range": "stddev: 0.026216809261191146",
            "extra": "mean: 96.72802800000113 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 8.364223840865854,
            "unit": "iter/sec",
            "range": "stddev: 0.005797453875690223",
            "extra": "mean: 119.55681950000053 msec\nrounds: 8"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 76.34404643392365,
            "unit": "iter/sec",
            "range": "stddev: 0.0008006126258417623",
            "extra": "mean: 13.098598341463438 msec\nrounds: 41"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "79d64d7a4776b9ec259424e5c37d71449e31e6ce",
          "message": "fix(version): derive __version__ from installed metadata (#69)\n\n__version__ was a hardcoded \"0.1.0\" literal that commitizen\n(version_provider = \"pep621\", which bumps only [project].version)\nnever touched, so it drifted from the release tag and reported\n\"0.1.0\" for every release since 0.1.1.\n\n- read the version from importlib.metadata.version(\"pyramids-lazy\")\n  so it always equals the installed distribution and tracks the\n  release tag / commitizen bump automatically\n- fall back to \"unknown\" guarded by # pragma: no cover for an\n  editable/source checkout without metadata, matching pyramids-core\n- add tests/test_version.py pinning __version__ to the installed\n  metadata and guarding against the stale \"0.1.0\" literal returning\n\nCloses #62",
          "timestamp": "2026-12-02T21:00:34Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/79d64d7a4776b9ec259424e5c37d71449e31e6ce"
        },
        "date": 1796360793674,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 13017.936694745478,
            "unit": "iter/sec",
            "range": "stddev: 0.000011860867822929844",
            "extra": "mean: 76.81708887120624 usec\nrounds: 3792"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 970.7799129315396,
            "unit": "iter/sec",
            "range": "stddev: 0.0002775168959386625",
            "extra": "mean: 1.030099600001222 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 491.5980860066992,
            "unit": "iter/sec",
            "range": "stddev: 0.0002449695626679327",
            "extra": "mean: 2.0341820451806494 msec\nrounds: 332"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 228.7190929126927,
            "unit": "iter/sec",
            "range": "stddev: 0.0007479776519705243",
            "extra": "mean: 4.3721754369746595 msec\nrounds: 119"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 5.436378688114755,
            "unit": "iter/sec",
            "range": "stddev: 0.09654275525093248",
            "extra": "mean: 183.94597899999923 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 7.179205089006672,
            "unit": "iter/sec",
            "range": "stddev: 0.07569842804605192",
            "extra": "mean: 139.29118719999707 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 105.32309377084124,
            "unit": "iter/sec",
            "range": "stddev: 0.0002888859360353978",
            "extra": "mean: 9.494593865385017 msec\nrounds: 52"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "0bcc97b78094d6dea5413882cb76c286a2c0689c",
          "message": "release: 0.4.0 (#78)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-04T21:30:36Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/0bcc97b78094d6dea5413882cb76c286a2c0689c"
        },
        "date": 1796476297607,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 13591.577944008874,
            "unit": "iter/sec",
            "range": "stddev: 0.000006900099531126272",
            "extra": "mean: 73.5749744525283 usec\nrounds: 3836"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 924.3931451423286,
            "unit": "iter/sec",
            "range": "stddev: 0.00031516535375656604",
            "extra": "mean: 1.0817908000021248 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 483.56488410706976,
            "unit": "iter/sec",
            "range": "stddev: 0.00033540539398662776",
            "extra": "mean: 2.067974811377293 msec\nrounds: 334"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 243.57396208025435,
            "unit": "iter/sec",
            "range": "stddev: 0.00009519838013094669",
            "extra": "mean: 4.105529143835635 msec\nrounds: 146"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 5.3772457865381185,
            "unit": "iter/sec",
            "range": "stddev: 0.28908350550693385",
            "extra": "mean: 185.96880999999854 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 11.837332946095946,
            "unit": "iter/sec",
            "range": "stddev: 0.007779859736315439",
            "extra": "mean: 84.47848890909236 msec\nrounds: 11"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 113.99690635195623,
            "unit": "iter/sec",
            "range": "stddev: 0.00033016154475826013",
            "extra": "mean: 8.772167877192922 msec\nrounds: 57"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "0bcc97b78094d6dea5413882cb76c286a2c0689c",
          "message": "release: 0.4.0 (#78)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-04T21:30:36Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/0bcc97b78094d6dea5413882cb76c286a2c0689c"
        },
        "date": 1796562703450,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 13128.65547377789,
            "unit": "iter/sec",
            "range": "stddev: 0.00000667959456583366",
            "extra": "mean: 76.16926211502151 usec\nrounds: 4189"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 952.482731962383,
            "unit": "iter/sec",
            "range": "stddev: 0.00031752983753305126",
            "extra": "mean: 1.049887800002125 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 510.8327912435351,
            "unit": "iter/sec",
            "range": "stddev: 0.00019533639790106429",
            "extra": "mean: 1.9575877217389883 msec\nrounds: 345"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 247.616413251676,
            "unit": "iter/sec",
            "range": "stddev: 0.00015592906028448743",
            "extra": "mean: 4.038504503268147 msec\nrounds: 153"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 11.558613465346381,
            "unit": "iter/sec",
            "range": "stddev: 0.039399042037535",
            "extra": "mean: 86.51556720000002 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.656119252746802,
            "unit": "iter/sec",
            "range": "stddev: 0.021050785722731648",
            "extra": "mean: 93.84279363636368 msec\nrounds: 11"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 122.12158104831903,
            "unit": "iter/sec",
            "range": "stddev: 0.00039394355354525066",
            "extra": "mean: 8.188560870370132 msec\nrounds: 54"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "0bcc97b78094d6dea5413882cb76c286a2c0689c",
          "message": "release: 0.4.0 (#78)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-04T21:30:36Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/0bcc97b78094d6dea5413882cb76c286a2c0689c"
        },
        "date": 1796655586252,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 19502.31947618222,
            "unit": "iter/sec",
            "range": "stddev: 0.000008210341382658903",
            "extra": "mean: 51.275952135912824 usec\nrounds: 3886"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 958.7497902735878,
            "unit": "iter/sec",
            "range": "stddev: 0.000362385184628546",
            "extra": "mean: 1.0430249999998864 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 620.8529475762862,
            "unit": "iter/sec",
            "range": "stddev: 0.0002913465187956184",
            "extra": "mean: 1.6106873679247964 msec\nrounds: 318"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 322.8186997892746,
            "unit": "iter/sec",
            "range": "stddev: 0.0003789578574883037",
            "extra": "mean: 3.0977139820362543 msec\nrounds: 167"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 2.019859264366691,
            "unit": "iter/sec",
            "range": "stddev: 0.3454611725480448",
            "extra": "mean: 495.0839979999998 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 12.863069858370375,
            "unit": "iter/sec",
            "range": "stddev: 0.006194013930376823",
            "extra": "mean: 77.7419395999992 msec\nrounds: 10"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 123.9054911692139,
            "unit": "iter/sec",
            "range": "stddev: 0.00026954896340541945",
            "extra": "mean: 8.070667333333363 msec\nrounds: 63"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "0bcc97b78094d6dea5413882cb76c286a2c0689c",
          "message": "release: 0.4.0 (#78)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-04T21:30:36Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/0bcc97b78094d6dea5413882cb76c286a2c0689c"
        },
        "date": 1796743379269,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 11429.367269378048,
            "unit": "iter/sec",
            "range": "stddev: 0.000020645075470059865",
            "extra": "mean: 87.49390726809823 usec\nrounds: 2793"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 961.3722550655576,
            "unit": "iter/sec",
            "range": "stddev: 0.0003028898177123429",
            "extra": "mean: 1.0401798000003737 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 489.775250374077,
            "unit": "iter/sec",
            "range": "stddev: 0.0002135190993615649",
            "extra": "mean: 2.041752822822769 msec\nrounds: 333"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 233.76900305842534,
            "unit": "iter/sec",
            "range": "stddev: 0.0004195786602500194",
            "extra": "mean: 4.277727102040438 msec\nrounds: 147"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 2.185736180845624,
            "unit": "iter/sec",
            "range": "stddev: 0.310836681583117",
            "extra": "mean: 457.5117567999982 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.295781546800482,
            "unit": "iter/sec",
            "range": "stddev: 0.011760990873073342",
            "extra": "mean: 97.12715790000033 msec\nrounds: 10"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 107.72837784642233,
            "unit": "iter/sec",
            "range": "stddev: 0.00029324387928790724",
            "extra": "mean: 9.282605196428381 msec\nrounds: 56"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "7126c7f8bf01c40f733149b7db0a8a2b65a8f4d2",
          "message": "test(ci): guard the threadsafe + API-safe pyramids-core floor against a downgrade (#81)\n\nThe pyramids-core floor is already >=0.87.0 on main, which vendors a threadsafe\nHDF5 (Threadsafety: ON, from 0.83.0 on) and so cannot hit the concurrent NetCDF\nMDArray read segfault. Lock that line in so it cannot silently regress.\n\n- Add tests/ci/test_core_floor.py: parse pyproject.toml and assert every declared\n  pyramids-core floor (the [project] dependency and the viz extra) stays at or\n  above the threadsafe + engine-accessor-API safe line, >=0.83.0. A revert toward\n  the crashing 0.81.0 -- whose vendored HDF5 was built non-threadsafe\n  (Threadsafety: OFF) -- now fails CI instead of shipping.\n- Document the rationale in pyproject.toml's dependency comment: the threadsafe\n  HDF5 guarantee and the #53 / core#1620 linkage, beside the existing API-floor notes.\n\nCloses #53\nRefs serapeum-org/pyramids-core#1620",
          "timestamp": "2026-12-08T23:04:46Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/7126c7f8bf01c40f733149b7db0a8a2b65a8f4d2"
        },
        "date": 1796838451376,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 12828.994853657663,
            "unit": "iter/sec",
            "range": "stddev: 0.000012181806373815622",
            "extra": "mean: 77.94842942936334 usec\nrounds: 3996"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 940.3484329472095,
            "unit": "iter/sec",
            "range": "stddev: 0.0003371461777008693",
            "extra": "mean: 1.063435599999707 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 516.9774679097779,
            "unit": "iter/sec",
            "range": "stddev: 0.00021246836874618238",
            "extra": "mean: 1.9343202790697223 msec\nrounds: 301"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 238.3803733887809,
            "unit": "iter/sec",
            "range": "stddev: 0.00012752138439292118",
            "extra": "mean: 4.19497622972959 msec\nrounds: 148"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.294097082510067,
            "unit": "iter/sec",
            "range": "stddev: 0.045932011830051744",
            "extra": "mean: 69.95894838461517 msec\nrounds: 13"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.809200181555669,
            "unit": "iter/sec",
            "range": "stddev: 0.017017915533086927",
            "extra": "mean: 92.51378299999983 msec\nrounds: 11"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 108.25266856211718,
            "unit": "iter/sec",
            "range": "stddev: 0.0003002894734389894",
            "extra": "mean: 9.23764756363658 msec\nrounds: 55"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "1b324e13fa628553084e8710f62270dbbc53face",
          "message": "releas: 0.4.1 (#87)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-09T19:05:28Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/1b324e13fa628553084e8710f62270dbbc53face"
        },
        "date": 1796930949222,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6457.1526275283295,
            "unit": "iter/sec",
            "range": "stddev: 0.000010955221592127439",
            "extra": "mean: 154.86702230589523 usec\nrounds: 3138"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 734.2939660541726,
            "unit": "iter/sec",
            "range": "stddev: 0.0002740577350499787",
            "extra": "mean: 1.3618524000321486 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 375.4019586522891,
            "unit": "iter/sec",
            "range": "stddev: 0.00020210087234132638",
            "extra": "mean: 2.6638113546078652 msec\nrounds: 282"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 171.09411522989282,
            "unit": "iter/sec",
            "range": "stddev: 0.0001313407300746097",
            "extra": "mean: 5.844736381823168 msec\nrounds: 110"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.905105373966537,
            "unit": "iter/sec",
            "range": "stddev: 0.0015151151490911093",
            "extra": "mean: 67.09110569232297 msec\nrounds: 13"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.350067992185704,
            "unit": "iter/sec",
            "range": "stddev: 0.0015251829908477816",
            "extra": "mean: 96.61772277776335 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 88.17650839560243,
            "unit": "iter/sec",
            "range": "stddev: 0.00040468789426035385",
            "extra": "mean: 11.340889066660667 msec\nrounds: 45"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "ac61459fbaaf840ffa3828eed7a9e6a66796b149",
          "message": "ci: bring the shared composite and third-party action pins up to date (#89)\n\nComposite actions (serapeum-org/github-actions), resolved per namespace\n(one infra commit carries several namespace tags, so these diverge):\n\n- release/github      v1.5.0 -> v1.6.0  (e65132c)\n- release/pypi        v1.0.4 -> v1.1.0  (ef83a5f); pass the new\n  package-manager-version: v0.84.2 so the publish pins pixi\n- mkdocs-deploy       v1.3.1 -> v2.0.0  (71653ea); drop the deploy-token\n  input it removed\n- python-setup/pixi   v1.2.2 -> v1.3.0  (71653ea)\n\nThird-party actions:\n\n- actions/upload-artifact    v4.6.2 (x4) and v7.0.1 (x4) -> v7.0.2 (cf430e0),\n  collapsing the two majors that ran side by side\n- actions/setup-python       v7.0.0 (x9) -> v7.1.0 (6d4fd22)\n- actions/download-artifact  v8.0.1 (x3) -> v8.0.2 (9000827), the rest were\n  already v8.0.2\n\nBehaviour changes handled with their bump:\n\n- mkdocs/v2.0.0 removed deploy-token; the gh-pages push now authenticates\n  with the credential actions/checkout persists. Both deploy jobs keep\n  contents: write and leave checkout at its default persist-credentials, so\n  the removal is safe.\n- pixi/v1.3.0 flips the cache default false->true, but all 7 call sites\n  already set cache: true explicitly, so behaviour is unchanged.\n- github-release/v1.6.0's new skip-tag input is not adopted here; that\n  tag-after-merge model belongs to #51.\n\nCorrected the stale \"one commit carries the release tag for every action\"\ncomments in github-release.yml and pypi-release.yml, now that the namespaces\nsit on separate commits. actions/checkout was already current at v7.0.1\neverywhere.\n\nCloses #84",
          "timestamp": "2026-12-11T19:54:40Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/ac61459fbaaf840ffa3828eed7a9e6a66796b149"
        },
        "date": 1797021705883,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 11327.052531629168,
            "unit": "iter/sec",
            "range": "stddev: 0.00000787367661223428",
            "extra": "mean: 88.28422020712304 usec\nrounds: 2475"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 696.7708850065744,
            "unit": "iter/sec",
            "range": "stddev: 0.0005204261278655705",
            "extra": "mean: 1.4351920000081009 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 347.4231421321853,
            "unit": "iter/sec",
            "range": "stddev: 0.000492448104995645",
            "extra": "mean: 2.87833445366609 msec\nrounds: 205"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 204.65391785026753,
            "unit": "iter/sec",
            "range": "stddev: 0.00016710568074451915",
            "extra": "mean: 4.886297855932753 msec\nrounds: 118"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 10.170787290617994,
            "unit": "iter/sec",
            "range": "stddev: 0.006541749932374553",
            "extra": "mean: 98.32080560001941 msec\nrounds: 10"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 7.390315250523067,
            "unit": "iter/sec",
            "range": "stddev: 0.0035846357095463636",
            "extra": "mean: 135.31222500003943 msec\nrounds: 7"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 53.674490564039054,
            "unit": "iter/sec",
            "range": "stddev: 0.0013043709724340905",
            "extra": "mean: 18.63082424241921 msec\nrounds: 33"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "b27279b18d33aa3146748b1d05b2b5cd47c2d6d3",
          "message": "feat(kerchunk): map blosc/zstd/lz4 HDF5 filter ids natively (#92)\n\nThe native kerchunk builder recognised only deflate/shuffle/fletcher32\nand raised for every other HDF5 filter id, which _native_or_fallback\ncaught and routed to the legacy kerchunk.hdf translator (the zarr-v3\ndeadlock path). NetCDF4/HDF5 products compressed with blosc, zstd or\nlz4 therefore fell back on every manifest build.\n\n- Map the registered filter ids that have a numcodecs equivalent to a\n  zarr-v2 compressor: blosc (32001), zstd (32015) and lz4 (32004); no\n  new dependency, since zarr>=3 already ships numcodecs.\n- Emit blosc as the compressor with its internal shuffle, never a\n  separate shuffle filter, so the data does not double-unshuffle.\n- Keep szip (4) and standalone bitshuffle (32008) raising and falling\n  back, now with a message that names them as unmappable rather than\n  merely unsupported.\n- Cover every new branch in TestFilterMapping, including the cd_values\n  default paths and the blosc compressor-code table.\n\nCloses #86",
          "timestamp": "2026-12-12T15:17:13Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/b27279b18d33aa3146748b1d05b2b5cd47c2d6d3"
        },
        "date": 1797103680286,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6618.279775322005,
            "unit": "iter/sec",
            "range": "stddev: 0.000017310309204419683",
            "extra": "mean: 151.09666468449444 usec\nrounds: 3027"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 700.5654403781716,
            "unit": "iter/sec",
            "range": "stddev: 0.00024338952843591633",
            "extra": "mean: 1.4274184000001355 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 349.43491388415316,
            "unit": "iter/sec",
            "range": "stddev: 0.0004135411244283299",
            "extra": "mean: 2.8617632648222617 msec\nrounds: 253"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 146.86348352619166,
            "unit": "iter/sec",
            "range": "stddev: 0.0014942989361382028",
            "extra": "mean: 6.80904453571442 msec\nrounds: 56"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.8289851550327,
            "unit": "iter/sec",
            "range": "stddev: 0.0010983438834385446",
            "extra": "mean: 67.43549808333427 msec\nrounds: 12"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.860150267769802,
            "unit": "iter/sec",
            "range": "stddev: 0.001783081566916584",
            "extra": "mean: 101.41833266666664 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 82.4779266092432,
            "unit": "iter/sec",
            "range": "stddev: 0.0003001689993019065",
            "extra": "mean: 12.124456095237623 msec\nrounds: 42"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "a05843dd7572e0c0cf999a424a1f26cb43cb61a8",
          "message": "release: 0.5.0 (#96)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-13T17:26:04Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/a05843dd7572e0c0cf999a424a1f26cb43cb61a8"
        },
        "date": 1797188293102,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6482.890424675813,
            "unit": "iter/sec",
            "range": "stddev: 0.000012605985803932799",
            "extra": "mean: 154.25218297593028 usec\nrounds: 2984"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 715.9230302553382,
            "unit": "iter/sec",
            "range": "stddev: 0.0002859931927136133",
            "extra": "mean: 1.3967982000011148 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 372.7761180425966,
            "unit": "iter/sec",
            "range": "stddev: 0.00009671422768282008",
            "extra": "mean: 2.6825752820510123 msec\nrounds: 273"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 170.4912546169962,
            "unit": "iter/sec",
            "range": "stddev: 0.00012507561072170307",
            "extra": "mean: 5.865403490909089 msec\nrounds: 110"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.389101959820747,
            "unit": "iter/sec",
            "range": "stddev: 0.000953736085832313",
            "extra": "mean: 69.49704038461462 msec\nrounds: 13"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.686438918892266,
            "unit": "iter/sec",
            "range": "stddev: 0.0025068327130033834",
            "extra": "mean: 103.23711411111229 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 79.248300602203,
            "unit": "iter/sec",
            "range": "stddev: 0.0005862971880751442",
            "extra": "mean: 12.618567116279605 msec\nrounds: 43"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "27ed431d8a86eb4ff5a5a49d8ee5a6a5208bb6d5",
          "message": "fix(parquet-plugin): delay-load GDAL on Windows so the driver host-resolves (#101)\n\nThe bundled Windows ogr_Parquet.dll name-bound its libgdal imports to core's\ncontent-hashed gdal-<hash>.dll. That name exists only in a pip platform-wheel\npyramids-core, and only for the one core release the hash came from. In a\nconda/pixi environment (GDAL from conda-forge as an unhashed gdal.dll) the\ndlopen failed with error 126 -- and because core calls gdal.AllRegister() at\nimport, it took down `import pyramids`.\n\nResolve the GDAL imports from the libgdal already resident in the host process\ninstead of binding a fixed DLL name:\n\n- windows-delayload-hook.c: a __pfnDliNotifyHook2 that, on\n  dliNotePreLoadLibrary, returns the resident libgdal module -- found by the\n  GDALAllRegister export, not by name -- so every delayed GDAL import binds to\n  it for any DLL name (gdal-<hash>.dll or conda's gdal.dll) and any release.\n- build-windows.ps1 + windows-delayload.cmake: the plugin still imports core's\n  gdal DLL via the generated import lib; the inject (CMAKE_PROJECT_ogr_Parquet\n  _INCLUDE, deferred with cmake_language(DEFER) to when the ogr_Parquet target\n  exists) compiles the hook in, links delayimp.lib + psapi.lib, and converts\n  that import to a delay import with /DELAYLOAD:<core gdal dll>.\n- verify.py: add _pe_delay_imports (PE data directory 13) and invert\n  _check_link_pe to require GDAL in the delay-load directory and NOT as a\n  direct bound import; it no longer reads the core's vendored dir, so it runs\n  in a conda layout.\n- bundle-pypi-wheels.yml: a verify-conda-windows leg installs conda-forge\n  pyramids + geopandas and proves `import pyramids` and a Parquet read succeed;\n  it gates the release.\n\nLinux (#100, blocked on core RTLD_GLOBAL) and macOS (#97) are unchanged here.\n\nCloses #99",
          "timestamp": "2026-12-14T18:57:20Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/27ed431d8a86eb4ff5a5a49d8ee5a6a5208bb6d5"
        },
        "date": 1797280844399,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6641.938772039343,
            "unit": "iter/sec",
            "range": "stddev: 0.00001191492747712033",
            "extra": "mean: 150.55844901939074 usec\nrounds: 3060"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 750.7518780055032,
            "unit": "iter/sec",
            "range": "stddev: 0.00024241696849835003",
            "extra": "mean: 1.3319980000005671 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 372.2754314630749,
            "unit": "iter/sec",
            "range": "stddev: 0.00021102260177172192",
            "extra": "mean: 2.686183173759044 msec\nrounds: 282"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 167.30954248141077,
            "unit": "iter/sec",
            "range": "stddev: 0.0002904687301078721",
            "extra": "mean: 5.9769453981449185 msec\nrounds: 108"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.347753134629526,
            "unit": "iter/sec",
            "range": "stddev: 0.004088145569543588",
            "extra": "mean: 69.69732407692565 msec\nrounds: 13"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.185562605339067,
            "unit": "iter/sec",
            "range": "stddev: 0.001642246467622744",
            "extra": "mean: 98.17818011111336 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 85.66084591741154,
            "unit": "iter/sec",
            "range": "stddev: 0.0006556762587787153",
            "extra": "mean: 11.673944954549402 msec\nrounds: 44"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "27ed431d8a86eb4ff5a5a49d8ee5a6a5208bb6d5",
          "message": "fix(parquet-plugin): delay-load GDAL on Windows so the driver host-resolves (#101)\n\nThe bundled Windows ogr_Parquet.dll name-bound its libgdal imports to core's\ncontent-hashed gdal-<hash>.dll. That name exists only in a pip platform-wheel\npyramids-core, and only for the one core release the hash came from. In a\nconda/pixi environment (GDAL from conda-forge as an unhashed gdal.dll) the\ndlopen failed with error 126 -- and because core calls gdal.AllRegister() at\nimport, it took down `import pyramids`.\n\nResolve the GDAL imports from the libgdal already resident in the host process\ninstead of binding a fixed DLL name:\n\n- windows-delayload-hook.c: a __pfnDliNotifyHook2 that, on\n  dliNotePreLoadLibrary, returns the resident libgdal module -- found by the\n  GDALAllRegister export, not by name -- so every delayed GDAL import binds to\n  it for any DLL name (gdal-<hash>.dll or conda's gdal.dll) and any release.\n- build-windows.ps1 + windows-delayload.cmake: the plugin still imports core's\n  gdal DLL via the generated import lib; the inject (CMAKE_PROJECT_ogr_Parquet\n  _INCLUDE, deferred with cmake_language(DEFER) to when the ogr_Parquet target\n  exists) compiles the hook in, links delayimp.lib + psapi.lib, and converts\n  that import to a delay import with /DELAYLOAD:<core gdal dll>.\n- verify.py: add _pe_delay_imports (PE data directory 13) and invert\n  _check_link_pe to require GDAL in the delay-load directory and NOT as a\n  direct bound import; it no longer reads the core's vendored dir, so it runs\n  in a conda layout.\n- bundle-pypi-wheels.yml: a verify-conda-windows leg installs conda-forge\n  pyramids + geopandas and proves `import pyramids` and a Parquet read succeed;\n  it gates the release.\n\nLinux (#100, blocked on core RTLD_GLOBAL) and macOS (#97) are unchanged here.\n\nCloses #99",
          "timestamp": "2026-12-14T18:57:20Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/27ed431d8a86eb4ff5a5a49d8ee5a6a5208bb6d5"
        },
        "date": 1797379928637,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 11200.805228129459,
            "unit": "iter/sec",
            "range": "stddev: 0.000008923333501086514",
            "extra": "mean: 89.27929551784561 usec\nrounds: 3235"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 803.0639781802269,
            "unit": "iter/sec",
            "range": "stddev: 0.0002828879794186473",
            "extra": "mean: 1.2452307999993195 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 380.92641839386283,
            "unit": "iter/sec",
            "range": "stddev: 0.00014633350761169536",
            "extra": "mean: 2.6251789104478434 msec\nrounds: 268"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 212.38667053204574,
            "unit": "iter/sec",
            "range": "stddev: 0.00021271966311127977",
            "extra": "mean: 4.708393410447649 msec\nrounds: 134"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 12.522766938164692,
            "unit": "iter/sec",
            "range": "stddev: 0.007852240693621478",
            "extra": "mean: 79.85455649999966 msec\nrounds: 12"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 8.484187327555858,
            "unit": "iter/sec",
            "range": "stddev: 0.009224336803747787",
            "extra": "mean: 117.86632724999978 msec\nrounds: 8"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 80.7133750466493,
            "unit": "iter/sec",
            "range": "stddev: 0.0005661608130027121",
            "extra": "mean: 12.38952031707307 msec\nrounds: 41"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "27ed431d8a86eb4ff5a5a49d8ee5a6a5208bb6d5",
          "message": "fix(parquet-plugin): delay-load GDAL on Windows so the driver host-resolves (#101)\n\nThe bundled Windows ogr_Parquet.dll name-bound its libgdal imports to core's\ncontent-hashed gdal-<hash>.dll. That name exists only in a pip platform-wheel\npyramids-core, and only for the one core release the hash came from. In a\nconda/pixi environment (GDAL from conda-forge as an unhashed gdal.dll) the\ndlopen failed with error 126 -- and because core calls gdal.AllRegister() at\nimport, it took down `import pyramids`.\n\nResolve the GDAL imports from the libgdal already resident in the host process\ninstead of binding a fixed DLL name:\n\n- windows-delayload-hook.c: a __pfnDliNotifyHook2 that, on\n  dliNotePreLoadLibrary, returns the resident libgdal module -- found by the\n  GDALAllRegister export, not by name -- so every delayed GDAL import binds to\n  it for any DLL name (gdal-<hash>.dll or conda's gdal.dll) and any release.\n- build-windows.ps1 + windows-delayload.cmake: the plugin still imports core's\n  gdal DLL via the generated import lib; the inject (CMAKE_PROJECT_ogr_Parquet\n  _INCLUDE, deferred with cmake_language(DEFER) to when the ogr_Parquet target\n  exists) compiles the hook in, links delayimp.lib + psapi.lib, and converts\n  that import to a delay import with /DELAYLOAD:<core gdal dll>.\n- verify.py: add _pe_delay_imports (PE data directory 13) and invert\n  _check_link_pe to require GDAL in the delay-load directory and NOT as a\n  direct bound import; it no longer reads the core's vendored dir, so it runs\n  in a conda layout.\n- bundle-pypi-wheels.yml: a verify-conda-windows leg installs conda-forge\n  pyramids + geopandas and proves `import pyramids` and a Parquet read succeed;\n  it gates the release.\n\nLinux (#100, blocked on core RTLD_GLOBAL) and macOS (#97) are unchanged here.\n\nCloses #99",
          "timestamp": "2026-12-14T18:57:20Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/27ed431d8a86eb4ff5a5a49d8ee5a6a5208bb6d5"
        },
        "date": 1797434156829,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6609.62764119421,
            "unit": "iter/sec",
            "range": "stddev: 0.000011206675618306867",
            "extra": "mean: 151.29445322570737 usec\nrounds: 3100"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 719.8751333460117,
            "unit": "iter/sec",
            "range": "stddev: 0.00029410936822239786",
            "extra": "mean: 1.3891297999862218 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 373.59799675792283,
            "unit": "iter/sec",
            "range": "stddev: 0.00011874225222268165",
            "extra": "mean: 2.6766738812252298 msec\nrounds: 261"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 170.33901854569288,
            "unit": "iter/sec",
            "range": "stddev: 0.00005922992013061252",
            "extra": "mean: 5.870645542857541 msec\nrounds: 105"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 15.130666486247057,
            "unit": "iter/sec",
            "range": "stddev: 0.0016656394825021019",
            "extra": "mean: 66.09094192307688 msec\nrounds: 13"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.72971447774521,
            "unit": "iter/sec",
            "range": "stddev: 0.00529650296013491",
            "extra": "mean: 102.77793888888533 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 86.29059578470718,
            "unit": "iter/sec",
            "range": "stddev: 0.0004976116735049011",
            "extra": "mean: 11.588748355556314 msec\nrounds: 45"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "308fb4f61f1ff7694ee0e072166aa7ee5ff6048d",
          "message": "release: 0.6.0 (#104)\n\n--------\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-16T20:26:07Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/308fb4f61f1ff7694ee0e072166aa7ee5ff6048d"
        },
        "date": 1797504795805,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 20736.183598743897,
            "unit": "iter/sec",
            "range": "stddev: 0.00000513448615287238",
            "extra": "mean: 48.22488165375694 usec\nrounds: 3870"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1115.199183494116,
            "unit": "iter/sec",
            "range": "stddev: 0.000383239733811217",
            "extra": "mean: 896.7008000013266 usec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 620.8409323183837,
            "unit": "iter/sec",
            "range": "stddev: 0.00018432623387778865",
            "extra": "mean: 1.6107185398774149 msec\nrounds: 326"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 323.68185996407476,
            "unit": "iter/sec",
            "range": "stddev: 0.0003891910171427909",
            "extra": "mean: 3.0894533296088613 msec\nrounds: 179"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 19.070211382815565,
            "unit": "iter/sec",
            "range": "stddev: 0.007186253467479251",
            "extra": "mean: 52.43780364705941 msec\nrounds: 17"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 12.572141633368366,
            "unit": "iter/sec",
            "range": "stddev: 0.017196511959762156",
            "extra": "mean: 79.54094291666654 msec\nrounds: 12"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 118.40967439668852,
            "unit": "iter/sec",
            "range": "stddev: 0.0009547364379325444",
            "extra": "mean: 8.44525588888847 msec\nrounds: 63"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "308fb4f61f1ff7694ee0e072166aa7ee5ff6048d",
          "message": "release: 0.6.0 (#104)\n\n--------\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-16T20:26:07Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/308fb4f61f1ff7694ee0e072166aa7ee5ff6048d"
        },
        "date": 1797589663912,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 22185.601848729733,
            "unit": "iter/sec",
            "range": "stddev: 0.0000034141910168256397",
            "extra": "mean: 45.07427866137679 usec\nrounds: 4841"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1229.8631432873517,
            "unit": "iter/sec",
            "range": "stddev: 0.0003113886066068331",
            "extra": "mean: 813.0986000011831 usec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 746.1421980555438,
            "unit": "iter/sec",
            "range": "stddev: 0.00007670149954158814",
            "extra": "mean: 1.340227107655904 msec\nrounds: 418"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 391.73147593623804,
            "unit": "iter/sec",
            "range": "stddev: 0.0000406813754961775",
            "extra": "mean: 2.55276908144795 msec\nrounds: 221"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 21.648192693398062,
            "unit": "iter/sec",
            "range": "stddev: 0.007311826277848086",
            "extra": "mean: 46.193232578947104 msec\nrounds: 19"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 15.517774000148147,
            "unit": "iter/sec",
            "range": "stddev: 0.00673905587050505",
            "extra": "mean: 64.44223249999988 msec\nrounds: 14"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 161.37113476880032,
            "unit": "iter/sec",
            "range": "stddev: 0.000211109608743589",
            "extra": "mean: 6.196895135135042 msec\nrounds: 74"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "308fb4f61f1ff7694ee0e072166aa7ee5ff6048d",
          "message": "release: 0.6.0 (#104)\n\n--------\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-16T20:26:07Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/308fb4f61f1ff7694ee0e072166aa7ee5ff6048d"
        },
        "date": 1797674233873,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 12904.714774048278,
            "unit": "iter/sec",
            "range": "stddev: 0.00001433102190025885",
            "extra": "mean: 77.49105792024372 usec\nrounds: 3712"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 964.0027863523308,
            "unit": "iter/sec",
            "range": "stddev: 0.00030679274434979823",
            "extra": "mean: 1.0373414000014236 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 496.2752034437397,
            "unit": "iter/sec",
            "range": "stddev: 0.00011019812855001971",
            "extra": "mean: 2.015011012157824 msec\nrounds: 329"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 236.1427555567255,
            "unit": "iter/sec",
            "range": "stddev: 0.00007927640612263042",
            "extra": "mean: 4.234726564625791 msec\nrounds: 147"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 16.022672757039683,
            "unit": "iter/sec",
            "range": "stddev: 0.009618535445319792",
            "extra": "mean: 62.41155986666722 msec\nrounds: 15"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 11.305023193534343,
            "unit": "iter/sec",
            "range": "stddev: 0.013350229344938501",
            "extra": "mean: 88.45625372727478 msec\nrounds: 11"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 107.21057405650541,
            "unit": "iter/sec",
            "range": "stddev: 0.0007742467208078269",
            "extra": "mean: 9.327438163636259 msec\nrounds: 55"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "308fb4f61f1ff7694ee0e072166aa7ee5ff6048d",
          "message": "release: 0.6.0 (#104)\n\n--------\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-16T20:26:07Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/308fb4f61f1ff7694ee0e072166aa7ee5ff6048d"
        },
        "date": 1797760842110,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 13167.363069173547,
            "unit": "iter/sec",
            "range": "stddev: 0.000010556424518093044",
            "extra": "mean: 75.9453502380538 usec\nrounds: 3569"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 925.4359589987195,
            "unit": "iter/sec",
            "range": "stddev: 0.00029301001986362324",
            "extra": "mean: 1.0805718000000297 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 421.94652772804676,
            "unit": "iter/sec",
            "range": "stddev: 0.0001372263562851681",
            "extra": "mean: 2.369968548821714 msec\nrounds: 297"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 247.5369800520437,
            "unit": "iter/sec",
            "range": "stddev: 0.00017939850541755798",
            "extra": "mean: 4.0398004362408955 msec\nrounds: 149"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 15.845034081774804,
            "unit": "iter/sec",
            "range": "stddev: 0.0020967421284947977",
            "extra": "mean: 63.111255857140435 msec\nrounds: 14"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.895365988820787,
            "unit": "iter/sec",
            "range": "stddev: 0.003572564549349106",
            "extra": "mean: 91.7821394000029 msec\nrounds: 10"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 89.00272787291917,
            "unit": "iter/sec",
            "range": "stddev: 0.0012288973332869205",
            "extra": "mean: 11.235610681818997 msec\nrounds: 44"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "308fb4f61f1ff7694ee0e072166aa7ee5ff6048d",
          "message": "release: 0.6.0 (#104)\n\n--------\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-16T20:26:07Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/308fb4f61f1ff7694ee0e072166aa7ee5ff6048d"
        },
        "date": 1797853269277,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 13696.582808946898,
            "unit": "iter/sec",
            "range": "stddev: 0.000017391426772820164",
            "extra": "mean: 73.01091184195073 usec\nrounds: 3800"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 984.2089578078118,
            "unit": "iter/sec",
            "range": "stddev: 0.0002976201932202216",
            "extra": "mean: 1.0160443999893687 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 478.13564309026594,
            "unit": "iter/sec",
            "range": "stddev: 0.00013227308422615114",
            "extra": "mean: 2.09145671202599 msec\nrounds: 316"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 274.6995816700688,
            "unit": "iter/sec",
            "range": "stddev: 0.0002503783532256833",
            "extra": "mean: 3.6403404545444915 msec\nrounds: 165"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 20.287308328001316,
            "unit": "iter/sec",
            "range": "stddev: 0.0009747582017656849",
            "extra": "mean: 49.29190131249506 msec\nrounds: 16"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 13.79595859326599,
            "unit": "iter/sec",
            "range": "stddev: 0.003604372513146421",
            "extra": "mean: 72.48499574999556 msec\nrounds: 12"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 100.59636696072268,
            "unit": "iter/sec",
            "range": "stddev: 0.0005256979943657218",
            "extra": "mean: 9.940716849053254 msec\nrounds: 53"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "308fb4f61f1ff7694ee0e072166aa7ee5ff6048d",
          "message": "release: 0.6.0 (#104)\n\n--------\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-16T20:26:07Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/308fb4f61f1ff7694ee0e072166aa7ee5ff6048d"
        },
        "date": 1797938325255,
        "tool": "pytest",
        "benches": [
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6670.607127820958,
            "unit": "iter/sec",
            "range": "stddev: 0.000015827427250804312",
            "extra": "mean: 149.91139199748721 usec\nrounds: 3199"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 731.4413578603077,
            "unit": "iter/sec",
            "range": "stddev: 0.00026217184858778615",
            "extra": "mean: 1.3671635999983778 msec\nrounds: 5"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 372.11404787516074,
            "unit": "iter/sec",
            "range": "stddev: 0.00017803805345840962",
            "extra": "mean: 2.6873481549814713 msec\nrounds: 271"
          },
          {
            "name": "benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 172.8229513039822,
            "unit": "iter/sec",
            "range": "stddev: 0.00006373256066637432",
            "extra": "mean: 5.786268504586972 msec\nrounds: 109"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 14.605866845720483,
            "unit": "iter/sec",
            "range": "stddev: 0.0008934034845293901",
            "extra": "mean: 68.46563853846168 msec\nrounds: 13"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 10.200221877946177,
            "unit": "iter/sec",
            "range": "stddev: 0.0012328030401834807",
            "extra": "mean: 98.03708311111275 msec\nrounds: 9"
          },
          {
            "name": "benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 85.68428453048742,
            "unit": "iter/sec",
            "range": "stddev: 0.0005173959553814424",
            "extra": "mean: 11.670751590908003 msec\nrounds: 44"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "8c27836b716ae40f4eea2384cc808f97dbf71e2c",
          "message": "release: 0.7.0 (#120)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-23T11:17:13Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/8c27836b716ae40f4eea2384cc808f97dbf71e2c"
        },
        "date": 1798025050850,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 19552.69504495993,
            "unit": "iter/sec",
            "range": "stddev: 0.0000037646578228000678",
            "extra": "mean: 51.14384475902561 usec\nrounds: 4026"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1002.2195153373578,
            "unit": "iter/sec",
            "range": "stddev: 0.0003809411425100213",
            "extra": "mean: 997.7854000013052 usec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 576.570560947578,
            "unit": "iter/sec",
            "range": "stddev: 0.0004212447732776275",
            "extra": "mean: 1.734393095541554 msec\nrounds: 314"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 325.4927131008976,
            "unit": "iter/sec",
            "range": "stddev: 0.00014202948080212636",
            "extra": "mean: 3.0722653987341824 msec\nrounds: 158"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 18.552156528866256,
            "unit": "iter/sec",
            "range": "stddev: 0.005139914609402831",
            "extra": "mean: 53.90208941176453 msec\nrounds: 17"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 13.503448836534533,
            "unit": "iter/sec",
            "range": "stddev: 0.005023667879360964",
            "extra": "mean: 74.05515525000024 msec\nrounds: 12"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 120.03197344191373,
            "unit": "iter/sec",
            "range": "stddev: 0.000635432909373688",
            "extra": "mean: 8.331113546874436 msec\nrounds: 64"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "9bc6f136fb002d483706bfbdd90b9d8731e2071e",
          "message": "release: 0.7.1 (#123)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-23T21:05:40Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/9bc6f136fb002d483706bfbdd90b9d8731e2071e"
        },
        "date": 1798111221143,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 21232.02181328524,
            "unit": "iter/sec",
            "range": "stddev: 0.0000031330952973886364",
            "extra": "mean: 47.09867052671748 usec\nrounds: 4577"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1118.0532278287883,
            "unit": "iter/sec",
            "range": "stddev: 0.0003163379292773392",
            "extra": "mean: 894.4118000016488 usec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 697.7796623378895,
            "unit": "iter/sec",
            "range": "stddev: 0.0001638992706518363",
            "extra": "mean: 1.4331171485416045 msec\nrounds: 377"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 361.62342463229055,
            "unit": "iter/sec",
            "range": "stddev: 0.00010993658275038274",
            "extra": "mean: 2.765307587628843 msec\nrounds: 194"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 17.79192506653219,
            "unit": "iter/sec",
            "range": "stddev: 0.0048441790035038835",
            "extra": "mean: 56.20527268749953 msec\nrounds: 16"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 12.55157610928502,
            "unit": "iter/sec",
            "range": "stddev: 0.017639824088743872",
            "extra": "mean: 79.67126927272906 msec\nrounds: 11"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 121.01266526001285,
            "unit": "iter/sec",
            "range": "stddev: 0.0007489921893182484",
            "extra": "mean: 8.263597846154022 msec\nrounds: 65"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "fb2189e84a5dad94204e26d96a83175d3de7d27e",
          "message": "fix(netcdf): serialise lazy MDArray reads of one file onto a shared lock (#131)\n\nbuild_lazy_array resolved its default lock with _resolve_lock(None) ->\ndefault_lock() with no token, so every lazy array got a fresh, independent\nlock. Two CachingFileManagers opening the same NetCDF/HDF5 store concurrently\nfrom dask worker threads therefore never serialised and raced inside GDAL's\nnon-thread-safe OpenMDArray -- a native segfault (exit 139) that surfaced\nintermittently on #126's ubuntu-py3.11 native-wheel CI leg.\n\n- Key the default lock by the store path (default_lock(str(path))) in\n  _resolve_lock, so same-file readers share one process-local, pickle-safe\n  mutex while different files stay parallel. The primitive already exists on\n  the pyramids.lazy_support facade, so this is a one-line behavioural fix, not\n  a pyramids-core change. lock=<obj> and lock=False are unchanged.\n- Add tests/netcdf/lazy/test_mdarray_read_lock.py: the _resolve_lock contract\n  (same path => shared mutex, different paths independent, Path key, no-path\n  fresh, False -> DummyLock, explicit-lock passthrough) plus a wiring guard\n  that stubs the shape probe and spies on CachingFileManager's lock= to prove\n  build_lazy_array passes the path (fails if the call site is reverted).\n- Per-path serialisation covers same-file concurrency; cross-file HDF5\n  global-state races, if any, are a separate upstream concern.\n\nCloses #132",
          "timestamp": "2026-12-24T23:14:24Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/fb2189e84a5dad94204e26d96a83175d3de7d27e"
        },
        "date": 1798198025493,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6599.159453751764,
            "unit": "iter/sec",
            "range": "stddev: 0.000011773102311935805",
            "extra": "mean: 151.53445025964305 usec\nrounds: 3096"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 728.1626214333345,
            "unit": "iter/sec",
            "range": "stddev: 0.00023512759693175347",
            "extra": "mean: 1.3733195999975578 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 357.8624308372304,
            "unit": "iter/sec",
            "range": "stddev: 0.00024165404663201685",
            "extra": "mean: 2.79436988582587 msec\nrounds: 254"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 170.37457320042049,
            "unit": "iter/sec",
            "range": "stddev: 0.00010939467942206707",
            "extra": "mean: 5.869420425920293 msec\nrounds: 108"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 12.564019424386577,
            "unit": "iter/sec",
            "range": "stddev: 0.0017284478908660107",
            "extra": "mean: 79.59236341667975 msec\nrounds: 12"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.315731048358082,
            "unit": "iter/sec",
            "range": "stddev: 0.0012873565766910297",
            "extra": "mean: 107.3453060000323 msec\nrounds: 9"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 81.99074100547135,
            "unit": "iter/sec",
            "range": "stddev: 0.00029110888701600773",
            "extra": "mean: 12.196499113640996 msec\nrounds: 44"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "13f76ef414ee0f32e8f0563ecd22230f5354a3b6",
          "message": "fix(parquet-plugin): load the bundled Windows Parquet driver on a bare `import pyramids` (#135)\n\nOn Windows 0.7.2 the bundled Parquet driver failed with WinError 126 unless\n`pyramids_lazy` was imported first. #126 had delvewheel vendor the Arrow DLLs\ninto `pyramids_lazy.libs/`, a directory put on the search path only by\n`win_dll`, which runs only on `import pyramids_lazy`. Core loads the plugin with\na plain LoadLibrary and never imports the package, so `import pyramids` alone\ncould not resolve the plugin's Arrow dependencies.\n\n- repair-windows.py now moves the mangled Arrow DLLs beside ogr_Parquet.dll in\n  gdalplugins/ and regenerates RECORD, so the Windows loader resolves them from\n  the plugin's own directory with no dependence on %PATH% or import order; #125\n  stays fixed because the names remain hashed\n- verify.py gains assertion 6, check_core_only_load: a Windows subprocess that\n  imports pyramids but never pyramids_lazy loads the driver and round-trips a\n  Parquet via gdal.OpenEx(allowed_drivers=[\"Parquet\"])\n- require pyramids-core>=0.91.0 and relock: 0.90.0 carries the companion-dir\n  %PATH% fix (core #1842) the relocation needs, and 0.91.0 makes the eager\n  NetCDF cube accept clip (moved to the accepted-ops boundary test)\n- build the plugin against core 0.91.0 (PINNED_CORE_VERSION) so the pip-wheel\n  verify legs install a matching core\n- cover the relocation and the core-only-load check in\n  tests/ci/test_parquet_windows_134.py\n\nCloses #134",
          "timestamp": "2026-12-26T00:38:23Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/13f76ef414ee0f32e8f0563ecd22230f5354a3b6"
        },
        "date": 1798282456443,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 14896.79912730998,
            "unit": "iter/sec",
            "range": "stddev: 0.000005368463894544474",
            "extra": "mean: 67.12851475366419 usec\nrounds: 3423"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 986.4326059197266,
            "unit": "iter/sec",
            "range": "stddev: 0.0003342264777818712",
            "extra": "mean: 1.0137540000187073 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 485.21382923852923,
            "unit": "iter/sec",
            "range": "stddev: 0.00014961161245726187",
            "extra": "mean: 2.0609470294145384 msec\nrounds: 306"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 278.6549982548222,
            "unit": "iter/sec",
            "range": "stddev: 0.00003643674729861615",
            "extra": "mean: 3.5886670121220217 msec\nrounds: 165"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 18.261639204978355,
            "unit": "iter/sec",
            "range": "stddev: 0.0008304407106914317",
            "extra": "mean: 54.75959681250231 msec\nrounds: 16"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 12.509105768998007,
            "unit": "iter/sec",
            "range": "stddev: 0.003877818476148303",
            "extra": "mean: 79.94176550000513 msec\nrounds: 12"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 99.37329002415314,
            "unit": "iter/sec",
            "range": "stddev: 0.0004223851416560927",
            "extra": "mean: 10.063066240002172 msec\nrounds: 50"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "13f76ef414ee0f32e8f0563ecd22230f5354a3b6",
          "message": "fix(parquet-plugin): load the bundled Windows Parquet driver on a bare `import pyramids` (#135)\n\nOn Windows 0.7.2 the bundled Parquet driver failed with WinError 126 unless\n`pyramids_lazy` was imported first. #126 had delvewheel vendor the Arrow DLLs\ninto `pyramids_lazy.libs/`, a directory put on the search path only by\n`win_dll`, which runs only on `import pyramids_lazy`. Core loads the plugin with\na plain LoadLibrary and never imports the package, so `import pyramids` alone\ncould not resolve the plugin's Arrow dependencies.\n\n- repair-windows.py now moves the mangled Arrow DLLs beside ogr_Parquet.dll in\n  gdalplugins/ and regenerates RECORD, so the Windows loader resolves them from\n  the plugin's own directory with no dependence on %PATH% or import order; #125\n  stays fixed because the names remain hashed\n- verify.py gains assertion 6, check_core_only_load: a Windows subprocess that\n  imports pyramids but never pyramids_lazy loads the driver and round-trips a\n  Parquet via gdal.OpenEx(allowed_drivers=[\"Parquet\"])\n- require pyramids-core>=0.91.0 and relock: 0.90.0 carries the companion-dir\n  %PATH% fix (core #1842) the relocation needs, and 0.91.0 makes the eager\n  NetCDF cube accept clip (moved to the accepted-ops boundary test)\n- build the plugin against core 0.91.0 (PINNED_CORE_VERSION) so the pip-wheel\n  verify legs install a matching core\n- cover the relocation and the core-only-load check in\n  tests/ci/test_parquet_windows_134.py\n\nCloses #134",
          "timestamp": "2026-12-26T00:38:23Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/13f76ef414ee0f32e8f0563ecd22230f5354a3b6"
        },
        "date": 1798369412636,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 20573.44237363717,
            "unit": "iter/sec",
            "range": "stddev: 0.0000030118757743449583",
            "extra": "mean: 48.60635288148964 usec\nrounds: 4928"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 1221.9387867313603,
            "unit": "iter/sec",
            "range": "stddev: 0.00033493074515129813",
            "extra": "mean: 818.3716000004893 usec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 663.6048763492156,
            "unit": "iter/sec",
            "range": "stddev: 0.0001889300181739038",
            "extra": "mean: 1.5069208133331433 msec\nrounds: 375"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 355.0518807842168,
            "unit": "iter/sec",
            "range": "stddev: 0.0002569170142662841",
            "extra": "mean: 2.816489798029689 msec\nrounds: 203"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 4.265657498098261,
            "unit": "iter/sec",
            "range": "stddev: 0.13195931088764404",
            "extra": "mean: 234.43044840000056 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 2.656710027357046,
            "unit": "iter/sec",
            "range": "stddev: 0.29899146598522885",
            "extra": "mean: 376.40539980000085 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 157.59613580675128,
            "unit": "iter/sec",
            "range": "stddev: 0.0004837965333357446",
            "extra": "mean: 6.345333246154129 msec\nrounds: 65"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "f70b76ff9cd7e47281410ce1c169aa22e8837cbe",
          "message": "release: 0.7.4 (#139)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-28T12:22:28Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/f70b76ff9cd7e47281410ce1c169aa22e8837cbe"
        },
        "date": 1798462742412,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6689.182890374174,
            "unit": "iter/sec",
            "range": "stddev: 0.000013715204695444165",
            "extra": "mean: 149.49509026566065 usec\nrounds: 2825"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 745.3875418911524,
            "unit": "iter/sec",
            "range": "stddev: 0.00023227527133933378",
            "extra": "mean: 1.3415839999993295 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 362.1630833900279,
            "unit": "iter/sec",
            "range": "stddev: 0.0002639130671012908",
            "extra": "mean: 2.7611870062500543 msec\nrounds: 160"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 165.47716818922038,
            "unit": "iter/sec",
            "range": "stddev: 0.0004463597407885804",
            "extra": "mean: 6.043129761904777 msec\nrounds: 105"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 12.098477017600107,
            "unit": "iter/sec",
            "range": "stddev: 0.0028630916027905756",
            "extra": "mean: 82.65503158333587 msec\nrounds: 12"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.115225124406301,
            "unit": "iter/sec",
            "range": "stddev: 0.0011814132231219912",
            "extra": "mean: 109.70656087499897 msec\nrounds: 8"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 82.86106194299308,
            "unit": "iter/sec",
            "range": "stddev: 0.001024325324977505",
            "extra": "mean: 12.06839469047575 msec\nrounds: 42"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "bc4488d974eef71ab793eee25f4b7c79feafb636",
          "message": "release: 0.7.5 (#146)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-29T11:12:19Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/bc4488d974eef71ab793eee25f4b7c79feafb636"
        },
        "date": 1798548155871,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 13530.69441400811,
            "unit": "iter/sec",
            "range": "stddev: 0.000006345345092708552",
            "extra": "mean: 73.9060368523818 usec\nrounds: 3609"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 983.8667498077721,
            "unit": "iter/sec",
            "range": "stddev: 0.0002820198944220472",
            "extra": "mean: 1.0163978000022666 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 511.8153861429831,
            "unit": "iter/sec",
            "range": "stddev: 0.00017314024721597072",
            "extra": "mean: 1.9538294999998993 msec\nrounds: 342"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 239.78813778056679,
            "unit": "iter/sec",
            "range": "stddev: 0.00013735830240332007",
            "extra": "mean: 4.170348080000157 msec\nrounds: 150"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 8.66761079484007,
            "unit": "iter/sec",
            "range": "stddev: 0.09706871138407885",
            "extra": "mean: 115.37204700000049 msec\nrounds: 13"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 4.179172474619371,
            "unit": "iter/sec",
            "range": "stddev: 0.1605020669551937",
            "extra": "mean: 239.28182100000015 msec\nrounds: 10"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 112.77590798454497,
            "unit": "iter/sec",
            "range": "stddev: 0.0003328411390342951",
            "extra": "mean: 8.867142086207295 msec\nrounds: 58"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "bc4488d974eef71ab793eee25f4b7c79feafb636",
          "message": "release: 0.7.5 (#146)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-29T11:12:19Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/bc4488d974eef71ab793eee25f4b7c79feafb636"
        },
        "date": 1798631040098,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 13072.079127918116,
            "unit": "iter/sec",
            "range": "stddev: 0.000017493587299170908",
            "extra": "mean: 76.49892493874934 usec\nrounds: 4090"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 974.6201125731385,
            "unit": "iter/sec",
            "range": "stddev: 0.0002690871994596076",
            "extra": "mean: 1.0260407999993504 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 447.2701369231,
            "unit": "iter/sec",
            "range": "stddev: 0.00020436874035363787",
            "extra": "mean: 2.235785306122353 msec\nrounds: 294"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 263.9316419669849,
            "unit": "iter/sec",
            "range": "stddev: 0.00023543594073295064",
            "extra": "mean: 3.788859844721042 msec\nrounds: 161"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 3.024167070463038,
            "unit": "iter/sec",
            "range": "stddev: 0.16385823351277984",
            "extra": "mean: 330.6695617999992 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 13.014464309254395,
            "unit": "iter/sec",
            "range": "stddev: 0.0015912972601017494",
            "extra": "mean: 76.83758441666437 msec\nrounds: 12"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 96.30751166271871,
            "unit": "iter/sec",
            "range": "stddev: 0.0006439243917365357",
            "extra": "mean: 10.38340605769287 msec\nrounds: 52"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "ca6c9866512db6cd337beca2f60c19b17ea34c3e",
          "message": "release: 0.7.6 (#149)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-30T18:05:47Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/ca6c9866512db6cd337beca2f60c19b17ea34c3e"
        },
        "date": 1798718840947,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6530.121535841151,
            "unit": "iter/sec",
            "range": "stddev: 0.000011742168183795704",
            "extra": "mean: 153.13650665020725 usec\nrounds: 3158"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 760.5012676806409,
            "unit": "iter/sec",
            "range": "stddev: 0.0002638382716882892",
            "extra": "mean: 1.3149221999981364 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 379.2065642109256,
            "unit": "iter/sec",
            "range": "stddev: 0.0001792425278487909",
            "extra": "mean: 2.6370851519431273 msec\nrounds: 283"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 170.83692531684108,
            "unit": "iter/sec",
            "range": "stddev: 0.0000654920317547754",
            "extra": "mean: 5.853535458715143 msec\nrounds: 109"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 13.069227366271726,
            "unit": "iter/sec",
            "range": "stddev: 0.001858424739984748",
            "extra": "mean: 76.51561733333523 msec\nrounds: 12"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 9.055259973004956,
            "unit": "iter/sec",
            "range": "stddev: 0.00812243098967342",
            "extra": "mean: 110.43305249999946 msec\nrounds: 8"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 84.69607514530779,
            "unit": "iter/sec",
            "range": "stddev: 0.0006230495411949277",
            "extra": "mean: 11.806922555553632 msec\nrounds: 45"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "github-actions[bot]",
            "username": "github-actions[bot]",
            "email": "41898282+github-actions[bot]@users.noreply.github.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "ca6c9866512db6cd337beca2f60c19b17ea34c3e",
          "message": "release: 0.7.6 (#149)\n\nCo-authored-by: MAfarrag <MAfarrag@users.noreply.github.com>",
          "timestamp": "2026-12-30T18:05:47Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/ca6c9866512db6cd337beca2f60c19b17ea34c3e"
        },
        "date": 1798806649523,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 6544.523671118634,
            "unit": "iter/sec",
            "range": "stddev: 0.000012986112827986778",
            "extra": "mean: 152.7995084520908 usec\nrounds: 3017"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 743.493428782795,
            "unit": "iter/sec",
            "range": "stddev: 0.00023060877502719605",
            "extra": "mean: 1.345001799998613 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 361.7976141536478,
            "unit": "iter/sec",
            "range": "stddev: 0.0001622011893266609",
            "extra": "mean: 2.76397621454552 msec\nrounds: 275"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 160.9840749008161,
            "unit": "iter/sec",
            "range": "stddev: 0.0006443584175371321",
            "extra": "mean: 6.211794555555325 msec\nrounds: 108"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 12.665202366630039,
            "unit": "iter/sec",
            "range": "stddev: 0.002133487723613241",
            "extra": "mean: 78.95649599999881 msec\nrounds: 12"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 8.766304710685349,
            "unit": "iter/sec",
            "range": "stddev: 0.005351853721885958",
            "extra": "mean: 114.07315088889034 msec\nrounds: 9"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 78.16365436969917,
            "unit": "iter/sec",
            "range": "stddev: 0.0007795335108441066",
            "extra": "mean: 12.793670000000137 msec\nrounds: 42"
          }
        ]
      },
      {
        "commit": {
          "author": {
            "name": "Mostafa Farrag",
            "username": "MAfarrag",
            "email": "moah.farag@gmail.com"
          },
          "committer": {
            "name": "GitHub",
            "username": "web-flow",
            "email": "noreply@github.com"
          },
          "id": "9d337a8db37d5484e03ab09e9af4ddfcf01b406e",
          "message": "fix(deps): require pyramids-core 0.92.0 and follow its moved helpers (#151)\n\npyramids-core 0.92.0 moves the time-axis analytics of\n`DatasetCollection` to `dc.series`, and the private `_cube` and\n`_stacked_cube` helpers move with them\n(serapeum-org/pyramids-core#2087). The lazy analytics tests use both\nhelpers, so 13 of the 40 fail on 0.92.0 until they follow the move.\nThe old and new locations never exist in the same release, so the floor\nand the tests have to change together.\n\n- raise the `pyramids-core` floor from 0.91.0 to 0.92.0, and the `viz`\n  extra from 0.87.0, and relock; no other package changes version\n- point the lazy analytics tests at `dc.series`\n- guard the new floor in `tests/ci/test_core_floor.py`\n- expect a chunked read of an overview level to fail at `read_array`\n  with a `ValueError`; core no longer waits until `compute()`\n- replace the deprecated `read_array(threadsafe=)` with `thread_safe=`\n  in the tests\n- update the floor in the installation guide and workflow comments\n\nNo code in `src/` changes. `dc.cumsum(lazy=True)` and the other public\nmethods still work and forward to `dc.series`.\n\nCloses #144",
          "timestamp": "2027-01-02T09:29:44Z",
          "url": "https://github.com/serapeum-org/pyramids-lazy/commit/9d337a8db37d5484e03ab09e9af4ddfcf01b406e"
        },
        "date": 1798888611051,
        "tool": "pytest",
        "benches": [
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_eager",
            "value": 11292.921950859936,
            "unit": "iter/sec",
            "range": "stddev: 0.000009245599645554112",
            "extra": "mean: 88.55104147105628 usec\nrounds: 2990"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_build",
            "value": 965.1080599105533,
            "unit": "iter/sec",
            "range": "stddev: 0.00004300956238585604",
            "extra": "mean: 1.036153402441464 msec\nrounds: 82"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_read_array_lazy_compute",
            "value": 344.2953767852559,
            "unit": "iter/sec",
            "range": "stddev: 0.00032055209436032434",
            "extra": "mean: 2.904482800022379 msec\nrounds: 5"
          },
          {
            "name": "tests/benchmarks/test_bench_netcdf.py::test_chunk_lazy_cube",
            "value": 196.0869300485446,
            "unit": "iter/sec",
            "range": "stddev: 0.00012295729315167983",
            "extra": "mean: 5.099778959017989 msec\nrounds: 122"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr",
            "value": 11.239400029873455,
            "unit": "iter/sec",
            "range": "stddev: 0.002314835316991744",
            "extra": "mean: 88.97272072726992 msec\nrounds: 11"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_write_dataset_to_zarr_with_overviews",
            "value": 7.78719829765662,
            "unit": "iter/sec",
            "range": "stddev: 0.003553602135916017",
            "extra": "mean: 128.41588999999232 msec\nrounds: 8"
          },
          {
            "name": "tests/benchmarks/test_bench_zarr.py::test_read_dataset_from_zarr",
            "value": 71.2689542935766,
            "unit": "iter/sec",
            "range": "stddev: 0.0003651300792337397",
            "extra": "mean: 14.031355025650054 msec\nrounds: 39"
          }
        ]
      }
    ]
  }
}
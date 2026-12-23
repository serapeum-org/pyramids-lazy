"""Tests for the lazy mesh multi-file opener (:func:`open_mesh_mfdataset`).

The lazy half of serapeum-org/pyramids-core#1458: ``MeshDataset.open_mfdataset`` reads a run
eagerly and joins it with ``concat``; ``open_mesh_mfdataset`` builds the same time-stacked dataset
but holds each temporal variable as a :class:`dask.array.Array`, read out-of-core at ``.compute()``.

Core's ``MeshDataset.open_mfdataset(chunks=...)`` forwarder is the pyramids-core half and does not
exist yet, so these tests call :func:`open_mesh_mfdataset` **directly** and assert parity against the
eager ``MeshDataset.open_mfdataset`` that ships today. The fixture mirrors core's own
``tests/netcdf/ugrid/test_parity_batch.py`` (three single-step files whose names sort WRONG lexically
-- ``t10`` before ``t2`` -- so the dated sort is actually exercised).
"""

from __future__ import annotations

import inspect
from pathlib import Path

import numpy as np
import pytest
from pyramids.netcdf.ugrid import MeshDataset
from pyramids.netcdf.ugrid.dataset import TIME_CALENDAR_ATTR, TIME_UNITS_ATTR

from tests._marks import requires_dask

pytestmark = pytest.mark.lazy

_NODE_X = np.array([0.0, 1.0, 1.0, 0.0])
_NODE_Y = np.array([0.0, 0.0, 1.0, 1.0])
_TRIANGLES = np.array([[0, 1, 2], [0, 2, 3]])

# A committed file declaring two UGRID topologies, `mesh_a` (temporal var `d_a` = [[1, 2]]) and
# `mesh_b` (temporal var `d_b` = [[100, 200]]), on disjoint node coordinates. Resolved relative to
# this test file (not the CWD) so it is found whether pytest runs from the main checkout or the
# worktree. Generated once via core's xarray interop writer; read here through GDAL alone.
_TWO_TOPOLOGY_FIXTURE = str(
    Path(__file__).parents[2] / "data" / "netcdf" / "ugrid" / "two_topologies.nc"
)


def _write_run(directory, *, dated: bool) -> list:
    """Write three single-step mesh files whose names sort wrong lexically (t10 before t2)."""
    paths = []
    for label, day in (("t9", 9), ("t10", 10), ("t2", 2)):
        ds = MeshDataset.from_arrays(
            node_x=_NODE_X,
            node_y=_NODE_Y,
            face_node_connectivity=_TRIANGLES,
            data={"d": np.array([[float(day), float(day) * 2]])},
            data_locations={"d": "face"},
        )
        ds["d"].dimensions = ("time", "mesh2d_nFaces")
        if dated:
            ds["d"].attributes = {
                **ds["d"].attributes,
                "time_values": [np.datetime64(f"2001-01-{day:02d}")],
                TIME_UNITS_ATTR: "days since 2001-01-01",
                TIME_CALENDAR_ATTR: "standard",
            }
        path = directory / f"run_{label}.nc"
        ds.io.to_file(str(path))
        paths.append(path)
    return paths


def _write_static_and_temporal(directory) -> list:
    """Write two dated files carrying one temporal variable ``d`` and one static variable ``z``."""
    paths = []
    for label, day in (("a", 1), ("b", 2)):
        ds = MeshDataset.from_arrays(
            node_x=_NODE_X,
            node_y=_NODE_Y,
            face_node_connectivity=_TRIANGLES,
            data={
                "d": np.array([[float(day), float(day) * 2]]),
                "z": np.array([10.0, 20.0]),
            },
            data_locations={"d": "face", "z": "face"},
        )
        ds["d"].dimensions = ("time", "mesh2d_nFaces")
        ds["z"].dimensions = ("mesh2d_nFaces",)
        ds["d"].attributes = {
            **ds["d"].attributes,
            "time_values": [np.datetime64(f"2001-01-{day:02d}")],
            TIME_UNITS_ATTR: "days since 2001-01-01",
            TIME_CALENDAR_ATTR: "standard",
        }
        path = directory / f"run_{label}.nc"
        ds.io.to_file(str(path))
        paths.append(path)
    return paths


class TestLaziness:
    """The result is a lazy wrapper over dask arrays, not a materialised dataset."""

    @requires_dask
    def test_returns_a_lazy_mesh_dataset(self, tmp_path):
        from pyramids_lazy import LazyMeshDataset
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        lazy = open_mesh_mfdataset(str(tmp_path / "run_*.nc"))
        assert isinstance(lazy, LazyMeshDataset)

    @requires_dask
    def test_a_temporal_variable_is_a_dask_array(self, tmp_path):
        import dask.array as da

        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        lazy = open_mesh_mfdataset(str(tmp_path / "run_*.nc"))
        assert isinstance(lazy["d"], da.Array)
        # The stacked time axis is three steps long but nothing is read until compute.
        assert lazy["d"].shape[0] == 3

    @requires_dask
    def test_one_chunk_per_file_by_default(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        lazy = open_mesh_mfdataset(str(tmp_path / "run_*.nc"))
        # Three single-step files -> three blocks of length one along the time axis.
        assert lazy["d"].chunks[0] == (1, 1, 1)

    @requires_dask
    def test_reads_nothing_at_open_and_one_file_per_block_at_compute(
        self, tmp_path, monkeypatch
    ):
        """Guard the module's reason to exist: open is metadata-only, reads happen at compute.

        Two independent checks, because the per-block loader is not the only way a value could be
        read eagerly:

        1. The dask graph is not materialised at open. A call-counter on the per-block loader
           `_load_mesh_variable` reads 0 at open and once per file at compute. (This catches a graph
           computed at open, but NOT a stray read that bypasses this loader -- see check 2.)
        2. No variable value is materialised at open by any path. The head dataset's temporal
           variable still holds only its lazy loader (`_data is None`) after `open_mesh_mfdataset`;
           a stray `.data`/`.load_array()` during graph build -- which would route through core's own
           loader, not `_load_mesh_variable`, so check 1 would miss it -- populates `_data` and fails
           here.
        """
        import pyramids_lazy.mesh.mfdataset as mm

        _write_run(tmp_path, dated=True)
        reads = {"n": 0}
        original = mm._load_mesh_variable

        def counting(*args, **kwargs):
            reads["n"] += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(mm, "_load_mesh_variable", counting)
        lazy = mm.open_mesh_mfdataset(str(tmp_path / "run_*.nc"))
        assert reads["n"] == 0, f"open must read no variable values, read {reads['n']}"
        head_var = lazy._head._data_variables["d"]
        assert head_var._data is None, "open must not materialise any variable value"
        assert head_var.has_data_source, "but the lazy loader must still be available"
        lazy.compute()
        assert reads["n"] == 3, (
            f"compute must read each of 3 files once, read {reads['n']}"
        )


class TestEagerParity:
    """`.compute()` must equal the eager `MeshDataset.open_mfdataset` byte for byte."""

    @requires_dask
    def test_compute_matches_eager_dated_order(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        pattern = str(tmp_path / "run_*.nc")
        eager = MeshDataset.open_mfdataset(pattern)
        lazy = open_mesh_mfdataset(pattern).compute()
        # A dated run comes back in time order (t2, t9, t10), not lexical.
        assert lazy["d"].data[:, 0].tolist() == [2.0, 9.0, 10.0]
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)

    @requires_dask
    def test_compute_matches_eager_sort_false(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        pattern = str(tmp_path / "run_*.nc")
        eager = MeshDataset.open_mfdataset(pattern, sort=False)
        lazy = open_mesh_mfdataset(pattern, sort=False).compute()
        assert lazy["d"].data[:, 0].tolist() == [10.0, 2.0, 9.0]
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)

    @requires_dask
    def test_joined_time_values_match_eager(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import _time_stamps, open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        pattern = str(tmp_path / "run_*.nc")
        eager = MeshDataset.open_mfdataset(pattern)
        lazy = open_mesh_mfdataset(pattern).compute()
        assert _time_stamps(lazy) == _time_stamps(eager)
        assert lazy["d"].n_time_steps == 3

    @requires_dask
    def test_an_explicit_sequence_is_stacked_in_that_order(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        paths = _write_run(tmp_path, dated=False)
        ordered = [str(paths[2]), str(paths[0]), str(paths[1])]  # t2, t9, t10
        eager = MeshDataset.open_mfdataset(ordered, sort=False)
        lazy = open_mesh_mfdataset(ordered, sort=False).compute()
        assert lazy["d"].data[:, 0].tolist() == [2.0, 9.0, 10.0]
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)

    @requires_dask
    def test_sort_false_preserves_caller_order_for_dated_files(self, tmp_path):
        """`sort=False` keeps the caller's order even for DATED files -- it does not re-sort.

        The clause that only became reachable through core once it forwarded `sort` (core
        849f1abd58): a dated run given out of chronological order must come back in the GIVEN
        order under `sort=False`, not re-stamped into time order. `sort=True` would reorder it.
        """
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        c = tmp_path / "c.nc"
        _write_one(
            a,
            data={"d": [[9.0, 18.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=9,
        )
        _write_one(
            b,
            data={"d": [[2.0, 4.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=2,
        )
        _write_one(
            c,
            data={"d": [[5.0, 10.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=5,
        )
        seq = [str(a), str(b), str(c)]  # dated but given 9, 2, 5 -- not chronological
        eager = MeshDataset.open_mfdataset(seq, sort=False)
        lazy = open_mesh_mfdataset(seq, sort=False).compute()
        assert lazy["d"].data[:, 0].tolist() == [9.0, 2.0, 5.0], (
            "caller order must be preserved"
        )
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)
        # Sanity: sort=True on the same input WOULD reorder to chronological, proving the
        # difference is real and sort=False is genuinely suppressing the sort.
        chrono = open_mesh_mfdataset(seq, sort=True).compute()
        assert chrono["d"].data[:, 0].tolist() == [2.0, 5.0, 9.0]

    @requires_dask
    def test_a_single_path_is_accepted(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        paths = _write_run(tmp_path, dated=True)
        lazy = open_mesh_mfdataset(str(paths[0])).compute()
        assert lazy["d"].n_time_steps == 1

    @requires_dask
    def test_a_run_of_several_files_names_no_source(self, tmp_path):
        """A mesh stacked from different files names none of them (#111).

        Naming the first one made `mesh.io.to_kerchunk` index that file alone. The value is spelled
        out rather than read off the eager result, which only drops the name from
        serapeum-org/pyramids-core#1874 on.
        """
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        paths = [str(path) for path in _write_run(tmp_path, dated=True)]
        lazy = open_mesh_mfdataset(paths, chunks="auto")
        assert lazy.compute()._file_name is None
        # `compute` clears the name on the result; the head it rebuilds from is left as it was.
        assert lazy._head._file_name == paths[2]
        assert lazy.compute()["d"].data[:, 0].tolist() == [2.0, 9.0, 10.0]

    @requires_dask
    @pytest.mark.parametrize("repeats", [1, 2])
    def test_a_run_of_one_file_keeps_its_source(self, tmp_path, repeats):
        """One file is still named, also when it is stacked with itself, as core's `concat` does."""
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        path = str(_write_run(tmp_path, dated=True)[0])
        mesh = open_mesh_mfdataset([path] * repeats, chunks="auto").compute()
        assert mesh._file_name == path
        assert mesh["d"].n_time_steps == repeats


class TestStaticVariables:
    """A static variable is carried from the head file unchanged, exactly as concat does."""

    @requires_dask
    def test_static_variable_is_not_stacked_but_survives_compute(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_static_and_temporal(tmp_path)
        pattern = str(tmp_path / "run_*.nc")
        eager = MeshDataset.open_mfdataset(pattern)
        lazy = open_mesh_mfdataset(pattern)
        # `z` is static: it is not one of the lazily-stacked temporal arrays.
        assert "z" not in lazy.temporal_variable_names
        assert "d" in lazy.temporal_variable_names
        with pytest.raises(KeyError, match="static"):
            _ = lazy["z"]
        materialised = lazy.compute()
        np.testing.assert_array_equal(materialised["z"].data, eager["z"].data)
        assert materialised["z"].n_time_steps == 0


class TestRefusals:
    """The lazy path refuses the same malformed runs the eager path refuses."""

    @requires_dask
    def test_a_pattern_matching_nothing_is_refused(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        with pytest.raises(ValueError, match="matches no file"):
            open_mesh_mfdataset(str(tmp_path / "absent_*.nc"))

    @requires_dask
    def test_an_empty_sequence_is_refused(self):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        with pytest.raises(ValueError, match="nothing to open"):
            open_mesh_mfdataset([])

    @requires_dask
    def test_a_file_on_a_different_topology_is_refused(self, tmp_path):
        from pyramids.netcdf.ugrid.dataset import AlignmentError

        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        good = _write_run(tmp_path, dated=True)[0]
        other = MeshDataset.from_arrays(
            node_x=np.array([0.0, 9.0, 9.0]),
            node_y=np.array([0.0, 0.0, 9.0]),
            face_node_connectivity=np.array([[0, 1, 2]]),
            data={"d": np.array([[1.0]])},
            data_locations={"d": "face"},
        )
        other["d"].dimensions = ("time", "mesh2d_nFaces")
        other_path = tmp_path / "other.nc"
        other.io.to_file(str(other_path))
        with pytest.raises(AlignmentError):
            open_mesh_mfdataset([str(good), str(other_path)], sort=False)


class TestChunks:
    """A non-None `chunks` rechunks each stacked variable."""

    @requires_dask
    def test_chunks_rechunks_the_time_axis(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        pattern = str(tmp_path / "run_*.nc")
        lazy = open_mesh_mfdataset(pattern, chunks={0: 3})
        # Rechunked to a single 3-step block along time, and still correct on compute.
        assert lazy["d"].chunks[0] == (3,)
        np.testing.assert_array_equal(
            lazy.compute()["d"].data, MeshDataset.open_mfdataset(pattern)["d"].data
        )


def _write_one(path, *, data, dims, dated_day=None) -> None:
    """Write a single mesh file on the shared topology with arbitrary variables and dimensions.

    Args:
        path: Destination ``.nc`` path.
        data: Mapping of variable name to its array.
        dims: Mapping of variable name to its dimension-name tuple (what makes it temporal/static).
        dated_day: When set, stamps variable ``d`` with a CF time coordinate for that day of Jan 2001.
    """
    ds = MeshDataset.from_arrays(
        node_x=_NODE_X,
        node_y=_NODE_Y,
        face_node_connectivity=_TRIANGLES,
        data={name: np.asarray(array, dtype="float64") for name, array in data.items()},
        data_locations={name: "face" for name in data},
    )
    for name, dim in dims.items():
        ds[name].dimensions = dim
    if dated_day is not None:
        ds["d"].attributes = {
            **ds["d"].attributes,
            "time_values": [np.datetime64(f"2001-01-{dated_day:02d}")],
            TIME_UNITS_ATTR: "days since 2001-01-01",
            TIME_CALENDAR_ATTR: "standard",
        }
    ds.io.to_file(str(path))


class TestAccessors:
    """The wrapper's inspection surface, before any materialisation."""

    @requires_dask
    def test_metadata_accessors_read_from_the_head_file(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_static_and_temporal(tmp_path)
        head = MeshDataset.open_mfdataset(str(tmp_path / "run_*.nc"))
        lazy = open_mesh_mfdataset(str(tmp_path / "run_*.nc"))
        assert lazy.mesh is not None
        assert lazy.crs == head.crs
        assert sorted(lazy.variable_names) == ["d", "z"]
        assert set(lazy.temporal_variables) == {"d"}
        assert lazy.chunks == {"d": lazy["d"].chunks}
        assert "d" in lazy and "z" in lazy
        assert "absent" not in lazy

    def test_data_variable_names_alias_warns_and_matches(self, tmp_path):
        """The pre-0.82 ``data_variable_names`` name still works, deprecated."""
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_static_and_temporal(tmp_path)
        lazy = open_mesh_mfdataset(str(tmp_path / "run_*.nc"))
        with pytest.warns(DeprecationWarning, match="use variable_names"):
            legacy = lazy.data_variable_names
        assert sorted(legacy) == sorted(lazy.variable_names)

    @requires_dask
    def test_getitem_unknown_variable_raises_plain_keyerror(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        lazy = open_mesh_mfdataset(str(tmp_path / "run_*.nc"))
        with pytest.raises(KeyError) as exc_info:
            _ = lazy["nope"]
        assert "static" not in str(exc_info.value), (
            "unknown var must not claim to be static"
        )

    @requires_dask
    def test_repr_names_the_temporal_variables(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        text = repr(open_mesh_mfdataset(str(tmp_path / "run_*.nc")))
        assert "LazyMeshDataset" in text, f"repr should name the class, got: {text}"
        assert "d" in text, f"repr should list the temporal variable, got: {text}"

    @requires_dask
    def test_load_is_an_alias_for_compute(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        _write_run(tmp_path, dated=True)
        pattern = str(tmp_path / "run_*.nc")
        lazy = open_mesh_mfdataset(pattern)
        np.testing.assert_array_equal(lazy.load()["d"].data, lazy.compute()["d"].data)


class TestJoinMismatchRefusals:
    """The static/temporal and variable-set mismatches concat refuses, refused here too."""

    @requires_dask
    def test_static_in_head_but_temporal_in_another_is_refused(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        _write_one(a, data={"d": [1.0, 2.0]}, dims={"d": ("mesh2d_nFaces",)})
        _write_one(b, data={"d": [[3.0, 4.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        with pytest.raises(ValueError, match="static in one dataset but temporal"):
            open_mesh_mfdataset([str(a), str(b)], sort=False)

    @requires_dask
    def test_temporal_in_head_but_static_in_another_is_refused(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        _write_one(a, data={"d": [[1.0, 2.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        _write_one(b, data={"d": [3.0, 4.0]}, dims={"d": ("mesh2d_nFaces",)})
        with pytest.raises(ValueError, match="temporal in one dataset but static"):
            open_mesh_mfdataset([str(a), str(b)], sort=False)

    @requires_dask
    def test_mismatched_variable_sets_are_refused(self, tmp_path):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        _write_one(a, data={"d": [[1.0, 2.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        _write_one(
            b,
            data={"d": [[3.0, 4.0]], "e": [[5.0, 6.0]]},
            dims={"d": ("time", "mesh2d_nFaces"), "e": ("time", "mesh2d_nFaces")},
        )
        with pytest.raises(ValueError, match="same variables in every file"):
            open_mesh_mfdataset([str(a), str(b)], sort=False)


class TestBackendForwarding:
    """The additive, duck-typed backend methods core reaches via `getattr`."""

    @requires_dask
    def test_open_mesh_mfdataset_forwards_through_the_singleton(self, tmp_path):
        from pyramids_lazy import LazyMeshDataset, backend

        _write_run(tmp_path, dated=True)
        pattern = str(tmp_path / "run_*.nc")
        lazy = backend.open_mesh_mfdataset(pattern)
        assert isinstance(lazy, LazyMeshDataset)
        np.testing.assert_array_equal(
            lazy.compute()["d"].data, MeshDataset.open_mfdataset(pattern)["d"].data
        )

    def test_lazy_mesh_type_returns_the_wrapper_class(self):
        from pyramids_lazy import LazyMeshDataset, backend

        assert backend.lazy_mesh_type() is LazyMeshDataset


class _MeshWithBothNames:
    """A mesh of a core that renamed `time_values`, where reading the old name warns."""

    time_stamp = ["stamp"]

    @property
    def time_values(self):
        raise AssertionError("the deprecated name must not be read")


class _MeshWithOldName:
    """A mesh of a core up to 0.90.0, which has only `time_values`."""

    time_values = ["stamp"]


class TestTimeStamps:
    """The stamps are read under the name the installed core gives them."""

    @pytest.mark.parametrize("mesh", [_MeshWithBothNames(), _MeshWithOldName()])
    def test_reads_time_stamp_when_core_has_it(self, mesh):
        from pyramids_lazy.mesh.mfdataset import _time_stamps

        assert _time_stamps(mesh) == ["stamp"]


class TestTimeCoordinateJoin:
    """A run whose files share no one time coordinate carries none, as concat does."""

    @requires_dask
    def test_a_mix_of_dated_and_undated_files_drops_the_stale_time_values(
        self, tmp_path
    ):
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        _write_one(
            a,
            data={"d": [[1.0, 2.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=1,
        )
        _write_one(b, data={"d": [[3.0, 4.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        pattern = [str(a), str(b)]
        eager = MeshDataset.open_mfdataset(pattern, sort=False)
        lazy = open_mesh_mfdataset(pattern, sort=False).compute()
        assert "time_values" not in lazy["d"].attributes, (
            "stale coordinate must be dropped"
        )
        assert "time_values" not in eager["d"].attributes
        assert not {TIME_UNITS_ATTR, TIME_CALENDAR_ATTR} & set(lazy["d"].attributes), (
            "the units describe the dropped stamps, so they go with them"
        )
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)

    @requires_dask
    @pytest.mark.parametrize(
        "days, expected",
        [
            pytest.param((1, None), None, id="dates-then-numbers"),
            pytest.param((None, 1), None, id="numbers-then-dates"),
            pytest.param((None, None), [0.0, 0.0], id="numbers-only"),
        ],
    )
    def test_plain_number_stamps_join_only_with_each_other(
        self, tmp_path, days, expected
    ):
        """Dates beside plain numbers leave no time axis; numbers alone still join (#117).

        Core reads the stored numbers of a time axis without CF units from
        serapeum-org/pyramids-core#1890 on. They are set by hand here, so the test also covers the
        releases before it, which read no stamps from such a file.
        """
        from pyramids_lazy.mesh.mfdataset import LazyMeshDataset, _build_lazy_variables

        parts = []
        for index, day in enumerate(days):
            path = tmp_path / f"{index}.nc"
            _write_one(
                path,
                data={"d": [[1.0, 2.0]]},
                dims={"d": ("time", "mesh2d_nFaces")},
                dated_day=day,
            )
            part = MeshDataset.read_file(str(path))
            if day is None:
                part["d"].attributes = {**part["d"].attributes, "time_values": [0.0]}
            parts.append(part)

        joined = LazyMeshDataset(parts[0], *_build_lazy_variables(parts, None, None))
        attributes = joined.compute()["d"].attributes
        assert attributes.get("time_values") == expected
        assert not {TIME_UNITS_ATTR, TIME_CALENDAR_ATTR} & set(attributes)

    @requires_dask
    def test_mixed_dated_and_undated_under_sort_true_keeps_undated_in_place(
        self, tmp_path
    ):
        """Dated files reorder within their own slots under `sort=True`; undated files stay put.

        Review L3: the sort reorders only the dated files, dropping them back into the slots they
        occupied, and leaves undated files where they were given. With a dated/undated/dated
        sequence out of time order, the two dated files swap into time order while the middle
        undated file does not move -- matching the eager path exactly.
        """
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        c = tmp_path / "c.nc"
        _write_one(
            a,
            data={"d": [[9.0, 18.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=9,
        )
        _write_one(b, data={"d": [[5.0, 10.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        _write_one(
            c,
            data={"d": [[2.0, 4.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=2,
        )
        seq = [str(a), str(b), str(c)]
        eager = MeshDataset.open_mfdataset(seq, sort=True)
        lazy = open_mesh_mfdataset(seq, sort=True).compute()
        assert lazy["d"].data[:, 0].tolist() == [2.0, 5.0, 9.0], (
            "undated b must stay in slot 1"
        )
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)

    @requires_dask
    def test_sort_false_keeps_mixed_dated_and_undated_in_exact_caller_slots(
        self, tmp_path
    ):
        """`sort=False` freezes a dated/undated/dated run in its GIVEN order -- nothing moves.

        The core agent's confirmation request: with `sort` now forwarded from core, prove that
        `sort=False` preserves the caller's exact order including the undated file in its given
        slot. The mirror of `test_mixed_dated_and_undated_under_sort_true_keeps_undated_in_place`:
        the same out-of-time-order sequence that `sort=True` reorders to `[2, 5, 9]` must come back
        unchanged as `[9, 5, 2]` under `sort=False` -- the two dated files are NOT re-stamped and
        the undated middle file stays exactly where it was given. Matches the eager path.
        """
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        c = tmp_path / "c.nc"
        _write_one(
            a,
            data={"d": [[9.0, 18.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=9,
        )
        _write_one(b, data={"d": [[5.0, 10.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        _write_one(
            c,
            data={"d": [[2.0, 4.0]]},
            dims={"d": ("time", "mesh2d_nFaces")},
            dated_day=2,
        )
        seq = [str(a), str(b), str(c)]
        eager = MeshDataset.open_mfdataset(seq, sort=False)
        lazy = open_mesh_mfdataset(seq, sort=False).compute()
        assert lazy["d"].data[:, 0].tolist() == [9.0, 5.0, 2.0], (
            "sort=False must keep dated AND undated files in their given slots"
        )
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)


class TestMeshNameSelection:
    """The per-block loader re-selects the topology by name on every lazy read."""

    @requires_dask
    def test_loader_forwards_mesh_name_and_honours_a_wrong_one(self, tmp_path):
        """`_load_mesh_variable` re-selects by `mesh_name`; a wrong name is rejected.

        The per-block loader re-opens each file and re-selects the topology by the resolved
        `mesh_name` so a multi-topology file reads the same mesh on every block. If it dropped
        `mesh_name`, a wrong name would silently read the default topology instead of raising.
        """
        import pyramids_lazy.mesh.mfdataset as mm

        path = tmp_path / "a.nc"
        _write_one(
            path, data={"d": [[1.0, 2.0]]}, dims={"d": ("time", "mesh2d_nFaces")}
        )
        selected = mm._load_mesh_variable(str(path), "d", mesh_name="mesh2d")
        np.testing.assert_array_equal(selected, np.array([[1.0, 2.0]]))
        with pytest.raises(ValueError, match="mesh2d|topology|named"):
            mm._load_mesh_variable(str(path), "d", mesh_name="not_a_topology")

    @requires_dask
    def test_open_with_explicit_mesh_name_matches_eager(self, tmp_path):
        """An explicit `mesh_name` stacks that topology and computes to the eager result."""
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        b = tmp_path / "b.nc"
        _write_one(a, data={"d": [[1.0, 2.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        _write_one(b, data={"d": [[3.0, 4.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        pattern = [str(a), str(b)]
        eager = MeshDataset.open_mfdataset(pattern, sort=False, mesh_name="mesh2d")
        lazy = open_mesh_mfdataset(pattern, sort=False, mesh_name="mesh2d").compute()
        np.testing.assert_array_equal(lazy["d"].data, eager["d"].data)

    @requires_dask
    def test_open_with_a_wrong_mesh_name_is_rejected(self, tmp_path):
        """A `mesh_name` naming no topology is refused at open, before any block read."""
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        a = tmp_path / "a.nc"
        _write_one(a, data={"d": [[1.0, 2.0]]}, dims={"d": ("time", "mesh2d_nFaces")})
        with pytest.raises(ValueError, match="topology|mesh2d|named"):
            open_mesh_mfdataset([str(a)], mesh_name="not_a_topology")

    @requires_dask
    def test_non_default_topology_is_selected_across_blocks(self):
        """A genuine two-topology file: selecting the non-default mesh reads ITS variable per block.

        The committed fixture declares `mesh_a` (var `d_a`=[[1,2]]) and `mesh_b` (var `d_b`=[[100,200]]).
        Opening with `mesh_name="mesh_b"` must stack `d_b` and compute to mesh_b's values on every
        block, matching the eager path. If the per-block loader dropped `mesh_name` it would read the
        default topology `mesh_a`, which has no `d_b`, and fail — so this guards the re-selection that
        single-topology tests cannot.
        """
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        paths = [_TWO_TOPOLOGY_FIXTURE, _TWO_TOPOLOGY_FIXTURE]
        lazy = open_mesh_mfdataset(paths, sort=False, mesh_name="mesh_b")
        eager = MeshDataset.open_mfdataset(paths, sort=False, mesh_name="mesh_b")
        assert lazy.temporal_variable_names == ["d_b"], (
            "must select mesh_b's own variable"
        )
        assert lazy.compute()["d_b"].data.tolist() == [[100.0, 200.0], [100.0, 200.0]]
        np.testing.assert_array_equal(lazy.compute()["d_b"].data, eager["d_b"].data)

    @requires_dask
    def test_the_default_topology_is_the_first_one(self):
        """Opening the two-topology fixture with `mesh_name=None` takes the first mesh (`mesh_a`)."""
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        lazy = open_mesh_mfdataset([_TWO_TOPOLOGY_FIXTURE], sort=False)
        assert lazy.temporal_variable_names == ["d_a"]
        assert lazy.compute()["d_a"].data.tolist() == [[1.0, 2.0]]


class TestDriverForwarding:
    """`driver=` is threaded to the initial read and to every per-block re-read."""

    @requires_dask
    def test_loader_forwards_an_unknown_driver(self, tmp_path):
        """`_load_mesh_variable` passes `driver` to `read_file`; an unknown driver is rejected."""
        from pyramids.netcdf.ugrid.dataset import DriverNotExistError

        import pyramids_lazy.mesh.mfdataset as mm

        path = tmp_path / "a.nc"
        _write_one(
            path, data={"d": [[1.0, 2.0]]}, dims={"d": ("time", "mesh2d_nFaces")}
        )
        with pytest.raises(DriverNotExistError):
            mm._load_mesh_variable(str(path), "d", driver="does_not_exist")

    @requires_dask
    def test_open_forwards_an_unknown_driver(self, tmp_path):
        """`open_mesh_mfdataset` passes `driver` to the initial read; an unknown driver is rejected."""
        from pyramids.netcdf.ugrid.dataset import DriverNotExistError

        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        path = tmp_path / "a.nc"
        _write_one(
            path, data={"d": [[1.0, 2.0]]}, dims={"d": ("time", "mesh2d_nFaces")}
        )
        with pytest.raises(DriverNotExistError):
            open_mesh_mfdataset([str(path)], driver="does_not_exist")


#: True once the installed pyramids-core carries the `open_mfdataset(chunks=)` forwarder
#: (serapeum-org/pyramids-core#1458). A capability probe, not an env gate: the released core this
#: suite runs against today has no such keyword, so the integration test below stays dormant until
#: that core ships, then activates automatically -- the mirror of core's own live backend test.
_CORE_HAS_CHUNKS_FORWARDER = (
    "chunks" in inspect.signature(MeshDataset.open_mfdataset).parameters
)


class TestCoreForwarderIntegration:
    """The real cross-repo seam: ``MeshDataset.open_mfdataset(chunks=...)`` into this backend.

    Every other test drives :func:`open_mesh_mfdataset` (the module function) directly, so the
    argument marshalling across the core/lazy boundary -- the exact place a ``sort=`` mismatch once
    hid, caught by neither suite because each tested its own half against a stand-in -- is never
    exercised end to end here. This closes that gap: it calls core's public forwarder, which
    ``getattr``-probes the installed backend for ``open_mesh_mfdataset`` and threads
    ``chunks``/``sort``/``driver``/``mesh_name`` into it against real objects on both sides. It is
    skipped on a released core with no ``chunks=`` forwarder yet and starts carrying weight the day
    that core ships.
    """

    @requires_dask
    @pytest.mark.skipif(
        not _CORE_HAS_CHUNKS_FORWARDER,
        reason="installed pyramids-core has no open_mfdataset(chunks=) forwarder yet (#1458)",
    )
    def test_core_forwarder_returns_lazy_and_matches_eager(self, tmp_path):
        """Core's ``chunks=`` forwarder returns this backend's ``LazyMeshDataset``, equal to eager.

        Calls the real forwarder (not the module function) with ``chunks="auto"``: it must return a
        ``pyramids_lazy`` ``LazyMeshDataset`` whose ``.compute()`` matches the eager read, with the
        dated sort fired (``t2, t9, t10 -> 2, 9, 10``). An axis-index chunk dict survives the seam
        too.
        """
        from pyramids_lazy.mesh.mfdataset import LazyMeshDataset

        _write_run(tmp_path, dated=True)
        glob = str(tmp_path / "run_*.nc")

        lazy = MeshDataset.open_mfdataset(glob, chunks="auto")
        assert isinstance(lazy, LazyMeshDataset), (
            f"core forwarder must return the lazy backend type, got {type(lazy)}"
        )
        eager = MeshDataset.open_mfdataset(glob)
        assert lazy.compute()["d"].data[:, 0].tolist() == [2.0, 9.0, 10.0], (
            "dated sort must fire through the forwarder"
        )
        np.testing.assert_array_equal(lazy.compute()["d"].data, eager["d"].data)

        lazy_axis = MeshDataset.open_mfdataset(glob, chunks={0: 1})
        assert isinstance(lazy_axis, LazyMeshDataset)
        np.testing.assert_array_equal(lazy_axis.compute()["d"].data, eager["d"].data)

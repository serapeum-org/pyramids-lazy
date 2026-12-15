"""The pyramids compute backend: the lazy/dask operations core delegates to.

``pyramids-lazy`` registers the module-level :data:`backend` singleton under the
``pyramids.compute_backend`` entry-point group. ``pyramids-core`` discovers it through
``pyramids.base._compute_backend.require_compute_backend`` and routes every lazy/dask operation
through it, so the dask/zarr stack stays out of a bare ``pyramids-core`` install.

The core-facing methods mirror the ``ComputeBackend`` Protocol core publishes -- that Protocol is the
authoritative contract -- with one deliberate addition: ``classify_zarr_store`` is an *additive*
capability core consumes duck-typed (via ``getattr``), kept off the ``runtime_checkable`` Protocol so
an older backend that lacks it still passes core's structural ``isinstance`` check. The same applies to
the mesh lazy accessors (``open_mesh_mfdataset`` / ``lazy_mesh_type``), added additively for
serapeum-org/pyramids-core#1458 and consumed duck-typed. All v1 operations
are implemented: each method forwards to the relocated body
in a sibling ``pyramids_lazy`` module (``_zarr``, ``_collection_zarr``, ``_vector_read``, ``_lazy``,
``_mfdataset``, ``_mesh_mfdataset``, ``_kerchunk_facade``, ``_lazy_cube``, ``_to_dask_dataframe``),
which import every core primitive through the ``pyramids.lazy_support`` facade.
"""

from __future__ import annotations

from typing import Any

#: The contract version this backend implements. Must stay ``>=`` core's
#: ``COMPUTE_BACKEND_API_VERSION``; additive Protocol methods do not bump it, a breaking change does.
#: v2: the required ``lazy_netcdf_type`` / ``lazy_feature_collection_type`` accessors (core's
#: public-class forwarding seam), published as methods below.
API_VERSION = 2


# Each op method imports its body module function-locally on purpose: `import pyramids_lazy`
# eagerly pulls only `_lazy_cube` (for LazyNetCDF), so deferring the rest keeps the heavier op
# modules and their deps (kerchunk, dask-geopandas, pyarrow) out of import until the op runs.
# Not for a cycle -- there is none -- so no `# noqa`; it is a load-cost choice.
class LazyComputeBackend:
    """Concrete ``pyramids.compute_backend`` backend for the dask/zarr lazy layer.

    See ``pyramids.base._compute_backend.ComputeBackend`` for the authoritative method contract and
    signatures; every Protocol method is implemented here one-for-one. ``classify_zarr_store`` is an
    additional, duck-typed extension core reaches via ``getattr`` -- deliberately not a Protocol
    member, so a backend predating it is not rejected by core's structural check.
    """

    api_version: int = API_VERSION

    def lazy_netcdf_type(self) -> type:
        """Return the class :meth:`build_lazy_cube` produces.

        Core forwards its public ``pyramids.netcdf.LazyNetCDF`` name (and the ``isinstance`` checks
        that go with it) to this, instead of importing ``pyramids_lazy`` itself, so the entry-point
        seam stays honest about which backend is installed.
        """
        from pyramids_lazy.netcdf.cube import LazyNetCDF

        return LazyNetCDF

    def lazy_feature_collection_type(self) -> type:
        """Return the class the lazy vector reads produce.

        Backs core's public ``pyramids.feature.LazyFeatureCollection`` and ``is_lazy_fc``.

        A method, NOT a property: ``runtime_checkable`` isinstance evaluates data members with
        ``getattr``, so as a property this body ran whenever core merely type-checked the backend.
        Importing the module needs ``dask-geopandas`` (the ``[parquet]`` extra), so that made the
        whole backend fail its structural check in every env without that extra -- and core, which
        treats a failing backend as one to skip, then fell back to eager execution for raster and
        cube work that never needed vectors at all. As a method the import is deferred to the call,
        where the branded hint is the right answer.
        """
        from pyramids_lazy.vector.collection import LazyFeatureCollection

        return LazyFeatureCollection

    def read_array_lazy(
        self, dataset: Any, *, chunks: Any, lock: Any = None, **kwargs: Any
    ) -> Any:
        """Lazy dask-backed read of a raster/variable (``Dataset``/``NetCDF`` ``read_array``).

        ``dataset`` is accepted for the Protocol; the object-specific prep (path, variable name,
        spatial-dim orientation, manager hook, cloud env) is done by core and forwarded in
        ``kwargs`` to :func:`build_lazy_array`.
        """
        from pyramids_lazy.netcdf.array import build_lazy_array

        return build_lazy_array(chunks=chunks, lock=lock, **kwargs)

    def build_lazy_cube(self, netcdf: Any, chunks: Any) -> Any:
        """Build the lazy cube view for ``NetCDF.chunk`` (returns a ``LazyNetCDF``)."""
        from pyramids_lazy.netcdf.cube import build_lazy_cube

        return build_lazy_cube(netcdf, chunks)

    def to_dask_dataframe(
        self, netcdf: Any, *, variables: Any, dropna: bool, chunks: Any
    ) -> Any:
        """Back ``NetCDF.to_dask_dataframe``."""
        from pyramids_lazy.netcdf.dataframe import to_dask_dataframe

        return to_dask_dataframe(
            netcdf, variables=variables, dropna=dropna, chunks=chunks
        )

    def to_kerchunk(self, source: Any, output_path: Any, **kwargs: Any) -> dict:
        """Back ``NetCDF.to_kerchunk`` (single-file kerchunk manifest)."""
        from pyramids_lazy.netcdf.kerchunk.facade import to_kerchunk

        return to_kerchunk(source, output_path, **kwargs)

    def combine_kerchunk(self, paths: Any, output_path: Any, **kwargs: Any) -> dict:
        """Back ``NetCDF.combine_kerchunk`` / ``DatasetCollection.to_kerchunk``."""
        from pyramids_lazy.netcdf.kerchunk.facade import combine_kerchunk

        return combine_kerchunk(paths, output_path, **kwargs)

    def open_mfdataset(self, paths: Any, variable: Any, **kwargs: Any) -> Any:
        """Back ``NetCDF.open_mfdataset`` (dask-stacked multi-file read)."""
        from pyramids_lazy.netcdf.mfdataset import open_mfdataset

        return open_mfdataset(paths, variable, **kwargs)

    def open_mesh_mfdataset(self, paths: Any, **kwargs: Any) -> Any:
        """Back ``MeshDataset.open_mfdataset(chunks=...)`` (dask-stacked multi-file mesh read).

        An **additive, duck-typed** extension core reaches via ``getattr``, like
        :meth:`classify_zarr_store` and deliberately **not** a ``ComputeBackend`` Protocol member:
        the Protocol is ``runtime_checkable`` and core drops any backend failing its structural
        ``isinstance`` check, so adding a method there would reject every already-released plugin.
        Returns a :class:`~pyramids_lazy.mesh.mfdataset.LazyMeshDataset`; see
        serapeum-org/pyramids-core#1458.
        """
        from pyramids_lazy.mesh.mfdataset import open_mesh_mfdataset

        return open_mesh_mfdataset(paths, **kwargs)

    def lazy_mesh_type(self) -> type:
        """Return the class :meth:`open_mesh_mfdataset` produces (the lazy time-stacked mesh).

        The mesh analogue of :meth:`lazy_netcdf_type`, provided so core *can* forward a public
        ``pyramids.netcdf.ugrid.LazyMeshDataset`` name (and its ``isinstance`` checks) to this
        without importing ``pyramids_lazy`` itself. **No released core consumes it yet** -- unlike
        ``lazy_netcdf_type`` / ``lazy_feature_collection_type``, which core does forward: core's
        ``MeshDataset.open_mfdataset(chunks=...)`` reaches ``LazyMeshDataset`` only as the return of
        :meth:`open_mesh_mfdataset` and never asks for its type. This accessor is therefore dead
        until someone wires that forwarding; it is kept for parity and that future use. An additive,
        duck-typed accessor core would reach via ``getattr`` -- see :meth:`open_mesh_mfdataset`.
        """
        from pyramids_lazy.mesh.mfdataset import LazyMeshDataset

        return LazyMeshDataset

    def write_dataset_to_zarr(self, dataset: Any, store: Any, **kwargs: Any) -> Any:
        """Back ``Dataset.to_zarr``."""
        from pyramids_lazy.raster.zarr import write_dataset_to_zarr

        return write_dataset_to_zarr(dataset, store, **kwargs)

    def read_dataset_from_zarr(self, store: Any, **kwargs: Any) -> Any:
        """Back ``Dataset.from_zarr`` (returns a ``Dataset``)."""
        from pyramids_lazy.raster.zarr import read_dataset_from_zarr

        return read_dataset_from_zarr(store, **kwargs)

    def classify_zarr_store(
        self, store: Any, storage_options: dict[str, Any] | None = None
    ) -> str:
        """Back core's ``Dataset.read_file`` Zarr routing: classify a ``.zarr`` store.

        Returns ``"single"`` / ``"cube"`` / ``"other"``. Core applies the cheap suffix gate itself
        and asks the backend to look inside a ``.zarr``; opening the store needs the optional
        ``zarr`` package, which lives here, so the classification does too. An unreadable or foreign
        store is reported as ``"other"`` (never raises) so core falls back to GDAL.
        """
        from pyramids_lazy.raster.zarr import classify_zarr_store

        return classify_zarr_store(store, storage_options)

    def write_collection_to_zarr(
        self, collection: Any, store: Any, **kwargs: Any
    ) -> Any:
        """Back ``DatasetCollection.to_zarr``."""
        from pyramids_lazy.collection.zarr import write_collection_to_zarr

        return write_collection_to_zarr(collection, store, **kwargs)

    def read_collection_from_zarr(
        self, collection_cls: Any, store: Any, **kwargs: Any
    ) -> Any:
        """Back ``DatasetCollection.from_zarr`` (returns a ``DatasetCollection``)."""
        from pyramids_lazy.collection.zarr import read_collection_from_zarr

        return read_collection_from_zarr(collection_cls, store, **kwargs)

    def read_vector_lazy(self, source: Any, **kwargs: Any) -> Any:
        """Back ``FeatureCollection.read_file(backend="dask")``."""
        from pyramids_lazy.vector.read import read_file_dask

        return read_file_dask(source, **kwargs)

    def read_vector_parquet_lazy(self, source: Any, **kwargs: Any) -> Any:
        """Back ``FeatureCollection.read_parquet(backend="dask")``."""
        from pyramids_lazy.vector.read import read_parquet_dask

        return read_parquet_dask(source, **kwargs)

    def delayed(self, func: Any, *args: Any, **kwargs: Any) -> Any:
        """Back the Dataset/DatasetCollection deferred paths (``compute=False``).

        Wraps an eager pyramids-core body (``to_file`` / reproject / align) in ``dask.delayed``;
        see :func:`pyramids_lazy._bootstrap.deferred.delayed`. An **additive, duck-typed** capability core
        reaches via ``getattr`` (``require_backend_method``) — deliberately **not** a
        ``ComputeBackend`` Protocol member, like :meth:`classify_zarr_store` /
        :meth:`open_mesh_mfdataset`, so a backend predating it is not rejected by core's structural
        ``isinstance`` check.
        """
        from pyramids_lazy._bootstrap.deferred import delayed

        return delayed(func, *args, **kwargs)

    def focal_lazy(self, source: Any, guarded: Any, *, depth: Any, dtype: Any) -> Any:
        """Back the lazy arm of ``Dataset`` focal filters (``chunks=``).

        Additive, duck-typed capability reached via ``getattr`` — not a ``ComputeBackend`` Protocol
        member. Tiles core's no-data-aware kernel with ``dask.array.map_overlap``; see
        :func:`pyramids_lazy.raster.focal.focal_lazy`.
        """
        from pyramids_lazy.raster.focal import focal_lazy

        return focal_lazy(source, guarded, depth=depth, dtype=dtype)

    def read_raster_array_lazy(self, read_chunk: Any, **kwargs: Any) -> Any:
        """Back ``Dataset.read_array(chunks=)`` (and the collection cube's per-timestep reader).

        Additive, duck-typed capability reached via ``getattr`` — not a ``ComputeBackend`` Protocol
        member — that assembles the dask graph from the pieces core prepared (manager, lock, shape,
        dtype) over the pickle-safe ``_read_chunk`` reader. Distinct from :meth:`read_array_lazy`,
        which reads an MDArray *variable* (NetCDF); this reads classic raster bands. See
        :func:`pyramids_lazy.raster.read.read_raster_array_lazy`.
        """
        from pyramids_lazy.raster.read import read_raster_array_lazy

        return read_raster_array_lazy(read_chunk, **kwargs)

    def write_raster_array_lazy(
        self,
        array: Any,
        target: Any,
        *,
        region: Any = None,
        lock: Any = None,
        compute: bool = True,
    ) -> Any:
        """Store a dask array into a window-addressable raster target.

        The write mirror of :meth:`read_raster_array_lazy`. Drives ``dask.array.store`` into core's
        one-band ``WriteTarget`` at ``region`` (absolute ``(row_slice, col_slice)`` cell offsets),
        serialising block writes under ``lock`` because a GDAL handle is not write-concurrent
        (``lock=None`` uses dask's own per-store lock; core passes the dataset's real mutex). With
        ``compute=False`` returns the lazy store graph (a dask collection) so a caller can fold the
        write into a larger graph.
        Additive, duck-typed capability reached via ``getattr`` (``require_backend_method``) — not a
        ``ComputeBackend`` Protocol member, like :meth:`read_raster_array_lazy` / :meth:`focal_lazy`,
        so a backend predating it is not rejected by core's structural check and ``API_VERSION`` does
        not bump. See :func:`pyramids_lazy.raster.write.write_raster_array_lazy`;
        serapeum-org/pyramids-core#1774.
        """
        from pyramids_lazy.raster.write import write_raster_array_lazy

        return write_raster_array_lazy(
            array, target, region=region, lock=lock, compute=compute
        )

    def map_blocks_lazy(self, func: Any, source: Any, **kwargs: Any) -> Any:
        """Back ``Dataset.map_blocks(chunks=)``.

        Additive, duck-typed capability reached via ``getattr``. See
        :func:`pyramids_lazy.raster.read.map_blocks_lazy`.
        """
        from pyramids_lazy.raster.read import map_blocks_lazy

        return map_blocks_lazy(func, source, **kwargs)

    def read_zarr_cube(self, store: Any, **kwargs: Any) -> Any:
        """Back the Zarr-backed arm of ``DatasetCollection.data`` (duck-typed).

        See :func:`pyramids_lazy.collection.cube.read_zarr_cube`.
        """
        from pyramids_lazy.collection.cube import read_zarr_cube

        return read_zarr_cube(store, **kwargs)

    def stack_lazy(self, arrays: Any, *, axis: int = 0) -> Any:
        """Back ``DatasetCollection.data``'s time-axis stack (duck-typed).

        See :func:`pyramids_lazy.collection.cube.stack_lazy`.
        """
        from pyramids_lazy.collection.cube import stack_lazy

        return stack_lazy(arrays, axis=axis)

    def from_array_lazy(self, array: Any, *, chunks: Any) -> Any:
        """Back the in-memory arm of ``DatasetCollection.data`` (duck-typed).

        See :func:`pyramids_lazy.collection.cube.from_array_lazy`.
        """
        from pyramids_lazy.collection.cube import from_array_lazy

        return from_array_lazy(array, chunks=chunks)

    def resolve_dask_op(self, op_name: Any, *, skipna: Any) -> Any:
        """Back ``DatasetCollection`` associative time reductions (duck-typed).

        Returns the ``dask.array`` reduction callable; see
        :func:`pyramids_lazy.collection.reduce.resolve_dask_op`.
        """
        from pyramids_lazy.collection.reduce import resolve_dask_op

        return resolve_dask_op(op_name, skipna=skipna)

    def build_group_reduction(self, group: Any, op: Any, **kwargs: Any) -> Any:
        """Back ``DatasetCollection.resample`` per-window reductions (duck-typed).

        See :func:`pyramids_lazy.collection.reduce.build_group_reduction`.
        """
        from pyramids_lazy.collection.reduce import build_group_reduction

        return build_group_reduction(group, op, **kwargs)

    def compute(self, *arrays: Any, scheduler: Any = None, client: Any = None) -> Any:
        """Back the single-pass ``dask.compute`` batching of collection reductions (duck-typed).

        With neither keyword the call is unchanged; ``scheduler`` and the duck-typed ``client`` let a
        caller fanning out :meth:`delayed` tasks say where they run (pyramids-lazy #102). Both are
        additive keywords core-side callers can feature-detect with ``accepts_keyword``.

        See :func:`pyramids_lazy.collection.reduce.compute`.
        """
        from pyramids_lazy.collection.reduce import compute

        return compute(*arrays, scheduler=scheduler, client=client)

    def set_lazy_vector_partition_bytes(self, value: int) -> None:
        """Set the lazy-vector dask partition-size target, in bytes.

        Backs ``pyramids.configure_lazy_vector(target_bytes_per_partition=...)``: core calls this
        through the ``backend`` seam rather than importing the lazy-vector module by path. An
        **additive, duck-typed** capability core reaches via ``getattr`` -- deliberately **not** a
        ``ComputeBackend`` Protocol member, like :meth:`classify_zarr_store` / :meth:`focal_lazy`, so
        a backend predating it is not rejected by core's structural ``isinstance`` check and
        ``API_VERSION`` does not bump.

        Args:
            value: Target bytes per dask partition. Coerced to ``int``.
        """
        from pyramids_lazy.vector import read

        read._LAZY_TARGET_BYTES_PER_PARTITION = int(value)

    def block_store(self, *, mode: str = "evict", scratch_dir: Any = None) -> Any:
        """Create a per-block intermediate store for a multi-pass block computation.

        Gives a caller somewhere to park phase-one per-block arrays that a later pass reads back --
        the piece ``map_blocks_lazy`` / ``focal_lazy`` (one pass, one function) cannot carry. ``mode``
        is ``"retain"`` (RAM), ``"cache"`` (spill ``.npy`` to ``scratch_dir``) or ``"evict"`` (keep
        nothing). An **additive, duck-typed** capability core would reach via ``getattr`` -- not a
        ``ComputeBackend`` Protocol member, like :meth:`classify_zarr_store` / :meth:`focal_lazy`, so a
        backend predating it is not rejected by core's structural ``isinstance`` check and
        ``API_VERSION`` does not bump. Returns a
        :class:`~pyramids_lazy.scheduler.block_store.BlockStore`; see serapeum-org/pyramids-lazy#80.
        """
        from pyramids_lazy.scheduler.block_store import BlockStore

        return BlockStore(mode=mode, scratch_dir=scratch_dir)


#: The singleton core resolves through the entry point. A single object, per the Protocol contract.
backend = LazyComputeBackend()

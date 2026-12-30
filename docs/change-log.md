## 0.7.6 (2026-12-30)

### Fix

- **parquet-plugin**: link Arrow statically into the macOS driver (#148)

## 0.7.5 (2026-12-28)

### Fix

- **netcdf**: free GDAL objects before a lazy chunk read releases its lock (#145)

## 0.7.4 (2026-12-27)

### Fix

- **parquet-plugin**: give the bundled Arrow libraries private names on macOS and Linux (#138)

## 0.7.3 (2026-12-26)

### Fix

- **parquet-plugin**: load the bundled Windows Parquet driver on a bare `import pyramids` (#135)
- **parquet-plugin**: load the Linux Parquet driver in conda environments (#107)

## 0.7.2 (2026-12-25)

### Fix

- **netcdf**: serialise lazy MDArray reads of one file onto a shared lock (#131)
- **ci**: pin every bundle job to the commit that triggered the run (#124)
- **parquet-plugin**: stop the bundled Arrow DLLs shadowing pyarrow on Windows (#126)
- **zarr**: apply a (bands, rows, cols) chunk tuple to multi-band sources (#121)
- **mesh**: leave no time axis on a lazy join of dates and plain numbers (#122)

## 0.7.1 (2026-12-23)

### Fix

- **zarr**: drop the replaced raster's metadata when overwriting a store (#119)

## 0.7.0 (2026-12-23)

### Fix

- **zarr**: read 4-D NetCDF stores as bands and write classic-mode files (#115)
- **zarr**: write a Dataset to Zarr when core has no flat read_array (#109)
- **mesh**: name no source file on a mesh stacked from several files (#113)

## 0.6.0 (2026-12-16)

### Feat

- **backend**: accept scheduler and client in compute for delayed fan-out (#103)

### Fix

- **parquet-plugin**: delay-load GDAL on Windows so the driver host-resolves (#101)
- **parquet-plugin**: resolve the macOS driver's libgdal from the host (#98)

## 0.5.0 (2026-12-13)

### Feat

- **backend**: add write_raster_array_lazy and BlockStore (#94)
- **kerchunk**: map blosc/zstd/lz4 HDF5 filter ids natively (#92)

### Refactor

- **backend**: add set_lazy_vector_partition_bytes (#91)
- **layout**: reorganize src/pyramids_lazy into domain subpackages (#88)

## 0.4.1 (2026-12-09)

## 0.4.0 (2026-12-04)

### Feat

- **gateway**: add gateway_cluster for dask-gateway elastic scale-out (#73)

### Fix

- **windows**: load bundled OGR-Parquet plugin by configuring the DLL search path before the GDAL scan (#71)
- **release**: make cleanup-on-failure tag guard fail-safe (#72)
- **version**: derive __version__ from installed metadata (#69)

## 0.3.1 (2026-12-02)

### Fix

- **deps**: require pyramids-core 0.83.0 and migrate to its engine accessors (#63)
- **release**: correct failed-release cleanup, input validation and draft handling (#56)

## 0.3.0 (2026-11-28)

### Feat

- **lazy**: bundle the OGR-Parquet driver into the native wheel (#43)
- **backend**: serve the dataset raster/compute lazy ops delegated from pyramids-core (#42)
- **parquet**: build the OGR Parquet driver as a standalone plugin wheel (#40)

### Fix

- **build**: restore native-wheel packaging + registration dropped in the py315 rework (#48)

## 0.2.0 (2026-11-17)

### Feat

- **mesh**: add lazy dask-backed mesh open_mfdataset (#26)

### Fix

- **deps**: require pyramids-core 0.80.0 and stop gating on hard deps (#36)
- **release**: publish the bumped release branch to PyPI, not stale main (#34)
- **release**: write the changelog on bump and drop the redundant lockfile step (#23)

## 0.1.1 (2026-11-15)

### Fix

- **lazy-cube**: persist the composed transformation, not the source (#14)

### Refactor

- **optional**: compose the lazy install hints locally (#20)

## 0.1.0 (2026-11-14)

### Feat

- **backend**: add classify_zarr_store for read_file GeoZarr routing (#7)
- **backend**: implement the pyramids.compute_backend lazy/dask backend
- **backend**: declare api_version 2 for the required class accessors
- **backend**: publish the lazy class types core forwards its public names to
- expose LazyNetCDF and LazyFeatureCollection as public names
- move the last 2 lazy NetCDF cube ops into the backend (build_lazy_cube, to_dask_dataframe)
- move the clean NetCDF lazy ops into the backend
- move the lazy (dask-geopandas) vector reads into the backend
- move the DatasetCollection Zarr cube read/write into the backend
- move the Dataset Zarr read/write bodies into the backend
- expose get_compute_backend() for core's first-party fallback
- scaffold pyramids-lazy compute-backend plugin

### Fix

- **parquet**: make the extras guard a ModuleNotFoundError subclass
- **backend**: expose the lazy class accessors as methods, not properties
- **types**: pass a dtype name to _representable, and keep the frame base typed
- **seam**: check core's lazy_support API version at import
- **parquet**: make the dask-geopandas guard reachable and name this package's extra

### Refactor

- **lazy**: close round-1 backlog — facade de-dup, stronger contract test, prose, version mgmt
- **seam**: drop the E402 suppressions by restructuring the check

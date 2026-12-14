# Injected into the standalone ogr_Parquet plugin build via -DCMAKE_PROJECT_ogr_Parquet_INCLUDE,
# so it runs at `project(ogr_Parquet)` in the driver's own directory scope -- before
# add_gdal_driver() has created the MODULE target. The delay-load wiring is therefore DEFERRED to
# the end of that directory scope, by which point ogr_Parquet exists:
#
#   - compile the preload hook (windows-delayload-hook.c) into the plugin;
#   - link MSVC's delay-load runtime (delayimp.lib) and psapi.lib (EnumProcessModules);
#   - convert the GDAL import to a DELAY import with /DELAYLOAD:<core gdal dll>.
#
# build-windows.ps1 still generates the import lib whose LIBRARY line is that same core DLL, so the
# plugin imports it normally and /DELAYLOAD turns that into a delay import. At first GDAL call the
# hook binds every delayed import to the libgdal already resident in the process (by export, not by
# name), so the driver host-resolves in both the pip-wheel and conda layouts. This is the Windows
# half of #97 / the fix for #99.
#
# Env vars are exported by build-windows.ps1: HOOK_C (the hook source path) and CORE_GDAL_DLL (the
# core gdal DLL's base name, e.g. gdal-<hash>.dll -- the same name the import lib records).

set(_HOOK_C "$ENV{HOOK_C}")
set(_CORE_GDAL_DLL "$ENV{CORE_GDAL_DLL}")

cmake_language(DEFER DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    CALL target_sources ogr_Parquet PRIVATE "${_HOOK_C}")
cmake_language(DEFER DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    CALL target_link_libraries ogr_Parquet PRIVATE delayimp.lib psapi.lib)
cmake_language(DEFER DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    CALL target_link_options ogr_Parquet PRIVATE "/DELAYLOAD:${_CORE_GDAL_DLL}")

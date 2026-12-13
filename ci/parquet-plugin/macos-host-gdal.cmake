# Injected into the standalone ogr_Parquet plugin build via
# -DCMAKE_PROJECT_ogr_Parquet_INCLUDE, so it runs right after `project(ogr_Parquet)` and BEFORE
# SetupStandalonePlugin.cmake's `find_package(GDAL REQUIRED)`.
#
# Why: GDAL's GdalDriverHelper links GDAL::GDAL into every plugin MODULE unconditionally
# (`target_link_libraries(... PRIVATE GDAL::GDAL)`), which records an LC_LOAD_DYLIB for core's
# libgdal -- the `/DLC/.../pyramids/.dylibs/libgdal.<ver>.dylib` hop #97 is about. A GDAL plugin is
# dlopen'd BY libgdal, so it does not need to link it: with `-undefined dynamic_lookup` the GDAL
# symbols resolve from the libgdal already resident in the host process. The one thing forcing the
# load command is that GDAL::GDAL carries an IMPORTED_LOCATION.
#
# Pre-create GDAL::GDAL as a HEADER-ONLY INTERFACE target: it contributes the include directories
# the driver compiles against but no library to link, so the MODULE records no libgdal dependency.
# CMake's FindGDAL guards target creation with `if(NOT TARGET GDAL::GDAL)`, so the later
# `find_package(GDAL REQUIRED)` leaves this target alone; the GDAL_* variables are seeded (FORCE)
# so find_package_handle_standard_args reports found and the STANDALONE strict-version check passes.
#
# Env vars are exported by build-macos.sh: GEN_INCLUDE (generated GDAL headers), CORE_GDAL (the
# wheel's libgdal, used only to satisfy the GDAL_LIBRARY variable check -- never linked), and
# GDAL_VERSION.

set(_HOST_GDAL_INCLUDE "$ENV{GEN_INCLUDE}")

if(NOT TARGET GDAL::GDAL)
    add_library(GDAL::GDAL INTERFACE IMPORTED GLOBAL)
    set_target_properties(GDAL::GDAL PROPERTIES
        INTERFACE_INCLUDE_DIRECTORIES "${_HOST_GDAL_INCLUDE}")
endif()

# Seed what find_package(GDAL) and the standalone strict-version check read, without pointing
# GDAL::GDAL at a library. GDAL_LIBRARY is set to the real file only so FindGDAL's variable check
# passes; the INTERFACE target above is what the driver links, so it is never pulled in.
set(GDAL_INCLUDE_DIR "${_HOST_GDAL_INCLUDE}" CACHE PATH "" FORCE)
set(GDAL_LIBRARY "$ENV{CORE_GDAL}" CACHE FILEPATH "" FORCE)
set(GDAL_VERSION "$ENV{GDAL_VERSION}" CACHE STRING "" FORCE)
set(GDAL_FOUND TRUE CACHE INTERNAL "host-resolved plugin: GDAL::GDAL is header-only")

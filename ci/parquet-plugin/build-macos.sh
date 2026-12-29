#!/usr/bin/env bash
# macOS driver compile for cibuildwheel `before-all`. The Mach-O analogue of build.sh.
#
# STATUS: first draft, CI-iterated. build.sh (ELF/gcc/patchelf) is proven on manylinux; this
# ports the same five steps to macOS (clang, .dylib). Unlike build.sh it vendors NO Arrow library:
# Arrow is linked statically into the module and every symbol but the driver entry point is hidden,
# so the two Arrow copies cannot share Arrow's weak filesystem-factory registry (#147).
# Known differences from Linux already accounted for: NEITHER auditwheel nor delocate runs in this
# pipeline -- cibw-repair-macos.sh only places the wheel, as cibw-retag.sh does on Linux -- plus
# cpl_config.h comes from conda's osx-64/osx-arm64 libgdal-core, and the soname is an install_name,
# not a DT_SONAME hash.
#
# Reads the same env as build.sh: CORE_VERSION, PLAT (a macosx_* tag), PYTAG, OUTPUT, plus
# ARROW_VERSION. Stages the plugin into src/pyramids_lazy/gdalplugins/ for the wheel build.
set -euo pipefail

CORE_VERSION="${CORE_VERSION:-}"
ARROW_VERSION="${ARROW_VERSION:-26.0.1}"
PLAT="${PLAT:-macosx_11_0_arm64}"
PYTAG="${PYTAG:-cp312}"
OUTPUT="${OUTPUT:-/tmp/pp-out}"
WORK="${WORK:-/tmp/pp}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PKG_PLUGINS="$(cd "$SCRIPT_DIR/../.." && pwd)/src/pyramids_lazy/gdalplugins"

die() { echo "ERROR: $*" >&2; exit 1; }
step() { echo; echo "=== $* ==="; }

# A mid-transfer reset (curl exit 56) is retryable only by re-invoking curl: plain --retry does
# not cover exit 56, and --retry-all-errors is absent on manylinux's curl (build.sh runs there),
# so all three scripts share one version-independent loop. curl_retry re-runs curl on ANY failure.
# -f keeps a 404 (a wrong pin) an error -- it is retried, then fails. See #67.
CURL_OPTS=(-fsSL --connect-timeout 30)
curl_retry() {
    local attempt=1 max=5
    while true; do
        curl "${CURL_OPTS[@]}" "$@" && return 0
        [ "$attempt" -ge "$max" ] && return 1
        echo "curl failed (attempt ${attempt}/${max}); retrying in 5s..." >&2
        attempt=$((attempt + 1))
        sleep 5
    done
}

mkdir -p "$WORK" "$OUTPUT"
PY="$(command -v python3.12 || command -v python3)"
"$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' \
    || die "need python >= 3.9, found $("$PY" -V 2>&1)"

# Arrow 26 bundles boost, whose locale/CMakeLists.txt calls source_group(TREE) with a file
# (locale.hpp) that sits beside the tree, not under it. CMake >= 3.28 (the Xcode runner's
# cmake) makes "is not a prefix of file" a hard error; 3.27.x still tolerates it. Pin it and
# put it first on PATH for both the Arrow and the plugin build.
"$PY" -m pip install --quiet "cmake==3.27.9" || die "could not pin cmake 3.27.9"
CMAKE_BIN="$("$PY" -c 'import cmake, os; print(os.path.join(os.path.dirname(cmake.__file__), "data", "bin"))')"
export PATH="$CMAKE_BIN:$PATH"
hash -r
echo "using cmake: $(command -v cmake) ($(cmake --version | head -1))"

step "1. download the pyramids-core macOS wheel this plugin will load beside"
cd "$WORK"
SPEC="pyramids-core${CORE_VERSION:+==$CORE_VERSION}"
"$PY" -m pip download --no-deps --only-binary=:all: \
    --platform "$PLAT" --python-version "${PYTAG#cp}" --implementation cp --abi "$PYTAG" \
    -d "$WORK/corewheel" "$SPEC" >/dev/null || die "could not download $SPEC for $PLAT"
rm -rf "$WORK/core" && mkdir -p "$WORK/core"
core_whl=("$WORK"/corewheel/pyramids_core-*.whl)  # exactly one; a glob avoids ls (SC2012)
"$PY" -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" \
    "${core_whl[0]}" "$WORK/core"
CORE_GDAL="$(find "$WORK/core" -name 'libgdal*.dylib' -print -quit)"
[ -n "$CORE_GDAL" ] || die "no libgdal*.dylib in the core macOS wheel"
CORE_INSTALL_NAME="$(otool -D "$CORE_GDAL" | tail -1)"
echo "vendored libgdal : $(basename "$CORE_GDAL")"
echo "its install_name : $CORE_INSTALL_NAME"
# The GDAL version for the source checkout + the conda header package, derived from the file.
GDAL_VERSION="${GDAL_VERSION:-$(basename "$CORE_GDAL" | sed -nE 's/.*\.([0-9]+\.[0-9]+\.[0-9]+)\.dylib$/\1/p')}"
[ -n "$GDAL_VERSION" ] || die "cannot derive the GDAL version from $(basename "$CORE_GDAL")"

step "2. GDAL $GDAL_VERSION sources + the generated cpl_config.h from conda libgdal-core"
curl_retry -o gdal.tar.gz \
    "https://download.osgeo.org/gdal/${GDAL_VERSION}/gdal-${GDAL_VERSION}.tar.gz" || die "GDAL source download failed"
tar -xzf gdal.tar.gz
GDAL_SRC="$WORK/gdal-${GDAL_VERSION}"
GEN_INCLUDE="$WORK/gdal-include"
rm -rf "$GEN_INCLUDE" && mkdir -p "$GEN_INCLUDE"
# Same transitive header set as build.sh (see its comment); flattened for the standalone build.
for sub in gcore gcore/multidim port ogr ogr/ogrsf_frmts ogr/ogrsf_frmts/generic frmts/mem alg apps; do
    find "$GDAL_SRC/$sub" -maxdepth 1 -name '*.h' -exec cp -n {} "$GEN_INCLUDE/" \;
done
cp "$GDAL_SRC/gcore/gdal_version.h.in" "$GEN_INCLUDE/gdal_version.h"
# cpl_config.h: the osx subdir of conda-forge libgdal-core (glibc->macOS: the macOS feature
# macros). extract_cpl_config.py + lib.sh's digest table need an osx entry (CI-iteration item).
case "$PLAT" in
    *arm64) CONDA_SUBDIR=osx-arm64 ;;
    *x86_64) CONDA_SUBDIR=osx-64 ;;
    *) die "unknown macOS platform $PLAT" ;;
esac
"$PY" -c 'import compression.zstd' 2>/dev/null || "$PY" -m pip install --quiet "zstandard==0.23.0" \
    || die "could not install a zstd decoder for cpl_config.h"
"$PY" "$SCRIPT_DIR/fetch_cpl_config.py" "$GDAL_VERSION" "$CONDA_SUBDIR" "$GEN_INCLUDE" \
    || die "could not obtain cpl_config.h for $CONDA_SUBDIR"

step "3. minimal Arrow $ARROW_VERSION, STATIC so its registry symbol stays private (#147)"
# Arrow is built static and linked INTO the plugin, instead of shipped as dylibs beside it.
# Arrow keeps its filesystem factories in a function-local static, GetInstance()::registry,
# which the compiler emits as a WEAK external symbol. dyld coalesces weak definitions across the
# whole process, so a SHARED bundled libarrow shares that one registry with pyarrow's own
# libarrow -- even under the private libpyramids_lazy_ name #138 gave it, because the clash is on
# a symbol name Arrow chooses, not on a file name. The copy that loads second re-registers the
# built-in `file` scheme and every later local read or write dies with "Attempted to register
# factory for scheme 'file' but that scheme is already registered" (#147, apache/arrow#44696).
# Static + an export list (step 4) keeps the symbol out of the export table, where dyld cannot
# see it. GDAL's driver supports this directly via ARROW_USE_STATIC_LIBRARIES.
curl_retry -o arrow.tar.gz \
    "https://archive.apache.org/dist/arrow/arrow-${ARROW_VERSION}/apache-arrow-${ARROW_VERSION}.tar.gz" \
    || die "Arrow source download failed"
tar -xzf arrow.tar.gz
ARROW_SRC="$WORK/apache-arrow-${ARROW_VERSION}/cpp"
ARROW_PREFIX="$WORK/arrow-prefix"
# Arrow fetches bundled Boost from ONE github.com release asset with no mirror and no retry:
# ThirdpartyToolchain.cmake:611 sets BOOST_SOURCE_URL to a single URL, where brotli and friends get
# a THIRDPARTY_MIRROR_URL fallback as well. One dropped connection there fails the whole build --
# it did on `macos arm64` in run 52538789819, "Closing connection 0" mid-GET, after the job had
# already waited an hour for a runner. Pre-fetch it with curl_retry (the loop the Arrow and GDAL
# sources already use, #67), check the sha256 Arrow itself publishes next to the version, and hand
# the local file to Arrow through its documented ARROW_BOOST_URL override (:608-609).
#
# Best-effort BY DESIGN: on any failure here ARROW_BOOST_URL stays unset and Arrow downloads
# exactly as it does today, so this can remove a failure mode but never add one. Both values are
# read from the Arrow tarball just extracted, so they cannot drift from the Arrow being built.
# The `|| true` on both reads is load-bearing: under `set -euo pipefail` a failing command
# substitution aborts the script, so without it a moved versions.txt would hard-fail the build
# instead of falling through -- the opposite of best-effort. Verified: exit 2 without, 0 with.
boost_versions="$ARROW_SRC/thirdparty/versions.txt"
boost_ver="$(sed -n 's/^ARROW_BOOST_BUILD_VERSION=//p' "$boost_versions" 2>/dev/null | head -1 || true)"
boost_sha="$(sed -n 's/^ARROW_BOOST_BUILD_SHA256_CHECKSUM=//p' "$boost_versions" 2>/dev/null | head -1 || true)"
if [ -n "$boost_ver" ] && [ -n "$boost_sha" ]; then
    boost_tar="$WORK/boost-${boost_ver}-cmake.tar.gz"
    if curl_retry -o "$boost_tar" \
        "https://github.com/boostorg/boost/releases/download/boost-${boost_ver}/boost-${boost_ver}-cmake.tar.gz"
    then
        if printf '%s  %s\n' "$boost_sha" "$boost_tar" | shasum -a 256 -c - > /dev/null 2>&1; then
            export ARROW_BOOST_URL="$boost_tar"
            echo "  pre-fetched boost $boost_ver, sha256 verified; Arrow will use the local copy"
        else
            rm -f "$boost_tar"
            echo "  boost sha256 mismatch; leaving Arrow to fetch it itself" >&2
        fi
    else
        echo "  boost pre-fetch failed; leaving Arrow to fetch it itself" >&2
    fi
else
    echo "  no boost version/sha256 in $boost_versions; leaving Arrow to fetch it itself" >&2
fi
mkdir -p "$ARROW_SRC/build" && cd "$ARROW_SRC/build"
cmake .. -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$ARROW_PREFIX" \
    -DARROW_DEPENDENCY_SOURCE=BUNDLED -DARROW_BUILD_SHARED=OFF -DARROW_BUILD_STATIC=ON \
    -DARROW_PARQUET=ON -DARROW_DATASET=ON -DARROW_COMPUTE=ON -DARROW_ACERO=ON \
    -DARROW_CSV=OFF -DARROW_JSON=OFF -DARROW_FILESYSTEM=ON \
    -DARROW_WITH_LZ4=ON -DARROW_WITH_SNAPPY=ON -DARROW_WITH_ZLIB=ON -DARROW_WITH_ZSTD=ON \
    > "$WORK/arrow-cmake.log" 2>&1 || { tail -40 "$WORK/arrow-cmake.log"; die "Arrow configure"; }
cmake --build . -j"$(sysctl -n hw.ncpu)" > "$WORK/arrow-build.log" 2>&1 \
    || { grep -nE "error:" "$WORK/arrow-build.log" | head; die "Arrow build"; }
cmake --install . > /dev/null

step "4. ogr_Parquet as a standalone plugin, with libgdal left to the host process"
PLUGIN_BUILD="$WORK/plugin-build"
mkdir -p "$PLUGIN_BUILD" && cd "$PLUGIN_BUILD"
# A GDAL plugin is dlopen'd BY libgdal, so it must NOT link a libgdal of its own: it should
# resolve those symbols from the libgdal already resident in the host process, so one binary loads
# in both layouts (pip platform wheel and conda/pixi core). Two things make that happen:
#   1. -undefined dynamic_lookup: undefined (GDAL) symbols are looked up flat at load, not treated
#      as link errors;
#   2. macos-host-gdal.cmake (injected via CMAKE_PROJECT_ogr_Parquet_INCLUDE): pre-creates
#      GDAL::GDAL as a HEADER-ONLY INTERFACE target, so GdalDriverHelper's unconditional
#      `target_link_libraries(... GDAL::GDAL)` adds include paths but no library -> the MODULE
#      records NO libgdal load command. (dynamic_lookup alone is NOT enough: CMake still links
#      GDAL::GDAL's IMPORTED_LOCATION and the symbols bind two-level -- the 2026-12 CI iteration
#      proved the `.dylibs` hop survived.)
# A third thing happens here, for #147: -exported_symbol,_RegisterOGRParquet makes every other
# symbol private-extern, so the static Arrow linked in by ARROW_USE_STATIC_LIBRARIES=ON keeps its
# weak FileSystemFactoryRegistry symbol out of the export trie and dyld cannot coalesce it with
# pyarrow's. _RegisterOGRParquet (the leading underscore is Mach-O's) is the ONLY symbol GDAL
# needs: it is what the 0.7.5 wheel's driver exports besides inlined Arrow template bodies. The
# step-5 nm gates are the ground truth for both halves -- entry point present, registry absent.
# The inject reads GEN_INCLUDE / CORE_GDAL / GDAL_VERSION from the environment; CORE_GDAL only
# satisfies find_package's variable check and is never linked. The step-5 otool gate is the ground
# truth: a surviving libgdal load command fails the build rather than shipping (#97).
export GEN_INCLUDE CORE_GDAL GDAL_VERSION
cmake "$GDAL_SRC/ogr/ogrsf_frmts/parquet" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$ARROW_PREFIX" \
    -DCMAKE_PROJECT_ogr_Parquet_INCLUDE="$SCRIPT_DIR/macos-host-gdal.cmake" \
    -DCMAKE_MODULE_LINKER_FLAGS="-Wl,-undefined,dynamic_lookup -Wl,-exported_symbol,_RegisterOGRParquet" \
    -DCMAKE_SHARED_LINKER_FLAGS="-Wl,-undefined,dynamic_lookup" \
    -DGDAL_INCLUDE_DIR="$GEN_INCLUDE" -DGDAL_LIBRARY="$CORE_GDAL" \
    -DArrow_DIR="$ARROW_PREFIX/lib/cmake/Arrow" -DParquet_DIR="$ARROW_PREFIX/lib/cmake/Parquet" \
    -DArrowDataset_DIR="$ARROW_PREFIX/lib/cmake/ArrowDataset" \
    -DGDAL_USE_ARROWDATASET=ON -DARROW_USE_STATIC_LIBRARIES=ON \
    > "$WORK/plugin-cmake.log" 2>&1 || { tail -50 "$WORK/plugin-cmake.log"; die "plugin configure"; }
cmake --build . -j"$(sysctl -n hw.ncpu)" > "$WORK/plugin-build.log" 2>&1 \
    || { grep -nE "error:" "$WORK/plugin-build.log" | head; die "plugin build"; }
# GDAL builds the driver as a MODULE library, which cmake names ogr_Parquet.so even on macOS.
PLUGIN_DYLIB="$(find "$PLUGIN_BUILD" \( -name 'ogr_Parquet.dylib' -o -name 'ogr_Parquet.so' \) -print -quit)"
if [ -z "$PLUGIN_DYLIB" ]; then
    echo "build dir contents:"; find "$PLUGIN_BUILD" -name 'ogr_Parquet*' -o -name '*.so' -o -name '*.dylib'
    die "ogr_Parquet.{so,dylib} was not produced"
fi

step "5. stage the plugin (Arrow is linked in; nothing is vendored beside it)"
mkdir -p "$PKG_PLUGINS"
cp "$PLUGIN_DYLIB" "$PKG_PLUGINS/"
PLUGIN_NAME="$(basename "$PLUGIN_DYLIB")"
cp "$GDAL_SRC/LICENSE.TXT" "$PKG_PLUGINS/GDAL-LICENSE.txt"
cp "$WORK/apache-arrow-${ARROW_VERSION}/LICENSE.txt" "$PKG_PLUGINS/Arrow-LICENSE.txt"
cp "$WORK/apache-arrow-${ARROW_VERSION}/NOTICE.txt" "$PKG_PLUGINS/Arrow-NOTICE.txt"
# No Arrow dylibs are copied, renamed (#137/#138) or rpath-rewritten any more: step 3 builds Arrow
# static and step 4 links it into the MODULE, so the wheel ships one object. That removes the #137
# install-name clash by construction AND the #147 weak-symbol clash the renaming could not reach.
# Gate it: a shared Arrow dylib in the prefix means step 3's ARROW_BUILD_SHARED=OFF did not take,
# and shipping it would put the weak registry symbol back in the export table.
shopt -s nullglob
shared_arrow=("$ARROW_PREFIX"/lib/libarrow*.dylib "$ARROW_PREFIX"/lib/libparquet*.dylib)
shopt -u nullglob
if [ "${#shared_arrow[@]}" -gt 0 ]; then
    printf '  shared Arrow dylib: %s\n' "${shared_arrow[@]}" >&2
    die "Arrow built shared libraries; step 3 must build it static only, or the weak \
registry symbol coalesces with pyarrow's own (#147)"
fi
# Ground-truth gates for #147, read from the staged objects' own symbol tables. nm -gU lists
# external DEFINED symbols only; -exported_symbol makes everything else private-extern, and dyld
# cannot coalesce a symbol that is not exported -- that is the whole mechanism this fix removes.
# Every staged object is checked, not just the driver: on 0.7.4/0.7.5 the registry symbol was
# exported by the bundled libpyramids_lazy_arrow dylib rather than by the module itself.
for obj in "$PKG_PLUGINS/$PLUGIN_NAME" "$PKG_PLUGINS"/*.dylib "$PKG_PLUGINS"/*.so; do
    { [ -f "$obj" ] && [ ! -L "$obj" ]; } || continue
    nm -gU "$obj" > "$WORK/staged-exports.txt" \
        || die "nm could not read the symbol table of $(basename "$obj")"
    registry="$(grep 'FileSystemFactoryRegistry' "$WORK/staged-exports.txt" || true)"
    if [ -n "$registry" ]; then
        printf '  %s exports: %s\n' "$(basename "$obj")" "$registry" >&2
        die "$(basename "$obj") exports Arrow's FileSystemFactoryRegistry; dyld would share one \
registry with pyarrow and every local read or write would fail (#147)"
    fi
done
# The export list hides everything, so assert the one symbol GDAL looks up survived it: without
# _RegisterOGRParquet the plugin loads and registers no driver at all. Captured and matched with
# `case` rather than piped into `grep -q`, for the reason build.sh:413-418 records about the same
# construct: grep exits on its first match, SIGPIPEs the writer, and under `pipefail` the pipeline
# reports failure -- so a match can read as no match. nm's output is one line here, which makes the
# pipe correct by accident rather than by construction. The driver's table is read three times in
# all -- the loop names it explicitly AND its *.so glob re-matches it, then this gate reads it once
# more. That is deliberate: naming the driver outright is what keeps the registry gate checking it
# if neither glob matches (nullglob is off, so an unmatched glob is skipped by the [ -f ] guard),
# and three nm runs on one object cost nothing in a build that compiles Arrow from source.
driver_exports="$(nm -gU "$PKG_PLUGINS/$PLUGIN_NAME")" \
    || die "nm could not read the staged driver's symbol table"
case "$driver_exports" in
    *_RegisterOGRParquet*) ;;
    *) die "the staged driver does not export _RegisterOGRParquet; GDAL would register no driver" ;;
esac
echo "  exports             : _RegisterOGRParquet present, no FileSystemFactoryRegistry (#147)"
# Core's libgdal is NOT recorded as a dependency at all. A GDAL plugin is dlopen'd BY libgdal
# into a process where it is already resident, so step 4's -undefined dynamic_lookup resolves the
# GDAL symbols from that host at load time and the driver carries no libgdal load command. This
# is what lets ONE binary load in both layouts; the old approach rewrote the dependency to
# @loader_path/../../<core dylib dir>/libgdal, a hop into pyramids-core's private .dylibs that
# exists only in a pip platform wheel and fails in any conda/pixi core (#97). Nothing re-vendors the
# wheel afterwards, so there is no repair-time flag involved: the contract is the link, and the gate
# below is what enforces it.
#
# Ground-truth gate: the staged driver must show no libgdal load command. If one survived the
# link, dynamic_lookup did not keep the library off the MODULE's load commands and the step-4
# configuration has to stop linking libgdal into it (e.g. drop -DGDAL_LIBRARY from the link).
echo "  load commands       :"
otool -L "$PKG_PLUGINS/$PLUGIN_NAME" | awk 'NR > 1 {print "    " $1}'
GDAL_LOADS="$(otool -L "$PKG_PLUGINS/$PLUGIN_NAME" | awk 'NR > 1 {print $1}' | grep -i 'libgdal' || true)"
if [ -n "$GDAL_LOADS" ]; then
    printf '  libgdal load command: %s\n' "$GDAL_LOADS" >&2
    die "the plugin still records a libgdal load command; it must resolve libgdal from the host (see #97)"
fi
echo "staged $PLUGIN_NAME; libgdal resolved from the host process (no load command)"
# Re-sign ad-hoc. Nothing rewrites the module now that there are no install_name_tool passes, but
# the arm64 loader refuses an invalidly-signed dylib outright, so re-signing the one staged object
# is cheap insurance against anything the wheel build does to it. Ad-hoc ("-" identity) is enough
# for a loadable, non-distributed CI artefact.
codesign --force --sign - "$PKG_PLUGINS/$PLUGIN_NAME" \
    || die "codesign (ad-hoc) failed on $PLUGIN_NAME"
echo "  re-signed the staged driver (ad-hoc)"

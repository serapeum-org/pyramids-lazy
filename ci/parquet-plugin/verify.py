"""Prove a built plugin wheel actually works, not merely that it built.

Eight assertions, run against an environment where `pyramids-core` and the freshly built
`pyramids-lazy-parquet` are both installed:

1. the plugin resolves libgdal from the host process -- read per platform. On **macOS** the driver
   carries **no** libgdal load command and resolves those symbols from the host that `dlopen`-ed it (`-undefined dynamic_lookup`), so a
   recorded `@loader_path/.../pyramids/.dylibs` hop is now a failure, not a requirement. On
   **Linux** the driver carries **no** libgdal `DT_NEEDED` either; pyramids-lazy publishes the
   resident libgdal's symbols before loading it (#100). On **Windows** the driver delay-loads GDAL
   (`/DELAYLOAD` + a preload hook that binds to the resident libgdal by export), so this asserts
   GDAL is delay-loaded and not a direct bound import;
2. nothing in the wheel links `libpython`, which the `py3-none` tag promises;
3. GDAL registers the Parquet driver once the plugin directory is on `GDAL_DRIVER_PATH`;
4. a real `.parquet` round-trips through core's own GDAL and reaches a `GeoDataFrame`;
5. `pyarrow` still imports after the driver has loaded -- the bundled Arrow libraries must not
   shadow pyarrow's own by DLL leaf name (Windows, serapeum-org/pyramids-lazy#125) or by soname
   (Linux, serapeum-org/pyramids-lazy#137). macOS ships no bundled Arrow library at all since
   #147, so there is nothing there for this one to clash with;
6. on Windows, the driver loads in a fresh process that imports `pyramids` but never
   `pyramids_lazy` -- the mangled Arrow DLLs must sit beside `ogr_Parquet.dll` so core can load
   the plugin without `win_dll`'s `%PATH%` setup running (serapeum-org/pyramids-lazy#134).
7. `pyarrow` can still OPEN a local file once the driver's Arrow is resident. Assertion 5 only
   proves `import pyarrow` works; a second Arrow copy that takes over Arrow's process-wide
   filesystem-factory registry breaks every local read and write afterwards
   (serapeum-org/pyramids-lazy#147).
8. on Linux, a fresh process that loads a package AFTER `pyramids_lazy` works and exits cleanly, for
   each package named with `--after-lazy`. `pyramids_lazy` promotes core's libgdal, and the libraries
   it depends on, to the global symbol scope at import. A wheel that bundles the same libraries and
   is loaded afterwards used to run on core's copies: `rasterio` ended with a corrupted heap
   (serapeum-org/pyramids-lazy#150), `fiona` aborted inside its own import (#153), and `h5py` ran on
   an HDF5 it was not built for (#154). Only named packages are checked, because
   `pypi-install-test.yml` runs this script against the published wheel, which may be older.

Assertion 4 goes through `osgeo.ogr` and `pyramids.feature._ogr.datasource_to_gdf`, NOT
through `FeatureCollection.iter_features` / `read_file`. That is not a shortcut -- those
paths cannot see this plugin at all. They are served by geopandas' pyogrio engine, and pyogrio's
PyPI wheel vendors a GDAL of its own:

    pyramids_core.libs/libgdal-58beb45a.so.39.3.13.3    <- soname .39, GDAL 3.13.3
    pyogrio.libs/libgdal-253d08a6.so.38.3.12.4          <- soname .38, GDAL 3.12.4

Two different major sonames, so a plugin linked against core's libgdal can never be loaded by
pyogrio's. The decision taken for this work is to keep the plugin on core's GDAL and route
plugin-provided drivers through `osgeo` inside pyramids-core; that core-side routing is
separate work, and `datasource_to_gdf` is the seam it will use. This script therefore asserts
the route that is actually being built, instead of one that is structurally incapable of passing.

Assertion 3 deliberately sets `GDAL_DRIVER_PATH` by hand rather than relying on the
`pyramids.gdal_plugin_path` entry point. That seam shipped in pyramids-core #1586 and is
unreleased as of 2026-11-19, so a released core does not yet append companion directories. Once
it does, `--via-entry-point` exercises the real path instead.

Usage:
    python verify.py                      # explicit GDAL_DRIVER_PATH (works against any core)
    python verify.py --via-entry-point    # rely on core's seam; needs a core that has it
    python verify.py --after-lazy rasterio h5py   # Linux: also run assertion 8 for these packages
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import signal
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# A literal, not `__doc__.splitlines()[0]`: python -OO strips docstrings, and indexing
# None raised AttributeError instead of printing usage.
_SUMMARY = "Prove a built plugin wheel actually works, not merely that it built."


def _plugin_dir() -> Path:
    """Locate the installed plugin directory without importing the package.

    Mirrors what pyramids-core's own discovery does -- `find_spec` only -- so this check cannot
    pass by a route the real consumer does not use. Importing the companion during discovery
    would drag its dependency tree into `import pyramids`, which is exactly what core avoids.

    Returns:
        pathlib.Path: The installed ``gdalplugins`` directory.

    Raises:
        SystemExit: If the plugin distribution is not installed.
    """
    spec = importlib.util.find_spec("pyramids_lazy")
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit("pyramids_lazy is not installed")
    return Path(next(iter(spec.submodule_search_locations))) / "gdalplugins"


def _macho_deps(path: Path) -> list[str]:
    """Read a Mach-O object's ``LC_LOAD_DYLIB`` paths via ``otool -L``.

    The macOS analogue of :func:`_parsed_needed`. ``otool -L`` prints the object's own name on
    the first line, then one indented ``<path> (compatibility ...)`` line per load command; this
    keeps the leading path token of each. ``otool`` ships with the Command Line Tools and is
    present on every GitHub macOS runner.

    Args:
        path: The Mach-O object to read.

    Returns:
        list[str]: Its load-command paths, in order, possibly empty.

    Raises:
        SystemExit: If ``otool`` is absent or fails on ``path`` -- reported as a diagnosis, the
            way every other packaging fault in this script is.
    """
    try:
        proc = subprocess.run(
            ["otool", "-L", str(path)], check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(
            f"could not read the load commands of {path.name}: {exc}"
        ) from exc
    deps = []
    for line in proc.stdout.splitlines()[1:]:
        token = line.strip().split(" ", 1)[0]
        if token:
            deps.append(token)
    return deps


def _check_link_macho(plugins: Path) -> str:
    """macOS counterpart of :func:`check_link`, read from Mach-O load commands.

    The host-resolution contract: a GDAL plugin is ``dlopen``-ed **by** libgdal, into a process
    where libgdal is already resident, so it must carry **no** libgdal load command of its own and
    resolve those symbols from the host (built with ``-undefined dynamic_lookup``). The old
    ``@loader_path/../../pyramids/.dylibs/libgdal.<ver>.dylib`` hop a delocate layout records
    points into a *sibling distribution's* private directory, which exists only in a pip
    platform-wheel core and is absent in any conda/source-GDAL core -- so it is now a failure, not
    a requirement. The core wheel's vendored directory is therefore no longer consulted; this runs
    unchanged in a conda env that has none.

    Args:
        plugins: The installed ``gdalplugins`` directory.

    Returns:
        str: A short description of how the plugin resolves libgdal, for ``main`` to print.

    Raises:
        SystemExit: If the plugin directory holds no ``ogr_Parquet.{so,dylib}``, the plugin
            records any libgdal load command (it must resolve libgdal from the host instead), or a
            staged object loads ``libpython`` / the Python framework.
    """
    drivers = [
        p
        for p in sorted(plugins.glob("ogr_Parquet.*"))
        if p.suffix in {".so", ".dylib"}
    ]
    if not drivers:
        raise SystemExit(f"no ogr_Parquet.so or .dylib in {plugins}")
    plugin_deps = _macho_deps(drivers[0])
    gdal_refs = [dep for dep in plugin_deps if "libgdal" in Path(dep).name]

    print(
        f"  plugin libgdal load : {', '.join(gdal_refs) or '(none -- host-resolved)'}"
    )
    if gdal_refs:
        raise SystemExit(
            f"plugin records a libgdal load command {gdal_refs!r}; a GDAL plugin is dlopened by "
            "libgdal into a process where it is already resident, so it must resolve those "
            "symbols from the host (link with -undefined dynamic_lookup), not load its own copy "
            "-- a recorded @loader_path/../../pyramids/.dylibs hop exists only in a pip "
            "platform-wheel layout and breaks in any conda/source-GDAL core"
        )
    staged = sorted(plugins.glob("*.dylib")) + sorted(plugins.glob("*.so"))
    for obj in staged:
        for dep in _macho_deps(obj):
            if "libpython" in dep or "Python.framework" in dep:
                raise SystemExit(f"{obj.name} loads {dep}; py3-none tag is a lie")
    print("  link check          : OK (libgdal host-resolved)")
    return "libgdal resolved from host"


def _pe_imports(path: Path) -> list[str]:
    """Read a PE object's imported DLL names from its import directory.

    The Windows analogue of :func:`_parsed_needed` / :func:`_macho_deps`, parsed in pure Python so
    the check needs no Visual Studio tooling (``dumpbin``) on PATH. Walks DOS header -> PE header
    -> optional header -> data directory 1 (imports), mapping each descriptor's Name RVA to a file
    offset through the section table.

    Args:
        path: The PE object (``.dll``) to read.

    Returns:
        list[str]: Its imported DLL names, in order, possibly empty.

    Raises:
        SystemExit: If it is not a PE object or the headers cannot be parsed -- reported as a
            diagnosis, like every other packaging fault here.
    """
    data = path.read_bytes()
    try:
        if data[:2] != b"MZ":
            raise ValueError(f"not a PE object (magic {data[:2]!r})")
        pe_off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe_off : pe_off + 4] != b"PE\0\0":
            raise ValueError("no PE signature")
        coff = pe_off + 4
        num_sections = struct.unpack_from("<H", data, coff + 2)[0]
        opt_size = struct.unpack_from("<H", data, coff + 16)[0]
        opt_off = coff + 20
        magic = struct.unpack_from("<H", data, opt_off)[0]
        if magic == 0x20B:
            dd_off = opt_off + 112  # PE32+
        elif magic == 0x10B:
            dd_off = opt_off + 96  # PE32
        else:
            raise ValueError(f"unknown optional header magic {magic:#x}")
        import_rva = struct.unpack_from("<I", data, dd_off + 8)[
            0
        ]  # data dir index 1 = imports
        if import_rva == 0:
            return []
        sec_off = opt_off + opt_size
        sections = []
        for i in range(num_sections):
            base = sec_off + i * 40
            vsize = struct.unpack_from("<I", data, base + 8)[0]
            vaddr = struct.unpack_from("<I", data, base + 12)[0]
            raw = struct.unpack_from("<I", data, base + 20)[0]
            sections.append((vaddr, vsize, raw))

        def rva_to_off(rva: int) -> int:
            for vaddr, vsize, raw in sections:
                if vaddr <= rva < vaddr + max(vsize, 1):
                    return raw + (rva - vaddr)
            raise ValueError(f"RVA {rva:#x} is in no section")

        names = []
        off = rva_to_off(import_rva)
        while True:
            desc = data[off : off + 20]
            if len(desc) < 20 or desc == b"\0" * 20:
                break
            name_rva = struct.unpack_from("<I", desc, 12)[0]
            if name_rva == 0:
                break
            noff = rva_to_off(name_rva)
            names.append(
                data[noff : data.index(b"\0", noff)].decode("ascii", "replace")
            )
            off += 20
        return names
    except (ValueError, struct.error, IndexError) as exc:
        raise SystemExit(f"{path.name} is not a readable PE object: {exc}") from exc


def _pe_delay_imports(path: Path) -> list[str]:
    """Read a PE object's DELAY-loaded DLL names from its delay-import directory.

    The companion to :func:`_pe_imports`, for data directory **13** (delay-load) instead of 1. A
    DLL linked with MSVC ``/DELAYLOAD:<name>`` records that name here, not in the normal import
    directory: the binding happens on first call, through the delay-load helper (and, for this
    plugin, the preload hook in ``windows-delayload-hook.c``). Each record is the 32-byte
    ``ImgDelayDescr`` whose second field is the DLL-name RVA; VS2015+ toolchains store RVAs here,
    which the section walk assumes. The DOS/PE/optional-header/section scaffolding mirrors
    :func:`_pe_imports` deliberately -- keeping the two readers independent rather than sharing a
    helper keeps each one a straight-line walk that is easy to check against the PE layout.

    Args:
        path: The PE object (``.dll``) to read.

    Returns:
        list[str]: Its delay-loaded DLL names, in order, possibly empty.

    Raises:
        SystemExit: If it is not a PE object or the headers cannot be parsed -- reported as a
            diagnosis, like :func:`_pe_imports`.
    """
    data = path.read_bytes()
    try:
        if data[:2] != b"MZ":
            raise ValueError(f"not a PE object (magic {data[:2]!r})")
        pe_off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe_off : pe_off + 4] != b"PE\0\0":
            raise ValueError("no PE signature")
        coff = pe_off + 4
        num_sections = struct.unpack_from("<H", data, coff + 2)[0]
        opt_size = struct.unpack_from("<H", data, coff + 16)[0]
        opt_off = coff + 20
        magic = struct.unpack_from("<H", data, opt_off)[0]
        if magic == 0x20B:
            dd_off = opt_off + 112  # PE32+
        elif magic == 0x10B:
            dd_off = opt_off + 96  # PE32
        else:
            raise ValueError(f"unknown optional header magic {magic:#x}")
        delay_rva = struct.unpack_from("<I", data, dd_off + 13 * 8)[
            0
        ]  # data dir index 13 = delay import
        if delay_rva == 0:
            return []
        sec_off = opt_off + opt_size
        sections = []
        for i in range(num_sections):
            base = sec_off + i * 40
            vsize = struct.unpack_from("<I", data, base + 8)[0]
            vaddr = struct.unpack_from("<I", data, base + 12)[0]
            raw = struct.unpack_from("<I", data, base + 20)[0]
            sections.append((vaddr, vsize, raw))

        def rva_to_off(rva: int) -> int:
            for vaddr, vsize, raw in sections:
                if vaddr <= rva < vaddr + max(vsize, 1):
                    return raw + (rva - vaddr)
            raise ValueError(f"RVA {rva:#x} is in no section")

        names = []
        off = rva_to_off(delay_rva)
        while True:
            desc = data[off : off + 32]
            if len(desc) < 32 or desc == b"\0" * 32:
                break
            name_rva = struct.unpack_from("<I", desc, 4)[0]  # ImgDelayDescr.rvaDLLName
            if name_rva == 0:
                break
            noff = rva_to_off(name_rva)
            names.append(
                data[noff : data.index(b"\0", noff)].decode("ascii", "replace")
            )
            off += 32
        return names
    except (ValueError, struct.error, IndexError) as exc:
        raise SystemExit(f"{path.name} is not a readable PE object: {exc}") from exc


def _check_link_pe(plugins: Path) -> str:
    """Windows counterpart of :func:`check_link`, read from the PE import tables.

    Host resolution on Windows is delay-load (#99): the plugin is linked ``/DELAYLOAD:<core gdal
    dll>`` with a preload hook (``windows-delayload-hook.c``) that binds the delayed GDAL imports
    to the libgdal already resident in the process, whatever its file name -- the pip-wheel's
    hashed ``gdal-<hash>.dll`` or conda-forge's unhashed ``gdal.dll``, any release. So the contract
    inverts the old one: GDAL must appear in the **delay-load** directory and must **not** be a
    direct bound import (a bound ``gdal-<hash>.dll`` pins the plugin to one core build and the
    pip-wheel layout, the #99 defect). Nothing staged may import a Python DLL. The installed core's
    own libraries are no longer read, so this runs unchanged in a conda env that has none.

    Args:
        plugins: The installed ``gdalplugins`` directory.

    Returns:
        str: The delay-loaded gdal DLL the plugin names, for ``main`` to print.

    Raises:
        SystemExit: If the plugin directory holds no ``ogr_Parquet.dll``, the driver binds a gdal
            DLL directly (it must delay-load it), the driver delay-loads no gdal DLL at all (the
            ``/DELAYLOAD`` wiring is missing), or a staged object imports a ``python3*.dll``.
    """
    drivers = [
        p for p in sorted(plugins.glob("ogr_Parquet.*")) if p.suffix.lower() == ".dll"
    ]
    if not drivers:
        raise SystemExit(f"no ogr_Parquet.dll in {plugins}")
    driver = drivers[0]
    bound_gdal = [dep for dep in _pe_imports(driver) if "gdal" in dep.lower()]
    delayed_gdal = [dep for dep in _pe_delay_imports(driver) if "gdal" in dep.lower()]

    print(f"  plugin gdal (bound)  : {', '.join(bound_gdal) or '(none)'}")
    print(f"  plugin gdal (delayed): {', '.join(delayed_gdal) or '(none)'}")
    if bound_gdal:
        raise SystemExit(
            f"plugin binds gdal directly in its import table ({bound_gdal!r}); on Windows the GDAL "
            "imports must be delay-loaded and host-resolved (#99), not bound to a core-private "
            "gdal-<hash>.dll that only the pip-wheel layout and one core build provide"
        )
    if not delayed_gdal:
        raise SystemExit(
            "plugin delay-loads no gdal DLL; the /DELAYLOAD wiring is missing, so its GDAL imports "
            "cannot be host-resolved on Windows (#99)"
        )
    for obj in sorted(plugins.glob("*.dll")):
        for dep in _pe_imports(obj) + _pe_delay_imports(obj):
            low = dep.lower()
            if low.startswith("python3") and low.endswith(".dll"):
                raise SystemExit(f"{obj.name} imports {dep}; py3-none tag is a lie")
    print("  link check          : OK (gdal delay-loaded, host-resolved)")
    return f"gdal delay-load {delayed_gdal[0]}"


def _check_link_elf(plugins: Path) -> str:
    """Linux counterpart of :func:`check_link`, read from the plugin's ELF `DT_NEEDED`.

    The host-resolution contract, identical to macOS: a GDAL plugin is `dlopen`-ed **by** libgdal
    into a process where it is already resident, so it must carry **no** libgdal `DT_NEEDED` of
    its own. ELF has no flat-namespace lookup and CPython loads `osgeo` with `RTLD_LOCAL`, so
    pyramids-lazy publishes the resident libgdal's symbols process-globally with core's
    `promote_gdal_symbols()` (serapeum-org/pyramids-core#1831) before the plugin loads; the plugin
    then resolves `_ZTI8OGRLayer` and friends from that promoted copy. A surviving libgdal
    `DT_NEEDED` names core's auditwheel-mangled `libgdal-<hash>.so.*` -- a pip-wheel-only private
    file no conda/source-GDAL core provides -- so it is now a failure, not a requirement (#100). The
    core wheel's vendored directory is no longer consulted; this runs unchanged in a conda layout
    with none.

    Args:
        plugins: The installed `gdalplugins` directory.

    Returns:
        str: A short description of how the plugin resolves libgdal, for `main` to print.

    Raises:
        SystemExit: If the plugin directory holds no `ogr_Parquet.{so,dylib}`, the plugin or a
            staged object is not a readable ELF object, the plugin records any libgdal
            `DT_NEEDED`, or a staged object links `libpython`.
    """
    drivers = sorted(plugins.glob("ogr_Parquet.*"))
    drivers = [p for p in drivers if p.suffix in {".so", ".dylib"}]
    if not drivers:
        raise SystemExit(f"no ogr_Parquet.so or .dylib in {plugins}")
    plugin_needs = _parsed_needed(drivers[0])
    gdal_refs = [dep for dep in plugin_needs if "libgdal" in Path(dep).name]

    print(f"  plugin DT_NEEDED    : {', '.join(plugin_needs) or '(none)'}")
    print(
        f"  plugin libgdal link : {', '.join(gdal_refs) or '(none -- host-resolved)'}"
    )
    if gdal_refs:
        raise SystemExit(
            f"plugin records a libgdal DT_NEEDED {gdal_refs!r}; a GDAL plugin is dlopened by "
            "libgdal into a process where it is already resident, so on Linux it must carry no "
            "libgdal DT_NEEDED and resolve those symbols from the host (pyramids-lazy promotes "
            "them RTLD_GLOBAL via core's promote_gdal_symbols()). A named core soname reaches a "
            "pip-wheel-only private file a conda/source-GDAL core does not provide (#100)"
        )
    # Both suffixes: globbing only *.so* meant that on a macOS layout this check scanned
    # nothing and the libpython assertion passed by examining an empty set.
    staged = sorted(plugins.glob("*.so*")) + sorted(plugins.glob("*.dylib"))
    for obj in staged:
        for dependency in _parsed_needed(obj):
            if "libpython" in dependency:
                raise SystemExit(
                    f"{obj.name} links {dependency}; py3-none tag is a lie"
                )
    print("  link check          : OK (libgdal host-resolved)")
    return "libgdal resolved from host"


def check_link(plugins: Path) -> str:
    """Assertion 1 + 2: the plugin resolves libgdal correctly, and links no interpreter.

    How "correctly" is read differs by platform, because only macOS has a clean plugin-side host
    resolution:

    * **macOS** -- the plugin records **no** libgdal load command and resolves those symbols from
      the host via `-undefined dynamic_lookup` (:func:`_check_link_macho`).
    * **Linux** -- the plugin records **no** libgdal `DT_NEEDED` and resolves those symbols from
      the host (:func:`_check_link_elf`), the same host-resolution contract as macOS. ELF has no
      flat-namespace lookup and CPython loads `osgeo` with `RTLD_LOCAL`, so pyramids-lazy
      publishes the resident libgdal's symbols process-globally with core's
      `promote_gdal_symbols()` (serapeum-org/pyramids-core#1831, 0.90.0) before the plugin loads.
      A surviving libgdal `DT_NEEDED` names a pip-wheel-only private file a conda/source core
      cannot provide, so it is now a failure, not a requirement (#100).
    * **Windows** -- the plugin delay-loads GDAL (`/DELAYLOAD` + a preload hook) and
      host-resolves at first call, so this asserts GDAL is in the **delay-load** directory and not
      a direct bound import (:func:`_check_link_pe`). Fixed in #99.

    Args:
        plugins: The installed `gdalplugins` directory.

    Returns:
        str: A short description of how the plugin resolves libgdal, for `main` to print.

    Raises:
        SystemExit: If the plugin directory holds no `ogr_Parquet.so` / `.dylib`; and, on
            Linux, if the plugin or a staged object is not an ELF object, the plugin records a
            libgdal `DT_NEEDED` (it must host-resolve instead), or a staged object links
            `libpython`. A damaged object -- ELF magic but truncated, 32-bit or corrupt -- is
            reported the same way, by :func:`_parsed_needed`, rather than escaping as the parser's
            `ValueError`.
    """
    if sys.platform == "darwin":
        # macOS carries no DT_SONAME; the ELF parser rejects Mach-O outright. Assert the
        # host-resolution contract (no libgdal load command, no interpreter) from otool instead.
        return _check_link_macho(plugins)
    if sys.platform.startswith("win"):
        # Windows host-resolves via delay-load: assert GDAL is delay-loaded (not a direct bound
        # import) from the PE delay-import directory. The installed core's libs are not read, so
        # this works in a conda layout that has no pyramids_core.libs (#99).
        return _check_link_pe(plugins)
    # ELF / Linux: host-resolution contract (#100) -- the plugin must carry no libgdal DT_NEEDED.
    return _check_link_elf(plugins)


# Resolved once, at import. Inserting it per call grew sys.path with duplicates and
# registered repeated `soname` modules under that bare, generic name.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))


def _core_plugin_dir() -> Path | None:
    """Locate pyramids-core's own bundled GDAL plugin directory, if the wheel ships one.

    Core composes ``GDAL_DRIVER_PATH`` from this directory plus the companions, but this
    script sets ``PYRAMIDS_KEEP_GDAL_ENV=1`` so that a released core leaves its value
    alone -- which also means core never gets to add its own directory. Reading it here
    is what keeps `gdal_netCDF`, `gdal_HDF5` and friends loadable during the check.

    Only the conda-extract and vcpkg wheels ship it; the from-source Linux wheels compile
    those drivers into libgdal, so ``None`` is a normal answer there.

    Returns:
        pathlib.Path | None: ``pyramids/_data/gdalplugins``, or ``None`` if absent.
    """
    spec = importlib.util.find_spec("pyramids")
    if spec is None or not spec.submodule_search_locations:
        return None
    package = Path(next(iter(spec.submodule_search_locations)))
    bundled = package / "_data" / "gdalplugins"
    return bundled if bundled.is_dir() else None


def _require_elf(path: Path) -> Path:
    """Reject a non-ELF object before handing it to the ELF-only parser.

    `check_link` globs `.dylib` as well as `.so`, anticipating the macOS phase, but
    `soname.py` reads ELF and nothing else. Passing a Mach-O object straight to it raised
    `ValueError: not an ELF file` -- an unhandled traceback from a script whose contract is
    to exit with a diagnosis. Until a macOS build exists, say so plainly.

    Args:
        path: The object about to be parsed.

    Returns:
        pathlib.Path: ``path``, unchanged.

    Raises:
        SystemExit: If it is not an ELF object.
        OSError: If ``path`` cannot be opened. Every caller takes its argument from a glob of
            an existing directory, so this is a race or a permission problem rather than a
            packaging fault, and is left to surface as itself.
    """
    with open(path, "rb") as handle:
        magic = handle.read(4)
    if magic != b"\x7fELF":
        raise SystemExit(
            f"{path.name} is not an ELF object (magic {magic!r}); this verifier reads "
            "ELF only, so the macOS build is not supported yet"
        )
    return path


def _parsed_needed(path: Path) -> list[str]:
    """Read an object's ``DT_NEEDED``, reporting a damaged file as a diagnosis.

    ``_require_elf`` screens out foreign formats by magic, but an object that carries ELF
    magic and is then truncated or corrupt still raises ``ValueError`` from the parser --
    which escaped this script untouched, past the very assertions it exists to make. A
    verifier must exit saying what is wrong with which file.

    Args:
        path: The object to read.

    Returns:
        list[str]: Its ``DT_NEEDED`` entries, empty when the object declares none.

    Raises:
        SystemExit: If it is not ELF, or is ELF but cannot be parsed.
        OSError: If ``path`` cannot be read, which :func:`_require_elf` raises first.
    """
    _require_elf(path)
    from soname import needed

    try:
        return needed(str(path))
    except ValueError as exc:
        raise SystemExit(f"{path.name} is not a readable ELF object: {exc}") from exc


def driver_path(plugins: Path, existing: str) -> str:
    """Put the plugin directory first on ``GDAL_DRIVER_PATH`` without losing the rest.

    Replacing the variable outright drops core's own bundled plugin directory and any
    inherited one, so unrelated drivers would disappear and this script would report a
    Parquet success in an environment it had quietly broken.

    Args:
        plugins: The installed ``gdalplugins`` directory to put first.
        existing: The current value, possibly empty, as ``os.pathsep``-separated entries.

    Returns:
        str: The composed value: ``plugins`` first, then the entries of ``existing`` in order,
            with empty segments dropped and duplicates removed. Two entries count as the same
            when ``os.path.normcase(os.path.normpath(...))`` agrees, so a repeat that differs
            only in case, in ``/`` versus ``\\``, or by a trailing separator or ``.`` component
            is dropped. The surviving entries are emitted as given, not normalised.
    """
    parts = [str(plugins)]
    seen = {os.path.normcase(os.path.normpath(parts[0]))}
    for part in existing.split(os.pathsep):
        if not part:
            continue
        key = os.path.normcase(os.path.normpath(part))
        if key not in seen:
            seen.add(key)
            parts.append(part)
    return os.pathsep.join(parts)


def check_driver(  # pragma: no cover - needs a real install + loadable plugin
    plugins: Path, via_entry_point: bool
) -> None:
    """Assertions 3 + 4: GDAL registers the driver, and a .parquet round-trips.

    Unless ``via_entry_point`` is set this mutates the process environment before importing
    ``pyramids``: ``GDAL_DRIVER_PATH`` is rewritten by :func:`driver_path` and
    ``PYRAMIDS_KEEP_GDAL_ENV`` is set to ``"1"``. Neither is restored, because core reads them
    during its one-shot GDAL bootstrap at import and the script exits straight afterwards.

    Args:
        plugins: The installed ``gdalplugins`` directory.
        via_entry_point: Rely on core's ``pyramids.gdal_plugin_path`` seam instead of setting
            ``GDAL_DRIVER_PATH`` directly. The seam is unreleased as of 2026-11-19, so the
            default is the explicit route, which works against any released core.

    Raises:
        SystemExit: If the driver does not register -- ``ogr.GetDriverByName`` still answers
            ``None`` rather than raising, even under ``gdal.UseExceptions()`` -- or if
            :func:`_round_trip` cannot reopen what it wrote, reads back a different feature
            count, or reaches a ``GeoDataFrame`` with the wrong number of rows or rows without
            geometry.
        RuntimeError: If :func:`_round_trip` cannot *write* the file. ``gdal.UseExceptions()``
            makes that failure arrive from ``CopyDataSource``, which is not wrapped, so it
            surfaces as GDAL's own error.
    """
    if not via_entry_point:
        # A released core forces GDAL_DRIVER_PATH to its own bundled dir unless this is
        # set; the companion seam that would append our directory is not in a release yet.
        # Appended, not replaced: overwriting it drops core's own bundled plugin directory
        # and any inherited one, so unrelated drivers would disappear and this script would
        # report a Parquet success in an environment it had quietly broken.
        # Core's own bundled directory is added explicitly. `driver_path` can only keep
        # what it is given, and at this point the variable is whatever the shell had --
        # normally nothing, because core has not run yet and will not touch it once
        # PYRAMIDS_KEEP_GDAL_ENV is set. Without this the check ran with core's own
        # plugins switched off.
        inherited = [os.environ.get("GDAL_DRIVER_PATH", "")]
        core_plugins = _core_plugin_dir()
        if core_plugins is not None:
            inherited.append(str(core_plugins))
        os.environ["GDAL_DRIVER_PATH"] = driver_path(
            plugins, os.pathsep.join(p for p in inherited if p)
        )
        os.environ["PYRAMIDS_KEEP_GDAL_ENV"] = "1"

    if sys.platform.startswith(("win", "linux")):
        # Import pyramids_lazy before pyramids so its import-time bootstrap runs first -- the same
        # path a real user reaches the plugin through (the lazy backend). On Windows it puts the
        # plugin's gdalplugins directory on the DLL search path, where its self-vendored Arrow DLLs
        # are found (no rpath there, #99/#61). On Linux it calls core's promote_gdal_symbols() and
        # re-registers the DT_NEEDED-less plugin (#100): the plugin host-resolves libgdal from the
        # process, which first needs the resident libgdal promoted RTLD_GLOBAL. macOS resolves both
        # from the plugin's own rpath + -undefined dynamic_lookup, so it needs no pre-import. This
        # must precede `import pyramids`, which triggers core's GDAL bootstrap and the plugin load.
        import pyramids_lazy  # noqa: F401,PLC0415

    import pyramids  # noqa: F401,PLC0415 - import triggers core's GDAL bootstrap
    from osgeo import gdal, ogr  # noqa: PLC0415

    gdal.UseExceptions()
    gdal.AllRegister()
    print(f"  GDAL build          : {gdal.VersionInfo('RELEASE_NAME')}")
    print(f"  GDAL_DRIVER_PATH    : {os.environ.get('GDAL_DRIVER_PATH')}")

    # GetDriverByName still returns None rather than raising, so this guard is live.
    driver = ogr.GetDriverByName("Parquet")
    if driver is None:
        raise SystemExit("the OGR Parquet driver did not register")
    print(f"  Parquet driver      : {driver.GetName()}")

    with tempfile.TemporaryDirectory() as scratch:
        _round_trip(driver, Path(scratch) / "points.parquet")


def _round_trip(  # pragma: no cover - reached only from check_driver
    driver, target: Path
) -> None:
    """Write five points, read them back, and reach a GeoDataFrame.

    Args:
        driver: The registered OGR Parquet driver.
        target: Path to write the ``.parquet`` to.

    Raises:
        SystemExit: If ``target`` cannot be written, the file cannot be reopened, the layer
            reports a feature count other than five, ``datasource_to_gdf`` produces a
            different number of rows, or those rows reach pyramids without geometry.
            GDAL's own message is carried through for the write failure, since a driver
            that registered but cannot write is a GDAL-level fault and its text says more
            than a rephrasing would -- but it still arrives as an exit rather than a
            traceback, because that is this script's contract.
    """
    from osgeo import ogr  # noqa: PLC0415

    source = ogr.GetDriverByName("MEM").CreateDataSource("mem")
    layer = source.CreateLayer("pts")
    for index in range(5):
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetGeometry(ogr.CreateGeometryFromWkt(f"POINT({index} {index})"))
        layer.CreateFeature(feature)
    # Wrapped for the same reason as `ogr.Open` below: `gdal.UseExceptions()` turns OGR
    # failures into exceptions, and an unhandled one ends this script in a traceback
    # instead of the diagnosis it exists to produce. GDAL's message is kept verbatim.
    try:
        driver.CopyDataSource(source, str(target))
    except RuntimeError as exc:
        raise SystemExit(f"could not write {target}: {exc}") from exc
    print(f"  wrote               : {target.name} ({target.stat().st_size} bytes)")

    # `gdal.UseExceptions()` switches OGR to exceptions too, so a failure here arrives as
    # RuntimeError and the `is None` branch this used to rely on was dead code -- the
    # script would have ended in a traceback instead of saying what went wrong.
    try:
        opened = ogr.Open(str(target))
    except RuntimeError as exc:
        raise SystemExit(f"could not reopen {target}: {exc}") from exc
    if opened is None:
        raise SystemExit(f"could not reopen {target}")
    count = opened.GetLayer(0).GetFeatureCount()
    if count != 5:
        raise SystemExit(f"expected 5 features, read {count}")
    print(f"  read back           : {count} features")

    # The capability this whole exercise exists for -- reached the way it will actually be
    # reached. See the module docstring: the pyogrio-backed readers run on their own vendored
    # libgdal (soname .38) and cannot load a plugin linked against core's (.39), so asserting
    # iter_features here would assert something no build of this plugin can satisfy.
    from pyramids.feature._ogr import datasource_to_gdf  # noqa: PLC0415

    frame = datasource_to_gdf(opened)
    if len(frame) != 5:
        raise SystemExit(f"datasource_to_gdf produced {len(frame)} rows, expected 5")
    if frame.geometry.isna().any():
        raise SystemExit("datasource_to_gdf produced rows with no geometry")
    print(f"  as a GeoDataFrame   : {len(frame)} rows, crs={frame.crs}")


def check_pyarrow_coexists() -> None:
    """Assertion 5: `pyarrow` still imports after the driver has loaded (Windows, macOS and Linux).

    The native wheel ships the driver's Arrow runtime beside the plugin in `gdalplugins/`. When those
    libraries share a name with pyarrow's own, the OS reuses the copy already loaded by GDAL's driver
    scan -- which exports only the subset of symbols the driver needs -- and a later `import pyarrow`
    binds to it and fails. The symptom differs by platform but the cause is one shared name:

    - Windows resolves an implicit DLL import by leaf name, so `import pyarrow.dataset` binds its
      `_dataset` extension to the plugin's `arrow_dataset.dll` and fails with `ImportError: ... DLL load
      failed while importing _dataset` (serapeum-org/pyramids-lazy#125).
    - macOS and Linux reuse a dylib/shared object already loaded under the same `@rpath` install name /
      soname, so `import pyarrow` itself fails with a missing-symbol `ImportError` (e.g. `OpaqueType`)
      (serapeum-org/pyramids-lazy#137).

    Giving the bundled libraries private names (`libpyramids_lazy_*`) removes the clash on Windows and
    Linux, and macOS has shipped no bundled Arrow library at all since #147 linked Arrow statically into
    the driver; this is that fix's regression oracle. Where pyarrow is not installed (the pip-layout
    verify leg) there is nothing to clash with, so it is skipped. The caller runs this only after
    :func:`check_driver`, so the driver's Arrow libraries are already resident -- importing pyarrow first
    is the known workaround and would mask the bug.

    Raises:
        SystemExit: With pyarrow installed, if importing it (or `pyarrow.dataset`) fails because the
            bundled Arrow libraries shadow pyarrow's own -- the #125 (Windows) / #137 (macOS, Linux)
            regression.
    """
    try:
        import pyarrow  # noqa: PLC0415 - optional; only the conda verify legs install it
        import pyarrow.dataset  # noqa: F401,PLC0415 - the submodule import that #125 breaks on Windows
    except ModuleNotFoundError:
        print("  pyarrow coexistence : skipped (pyarrow not installed)")
        return
    except ImportError as exc:
        raise SystemExit(
            "pyarrow failed to import after the driver loaded -- the bundled Arrow libraries are "
            "shadowing pyarrow's own (serapeum-org/pyramids-lazy#125 on Windows, #137 on macOS/Linux): "
            f"{exc}"
        ) from exc
    print(f"  pyarrow coexistence : OK (pyarrow {pyarrow.__version__})")


def check_pyarrow_local_files() -> None:
    """Assertion 7: `pyarrow` can still open a local file once the driver's Arrow is resident.

    Arrow keeps its filesystem factories in ONE registry per process -- a function-local static in
    `FileSystemFactoryRegistry::GetInstance()` (`cpp/src/arrow/filesystem/filesystem.cc:712-715` in Arrow
    26.0.1 -- the class, `GetInstance()`, then `static FileSystemFactoryRegistry registry;` on 715; the
    same four lines sit at 706-709 in 27.0.0 and on `main`). The compiler emits that static as a WEAK
    external symbol, `__ZZN5arrow2fs25FileSystemFactoryRegistry11GetInstanceEvE8registry`, and dyld
    coalesces weak definitions process-wide, so on macOS two Arrow copies share one registry whatever
    their libraries are named. The copy that loads second then re-registers the built-in `file` scheme;
    Arrow stores that error in the shared entry (`RegisterFactory(..., defer_error=true)`) and it
    surfaces on first use, not at import:

        pyarrow.lib.ArrowKeyError: Attempted to register factory for scheme 'file' but that scheme
        is already registered.

    This is a DIFFERENT failure from the #125/#137 name clash, and the private library names from
    #138 cannot prevent it, because the colliding symbol is one Arrow chooses rather than a file
    name. `import pyarrow` keeps working, so :func:`check_pyarrow_coexists` stays green through it
    (serapeum-org/pyramids-lazy#147; upstream apache/arrow#44696).

    Both shapes the issue reports are exercised: `LocalFileSystem()` on its own, which is the repro
    script #147 ships, and a real Parquet round-trip. The reported traceback reaches that
    constructor on two different lines, and this probe covers what they share rather than both
    frames. On pyarrow 26.0.1, `pyarrow.parquet.write_table` / `read_table`,
    `pyarrow.dataset.dataset(path)` and `GeoDataFrame.to_parquet` all build their filesystem at
    `pyarrow/fs.py:160`, `LocalFileSystem(use_mmap=memory_map)` in `_resolve_filesystem_and_path`,
    which the round-trip walks end to end. `pyarrow/fs.py:121` (`_ensure_filesystem`) is the fsspec
    branch, reached when the caller hands in an fsspec `LocalFileSystem` -- which is what dask's
    `ArrowDatasetEngine` does (`filesystem=_wrapped_fs(fs)`), so it accounts for 4 of the 6
    `LocalFileSystem` frames in the macOS run this was filed from, against 2 for `:160`. Both
    branches end in the same constructor, so calling it directly is what makes the probe cover
    them; it does not reproduce the dask frame itself.

    Raises:
        SystemExit: With pyarrow installed, if constructing `LocalFileSystem` or round-tripping a
            local Parquet file fails -- the #147 regression.
    """
    try:
        import pyarrow  # noqa: PLC0415 - optional; only the conda verify legs install it
        import pyarrow.fs  # noqa: PLC0415 - where the shared-registry collision surfaces
        import pyarrow.parquet  # noqa: PLC0415 - the write path GeoDataFrame.to_parquet uses
    except ModuleNotFoundError:
        print("  pyarrow local files : skipped (pyarrow not installed)")
        return

    try:
        pyarrow.fs.LocalFileSystem()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "probe.parquet"
            pyarrow.parquet.write_table(pyarrow.table({"n": [1, 2, 3]}), target)
            rows = pyarrow.parquet.read_table(target).num_rows
    except Exception as exc:
        raise SystemExit(
            "pyarrow cannot open a local file after the driver loaded -- the bundled Arrow and "
            "pyarrow's own are sharing Arrow's weak FileSystemFactoryRegistry symbol "
            f"(serapeum-org/pyramids-lazy#147): {type(exc).__name__}: {exc}"
        ) from exc
    print(f"  pyarrow local files : OK ({rows} rows round-tripped through pyarrow)")


#: Body of the subprocess assertion 6 runs: import pyramids (NEVER pyramids_lazy), register the driver
#: from GDAL_DRIVER_PATH, and round-trip a tiny Parquet through it. `%`-formatting and double quotes keep
#: it free of f-strings / braces so it survives being passed to ``python -c``.
_CORE_ONLY_SCRIPT = '''\
import os, sys, tempfile, pathlib
os.environ["GDAL_DRIVER_PATH"] = sys.argv[1]
os.environ["PYRAMIDS_KEEP_GDAL_ENV"] = "1"
import pyramids  # noqa: F401 -- NOT pyramids_lazy: core must load the plugin on its own
from osgeo import gdal, ogr
gdal.UseExceptions()
gdal.AllRegister()
driver = ogr.GetDriverByName("Parquet")
if driver is None:
    sys.exit("the Parquet driver did not register")
target = pathlib.Path(tempfile.mkdtemp()) / "points.parquet"
source = ogr.GetDriverByName("MEM").CreateDataSource("mem")
layer = source.CreateLayer("pts")
for index in range(2):
    feature = ogr.Feature(layer.GetLayerDefn())
    feature.SetGeometry(ogr.CreateGeometryFromWkt("POINT(%d %d)" % (index, index)))
    layer.CreateFeature(feature)
driver.CopyDataSource(source, str(target))
reopened = gdal.OpenEx(str(target), gdal.OF_VECTOR, allowed_drivers=["Parquet"])
if reopened is None:
    sys.exit("could not reopen %s through the Parquet driver" % target)
read_layer = reopened.GetLayer(0)
if read_layer is None:
    sys.exit("reopened %s exposes no layer" % target)
count = read_layer.GetFeatureCount()
sys.exit(0 if count == 2 else "expected 2 features, read %r" % count)
'''


def check_core_only_load(plugins: Path) -> None:
    """Assertion 6 (Windows): the plugin loads in a process that imports pyramids but NOT pyramids_lazy.

    Core loads the bundled plugin with a plain ``LoadLibrary`` and never imports ``pyramids_lazy``, so
    ``win_dll.py``'s ``%PATH%`` setup does not run. If the plugin's Arrow DLLs live anywhere other than
    beside ``ogr_Parquet.dll`` (they were mangled into ``pyramids_lazy.libs`` by #126), the loader can't
    resolve them and the driver fails with ``WinError 126`` on ``import pyramids`` alone
    (serapeum-org/pyramids-lazy#134). This spawns a fresh interpreter that imports only ``pyramids``,
    registers the driver from ``GDAL_DRIVER_PATH``, and round-trips a Parquet through it.

    The check is Windows-only (the leaf-name / search-path mechanics are Windows'). The subprocess runs
    with the ``pyramids_lazy.libs`` entry stripped from ``%PATH%``, so it reproduces the core-only load
    faithfully even when the parent verify process has already imported ``pyramids_lazy``.

    Args:
        plugins: The installed ``gdalplugins`` directory (passed to the subprocess as
            ``GDAL_DRIVER_PATH`` and used to locate the sibling ``pyramids_lazy.libs`` to strip).

    Raises:
        SystemExit: On Windows, if the pyramids-only subprocess cannot load the driver and read the
            Parquet back -- the #134 regression.
    """
    if not sys.platform.startswith("win"):
        print("  core-only load      : n/a (not Windows)")
        return
    lazy_libs = os.path.normcase(
        str(plugins.parent.parent / "pyramids_lazy.libs").rstrip("\\/")
    )
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join(
        part
        for part in env.get("PATH", "").split(os.pathsep)
        if part and os.path.normcase(part.rstrip("\\/")) != lazy_libs
    )
    proc = subprocess.run(
        [sys.executable, "-c", _CORE_ONLY_SCRIPT, str(plugins)],
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr.strip() or proc.stdout.strip() or "").splitlines()
        raise SystemExit(
            "the Parquet driver failed to load in a process that imports pyramids but never "
            f"pyramids_lazy (serapeum-org/pyramids-lazy#134): {detail[-1] if detail else proc.returncode}"
        )
    print("  core-only load      : OK (a pyramids-only process read the parquet)")


#: Part of two programs below: 10 E, 50 N has to reach EPSG:3857 through the package's own PROJ. Compared
#: with a tolerance, because the last two digits of the northing differ between machines.
_POINT_CHECK = """
xs, ys = transform("EPSG:4326", "EPSG:3857", [10], [50])
if not (
    math.isclose(xs[0], 1113194.9079327357, abs_tol=1e-6)
    and math.isclose(ys[0], 6446275.841017159, abs_tol=1e-6)
):
    raise SystemExit("10E 50N became (%r, %r)" % (xs[0], ys[0]))
"""

#: What assertion 8 runs for each package: the issue it guards, and the program of the subprocess. Each
#: program imports `pyramids_lazy` first, because its import promotes core's libgdal on Linux. It then
#: uses the package, exits with a message when a result is wrong, and prints what it did.
#:
#: The `rasterio` and `fiona` programs also use a compiled module that importing the package does not load
#: (`rasterio.shutil`, `fiona._transform`): bound to core's GDAL, `rasterio.shutil.copy` crashed inside
#: the call while the rest of `rasterio` worked.
_AFTER_LAZY_PROGRAMS = {
    "rasterio": (
        150,
        """\
import math
import pathlib
import tempfile
import pyramids_lazy
import numpy
import rasterio
import rasterio.shutil
from rasterio.warp import transform
with tempfile.TemporaryDirectory() as scratch:
    source = str(pathlib.Path(scratch) / "source.tif")
    target = str(pathlib.Path(scratch) / "target.tif")
    grid = rasterio.Affine(1, 0, 0, 0, -1, 2)
    profile = dict(driver="GTiff", width=2, height=2, count=1, dtype="uint8")
    with rasterio.open(source, "w", crs="EPSG:4326", transform=grid, **profile) as new:
        new.write(numpy.full((1, 2, 2), 7, "uint8"))
    with rasterio.open(source) as opened:
        rasterio.shutil.copy(opened, target, driver="GTiff")
    with rasterio.open(target) as copied:
        total = int(copied.read().sum())
if total != 28:
    raise SystemExit("rasterio.shutil.copy wrote pixels summing to %d, not 28" % total)
"""
        + _POINT_CHECK
        + """
print("GDAL %s, copied a GeoTIFF, transformed a point" % rasterio.__gdal_version__)
""",
    ),
    "fiona": (
        153,
        """\
import json
import math
import pathlib
import tempfile
import pyramids_lazy
import fiona
from fiona.transform import transform
point = {"type": "Point", "coordinates": [10, 50]}
feature = {"type": "Feature", "properties": {"n": 1}, "geometry": point}
with tempfile.TemporaryDirectory() as scratch:
    source = pathlib.Path(scratch) / "point.geojson"
    source.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))
    with fiona.open(str(source)) as opened:
        found = (len(opened), opened.crs.to_string())
if found != (1, "EPSG:4326"):
    raise SystemExit("fiona read %r from a one-point GeoJSON" % (found,))
"""
        + _POINT_CHECK
        + """
print("GDAL %s, read a GeoJSON, transformed a point" % fiona.__gdal_version__)
""",
    ),
    "h5py": (
        154,
        """\
import pyramids_lazy
import h5py
running = h5py.version.hdf5_version_tuple
built = h5py.version.hdf5_built_version_tuple
if running != built:
    raise SystemExit("h5py runs on HDF5 %r but was built for %r" % (running, built))
print("HDF5 %s, the version h5py was built for" % h5py.version.hdf5_version)
""",
    ),
}


def _exit_description(returncode: int) -> str:
    """Describe how a child process ended, naming the signal when one killed it.

    Args:
        returncode: `subprocess.CompletedProcess.returncode`; negative when a signal ended the child.

    Returns:
        str: `"killed by SIGSEGV"` style text for a signal, `"exit code N"` otherwise.

    Examples:
        - A signal is named, and an ordinary exit code is given as it is:
            ```python
            >>> _exit_description(-11)
            'killed by SIGSEGV'
            >>> _exit_description(1)
            'exit code 1'

            ```
    """
    if returncode < 0:
        try:
            return f"killed by {signal.Signals(-returncode).name}"
        except ValueError:
            return f"killed by signal {-returncode}"
    return f"exit code {returncode}"


def check_packages_after_lazy(packages: list[str]) -> None:
    """Assertion 8 (Linux): each package works in a process that loads it after `pyramids_lazy`.

    On Linux `import pyramids_lazy` promotes core's libgdal, and with it `libproj`, `libgeos` and
    `libhdf5`, to the process-global symbol scope so that the bundled driver can resolve them. A wheel
    that bundles the same libraries and is first loaded after that binds to core's copies.
    `pyramids_lazy` therefore imports `rasterio`, `fiona` and `h5py` itself just before promoting; this
    is that fix's regression oracle (serapeum-org/pyramids-lazy#150, #153, #154).

    Each program runs in a fresh interpreter, because a failure can be in how the process ends and
    because this process has a load order of its own. They run before :func:`check_driver`, which may
    export `GDAL_DRIVER_PATH` for this process: a child that inherited it would load the plugin during
    `import pyramids`, before libgdal is promoted.

    Args:
        packages: The packages to check, keys of `_AFTER_LAZY_PROGRAMS`. Naming one that is not
            installed is a failure and not a skip, so that a CI leg cannot stop checking unnoticed.

    Raises:
        SystemExit: On Linux, if a named package is not installed, or if its program does not exit
            with code 0: it was killed, or it found a wrong result and said which.
    """
    if not packages:
        print("  after pyramids_lazy : not requested (--after-lazy)")
    elif not sys.platform.startswith("linux"):
        print("  after pyramids_lazy : n/a (not Linux)")
        packages = []
    for package in packages:
        issue, program = _AFTER_LAZY_PROGRAMS[package]
        if importlib.util.find_spec(package) is None:
            raise SystemExit(
                f"--after-lazy {package} was given, but {package} is not installed"
            )
        proc = subprocess.run(
            [sys.executable, "-c", program], capture_output=True, text=True
        )
        if proc.returncode != 0:
            detail = proc.stderr.strip().splitlines()
            raise SystemExit(
                f"{package} does not work in a process that loads it after pyramids_lazy "
                f"(serapeum-org/pyramids-lazy#{issue}): {_exit_description(proc.returncode)}"
                + (f", {detail[-1]}" if detail else "")
            )
        print(f"  {package:<20}: OK ({proc.stdout.strip()})")


def main(argv: list[str]) -> int:
    """Run every assertion, printing what was checked.

    Args:
        argv: Process argv. The options are `--via-entry-point` and `--after-lazy`.

    Returns:
        int: `0` when every assertion passed. There is no non-zero return.

    Raises:
        SystemExit: `2` from `argparse` for an unrecognised option, or `0` for `--help`
            -- both before any assertion runs. Otherwise the diagnosis raised by whichever
            assertion failed first: discovery, then :func:`check_link`, then
            :func:`check_core_only_load`, then :func:`check_packages_after_lazy`, then
            :func:`check_driver`, then :func:`check_pyarrow_coexists`, then
            :func:`check_pyarrow_local_files`.
    """
    parser = argparse.ArgumentParser(description=_SUMMARY)
    parser.add_argument(
        "--via-entry-point",
        action="store_true",
        help="rely on core's pyramids.gdal_plugin_path seam instead of setting the env var",
    )
    parser.add_argument(
        "--after-lazy",
        nargs="+",
        choices=sorted(_AFTER_LAZY_PROGRAMS),
        default=[],
        metavar="PACKAGE",
        help="on Linux, check that these installed packages work when loaded after pyramids_lazy "
        "(%(choices)s)",
    )
    args = parser.parse_args(argv[1:])

    plugins = _plugin_dir()
    print(f"plugin directory: {plugins}")
    print("--- link ---")
    resolution = check_link(plugins)
    print("--- core-only load ---")
    check_core_only_load(plugins)
    print("--- packages loaded after pyramids_lazy ---")
    check_packages_after_lazy(args.after_lazy)
    print("--- runtime ---")
    check_driver(plugins, args.via_entry_point)
    print("--- pyarrow coexistence ---")
    check_pyarrow_coexists()
    print("--- pyarrow local files ---")
    check_pyarrow_local_files()
    print(f"\nALL CHECKS PASSED ({resolution})")
    return 0


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(main(sys.argv))

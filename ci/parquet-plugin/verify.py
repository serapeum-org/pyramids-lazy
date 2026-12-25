"""Prove a built plugin wheel actually works, not merely that it built.

Six assertions, run against an environment where ``pyramids-core`` and the freshly built
``pyramids-lazy-parquet`` are both installed:

1. the plugin resolves libgdal correctly -- read per platform, because only macOS has a clean
   plugin-side host resolution. On **macOS** the driver carries **no** libgdal load command and
   resolves those symbols from the host that ``dlopen``-ed it (``-undefined dynamic_lookup``), so a
   recorded ``@loader_path/.../pyramids/.dylibs`` hop is now a failure, not a requirement. On
   **Linux** the driver must keep a ``DT_NEEDED`` on the installed core's libgdal soname -- ELF has
   no flat-namespace lookup and ``osgeo`` is loaded ``RTLD_LOCAL``, so dropping it fails at
   ``dlopen`` (``undefined symbol``); conda-layout host resolution there is tracked in #100 (blocked
   on the core ``RTLD_GLOBAL`` change, serapeum-org/pyramids-core#1813), so for now this asserts the
   soname matches the installed core. On **Windows** the driver delay-loads GDAL
   (``/DELAYLOAD`` + a preload hook that binds to the resident libgdal by export), so this asserts
   GDAL is delay-loaded and not a direct bound import;
2. nothing in the wheel links ``libpython``, which the ``py3-none`` tag promises;
3. GDAL registers the Parquet driver once the plugin directory is on ``GDAL_DRIVER_PATH``;
4. a real ``.parquet`` round-trips through core's own GDAL and reaches a ``GeoDataFrame``;
5. on Windows, ``pyarrow.dataset`` still imports after the driver has loaded -- the bundled Arrow
   DLLs must not shadow pyarrow's own by leaf name (serapeum-org/pyramids-lazy#125);
6. on Windows, the driver loads in a fresh process that imports ``pyramids`` but never
   ``pyramids_lazy`` -- the mangled Arrow DLLs must sit beside ``ogr_Parquet.dll`` so core can load
   the plugin without ``win_dll``'s ``%PATH%`` setup running (serapeum-org/pyramids-lazy#134).

Assertion 4 goes through ``osgeo.ogr`` and ``pyramids.feature._ogr.datasource_to_gdf``, NOT
through ``FeatureCollection.iter_features`` / ``read_file``. That is not a shortcut -- those
paths cannot see this plugin at all. They are served by geopandas' pyogrio engine, and pyogrio's
PyPI wheel vendors a GDAL of its own:

    pyramids_core.libs/libgdal-58beb45a.so.39.3.13.3    <- soname .39, GDAL 3.13.3
    pyogrio.libs/libgdal-253d08a6.so.38.3.12.4          <- soname .38, GDAL 3.12.4

Two different major sonames, so a plugin linked against core's libgdal can never be loaded by
pyogrio's. The decision taken for this work is to keep the plugin on core's GDAL and route
plugin-provided drivers through ``osgeo`` inside pyramids-core; that core-side routing is
separate work, and ``datasource_to_gdf`` is the seam it will use. This script therefore asserts
the route that is actually being built, instead of one that is structurally incapable of passing.

Assertion 3 deliberately sets ``GDAL_DRIVER_PATH`` by hand rather than relying on the
``pyramids.gdal_plugin_path`` entry point. That seam shipped in pyramids-core #1586 and is
unreleased as of 2026-11-19, so a released core does not yet append companion directories. Once
it does, `--via-entry-point` exercises the real path instead.

Usage:
    python verify.py                      # explicit GDAL_DRIVER_PATH (works against any core)
    python verify.py --via-entry-point    # rely on core's seam; needs a core that has it
"""

from __future__ import annotations

import argparse
import importlib.util
import os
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


def _core_libs() -> Path:
    """Locate the installed core wheel's private native library directory.

    Only the Linux (ELF) link check consults this: on Linux the plugin links core's libgdal soname
    and must be checked against the libgdal the installed core actually ships. macOS and Windows
    resolve libgdal from the host and never read it.

    Returns:
        pathlib.Path: ``pyramids_core.libs`` (or the older ``pyramids/.libs``).

    Raises:
        SystemExit: If pyramids-core is absent, or is a source/editable install with no
            vendored libraries to link against.
    """
    spec = importlib.util.find_spec("pyramids")
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit("pyramids-core is not installed")
    package = Path(next(iter(spec.submodule_search_locations)))
    # pyramids_core.libs is auditwheel's (Linux), .dylibs is delocate's (macOS), .libs is the
    # older layout. macOS core ships libgdal in <package>/.dylibs, so that case must be listed
    # or check_link reports "no vendored library directory" before it can read anything.
    for candidate in (
        package.parent / "pyramids_core.libs",
        package / ".dylibs",
        package / ".libs",
    ):
        if candidate.is_dir():
            return candidate
    raise SystemExit(f"no vendored library directory beside {package}")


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


def check_link(plugins: Path) -> str:
    """Assertion 1 + 2: the plugin resolves libgdal correctly, and links no interpreter.

    How "correctly" is read differs by platform, because only macOS has a clean plugin-side host
    resolution:

    * **macOS** -- the plugin records **no** libgdal load command and resolves those symbols from
      the host via ``-undefined dynamic_lookup`` (:func:`_check_link_macho`).
    * **Linux** -- the plugin **must** keep a ``DT_NEEDED`` on the installed core's libgdal soname.
      ELF has no flat-namespace lookup and CPython loads ``osgeo`` with ``RTLD_LOCAL``, so a plugin
      with no libgdal ``DT_NEEDED`` fails to resolve the GDAL symbols at ``dlopen``
      (``undefined symbol: _ZTI8OGRLayer``). Conda-layout host resolution here is tracked in #100,
      blocked on core loading libgdal ``RTLD_GLOBAL`` (serapeum-org/pyramids-core#1813); for now the
      plugin links core's vendored soname and this asserts it matches the installed core.
    * **Windows** -- the plugin delay-loads GDAL (``/DELAYLOAD`` + a preload hook) and
      host-resolves at first call, so this asserts GDAL is in the **delay-load** directory and not
      a direct bound import (:func:`_check_link_pe`). Fixed in #99.

    Args:
        plugins: The installed ``gdalplugins`` directory.

    Returns:
        str: A short description of how the plugin resolves libgdal, for ``main`` to print. On
            Linux this is the installed libgdal's ``DT_SONAME`` (or its file name when it declares
            none), recording which core build the plugin was proved against.

    Raises:
        SystemExit: If the plugin directory holds no ``ogr_Parquet.so`` / ``.dylib``; and, on
            Linux, if the core carries no libgdal, that libgdal or the plugin is not an ELF object,
            the plugin's soname does not match the installed core, or a staged object links
            ``libpython``. A damaged object -- ELF magic but truncated, 32-bit or corrupt -- is
            reported the same way, by :func:`_parsed_needed` / :func:`_parsed_soname`, rather than
            escaping as the parser's ``ValueError``.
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
    # ELF / Linux: the plugin links core's libgdal soname (it cannot host-resolve -- see the
    # docstring), so assert it matches the installed core, the one check neither artefact can make
    # alone.
    libs = _core_libs()
    installed = sorted(libs.glob("libgdal*.so*")) + sorted(libs.glob("libgdal*.dylib"))
    if not installed:
        raise SystemExit(f"no libgdal in {libs}")
    installed_soname = _parsed_soname(installed[0]) or installed[0].name
    drivers = sorted(plugins.glob("ogr_Parquet.*"))
    drivers = [p for p in drivers if p.suffix in {".so", ".dylib"}]
    if not drivers:
        raise SystemExit(f"no ogr_Parquet.so or .dylib in {plugins}")
    plugin_needs = _parsed_needed(drivers[0])

    print(f"  installed libgdal   : {installed[0].name}")
    print(f"  its DT_SONAME       : {installed_soname}")
    print(f"  plugin DT_NEEDED    : {', '.join(plugin_needs)}")
    if installed_soname not in plugin_needs:
        raise SystemExit(
            f"plugin links {plugin_needs!r} but the installed core provides "
            f"{installed_soname!r} -- this wheel was built against a different core build"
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
    print("  link check          : OK")
    return installed_soname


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


def _parsed_soname(path: Path) -> str | None:
    """Read an object's ``DT_SONAME``, reporting a damaged file as a diagnosis.

    Args:
        path: The object to read.

    Returns:
        str | None: Its ``DT_SONAME``, or ``None`` when it declares none. A GDAL driver plugin
            declares none, so ``None`` is a normal answer.

    Raises:
        SystemExit: If it is not ELF, or is ELF but cannot be parsed.
        OSError: If ``path`` cannot be read, which :func:`_require_elf` raises first.
    """
    _require_elf(path)
    from soname import soname as read_soname

    try:
        return read_soname(str(path))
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

    if sys.platform.startswith("win"):
        # Windows has no rpath: the plugin's self-vendored Arrow DLLs are found only once
        # pyramids_lazy has put its gdalplugins directory on the DLL search path, which it does at
        # import (see pyramids_lazy/__init__). Linux and macOS resolve them from the plugin's own
        # rpath, so this import is Windows-only. It must precede `import pyramids`, which triggers
        # core's GDAL bootstrap and the plugin load.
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
    """Assertion 5 (Windows): ``pyarrow.dataset`` still imports after the driver has loaded.

    The native Windows wheel ships the driver's Arrow runtime (``arrow.dll``, ``arrow_dataset.dll``,
    ``parquet.dll``, ...) in ``gdalplugins/``. Windows resolves an implicit DLL import by leaf name
    against whatever module of that name is already resident, so once GDAL's driver scan has loaded the
    plugin's Arrow DLLs, a later ``import pyarrow.dataset`` binds its ``_dataset`` extension to the
    plugin's ``arrow_dataset.dll`` -- which lacks a symbol pyarrow needs -- and fails with ``ImportError:
    ... DLL load failed while importing _dataset`` (serapeum-org/pyramids-lazy#125). Mangling the bundled
    Arrow DLL names removes the clash; this is that fix's regression oracle.

    The clash is a Windows leaf-name collision, so the assertion is Windows-only: off Windows it prints
    ``n/a``. Where pyarrow is not installed (the pip-layout verify leg) there is nothing to clash with, so
    it is skipped. The caller runs this only after :func:`check_driver`, so the plugin's Arrow DLLs are
    already resident -- importing pyarrow first is the known workaround and would mask the bug.

    Raises:
        SystemExit: On Windows with pyarrow installed, if ``import pyarrow.dataset`` fails -- the #125
            regression.
    """
    if not sys.platform.startswith("win"):
        print("  pyarrow coexistence : n/a (not Windows)")
        return
    try:
        import pyarrow  # noqa: PLC0415 - optional; only the Windows conda verify leg installs it
    except ModuleNotFoundError:
        print("  pyarrow coexistence : skipped (pyarrow not installed)")
        return
    try:
        import pyarrow.dataset  # noqa: F401,PLC0415 - the import that #125 breaks
    except ImportError as exc:
        raise SystemExit(
            "pyarrow.dataset failed to import after the driver loaded -- the bundled Arrow DLLs are "
            f"shadowing pyarrow's own by leaf name (serapeum-org/pyramids-lazy#125): {exc}"
        ) from exc
    print(f"  pyarrow coexistence : OK (pyarrow {pyarrow.__version__})")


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


def main(argv: list[str]) -> int:
    """Run every assertion, printing what was checked.

    Args:
        argv: Process argv. ``--via-entry-point`` is the only option.

    Returns:
        int: ``0`` when every assertion passed. There is no non-zero return.

    Raises:
        SystemExit: ``2`` from ``argparse`` for an unrecognised option, or ``0`` for ``--help``
            -- both before any assertion runs. Otherwise the diagnosis raised by whichever
            assertion failed first: discovery, then :func:`check_link`, then
            :func:`check_core_only_load`, then :func:`check_driver`, then
            :func:`check_pyarrow_coexists`.
    """
    parser = argparse.ArgumentParser(description=_SUMMARY)
    parser.add_argument(
        "--via-entry-point",
        action="store_true",
        help="rely on core's pyramids.gdal_plugin_path seam instead of setting the env var",
    )
    args = parser.parse_args(argv[1:])

    plugins = _plugin_dir()
    print(f"plugin directory: {plugins}")
    print("--- link ---")
    resolution = check_link(plugins)
    print("--- core-only load ---")
    check_core_only_load(plugins)
    print("--- runtime ---")
    check_driver(plugins, args.via_entry_point)
    print("--- pyarrow coexistence ---")
    check_pyarrow_coexists()
    print(f"\nALL CHECKS PASSED ({resolution})")
    return 0


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(main(sys.argv))

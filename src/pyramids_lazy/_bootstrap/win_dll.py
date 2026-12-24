"""Windows DLL-search-path resolution for the bundled OGR-Parquet plugin.

The native (platform) wheel ships ``gdalplugins/ogr_Parquet.dll``. On Windows that plugin has two
dependency sets GDAL must be able to find when it ``LoadLibrary``s it during its driver auto-scan:

1. its Arrow runtime (``arrow.dll``, ``parquet.dll``, …), which delvewheel vendors — with **mangled**
   names, so they cannot shadow a separately-installed pyarrow's identically-named DLLs
   (serapeum-org/pyramids-lazy#125) — into ``pyramids_lazy.libs``, a sibling of the installed
   ``pyramids_lazy`` package; and
2. pyramids-core's vendored GDAL core DLL, which lives in core's ``pyramids_core.libs`` directory —
   a sibling of the installed ``pyramids`` package, not of the plugin.

Windows has no ``$ORIGIN`` / ``@loader_path``, and GDAL loads the plugin with a plain ``LoadLibrary``
whose standard search consults ``%PATH%`` but **not** the directories ``os.add_dll_directory``
registers (those need the ``LOAD_LIBRARY_SEARCH_USER_DIRS`` flag GDAL does not pass). Core exposes
its own GDAL only through ``add_dll_directory`` (its delvewheel bootstrap), so that directory is
invisible to the plugin's load unless it is *also* placed on ``%PATH%``. Yielding both directories
here — and prepending each to ``%PATH%`` in ``pyramids_lazy.__init__`` — is what resolves
serapeum-org/pyramids-lazy#61, where the plugin failed with ``WinError 126`` because only its own
directory had been added.

:func:`plugin_dll_search_dirs` holds the pure path arithmetic (testable on every OS, no DLL loading);
:func:`configure_windows_dll_search` performs the import-time side effects (``add_dll_directory`` and
the ``%PATH%`` prepend) and is invoked once when this module is imported. ``pyramids_lazy.__init__``
imports this module **before** ``_seam`` precisely so the search path is configured before
``pyramids.lazy_support`` triggers GDAL's driver auto-scan.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

#: delvewheel names core's vendored-library directory ``<distribution>.libs``; core's distribution
#: is ``pyramids_core``. The directory is a sibling of the installed ``pyramids`` package.
_CORE_LIBS_DIRNAME = "pyramids_core.libs"

#: delvewheel names *this* package's vendored-library directory the same way: ``pyramids_lazy.libs``,
#: a sibling of the installed ``pyramids_lazy`` package. The native Windows wheel's bundled Arrow DLLs
#: live here with mangled names (serapeum-org/pyramids-lazy#125); absent on a source/sdist install.
_LAZY_LIBS_DIRNAME = "pyramids_lazy.libs"


def plugin_dll_search_dirs(plugin_dir: Path, core_init_file: str | None) -> list[Path]:
    """Return the directories whose DLLs GDAL must find to load the bundled OGR-Parquet plugin.

    Always yields ``plugin_dir`` itself (the plugin). When the ``pyramids_lazy.libs`` directory
    delvewheel vendors the mangled Arrow DLLs into exists — a sibling of the installed
    ``pyramids_lazy`` package, present only on the native Windows wheel — it is appended, because it
    holds the Arrow runtime ``ogr_Parquet.dll`` links. When ``core_init_file`` locates an
    installation whose ``pyramids_core.libs`` directory exists — i.e. a delvewheel-vendored PyPI
    ``pyramids-core`` — that directory is appended too, because it holds the GDAL core DLL the plugin
    links. A conda or source install has neither directory (Arrow and GDAL come from the environment
    / are bundled beside the plugin), so only the plugin dir is returned and the ``%PATH%`` additions
    downstream are a harmless no-op.

    Args:
        plugin_dir: The installed ``gdalplugins`` directory. Assumed to exist (the caller gates on
            that); it is always the first entry of the result. ``pyramids_lazy.libs`` is located
            lexically as a sibling of the package directory two parents up from it.
        core_init_file: The filesystem path of the installed ``pyramids`` package's ``__init__.py``
            (e.g. from ``importlib.util.find_spec("pyramids").origin``), or ``None`` when no
            ``pyramids`` spec can be located. Core's ``pyramids_core.libs`` is located lexically as a
            sibling of the package directory that file lives in (the path is not canonicalised).

    Returns:
        The directories to place on the Windows DLL search path: ``plugin_dir`` first, then
        ``pyramids_lazy.libs`` and core's lib directory when each is present.
    """
    dirs = [plugin_dir]
    lazy_libs = plugin_dir.parent.parent / _LAZY_LIBS_DIRNAME
    if lazy_libs.is_dir():
        dirs.append(lazy_libs)
    if core_init_file is not None:
        # Derived lexically (no .resolve()): the path only has to be found by the OS loader, which
        # follows symlinks itself, and canonicalising it here would return a different prefix from
        # plugin_dir on a symlinked layout (e.g. macOS /var -> /private/var).
        core_libs = Path(core_init_file).parent.parent / _CORE_LIBS_DIRNAME
        if core_libs.is_dir():
            dirs.append(core_libs)
    return dirs


def bundled_plugin_dir() -> Path:
    """Return the installed ``gdalplugins`` directory (the package root, not this subpackage).

    This module lives in the ``pyramids_lazy._bootstrap`` subpackage, so the package root -- where
    the native wheel stages ``gdalplugins/`` -- is **two** parents up from this file, not one.
    Computed lexically (no ``.resolve()``); the directory may not exist on a source/sdist install,
    which the caller gates on.

    Returns:
        The ``<pyramids_lazy>/gdalplugins`` path.
    """
    return Path(__file__).parent.parent / "gdalplugins"


def configure_windows_dll_search() -> None:  # pragma: no cover - windows wheel only
    """Put the bundled plugin's dependency directories on the Windows DLL search path.

    A no-op unless this is the native Windows wheel: it returns immediately off Windows, and off the
    native wheel the ``gdalplugins`` directory is absent so there is nothing to configure. When the
    directory is present, each entry :func:`plugin_dll_search_dirs` yields is both registered with
    :func:`os.add_dll_directory` (for ctypes-style loads) and prepended to ``%PATH%`` (the lever
    GDAL's own plain ``LoadLibrary`` actually consults). Core's ``pyramids`` package is located with
    :func:`importlib.util.find_spec`, which does not import it — the search path must be ready before
    anything imports ``pyramids.lazy_support`` and triggers GDAL's plugin scan.
    """
    if sys.platform != "win32":
        return
    plugin_dir = bundled_plugin_dir()
    if not plugin_dir.is_dir():
        return
    core_spec = importlib.util.find_spec("pyramids")
    core_init = core_spec.origin if core_spec is not None else None
    for dll_dir in plugin_dll_search_dirs(plugin_dir, core_init):
        os.add_dll_directory(str(dll_dir))
        os.environ["PATH"] = str(dll_dir) + os.pathsep + os.environ.get("PATH", "")


configure_windows_dll_search()

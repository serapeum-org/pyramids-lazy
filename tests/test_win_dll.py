"""Unit tests for the Windows DLL-search-path helper that lets the bundled OGR-Parquet plugin load.

The bug these pin (serapeum-org/pyramids-lazy#61): on the native Windows wheel, GDAL loads
``gdalplugins/ogr_Parquet.dll`` with a plain ``LoadLibrary`` that searches ``%PATH%`` but not the
directories ``os.add_dll_directory`` registers. The plugin links two sets of DLLs — its own vendored
Arrow DLLs (siblings in ``gdalplugins/``) *and* pyramids-core's vendored GDAL core DLL (in core's
``pyramids_core.libs`` dir, exposed by core only via ``add_dll_directory``). The old bootstrap put
only the plugin's own dir on ``%PATH%``, so core's ``gdal.dll`` stayed unreachable and the plugin
failed to load with ``WinError 126``. :func:`plugin_dll_search_dirs` is the pure path logic that now
also yields core's lib dir; these tests are the regression oracle for it and run on every OS (the
logic is path arithmetic, not a real DLL load).
"""

from __future__ import annotations

from pathlib import Path

import pytest

import pyramids_lazy
from pyramids_lazy._bootstrap.win_dll import bundled_plugin_dir, plugin_dll_search_dirs


def test_bundled_plugin_dir_resolves_to_the_package_root() -> None:
    """`gdalplugins` is located at the package root, not the `_bootstrap` subpackage win_dll lives in.

    win_dll moved into `pyramids_lazy._bootstrap` in #85; if it still took a single `.parent` it
    would point at `_bootstrap/gdalplugins`, which never exists, so `configure_windows_dll_search`
    would no-op and the native Windows wheel's plugin would fail to load (WinError 126, #61). This
    pins the resolution off-Windows, where the wheel-only verify leg cannot.
    """
    package_root = Path(pyramids_lazy.__file__).parent

    assert bundled_plugin_dir() == package_root / "gdalplugins"


def _layout(
    root: Path, *, with_core_libs: bool, with_lazy_libs: bool = False
) -> tuple[Path, str]:
    """Build a synthetic ``site-packages`` layout and return ``(plugin_dir, core_init_file)``."""
    plugin_dir = root / "pyramids_lazy" / "gdalplugins"
    plugin_dir.mkdir(parents=True)
    core_init = root / "pyramids" / "__init__.py"
    core_init.parent.mkdir(parents=True)
    core_init.write_text("", encoding="utf-8")
    if with_core_libs:
        (root / "pyramids_core.libs").mkdir()
    if with_lazy_libs:
        (root / "pyramids_lazy.libs").mkdir()
    return plugin_dir, str(core_init)


def test_includes_core_libs_dir_when_present(tmp_path: Path) -> None:
    """The regression oracle: core's vendored lib dir is on the search list, not just the plugin dir."""
    plugin_dir, core_init = _layout(tmp_path, with_core_libs=True)

    dirs = plugin_dll_search_dirs(plugin_dir, core_init)

    assert plugin_dir in dirs
    assert tmp_path / "pyramids_core.libs" in dirs


def test_omits_core_libs_when_absent(tmp_path: Path) -> None:
    """A conda/source core has no ``pyramids_core.libs``; the plugin dir is then the only entry."""
    plugin_dir, core_init = _layout(tmp_path, with_core_libs=False)

    dirs = plugin_dll_search_dirs(plugin_dir, core_init)

    assert dirs == [plugin_dir]


def test_includes_lazy_libs_dir_when_present(tmp_path: Path) -> None:
    """The #125 oracle: the delvewheel-mangled ``pyramids_lazy.libs`` Arrow dir is on the search list.

    GDAL loads the plugin with a plain ``LoadLibrary`` that consults ``%PATH%`` only, so the directory
    delvewheel vendors the (mangled) Arrow DLLs into must be yielded here to be prepended to ``%PATH%``
    downstream. Without this entry the plugin would fail to resolve its Arrow imports once they were
    moved out of ``gdalplugins`` and mangled.
    """
    plugin_dir, core_init = _layout(tmp_path, with_core_libs=False, with_lazy_libs=True)

    dirs = plugin_dll_search_dirs(plugin_dir, core_init)

    assert dirs == [plugin_dir, tmp_path / "pyramids_lazy.libs"]


def test_omits_lazy_libs_when_absent(tmp_path: Path) -> None:
    """A source/sdist install has no ``pyramids_lazy.libs`` (Arrow is not vendored); it is not yielded."""
    plugin_dir, core_init = _layout(
        tmp_path, with_core_libs=False, with_lazy_libs=False
    )

    dirs = plugin_dll_search_dirs(plugin_dir, core_init)

    assert tmp_path / "pyramids_lazy.libs" not in dirs


def test_includes_both_lazy_libs_and_core_libs_when_present(tmp_path: Path) -> None:
    """A PyPI wheel-on-wheel layout: the Arrow dir (ours) and the GDAL dir (core's) are both listed."""
    plugin_dir, core_init = _layout(tmp_path, with_core_libs=True, with_lazy_libs=True)

    dirs = plugin_dll_search_dirs(plugin_dir, core_init)

    assert dirs == [
        plugin_dir,
        tmp_path / "pyramids_lazy.libs",
        tmp_path / "pyramids_core.libs",
    ]


def test_tolerates_unlocatable_core(tmp_path: Path) -> None:
    """A ``None`` core origin (no importable ``pyramids`` spec) degrades to the plugin dir alone."""
    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()

    dirs = plugin_dll_search_dirs(plugin_dir, None)

    assert dirs == [plugin_dir]


def test_core_dir_is_derived_lexically_not_resolved(tmp_path: Path) -> None:
    """The core dir keeps the caller's (possibly symlinked) prefix; it is not canonicalised.

    Models the macOS CI runner, where pytest's temp dir sits under a symlinked ``/var`` ->
    ``/private/var``: a ``.resolve()`` on the core path would return the ``/private/var`` form,
    which no longer equals the symlink-based path the caller passed, so membership checks (and the
    other tests here) would fail for a reason unrelated to the bug being fixed.
    """
    real = tmp_path / "real_site"
    (real / "pyramids").mkdir(parents=True)
    (real / "pyramids" / "__init__.py").write_text("", encoding="utf-8")
    (real / "pyramids_core.libs").mkdir()
    link = tmp_path / "link_site"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlink creation unavailable here: {exc}")
    plugin_dir = link / "pyramids_lazy" / "gdalplugins"
    plugin_dir.mkdir(parents=True)

    dirs = plugin_dll_search_dirs(plugin_dir, str(link / "pyramids" / "__init__.py"))

    assert link / "pyramids_core.libs" in dirs

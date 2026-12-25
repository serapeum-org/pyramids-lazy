"""Unit tests for the Linux promote + re-register bootstrap (serapeum-org/pyramids-lazy#100).

The bug these pin: on Linux the bundled `gdalplugins/ogr_Parquet.so` carries no libgdal
`DT_NEEDED` and resolves those symbols from the host. CPython loads `osgeo._gdal` with
`RTLD_LOCAL` and ELF has no flat-namespace lookup, so the plugin cannot see the GDAL symbols until
the resident libgdal is promoted `RTLD_GLOBAL`. :func:`promote_and_register` calls core's
`promote_gdal_symbols()` (facade, pyramids-core >= 0.90.0) and, once it reports success, re-adds the
plugin directory that core's #1810 containment dropped from `GDAL_DRIVER_PATH` and re-runs
`AllRegister`. The real promotion is Linux-only, so these tests drive the orchestration with the
primitive and GDAL mocked, and therefore run on every OS.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from osgeo import gdal

import pyramids_lazy._bootstrap.gdal_register as gdal_register


@pytest.fixture
def _patched_lazy_support(monkeypatch):
    """Yield a setter that installs a fake `promote_gdal_symbols` on core's facade.

    Returns:
        Callable[[object], None]: Takes the fake to bind as `pyramids.lazy_support`'s
            `promote_gdal_symbols` (`raising=False` so it works against a core that has none).
    """
    import pyramids.lazy_support as lazy_support

    def _install(fake) -> None:
        monkeypatch.setattr(lazy_support, "promote_gdal_symbols", fake, raising=False)

    return _install


def _recorded_gdal(monkeypatch, *, existing: str = ""):
    """Mock the GDAL calls `promote_and_register` makes and return a recorder dict."""
    calls: dict[str, object] = {"all_register": 0, "set": None}
    monkeypatch.setattr(
        gdal,
        "AllRegister",
        lambda: calls.__setitem__("all_register", calls["all_register"] + 1),
    )
    monkeypatch.setattr(gdal, "GetConfigOption", lambda *_: existing)
    monkeypatch.setattr(
        gdal, "SetConfigOption", lambda _k, v: calls.__setitem__("set", v)
    )
    return calls


def test_an_old_core_without_the_facade_export_is_a_no_op(
    monkeypatch, _patched_lazy_support, tmp_path: Path
):
    """Under the published >=0.91.0 floor this cannot happen; an editable under-floor core must not crash.

    Test scenario:
        A native wheel (so a bundled plugin dir exists, past the first guard) sits beside a source/
        PYTHONPATH core older than 0.90.0 with no `promote_gdal_symbols` on the facade, so the
        `from pyramids.lazy_support import ...` raises `ImportError`. The driver stays unavailable
        (as before the fix) rather than taking down `import pyramids_lazy`.
    """
    import pyramids.lazy_support as lazy_support

    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()
    monkeypatch.setattr(gdal_register, "bundled_plugin_dir", lambda: plugin_dir)
    monkeypatch.delattr(lazy_support, "promote_gdal_symbols", raising=False)
    calls = _recorded_gdal(monkeypatch)

    gdal_register.promote_and_register()

    assert calls["all_register"] == 0


def test_a_promotion_that_does_not_fire_skips_registration(
    monkeypatch, _patched_lazy_support, tmp_path: Path
):
    """Off Linux / host-managed GDAL, `promote_gdal_symbols()` returns False and nothing re-registers."""
    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()
    monkeypatch.setattr(gdal_register, "bundled_plugin_dir", lambda: plugin_dir)
    _patched_lazy_support(lambda: False)
    calls = _recorded_gdal(monkeypatch)

    gdal_register.promote_and_register()

    assert calls["all_register"] == 0


def test_a_successful_promotion_re_adds_the_plugin_dir_and_registers(
    monkeypatch, _patched_lazy_support, tmp_path: Path
):
    """The success path: the plugin directory leads `GDAL_DRIVER_PATH` and `AllRegister` runs."""
    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()
    _patched_lazy_support(lambda: True)
    monkeypatch.setattr(gdal_register, "bundled_plugin_dir", lambda: plugin_dir)
    monkeypatch.delenv("GDAL_DRIVER_PATH", raising=False)
    calls = _recorded_gdal(monkeypatch)

    gdal_register.promote_and_register()

    assert calls["all_register"] == 1
    assert calls["set"] == str(plugin_dir)


def test_the_plugin_dir_is_not_exported_to_child_processes(
    monkeypatch, _patched_lazy_support, tmp_path: Path
):
    """`os.environ` is left alone, because a child process inherits it before it has promoted libgdal.

    Test scenario:
        Core treats an inherited `GDAL_DRIVER_PATH` as its own, so a child that inherits the plugin
        directory loads the plugin during `import pyramids`, fails, and cannot import pyramids. That
        breaks a process-based dask cluster on Linux. Both an unset and a set variable must survive.
    """
    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()
    _patched_lazy_support(lambda: True)
    monkeypatch.setattr(gdal_register, "bundled_plugin_dir", lambda: plugin_dir)
    _recorded_gdal(monkeypatch)

    monkeypatch.delenv("GDAL_DRIVER_PATH", raising=False)
    gdal_register.promote_and_register()
    assert "GDAL_DRIVER_PATH" not in os.environ

    monkeypatch.setenv("GDAL_DRIVER_PATH", "user_plugins")
    gdal_register.promote_and_register()
    assert os.environ["GDAL_DRIVER_PATH"] == "user_plugins"


@pytest.mark.parametrize("previous", ["", "other_plugins"], ids=["unset", "set"])
def test_a_plugin_that_will_not_load_costs_only_its_driver(
    monkeypatch, caplog, _patched_lazy_support, tmp_path: Path, previous: str
):
    """A failing `AllRegister` is logged and undone, so `import pyramids_lazy` still succeeds."""
    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()
    _patched_lazy_support(lambda: True)
    monkeypatch.setattr(gdal_register, "bundled_plugin_dir", lambda: plugin_dir)
    monkeypatch.delenv("GDAL_DRIVER_PATH", raising=False)
    calls = _recorded_gdal(monkeypatch, existing=previous)

    def _fail() -> None:
        raise RuntimeError("ogr_Parquet.so: undefined symbol: _ZTI8OGRLayer")

    monkeypatch.setattr(gdal, "AllRegister", _fail)

    gdal_register.promote_and_register()

    assert calls["set"] == (previous or None)
    assert "undefined symbol: _ZTI8OGRLayer" in caplog.text


def test_an_existing_driver_path_is_preserved_and_deduplicated(
    monkeypatch, _patched_lazy_support, tmp_path: Path
):
    """A pre-existing `GDAL_DRIVER_PATH` keeps its other entries; the plugin dir is not duplicated."""
    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()
    other = str(tmp_path / "other_plugins")
    existing = os.pathsep.join([str(plugin_dir), other])
    _patched_lazy_support(lambda: True)
    monkeypatch.setattr(gdal_register, "bundled_plugin_dir", lambda: plugin_dir)
    monkeypatch.delenv("GDAL_DRIVER_PATH", raising=False)
    calls = _recorded_gdal(monkeypatch, existing=existing)

    gdal_register.promote_and_register()

    assert str(calls["set"]).split(os.pathsep) == [str(plugin_dir), other]


def test_an_env_only_driver_path_is_read_when_the_config_option_is_empty(
    monkeypatch, _patched_lazy_support, tmp_path: Path
):
    """The `or os.environ` fallback: an inherited GDAL_DRIVER_PATH set only in the environment is kept.

    Test scenario:
        `gdal.GetConfigOption` can report an empty string even when the process inherited a
        `GDAL_DRIVER_PATH` in its environment, so the composition must fall back to `os.environ`
        and preserve that entry rather than dropping it.
    """
    plugin_dir = tmp_path / "gdalplugins"
    plugin_dir.mkdir()
    other = str(tmp_path / "other_plugins")
    _patched_lazy_support(lambda: True)
    monkeypatch.setattr(gdal_register, "bundled_plugin_dir", lambda: plugin_dir)
    monkeypatch.setenv("GDAL_DRIVER_PATH", other)
    # GetConfigOption returns "" (the default here), forcing the os.environ fallback arm.
    calls = _recorded_gdal(monkeypatch, existing="")

    gdal_register.promote_and_register()

    assert str(calls["set"]).split(os.pathsep) == [str(plugin_dir), other]


def test_a_source_install_without_a_plugin_dir_does_not_even_promote(
    monkeypatch, _patched_lazy_support, tmp_path: Path
):
    """No bundled `gdalplugins/` (sdist/source install) -> return before promoting or registering.

    Test scenario:
        The plugin-directory check comes first, so with nothing to make resolvable the function must
        not widen libgdal's symbol scope at all -- promoting where no plugin needs it is the pyproj/
        shapely `nan` hazard. Assert `promote_gdal_symbols` is never called and nothing registers.
    """
    promote_calls = {"n": 0}

    def _counting_promote() -> bool:
        promote_calls["n"] += 1
        return True

    _patched_lazy_support(_counting_promote)
    monkeypatch.setattr(
        gdal_register, "bundled_plugin_dir", lambda: tmp_path / "absent"
    )
    calls = _recorded_gdal(monkeypatch)

    gdal_register.promote_and_register()

    assert promote_calls["n"] == 0
    assert calls["all_register"] == 0

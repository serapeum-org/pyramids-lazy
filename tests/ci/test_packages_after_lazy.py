"""Tests for `verify.check_packages_after_lazy` and its CI wiring (serapeum-org/pyramids-lazy#150, #153, #154).

On Linux a package whose wheel bundles the same libraries as core ran on core's copies when it was
loaded after `pyramids_lazy`: `rasterio` ended with a corrupted heap, `fiona` aborted inside its own
import, and `h5py` ran on an HDF5 it was not built for. The fix is in
`pyramids_lazy._bootstrap.gdal_register`; `verify.py` assertion 8 is its regression oracle and runs one
program per package in a subprocess on the Linux wheel legs.

The failures need the native Linux wheel and the real packages, so they are reproduced in CI and not
here. These tests pin the decisions around them, with `sys.platform`, `find_spec` and `subprocess.run`
stubbed, and therefore run on every OS: when a program runs, how its end is judged, that the programs
reject a wrong result, and that the workflow installs and names the packages.

The script lives under `ci/parquet-plugin/` (a directory name with a hyphen, so not importable) and
is loaded from its path, like `test_parquet_windows_134.py` does.
"""

from __future__ import annotations

import importlib.util
import math
import os
import signal
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

pytestmark = pytest.mark.core

REPO = Path(__file__).resolve().parents[2]
CI_DIR = REPO / "ci" / "parquet-plugin"
WORKFLOW = REPO / ".github" / "workflows" / "bundle-pypi-wheels.yml"

PACKAGES = ("rasterio", "fiona", "h5py")


def _load(name: str) -> ModuleType:
    """Import one of the ci scripts from its path under a prefixed, non-shadowing key.

    Args:
        name: File name, e.g. `"verify.py"`.

    Returns:
        ModuleType: The loaded module.
    """
    path = CI_DIR / name
    key = f"_ci_parquet_plugin_{path.stem}"
    spec = importlib.util.spec_from_file_location(key, path)
    assert spec is not None and spec.loader is not None, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


verify = _load("verify.py")


def _on_linux(monkeypatch, *, installed: bool = True) -> None:
    """Pin the Linux branch and decide whether the packages look installed."""
    monkeypatch.setattr(verify.sys, "platform", "linux")
    monkeypatch.setattr(
        verify.importlib.util, "find_spec", lambda name: object() if installed else None
    )


def _child(monkeypatch, returncode: int, stdout: str = "", stderr: str = "") -> list:
    """Replace `subprocess.run` with a child that ends as given; return the commands it was sent."""
    commands: list = []

    def _run(cmd, **_kwargs):
        commands.append(cmd)
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(verify.subprocess, "run", _run)
    return commands


class TestCheckPackagesAfterLazy:
    """verify.py assertion 8: a named package must work when loaded after `pyramids_lazy`."""

    @pytest.mark.parametrize("platform", ["win32", "darwin"])
    def test_off_linux_is_not_applicable(self, monkeypatch, capsys, platform) -> None:
        """Nothing is promoted off Linux, so the check reports n/a and spawns nothing."""
        monkeypatch.setattr(verify.sys, "platform", platform)
        commands = _child(monkeypatch, 0)

        verify.check_packages_after_lazy(list(PACKAGES))

        assert commands == [], "no subprocess may be started off Linux"
        assert "n/a" in capsys.readouterr().out

    def test_an_unnamed_package_is_not_checked(self, monkeypatch, capsys) -> None:
        """Without a name nothing runs, although the packages are installed.

        Test scenario:
            `pypi-install-test.yml` runs this script against the published wheel. `h5py` is always
            installed there, so a check that ran by itself would fail on every release older than
            the fix.
        """
        _on_linux(monkeypatch)
        commands = _child(monkeypatch, 0)

        verify.check_packages_after_lazy([])

        assert commands == []
        assert "not requested" in capsys.readouterr().out

    @pytest.mark.parametrize("package", PACKAGES)
    def test_a_named_package_must_be_installed(self, monkeypatch, package) -> None:
        """A missing package is an error, so a CI leg cannot lose the check unnoticed."""
        _on_linux(monkeypatch, installed=False)
        commands = _child(monkeypatch, 0)

        with pytest.raises(SystemExit, match=f"{package} is not installed"):
            verify.check_packages_after_lazy([package])
        assert commands == []

    def test_each_named_package_runs_its_own_program(self, monkeypatch, capsys) -> None:
        """One subprocess per package, in a fresh interpreter, and its last words are reported."""
        _on_linux(monkeypatch)
        commands = _child(monkeypatch, 0, "HDF5 2.0.0\n")

        verify.check_packages_after_lazy(list(PACKAGES))

        programs = [verify._AFTER_LAZY_PROGRAMS[package][1] for package in PACKAGES]
        assert commands == [[sys.executable, "-c", program] for program in programs]
        out = capsys.readouterr().out
        assert out.count("OK (HDF5 2.0.0)") == len(PACKAGES)

    @pytest.mark.parametrize(
        ("returncode", "stderr", "expected"),
        [
            (-signal.SIGSEGV, "", "killed by SIGSEGV"),
            (-signal.SIGABRT, "  what():  std::bad_alloc", "std::bad_alloc"),
            (134, "free(): invalid pointer", "exit code 134, free(): invalid pointer"),
            (1, "h5py runs on HDF5 (2, 2, 0)", "exit code 1, h5py runs on HDF5"),
            (-250, "", "killed by signal 250"),
        ],
        ids=["segfault", "abort", "shell-style-134", "wrong-result", "unknown-signal"],
    )
    @pytest.mark.parametrize(
        ("package", "issue"), [("rasterio", 150), ("fiona", 153), ("h5py", 154)]
    )
    def test_any_other_end_than_zero_fails(
        self, monkeypatch, package, issue, returncode, stderr, expected
    ) -> None:
        """A crash and a wrong result both fail, and the message names the package and its issue.

        Test scenario:
            The corrupted heap of #150 was measured as a segmentation fault (139 in a shell) and as
            glibc's abort (134), so every non-zero end counts. `rasterio` had already printed the
            right results each time, so what the child printed must not rescue it.
        """
        _on_linux(monkeypatch)
        _child(monkeypatch, returncode, "GDAL 3.12.1, transformed a point\n", stderr)

        with pytest.raises(SystemExit) as exc:
            verify.check_packages_after_lazy([package])

        assert str(exc.value).startswith(package)
        assert f"#{issue}" in str(exc.value)
        assert expected in str(exc.value)


class TestThePrograms:
    """What the subprocesses run. The load order inside them is the whole point of the check."""

    @pytest.mark.parametrize("package", PACKAGES)
    def test_pyramids_lazy_is_imported_first(self, package) -> None:
        """A package loaded first is the known workaround and would pass on the unfixed package."""
        program = verify._AFTER_LAZY_PROGRAMS[package][1]

        compile(program, package, "exec")
        assert program.index("import pyramids_lazy") < program.index(package)

    @pytest.mark.parametrize(
        ("package", "use"),
        [
            ("rasterio", "rasterio.shutil.copy(opened, target"),
            ("fiona", "from fiona.transform import transform"),
        ],
    )
    def test_a_module_loaded_on_demand_is_used(self, package, use) -> None:
        """A check without such a module passed while `rasterio.shutil.copy` crashed."""
        assert use in verify._AFTER_LAZY_PROGRAMS[package][1]

    @pytest.mark.parametrize(
        ("point", "accepted"),
        [
            ((1113194.9079327357, 6446275.841017161), True),
            ((math.nan, math.nan), False),
            ((0.0, 0.0), False),
        ],
        ids=["last-digits-differ", "nan", "zero"],
    )
    def test_the_point_check(self, point, accepted) -> None:
        """A point from another machine passes; `nan`, the answer of a broken PROJ, does not."""
        names = {"math": math, "transform": lambda *_: ([point[0]], [point[1]])}

        if accepted:
            exec(verify._POINT_CHECK, names)
        else:
            with pytest.raises(SystemExit, match="10E 50N became"):
                exec(verify._POINT_CHECK, names)

    @pytest.mark.parametrize(
        ("running", "returncode"), [("(2, 0, 0)", 0), ("(2, 2, 0)", 1)]
    )
    def test_the_h5py_program_compares_the_versions(
        self, tmp_path: Path, running, returncode
    ) -> None:
        """`h5py` does not crash on the wrong HDF5, so the program has to notice it itself."""
        (tmp_path / "pyramids_lazy.py").write_text("", encoding="utf-8")
        (tmp_path / "h5py.py").write_text(
            "class version:\n"
            f"    hdf5_version_tuple = {running}\n"
            "    hdf5_built_version_tuple = (2, 0, 0)\n"
            "    hdf5_version = '2.0.0'\n",
            encoding="utf-8",
        )

        done = subprocess.run(
            [sys.executable, "-c", verify._AFTER_LAZY_PROGRAMS["h5py"][1]],
            env={**os.environ, "PYTHONPATH": str(tmp_path)},
            capture_output=True,
            text=True,
        )

        assert done.returncode == returncode, done.stderr
        assert ("was built for (2, 0, 0)" in done.stderr) is (returncode == 1)


class TestVerifyCliRunsTheCheck:
    """`main` runs assertion 8, before the in-process driver check, for the packages it is given."""

    @pytest.mark.parametrize(
        ("argv", "packages"),
        [([], []), (["--after-lazy", "rasterio", "h5py"], ["rasterio", "h5py"])],
        ids=["default", "named"],
    )
    def test_main_runs_the_check_before_the_driver_check(
        self, monkeypatch, tmp_path: Path, argv, packages
    ) -> None:
        """The subprocesses come before `check_driver`, which may export `GDAL_DRIVER_PATH`."""
        order: list = []
        plugins = tmp_path / "gdalplugins"
        plugins.mkdir()
        monkeypatch.setattr(verify, "_plugin_dir", lambda: plugins)
        monkeypatch.setattr(verify, "check_link", lambda p: "so")
        monkeypatch.setattr(verify, "check_core_only_load", lambda p: None)
        monkeypatch.setattr(verify, "check_packages_after_lazy", order.append)
        monkeypatch.setattr(verify, "check_driver", lambda p, e: order.append("driver"))
        monkeypatch.setattr(verify, "check_pyarrow_coexists", lambda: None)
        monkeypatch.setattr(verify, "check_pyarrow_local_files", lambda: None)

        assert verify.main(["verify.py", *argv]) == 0
        assert order == [packages, "driver"]

    def test_an_unknown_package_is_refused(self, capsys) -> None:
        """A misspelled name must not pass as a package that was checked."""
        with pytest.raises(SystemExit) as exc:
            verify.main(["verify.py", "--after-lazy", "rasterioo"])

        assert exc.value.code == 2
        assert "rasterioo" in capsys.readouterr().err


class TestWorkflowRunsTheCheck:
    """The Linux pip-wheel legs must install the packages and name them."""

    @pytest.mark.parametrize(
        ("leg", "next_leg", "install", "named"),
        [
            (
                "  verify-rocky9:",
                "  verify-rocky9-aarch64:",
                "rasterio fiona",
                "rasterio fiona h5py",
            ),
            (
                "  verify-rocky9-aarch64:",
                "  verify-macos:",
                "rasterio",
                "rasterio h5py",
            ),
        ],
        ids=["x86_64", "aarch64"],
    )
    def test_the_rocky9_legs_install_and_name_the_packages(
        self, leg, next_leg, install, named
    ) -> None:
        """Only named packages are checked; `fiona` has no aarch64 wheel, so only x86_64 names it."""
        body = WORKFLOW.read_text(encoding="utf-8").split(leg)[1].split(next_leg)[0]

        assert f"pip install {install} --only-binary=:all:\n" in body
        assert f"verify.py --via-entry-point --after-lazy {named}\n" in body

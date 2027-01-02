"""Tests for `verify.check_rasterio_after_lazy` and its CI wiring (serapeum-org/pyramids-lazy#150).

On Linux a process that loaded `rasterio` after `pyramids_lazy` ended with a corrupted heap at exit,
because the `rasterio` wheel bound its bundled GDAL stack to the copies `pyramids_lazy` had just
promoted. The fix is in `pyramids_lazy._bootstrap.gdal_register`; `verify.py` assertion 8 is its
regression oracle and runs the failing program in a subprocess on the Linux wheel legs.

The crash needs the native Linux wheel and the real `rasterio`, so it is reproduced in CI and not
here. These tests pin the decisions around it, with `sys.platform`, `find_spec` and `subprocess.run`
stubbed, and therefore run on every OS: when the check runs, what it accepts, what it rejects, and
that the workflow installs `rasterio` where the check is required.

The script lives under `ci/parquet-plugin/` (a directory name with a hyphen, so not importable) and
is loaded from its path, like `test_parquet_windows_134.py` does.
"""

from __future__ import annotations

import importlib.util
import signal
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

pytestmark = pytest.mark.core

REPO = Path(__file__).resolve().parents[2]
CI_DIR = REPO / "ci" / "parquet-plugin"
WORKFLOW = REPO / ".github" / "workflows" / "bundle-pypi-wheels.yml"

#: What the child prints for 10 E, 50 N: the northing as this repo measured it on Linux, which differs
#: from the issue's own value in the last two digits.
_POINT = "1113194.9079327357 6446275.841017161\n"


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


def _on_linux(monkeypatch, *, rasterio_installed: bool) -> None:
    """Pin the Linux branch and decide whether `rasterio` looks installed."""
    monkeypatch.setattr(verify.sys, "platform", "linux")
    monkeypatch.setattr(
        verify.importlib.util,
        "find_spec",
        lambda name: object() if rasterio_installed else None,
    )


def _child(monkeypatch, returncode: int, stdout: str = "", stderr: str = "") -> list:
    """Replace `subprocess.run` with a child that ends as given; return the commands it was sent."""
    commands: list = []

    def _run(cmd, **_kwargs):
        commands.append(cmd)
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(verify.subprocess, "run", _run)
    return commands


class TestCheckRasterioAfterLazy:
    """verify.py assertion 8: a process loading `rasterio` after `pyramids_lazy` must exit cleanly."""

    @pytest.mark.parametrize("platform", ["win32", "darwin"])
    def test_off_linux_is_not_applicable(self, monkeypatch, capsys, platform) -> None:
        """Nothing is promoted off Linux, so the check reports n/a and spawns nothing."""
        monkeypatch.setattr(verify.sys, "platform", platform)
        commands = _child(monkeypatch, 0, _POINT)

        verify.check_rasterio_after_lazy(require=True)

        assert commands == [], "no subprocess may be started off Linux"
        assert "n/a" in capsys.readouterr().out

    def test_a_missing_rasterio_is_skipped(self, monkeypatch, capsys) -> None:
        """Without `rasterio` there is nothing to load after `pyramids_lazy`, so it is skipped."""
        _on_linux(monkeypatch, rasterio_installed=False)
        commands = _child(monkeypatch, 0, _POINT)

        verify.check_rasterio_after_lazy()

        assert commands == []
        assert "skipped (rasterio not installed)" in capsys.readouterr().out

    def test_a_missing_rasterio_fails_when_required(self, monkeypatch) -> None:
        """`--require-rasterio` makes the skip an error, so a CI leg cannot lose the check unnoticed."""
        _on_linux(monkeypatch, rasterio_installed=False)
        _child(monkeypatch, 0, _POINT)

        with pytest.raises(SystemExit, match="--require-rasterio"):
            verify.check_rasterio_after_lazy(require=True)

    def test_a_clean_exit_with_the_right_point_passes(
        self, monkeypatch, capsys
    ) -> None:
        """Exit code 0 and the transformed point report OK; the child loads `pyramids_lazy` first.

        Test scenario:
            The import order inside the child is the whole point of the check: `rasterio` loaded
            first is the known workaround and would pass against the unfixed package too. The child
            must also call `rasterio.shutil.copy`, because `import rasterio` does not load that
            compiled module, and a check without it passed while the call crashed. The
            northing differs from the issue's literal in its last two digits and must still pass.
        """
        _on_linux(monkeypatch, rasterio_installed=True)
        commands = _child(monkeypatch, 0, "a warning on stdout\n" + _POINT)

        verify.check_rasterio_after_lazy()

        executable, flag, script = commands[0]
        assert (executable, flag) == (sys.executable, "-c")
        assert script.index("import pyramids_lazy") < script.index("import rasterio")
        assert "rasterio.shutil.copy(opened, target" in script
        assert "OK (exit 0" in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("returncode", "stderr", "expected"),
        [
            (-signal.SIGSEGV, "", "killed by SIGSEGV"),
            (
                -signal.SIGABRT,
                "corrupted size vs. prev_size while consolidating",
                "SIGABRT",
            ),
            (134, "free(): invalid pointer", "exit code 134, free(): invalid pointer"),
            (-250, "", "killed by signal 250"),
        ],
        ids=["segfault", "abort", "shell-style-134", "unknown-signal"],
    )
    def test_a_process_that_does_not_exit_cleanly_fails(
        self, monkeypatch, returncode, stderr, expected
    ) -> None:
        """Any non-zero end is the #150 regression, whichever way the corrupted heap surfaces.

        Test scenario:
            The same defect was measured as a segmentation fault (139 in a shell) and as glibc's
            abort (134), so the check rejects every non-zero exit instead of one code. The child
            had already printed the right point each time, so stdout must not rescue it.
        """
        _on_linux(monkeypatch, rasterio_installed=True)
        _child(monkeypatch, returncode, _POINT, stderr)

        with pytest.raises(SystemExit) as exc:
            verify.check_rasterio_after_lazy()

        assert "#150" in str(exc.value)
        assert expected in str(exc.value)

    @pytest.mark.parametrize(
        ("stdout", "expected"),
        [
            ("nan nan\n", "wrong point"),
            ("0.0 0.0\n", "wrong point"),
            ("imported\n", "printed no point"),
            ("", "printed no point"),
        ],
        ids=["nan", "zero", "no-numbers", "no-output"],
    )
    def test_a_clean_exit_without_the_right_point_fails(
        self, monkeypatch, stdout, expected
    ) -> None:
        """Exit code 0 is not enough: `rasterio` bound to the wrong PROJ can answer `nan`."""
        _on_linux(monkeypatch, rasterio_installed=True)
        _child(monkeypatch, 0, stdout)

        with pytest.raises(SystemExit, match=expected):
            verify.check_rasterio_after_lazy()


class TestVerifyCliRunsTheRasterioCheck:
    """`main` runs assertion 8, before the in-process driver check, and passes the flag through."""

    @pytest.mark.parametrize(
        ("argv", "required"),
        [(["verify.py"], False), (["verify.py", "--require-rasterio"], True)],
        ids=["default", "required"],
    )
    def test_main_runs_the_check_before_the_driver_check(
        self, monkeypatch, tmp_path: Path, argv, required
    ) -> None:
        """The subprocess check comes before `check_driver`, which may export `GDAL_DRIVER_PATH`."""
        order: list = []
        plugins = tmp_path / "gdalplugins"
        plugins.mkdir()
        monkeypatch.setattr(verify, "_plugin_dir", lambda: plugins)
        monkeypatch.setattr(verify, "check_link", lambda p: "so")
        monkeypatch.setattr(verify, "check_core_only_load", lambda p: None)
        monkeypatch.setattr(
            verify, "check_rasterio_after_lazy", lambda r: order.append(("rasterio", r))
        )
        monkeypatch.setattr(verify, "check_driver", lambda p, e: order.append("driver"))
        monkeypatch.setattr(verify, "check_pyarrow_coexists", lambda: None)
        monkeypatch.setattr(verify, "check_pyarrow_local_files", lambda: None)

        assert verify.main(argv) == 0
        assert order == [("rasterio", required), "driver"]


class TestWorkflowRunsTheRasterioCheck:
    """The Linux pip-wheel legs must install `rasterio` and require the check."""

    @pytest.mark.parametrize(
        ("leg", "next_leg"),
        [
            ("  verify-rocky9:", "  verify-rocky9-aarch64:"),
            ("  verify-rocky9-aarch64:", "  verify-macos:"),
        ],
        ids=["x86_64", "aarch64"],
    )
    def test_the_rocky9_legs_install_rasterio_and_require_the_check(
        self, leg, next_leg
    ) -> None:
        """Both architectures install the PyPI `rasterio` wheel and pass `--require-rasterio`.

        Test scenario:
            The check skips where `rasterio` is absent, which is every leg unless one installs it.
            Without `--require-rasterio` a leg that lost the install would keep passing while the
            oracle ran nowhere.
        """
        body = WORKFLOW.read_text(encoding="utf-8").split(leg)[1].split(next_leg)[0]

        assert "pip install rasterio --only-binary=:all:" in body
        assert "verify.py --via-entry-point --require-rasterio" in body

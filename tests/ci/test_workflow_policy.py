"""Guards on this repo's GitHub Actions workflow policy."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

# this repo registers a `core` marker (pyproject.toml); keep it
pytestmark = pytest.mark.core

_REPO_ROOT = Path(__file__).resolve().parents[2]
_TESTS_WORKFLOW = _REPO_ROOT / ".github" / "workflows" / "tests.yml"
_CODECOV_CONFIG = _REPO_ROOT / "codecov.yml"


class TestMacOSRunsOnMainButNotOnPullRequests:
    """tests.yml spends its macOS runners on `main`, not on every pull request.

    macOS is the scarcest hosted runner. Running the macOS leg on `pull_request` as well as
    `push` paid for it twice for no extra signal on most PRs, so the `os` list is resolved from
    the event: ubuntu + windows on a pull request, and those two plus macOS on a push to main.

    This has to be done by making the LIST event-dependent, because GitHub does not accept an
    `if:` on a matrix row -- the row either exists or it does not. That makes the expression
    itself the thing to guard: a plain `os: [...]` list cannot express the distinction, so
    reverting to one silently restores the macOS jobs on every pull request.
    """

    @staticmethod
    def _os_expressions() -> dict[str, object]:
        """Return `{job name: the raw `os` matrix value}` for every job that declares one.

        The return type is deliberately `object`, not `str`: a static YAML list parses as a
        `list`, and catching exactly that is what the assertions below exist for.
        """
        parsed = yaml.safe_load(_TESTS_WORKFLOW.read_text(encoding="utf-8"))
        matrices = {
            name: job.get("strategy", {}).get("matrix", {})
            for name, job in parsed["jobs"].items()
        }
        found = {
            name: matrix["os"]
            for name, matrix in matrices.items()
            if isinstance(matrix, dict) and "os" in matrix
        }
        assert found, (
            "no job in tests.yml declares `strategy.matrix.os`. If the matrices were "
            "restructured, point this guard at their replacement rather than deleting it."
        )
        return found

    @staticmethod
    def _arms(job: str, expression: object) -> tuple[list[str], list[str]]:
        """Split one `os` expression into its (pull-request, push-to-main) runner lists."""
        assert isinstance(expression, str), (
            f"tests.yml's `{job}` declares a static `os` list ({expression!r}), so macOS runs on "
            f"pull requests again. GitHub takes no `if:` on a matrix row, so the list itself "
            f"must be resolved from `github.event_name`."
        )
        arms = re.findall(r"'(\[[^']*\])'", expression)
        assert len(arms) == 2, (
            f"tests.yml's `{job}` `os` expression does not hold exactly two JSON array literals "
            f"(pull-request arm, then push arm); got {len(arms)}: {expression}"
        )
        pull_request_arm, push_arm = (yaml.safe_load(arm) for arm in arms)
        return pull_request_arm, push_arm

    def test_every_os_matrix_is_resolved_from_the_event(self):
        """Each `os` matrix is an expression keyed on `github.event_name`, not a static list."""
        for job, expression in self._os_expressions().items():
            assert isinstance(expression, str), (
                f"tests.yml's `{job}` declares a static `os` list ({expression!r}). A static "
                f"list cannot exclude macOS on pull requests -- GitHub takes no `if:` on a matrix "
                f"row -- so this restores the macOS jobs on every PR. Resolve it from "
                f"`github.event_name` instead."
            )
            assert "github.event_name == 'pull_request'" in expression, (
                f"tests.yml's `{job}` builds `os` from an expression that does not test "
                f"`github.event_name == 'pull_request'`, so it cannot be distinguishing pull "
                f"requests from pushes to main. Expression: {expression}"
            )

    def test_macos_is_absent_on_pull_requests_and_present_on_main(self):
        """The pull-request arm carries no macOS runner; the push-to-main arm carries it."""
        for job, expression in self._os_expressions().items():
            pull_request_arm, push_arm = self._arms(job, expression)
            assert not [runner for runner in pull_request_arm if "macos" in runner], (
                f"tests.yml's `{job}` still schedules macOS on pull requests "
                f"({pull_request_arm}). That is the cost this guard exists to hold down."
            )
            assert [runner for runner in push_arm if "macos" in runner], (
                f"tests.yml's `{job}` no longer schedules macOS on pushes to main ({push_arm}). "
                f"main must still cover the platform."
            )

    def test_only_macos_differs_between_the_two_arms(self):
        """The arms are identical once macOS is removed -- the event gates macOS, nothing else."""
        for job, expression in self._os_expressions().items():
            pull_request_arm, push_arm = self._arms(job, expression)
            without_macos = [runner for runner in push_arm if "macos" not in runner]
            assert pull_request_arm == without_macos, (
                f"tests.yml's `{job}` pull-request arm is not the push arm minus macOS: "
                f"{pull_request_arm} vs {without_macos}. Only macOS may be event-gated -- a PR "
                f"must still run every other platform."
            )


class TestCodecovToleratesCrossPlatformJitter:
    """codecov.yml must let `codecov/project` absorb the coverage lost by dropping macOS on PRs.

    `TestMacOSRunsOnMainButNotOnPullRequests` keeps macOS off pull-request runs, so a PR uploads
    coverage from fewer platforms than the `main` baseline it is scored against. Lines exercised
    only on macOS then read as uncovered on the PR, dropping the aggregate a fraction of a percent
    -- which fails Codecov's default `project` status (target = base, threshold = 0) on PRs that
    changed no source. A `project` threshold absorbs that cross-platform jitter while a real
    regression beyond it still fails. The two policies are coupled: remove the threshold while
    macOS stays off PRs and every PR's `codecov/project` goes red again.
    """

    @staticmethod
    def _project_threshold_percent() -> float:
        """Return `coverage.status.project.default.threshold` from codecov.yml, as a float percent."""
        assert _CODECOV_CONFIG.is_file(), (
            f"codecov.yml is missing ({_CODECOV_CONFIG}). With no config Codecov scores `project` "
            f"against the base at a 0 threshold, so dropping macOS on PRs fails the check on every "
            f"source-free PR. Add a `coverage.status.project.default.threshold` to absorb the jitter."
        )
        parsed = yaml.safe_load(_CODECOV_CONFIG.read_text(encoding="utf-8"))
        project = parsed.get("coverage", {}).get("status", {}).get("project", {})
        default = project.get("default", {}) if isinstance(project, dict) else {}
        threshold = default.get("threshold") if isinstance(default, dict) else None
        assert threshold is not None, (
            "codecov.yml declares no `coverage.status.project.default.threshold`. macOS is off "
            "pull-request runs (see TestMacOSRunsOnMainButNotOnPullRequests), so without a "
            "threshold `codecov/project` fails on every source-free PR."
        )
        return float(str(threshold).rstrip("%").strip())

    def test_project_status_has_a_threshold_that_absorbs_cross_platform_jitter(self):
        """A non-zero `project` threshold exists, so the macOS-off-PR coverage delta does not fail CI."""
        assert self._project_threshold_percent() > 0, (
            "codecov.yml's `project` threshold is 0, which cannot absorb the coverage lost by "
            "dropping macOS on PRs; `codecov/project` will fail on source-free pull requests."
        )


class TestCodecovWaitsForEveryUpload:
    """codecov.yml's `after_n_builds` must equal the coverage uploads a pull request produces.

    Codecov scores `project`/`patch` only once it has seen `after_n_builds` uploads. tests.yml
    uploads one coverage report per cell of the job that carries a `codecov/codecov-action` step
    (here, `main-package`). On a pull request that is the PR-arm `os` list x the Python list plus
    any `include` row on that arm -- macOS is excluded. If `after_n_builds` is below that count,
    Codecov scores early on a partial total and `codecov/project` flickers red; if above, the count
    is never reached on a PR and the check never posts at all. This guard derives the number from
    the matrix so it cannot silently drift when the matrix changes. `wait_for_ci` additionally
    keeps a push to main (which also runs macOS, so more uploads) from scoring on its first N.
    """

    @staticmethod
    def _coverage_jobs() -> dict[str, object]:
        """Return `{job: job dict}` for each tests.yml job that uploads coverage via codecov-action."""
        parsed = yaml.safe_load(_TESTS_WORKFLOW.read_text(encoding="utf-8"))
        jobs = {
            name: job
            for name, job in parsed["jobs"].items()
            if any(
                "codecov/codecov-action" in str(step.get("uses", ""))
                for step in job.get("steps", [])
            )
        }
        assert jobs, (
            "no tests.yml job uploads coverage via codecov/codecov-action, so the upload-count "
            "guard has nothing to bind to. If the upload moved, point this guard at it."
        )
        return jobs

    @staticmethod
    def _pull_request_cells(job: object) -> int:
        """Count the coverage uploads one job produces on a pull request (its PR-arm matrix cells)."""
        matrix = job.get("strategy", {}).get("matrix", {})
        os_expr = matrix["os"]
        arms = re.findall(r"'(\[[^']*\])'", os_expr) if isinstance(os_expr, str) else []
        assert arms, (
            f"a coverage job's `os` matrix is not an event-keyed expression ({os_expr!r}); the "
            f"pull-request arm cannot be read to count uploads."
        )
        pull_request_os = yaml.safe_load(arms[0])
        environments = matrix["environment"]
        cells = len(pull_request_os) * len(environments)
        for include_row in matrix.get("include", []):
            if include_row.get("os") in pull_request_os:
                cells += 1
        return cells

    def _expected_pull_request_uploads(self) -> int:
        """Sum the PR-arm coverage uploads across every coverage-uploading job."""
        return sum(
            self._pull_request_cells(job) for job in self._coverage_jobs().values()
        )

    @staticmethod
    def _notify() -> dict:
        """Return codecov.yml's `codecov.notify` block."""
        assert _CODECOV_CONFIG.is_file(), f"codecov.yml is missing ({_CODECOV_CONFIG})."
        parsed = yaml.safe_load(_CODECOV_CONFIG.read_text(encoding="utf-8"))
        return parsed.get("codecov", {}).get("notify", {})

    def test_after_n_builds_matches_the_pull_request_upload_count(self):
        """`after_n_builds` equals the uploads a PR produces, so Codecov never scores early or waits forever."""
        expected = self._expected_pull_request_uploads()
        after_n_builds = self._notify().get("after_n_builds")
        assert after_n_builds == expected, (
            f"codecov.yml after_n_builds={after_n_builds!r} but a pull request uploads {expected} "
            f"coverage reports (the coverage job's PR-arm matrix cells). A lower value scores "
            f"`project` early on a partial total (red flicker); a higher one is never reached on a "
            f"PR so the check never posts. Keep it in step with tests.yml's matrix."
        )

    def test_wait_for_ci_is_enabled(self):
        """`wait_for_ci` keeps a push (more uploads than a PR) from scoring on its first N uploads."""
        assert self._notify().get("wait_for_ci") is True, (
            "codecov.yml must set `codecov.notify.wait_for_ci: true` so a push to main -- which also "
            "runs macOS and so uploads more than a pull request -- waits for its whole run before "
            "Codecov scores coverage, rather than scoring on the first `after_n_builds` uploads."
        )

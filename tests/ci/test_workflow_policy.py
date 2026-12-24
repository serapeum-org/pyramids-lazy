"""Guards on this repo's GitHub Actions workflow policy."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

# this repo registers a `core` marker (pyproject.toml); keep it
pytestmark = pytest.mark.core

_TESTS_WORKFLOW = (
    Path(__file__).resolve().parents[2] / ".github" / "workflows" / "tests.yml"
)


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

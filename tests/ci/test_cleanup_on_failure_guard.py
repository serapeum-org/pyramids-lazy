"""Guard the tag check in `github-release.yml`'s `cleanup-on-failure` job (issue #66).

The job deletes the throwaway `release/auto-*` branch when a release fails or is cancelled, but must
NOT delete a branch whose tip is tagged: the tag and its GitHub Release are kept on failure, and the
branch holds the only copy of that commit, so deleting it strands the tag and makes the next dispatch
recompute the same version and collide. The guard that enforces this ran the tag lookup as the
*condition* of an `if`::

    if gh api "repos/$REPOSITORY/git/matching-refs/tags" --jq '.[].object.sha' | grep -qx "$TIP"; then

Under `set -euo pipefail` that is fail-UNSAFE: a transient `gh` error (or a SIGPIPE from `grep -qx`
closing the pipe early) makes the pipeline non-zero, the `if` false, and execution falls through to the
delete -- deleting the very branch the guard exists to protect. The fix captures the tag list first and
keeps the branch when the lookup fails, lists the `repos/<repo>/tags` endpoint (whose `.commit.sha`
dereferences annotated tags, unlike the refs API's `.object.sha`) with `--paginate`, and matches with a
here-string so there is no pipe to carry a pipefail/SIGPIPE false-miss. The same capture-then-test shape
is applied to the open-PR check so a `gh pr list` error keeps the branch instead of aborting the job.

The tests drive the step's own `run:` script through a real `bash`, substituting `gh` with a fake on
`PATH` that the test steers via environment variables -- the only faithful way to prove a control-flow
change in shell, since a reimplementation would only prove it agrees with itself. The latent mechanisms
that cannot be provoked at the current tag count (pagination, annotated tags, the SIGPIPE false-miss)
are pinned as assertions on the resulting script text instead.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from tests.ci._bash import BASH, requires_bash

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "github-release.yml"

_BASH = BASH

#: A plausible branch tip, and a branch name that satisfies the step's `release/auto-*` name guard.
_TIP = "deadbeef0000000000000000000000000000beef"
_BRANCH = "release/auto-1-1"

#: The fake `gh`'s dispatch is steered entirely by these, so a test states its scenario as data.
_FAIL = "FAIL"


@pytest.fixture(autouse=True)
def _bash_must_be_present(request):
    """Fail a `bash`-marked test when no usable `bash` exists, rather than skipping it.

    The repo's convention is that a test needing something absent is deselected on the command line,
    never folded into a silent skip count -- a skip here would leave the guard this module exists for
    invisible while the suite stayed green.

    Args:
        request: The pytest request, used to read the test's own markers.
    """
    if request.node.get_closest_marker("bash") and _BASH is None:
        pytest.fail(
            "no usable bash found: these tests drive the workflow's own shell, so skipping them "
            "would leave only the YAML parsing covered. Install bash (Git for Windows provides it) "
            "or deselect deliberately with -m 'not bash'."
        )


def _cleanup_script() -> str:
    """Return the `run:` shell of `cleanup-on-failure`'s branch-deletion step.

    Reads it off the live workflow so a rename or a rewrite of the step cannot leave this guard
    quietly testing nothing.

    Returns:
        str: The step's `run:` script.

    Raises:
        AssertionError: If the job or its step cannot be found.
    """
    import yaml

    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["cleanup-on-failure"]["steps"]
    for step in steps:
        if "run" in step and "release branch" in step.get("name", ""):
            return step["run"]
    raise AssertionError(
        "cleanup-on-failure has no branch-deletion step with a run: script"
    )


def _cleanup_code() -> str:
    """Return the cleanup step's shell with comment-only lines dropped.

    The static idiom assertions below are about the EXECUTABLE shell, not the prose explaining it --
    and the fix's comments necessarily quote the old `git/matching-refs/tags | grep` form they replace.
    Scanning the whole script would let a comment satisfy (or break) an assertion that is meant to be
    about the code. Only full-line `#` comments are stripped; no line in this step carries a trailing
    inline `#`.

    Returns:
        str: The step's shell with comment-only lines removed.
    """
    return "\n".join(
        line
        for line in _cleanup_script().splitlines()
        if not line.lstrip().startswith("#")
    )


def _write_fake_gh(bin_dir: Path) -> None:
    """Plant a fake `gh` in `bin_dir` that stands in for every call the step makes.

    The step makes four kinds of `gh` call -- `pr list`, the tip-resolving `api .../git/ref/heads/...`,
    the tag listing (`.../matching-refs/tags` before the fix, `.../tags` after), and `api -X DELETE` --
    and the fake dispatches on the argument shape. Each branch is steered by an environment variable
    (`FAKE_PR_LIST`, `FAKE_TIP`, `FAKE_TAGS`); the string `FAIL` makes that call error the way a
    transient `gh` failure would. A `DELETE` call is recorded by appending to `$FAKE_DELETE_LOG`, which
    is how a test tells "kept the branch" from "deleted it".

    Args:
        bin_dir: Directory to plant the `gh` script in; the caller prepends it to `PATH`.
    """
    bin_dir.mkdir(parents=True, exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(
        """#!/bin/sh
# A DELETE is the action under test; record it and succeed.
for arg in "$@"; do
  if [ "$arg" = "DELETE" ]; then
    echo "$*" >> "$FAKE_DELETE_LOG"
    exit 0
  fi
done
case "$*" in
  *tags*)
    if [ "$FAKE_TAGS" = "FAIL" ]; then
      echo "gh: could not list tags (simulated transient error)" >&2
      exit 1
    fi
    [ -n "$FAKE_TAGS" ] && printf '%s\\n' "$FAKE_TAGS"
    exit 0 ;;
  *ref/heads*)
    if [ "$FAKE_TIP" = "FAIL" ]; then exit 1; fi
    printf '%s\\n' "$FAKE_TIP"
    exit 0 ;;
esac
case "$1" in
  pr)
    if [ "$FAKE_PR_LIST" = "FAIL" ]; then
      echo "gh: could not list PRs (simulated transient error)" >&2
      exit 1
    fi
    printf '%s\\n' "$FAKE_PR_LIST"
    exit 0 ;;
esac
echo "unexpected gh call: $*" >&2
exit 99
""",
        encoding="utf-8",
    )
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _run_cleanup(
    tmp_path: Path,
    *,
    pr_list: str = "0",
    tip: str = _TIP,
    tags: str = "",
) -> tuple[subprocess.CompletedProcess[str], bool]:
    """Run the real cleanup step with a fake `gh` and report whether it deleted the branch.

    Args:
        tmp_path: Working directory; holds the fake `gh` and the delete log.
        pr_list: What `gh pr list ... --jq length` prints (a count), or `FAIL` to error.
        tip: What the tip-resolving `gh api` prints, or `FAIL` to error (the already-gone path).
        tags: Newline-free single value, or several joined by a newline, the tag listing prints;
            `""` is "no tags", `FAIL` errors the lookup.

    Returns:
        tuple: The finished process, and whether an `api -X DELETE` was issued.

    Raises:
        AssertionError: If no `bash` was found; every caller sits in a `@requires_bash` class, so
            this firing means that guard was dropped rather than that the machine is unusual.
    """
    assert _BASH is not None
    bin_dir = tmp_path / "bin"
    _write_fake_gh(bin_dir)
    delete_log = tmp_path / "deletes.log"

    env = {
        **os.environ,
        "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
        "LC_ALL": "C",
        "REPOSITORY": "serapeum-org/pyramids-lazy",
        "BRANCH": _BRANCH,
        "GH_TOKEN": "x",
        "FAKE_PR_LIST": pr_list,
        "FAKE_TIP": tip,
        "FAKE_TAGS": tags,
        "FAKE_DELETE_LOG": delete_log.as_posix(),
    }
    result = subprocess.run(
        [_BASH, "-c", _cleanup_script()],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        env=env,
    )
    deleted = delete_log.exists() and bool(
        delete_log.read_text(encoding="utf-8").strip()
    )
    return result, deleted


@requires_bash
class TestTheTagGuardIsFailSafe:
    """The branch must survive every way the tag lookup can fail -- that is issue #66."""

    def test_a_failed_tag_lookup_keeps_the_branch(self, tmp_path):
        """The active bug: an errored tag lookup must keep the branch, not fall through to delete.

        Args:
            tmp_path: Working directory for the step, from pytest.

        Test scenario:
            No open PR, a resolvable tip, and the tag listing erroring the way a transient `gh`
            failure would. The old `if gh ... | grep` ran the lookup as the `if` condition, so a
            non-zero pipeline read as "not tagged" and the branch -- which may be tagged -- was
            deleted. The step must instead keep the branch and exit 0.
        """
        result, deleted = _run_cleanup(tmp_path, pr_list="0", tip=_TIP, tags=_FAIL)

        assert not deleted, (
            "a failed tag lookup must keep the branch; deleting it strands a possibly-tagged commit"
        )
        assert result.returncode == 0, (
            f"the step should exit 0 when it keeps the branch: {result.stderr}"
        )

    def test_a_tagged_tip_keeps_the_branch(self, tmp_path):
        """The positive keep path: when the tip is in the tag list, the branch is retained.

        Args:
            tmp_path: Working directory for the step, from pytest.

        Test scenario:
            The tag listing contains the tip among several shas, so the match must find it and the
            step must keep the branch. A second, unrelated sha is present so a pass proves the match
            is value-based, not "any output means tagged".
        """
        other = "abc1230000000000000000000000000000001234"
        result, deleted = _run_cleanup(
            tmp_path, pr_list="0", tip=_TIP, tags=f"{other}\n{_TIP}"
        )

        assert not deleted, (
            "a tagged tip must keep the branch so the tag stays reachable"
        )
        assert result.returncode == 0, result.stderr

    def test_an_untagged_tip_is_deleted(self, tmp_path):
        """The guard must not over-correct: a genuinely orphaned, untagged branch is still deleted.

        Args:
            tmp_path: Working directory for the step, from pytest.

        Test scenario:
            A resolvable tip that appears in no tag, with no open PR -- exactly the branch the job
            exists to clean up. The fix must keep deleting it, or a failed release leaks its branch.
        """
        other = "abc1230000000000000000000000000000001234"
        result, deleted = _run_cleanup(tmp_path, pr_list="0", tip=_TIP, tags=other)

        assert deleted, "an untagged orphan branch must still be deleted"
        assert result.returncode == 0, result.stderr

    def test_a_failed_pr_lookup_keeps_the_branch_without_failing_the_job(
        self, tmp_path
    ):
        """DoD item 3: a `gh pr list` error must keep the branch and exit 0, not abort the step.

        Args:
            tmp_path: Working directory for the step, from pytest.

        Test scenario:
            The open-PR check errors. Unguarded under `set -e` the bare assignment aborted the step
            non-zero (branch kept only incidentally, job red). The `if !`-guarded form must keep the
            branch deliberately and exit 0, mirroring the release job's own copy of this check.
        """
        result, deleted = _run_cleanup(tmp_path, pr_list=_FAIL, tip=_TIP, tags="")

        assert not deleted, "a failed PR lookup must not reach the delete"
        assert result.returncode == 0, (
            f"a failed PR lookup must keep the branch and exit 0, not abort the job: {result.stderr}"
        )


class TestTheScriptUsesTheFailSafeIdioms:
    """The latent mechanisms (#2-#4) cannot be provoked at the current tag count, so pin the text."""

    def test_the_tag_listing_uses_the_dereferencing_endpoint_with_pagination(self):
        """Mechanisms #3/#4: list `repos/<repo>/tags` (`.commit.sha`) with `--paginate`.

        Test scenario:
            The refs API's `.object.sha` is the tag-OBJECT sha for an annotated tag, never the
            commit, so it would never equal the tip and the guard would delete every annotated-tagged
            branch. `repos/<repo>/tags` exposes `.commit.sha`, which dereferences it. `--paginate`
            covers a tag list past one page, where a newly cut tag can otherwise be off-page.
        """
        script = _cleanup_code()

        assert "git/matching-refs/tags" not in script, (
            "the refs endpoint's .object.sha does not dereference annotated tags; use repos/<repo>/tags"
        )
        assert "/tags" in script and ".commit.sha" in script, (
            "list repos/<repo>/tags and read .commit.sha so annotated tags dereference to the commit"
        )
        assert "--paginate" in script, (
            "the tag listing must paginate, or a tag past page one is missed"
        )

    def test_the_tag_match_uses_a_here_string_not_a_pipe(self):
        """Mechanism #2: match against a captured value, so there is no pipe to carry a false-miss.

        Test scenario:
            `gh api ... | grep -qx` lets `grep` SIGPIPE the still-running `gh` on its first match;
            under `set -o pipefail` that makes the pipeline non-zero and a real match reads as a miss.
            A here-string (`grep -qx "$TIP" <<<`) removes the pipe entirely.
        """
        code = _cleanup_code()

        assert "<<<" in code, (
            "match the tag list with a here-string, not a pipe into grep"
        )
        # Scoped to the tag lookup: the delete-error classifier's `"$ERR" | grep` is a correct,
        # unrelated pipe over a captured string and must stay allowed.
        piped_gh = [
            line for line in code.splitlines() if "gh api" in line and "| grep" in line
        ]
        assert not piped_gh, (
            f"a gh api lookup must not be piped straight into grep as an if-condition: {piped_gh}"
        )

    def test_the_tag_lookup_is_captured_before_it_is_tested(self):
        """Mechanism #1, as text: the lookup is an `if ! VAR=$(...)` capture, not an `if <pipeline>`.

        Test scenario:
            The capture-then-test shape is what lets a failed lookup take an explicit keep-the-branch
            exit instead of falling through to the delete. Pinning it keeps a future edit from
            reintroducing the `if gh ... ; then` condition form.
        """
        script = _cleanup_code()

        assert "if ! TAG_SHAS=" in script or "if ! TAGS=" in script, (
            "capture the tag list into a variable and test the capture, so a failed lookup keeps the branch"
        )

    def test_the_open_pr_check_is_guarded_like_the_release_job(self):
        """DoD item 3, as text: the `gh pr list` is `if !`-guarded, matching the release job.

        Test scenario:
            A bare `OPEN_PRS="$(gh pr list ...)"` aborts the whole step under `set -e` on a transient
            error; the `if !` form turns that into a deliberate keep-the-branch exit with a warning.
        """
        script = _cleanup_code()

        assert "if ! OPEN_PRS=" in script, (
            "guard the open-PR check with `if !` so a gh error keeps the branch instead of aborting"
        )

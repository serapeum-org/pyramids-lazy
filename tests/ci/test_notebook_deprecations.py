"""The example notebooks must not call a pyramids-core API core has deprecated.

`tests.yml` executes `docs/examples` through `pytest --nbval --nbval-lax` on every matrix leg,
but nbval runs each cell in a Jupyter kernel subprocess, so a `DeprecationWarning` raised in
there never reaches pytest's warning summary. A `-W always::DeprecationWarning` run over the
suite therefore cannot see a deprecated call that lives only in a notebook -- which is exactly
how `ds.io.map_blocks` survived the sweep in this branch's earlier commit.

A deprecated call in a notebook is not cosmetic: core removes `ds.io.map_blocks` in 0.90.0 and
this repo's `pyramids-core` floor has no upper bound, so the notebooks step would go red on an
ordinary core release. These assertions fail at the point the alias is reintroduced instead.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

#: Repo root, from `tests/ci/` -> `tests/` -> root.
REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "docs" / "examples"

#: Deprecated pyramids-core spellings, mapped to the current one. Each key is a call core still
#: accepts but warns on, so a notebook using it executes green today and breaks on the removal
#: release named in core's warning.
DEPRECATED_CALLS = {
    ".io.map_blocks": ".analysis.map_blocks (core removes the `io` alias in 0.90.0)",
    # Both spellings warn: `dc.series.reduce_time` forwards to the deprecated
    # `DatasetCollection.reduce_time`, so the substring below is meant to catch it too.
    ".reduce_time(": ".resample( or .series.resample( (both reduce_time spellings warn)",
}


def _notebooks() -> list[Path]:
    """Every example notebook the `notebooks` CI task executes."""
    return sorted(EXAMPLES.rglob("*.ipynb"))


def _code_lines(notebook: Path) -> list[tuple[int, str]]:
    """Every source line of every code cell, as `(cell_index, line)`."""
    cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
    return [
        (index, line)
        for index, cell in enumerate(cells)
        if cell.get("cell_type") == "code"
        for line in cell.get("source", [])
    ]


class TestTheExampleNotebooksAreFree:
    """No example notebook may call a deprecated pyramids-core API."""

    def test_the_notebook_directory_is_where_ci_looks(self):
        """Guard the guard: if `docs/examples` moves, these assertions must not silently pass."""
        assert EXAMPLES.is_dir(), (
            f"docs/examples not found at {EXAMPLES}; update this guard"
        )
        assert _notebooks(), (
            f"no notebooks under {EXAMPLES}; the checks below would be vacuous"
        )

    @pytest.mark.parametrize(
        "spelling",
        [
            "out = coll.reduce_time(times, freq='1D')",
            "out = coll.series.reduce_time(times, freq='1D')",
            "out = dc.series.reduce_time(t)",
        ],
        ids=["flat", "series-facade", "series-facade-short"],
    )
    def test_the_reduce_time_pattern_catches_the_facade_spelling_too(self, spelling):
        """Both `reduce_time` spellings warn upstream, so the registered pattern catches both.

        `_ColSeries.reduce_time` forwards to the deprecated `DatasetCollection.reduce_time`, so
        `dc.series.reduce_time(...)` is just as deprecated as the flat call. This reads the live
        `DEPRECATED_CALLS` key rather than a copy of it, so anchoring that pattern on a receiver
        (`coll.reduce_time(`) fails here instead of silently passing the facade form through.
        """
        patterns = [key for key in DEPRECATED_CALLS if "reduce_time" in key]
        assert patterns, "DEPRECATED_CALLS no longer registers a reduce_time pattern"
        assert any(pattern in spelling for pattern in patterns), (
            f"none of the registered reduce_time patterns {patterns} match {spelling!r}; "
            "anchoring on the flat receiver lets the equally-deprecated series facade through"
        )

    @pytest.mark.parametrize("deprecated", list(DEPRECATED_CALLS))
    def test_no_notebook_uses_the_deprecated_spelling(self, deprecated):
        """Each deprecated spelling is absent from every executed notebook's code cells."""
        offenders = [
            f"{notebook.relative_to(REPO_ROOT).as_posix()} (cell {index}): {line.strip()}"
            for notebook in _notebooks()
            for index, line in _code_lines(notebook)
            if deprecated in line
        ]
        assert not offenders, (
            f"`{deprecated}` is deprecated by pyramids-core; use "
            f"{DEPRECATED_CALLS[deprecated]}. Found in:\n  " + "\n  ".join(offenders)
        )

"""Guard the ``pyramids-core`` dependency floor against a silent downgrade.

The floor is load-bearing for serapeum-org/pyramids-lazy#53: the bare-wheel segfault in concurrent
NetCDF MDArray chunk reads was a *non-threadsafe* HDF5 vendored in old pyramids-core wheels
(``Threadsafety: OFF`` in 0.81.0). pyramids-core rebuilt HDF5 threadsafe (``Threadsafety: ON`` from
0.83.0 onward; verified in the 0.87.0 wheel binary) under serapeum-org/pyramids-core#1620. Flooring at
``>=0.87.0`` makes the threadsafe core a *guaranteed* install, not a resolver accident -- a resolver
left free to pick 0.81.0 would reintroduce the crash. This test fails if anyone lowers the floor
below the threadsafe-HDF5 release, so the regression cannot slip back in through ``pyproject.toml``
alone.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

#: First pyramids-core release whose vendored HDF5 is built threadsafe (closes #53).
MIN_THREADSAFE_CORE = (0, 87, 0)

_PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _core_floor(requirement: str) -> tuple[int, int, int]:
    """Parse the ``>=X.Y.Z`` lower bound out of a ``pyramids-core`` requirement string.

    Args:
        requirement: A dependency spec such as ``"pyramids-core>=0.87.0"`` or
            ``"pyramids-core[viz]>=0.87.0"``.

    Returns:
        The lower-bound version as a ``(major, minor, patch)`` tuple.
    """
    lower = requirement.split(">=", 1)[1].split(",", 1)[0].strip()
    major, minor, patch = (int(part) for part in lower.split(".")[:3])
    return major, minor, patch


def _requirements() -> list[str]:
    """Return every ``pyramids-core`` requirement declared in ``pyproject.toml``.

    Collects both the core ``[project].dependencies`` entry and any ``pyramids-core`` requirement in
    an optional-dependency group (e.g. the ``viz`` extra).

    Returns:
        The matching requirement strings, in declaration order.
    """
    data = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
    project = data["project"]
    found = [
        r
        for r in project["dependencies"]
        if r.replace("_", "-").startswith("pyramids-core")
    ]
    for group in project.get("optional-dependencies", {}).values():
        found += [r for r in group if r.replace("_", "-").startswith("pyramids-core")]
    return found


class TestCoreFloor:
    """The ``pyramids-core`` floor must stay at or above the threadsafe-HDF5 release (#53)."""

    def test_at_least_one_core_requirement_is_declared(self) -> None:
        """``pyproject.toml`` must actually pin ``pyramids-core`` somewhere (guards the parser)."""
        reqs = _requirements()
        assert reqs, "no pyramids-core requirement found in pyproject.toml [project]"

    def test_every_core_floor_is_threadsafe(self) -> None:
        """Every declared ``pyramids-core`` floor is >= 0.87.0, the first threadsafe-HDF5 core.

        Test scenario:
            Reverting the #53 bump (e.g. back to ``>=0.83.0`` or the pre-fix ``>=0.81.0``) lowers a
            floor below ``MIN_THREADSAFE_CORE`` and fails here, so the non-threadsafe core can never
            be the minimum again.
        """
        for req in _requirements():
            floor = _core_floor(req)
            assert floor >= MIN_THREADSAFE_CORE, (
                f"pyramids-core floor {floor} in {req!r} is below the threadsafe-HDF5 release "
                f"{MIN_THREADSAFE_CORE} (serapeum-org/pyramids-lazy#53)"
            )

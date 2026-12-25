"""Guard the ``pyramids-core`` dependency floor against a silent downgrade below the safe line.

The floor is load-bearing for serapeum-org/pyramids-lazy#53: the bare-wheel segfault in concurrent
NetCDF MDArray chunk reads came from a *non-threadsafe* HDF5 vendored in an old pyramids-core wheel
(``Threadsafety: OFF`` in 0.81.0). pyramids-core rebuilt HDF5 threadsafe upstream
(serapeum-org/pyramids-core#1620); by 0.83.0 the vendored HDF5 is ``Threadsafety: ON`` (verified here
in the 0.83.0 and 0.87.0 wheel binaries).

0.83.0 is independently this backend's minimum for the engine-accessor API, so the supported floor was
*already* threadsafe -- #53 cannot recur on any core this backend accepts. This guard pins that safety
line: every declared floor must stay ``>= 0.83.0``, so a future edit cannot drop ``pyproject.toml``
back to a non-threadsafe (and API-incompatible) core like 0.81.0. The *declared* floor is currently
``>=0.91.0`` (the Windows %PATH% fix #134 needs landed in core 0.90.0 / #1842; 0.91.0 is
the floor because the lazy-cube boundary suite now expects the eager cube to accept ``clip``), which comfortably
satisfies the line -- but
the invariant the guard enforces is the threadsafe + API minimum, not the latest version number.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

#: Lowest pyramids-core this backend accepts: the engine-accessor API floor, whose vendored HDF5 is
#: also built threadsafe (``Threadsafety: ON``). Dropping below it reintroduces serapeum-org/
#: pyramids-lazy#53 (0.81.0 shipped a non-threadsafe HDF5). This is the safety line, not the pinned
#: latest floor (``>=0.91.0`` today).
MIN_SAFE_CORE = (0, 83, 0)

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
    """The ``pyramids-core`` floor must stay at or above the threadsafe + API safe line (#53)."""

    def test_at_least_one_core_requirement_is_declared(self) -> None:
        """``pyproject.toml`` must actually pin ``pyramids-core`` somewhere (guards the parser)."""
        reqs = _requirements()
        assert reqs, "no pyramids-core requirement found in pyproject.toml [project]"

    def test_every_core_floor_is_threadsafe(self) -> None:
        """Every declared ``pyramids-core`` floor is >= 0.83.0, the threadsafe + API safe line.

        Test scenario:
            A revert to the pre-fix ``>=0.81.0`` (non-threadsafe HDF5, and below the engine-accessor
            API floor) drops below ``MIN_SAFE_CORE`` and fails here, so #53's non-threadsafe core can
            never become the minimum again. A floor anywhere from 0.83.0 up -- including today's
            pinned ``>=0.91.0`` -- passes, because every such core is threadsafe.
        """
        for req in _requirements():
            floor = _core_floor(req)
            assert floor >= MIN_SAFE_CORE, (
                f"pyramids-core floor {floor} in {req!r} is below the threadsafe + API safe line "
                f"{MIN_SAFE_CORE} (serapeum-org/pyramids-lazy#53)"
            )

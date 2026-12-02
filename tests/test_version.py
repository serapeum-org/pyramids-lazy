"""The package ``__version__`` tracks the installed distribution metadata, never a literal.

Regression guard for #62: ``__version__`` was a hardcoded ``"0.1.0"`` that ``commitizen``
(``version_provider = "pep621"``, which bumps only ``[project].version``) never touched, so it drifted
from the release tag on every bump. Deriving it from ``importlib.metadata`` makes drift impossible.
"""

from __future__ import annotations

from importlib.metadata import version

import pyramids_lazy


def test_version_matches_installed_distribution_metadata():
    """``pyramids_lazy.__version__`` equals ``importlib.metadata.version("pyramids-lazy")``."""
    assert pyramids_lazy.__version__ == version("pyramids-lazy")


def test_version_is_not_the_stale_literal():
    """The old hardcoded ``0.1.0`` must not resurface once the installed release has moved past it."""
    assert pyramids_lazy.__version__ != "0.1.0" or version("pyramids-lazy") == "0.1.0"

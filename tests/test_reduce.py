"""Unit tests for the time-axis reduction builders in ``pyramids_lazy.collection.reduce``."""

import dask
import pytest

from pyramids_lazy.backend import backend
from pyramids_lazy.collection.reduce import compute, resolve_dask_op


class TestResolveDaskOp:
    """The op-name guard in the dask reduction resolver."""

    def test_rejects_unknown_op(self):
        """``resolve_dask_op`` raises ``ValueError`` for an op outside the supported set.

        Test scenario:
            A reduction name the resolver does not know is rejected before any dask work, naming
            the supported set.
        """
        with pytest.raises(ValueError, match="Unsupported reduction"):
            resolve_dask_op("bogus", skipna=True)


class _RecordingClient:
    """A minimal ``distributed.Client`` stand-in for the ``client=`` branch.

    Records the arguments the branch passes and evaluates the delayeds eagerly, so a test can
    assert both that ``client.compute``/``client.gather`` were driven in the documented order and
    that the gathered result is correct -- without a real ``distributed`` cluster.
    """

    def __init__(self):
        self.compute_arg = None
        self.gather_arg = None

    def compute(self, arrays):
        """Stand in for ``Client.compute``: capture the list and return it as the "futures"."""
        self.compute_arg = arrays
        return ("futures", arrays)

    def gather(self, futures):
        """Stand in for ``Client.gather``: capture the futures and materialise them.

        Returns a ``list`` on purpose: a real ``distributed.Client.gather`` returns a collection of
        the same type as its input (a list here), so the stub mirrors that, letting a test assert
        ``compute`` normalises the client path's result to the documented tuple.
        """
        self.gather_arg = futures
        return list(dask.compute(*futures[1]))


def _doubles():
    """Four ``dask.delayed`` doublings: materialise to ``(0, 2, 4, 6)``."""
    return [dask.delayed(lambda i: i * 2)(i) for i in range(4)]


class TestCompute:
    """``compute`` batches lazy objects and now accepts ``scheduler`` / ``client`` (#102)."""

    def test_default_is_unchanged(self):
        """Neither keyword given: a plain ``dask.compute`` over the args, as before.

        Test scenario:
            The pre-#102 call shape must be byte-for-byte unchanged, so every current caller
            (the collection reductions) keeps working.
        """
        assert compute(*_doubles()) == (0, 2, 4, 6)

    def test_scheduler_is_forwarded(self):
        """``scheduler=`` is passed through to ``dask.compute``.

        Test scenario:
            A caller fanning out ``delayed`` tasks on numba kernels picks ``"threads"`` deliberately;
            the seam must carry that choice rather than silently defaulting.
        """
        assert compute(*_doubles(), scheduler="threads") == (0, 2, 4, 6)
        assert compute(*_doubles(), scheduler="synchronous") == (0, 2, 4, 6)

    def test_client_branch_gathers(self):
        """``client=`` routes through ``client.gather(client.compute(list(arrays)))``.

        Test scenario:
            The multi-machine path hands the delayeds to a ``distributed.Client``; the branch must
            call ``compute`` with the args as a list and then ``gather`` what it returned.
        """
        client = _RecordingClient()
        delayeds = _doubles()
        result = compute(*delayeds, client=client)
        assert result == (0, 2, 4, 6)
        assert isinstance(
            result, tuple
        )  # normalised from gather's list to the documented tuple
        assert client.compute_arg == delayeds
        assert isinstance(client.compute_arg, list)
        assert client.gather_arg == ("futures", delayeds)

    def test_client_takes_precedence_over_scheduler(self):
        """When both are given, the ``client`` branch wins and ``scheduler`` is ignored.

        Test scenario:
            A caller that supplies a client is on the distributed path; a stray ``scheduler`` must
            not divert to the local ``dask.compute`` branch.
        """
        client = _RecordingClient()
        result = compute(*_doubles(), scheduler="threads", client=client)
        assert result == (0, 2, 4, 6)
        assert isinstance(result, tuple)
        assert client.compute_arg is not None

    def test_backend_forwards_the_keywords(self):
        """The ``backend.compute`` forwarder accepts and forwards both keywords (the public seam).

        Test scenario:
            ``require_compute_backend().compute(*d, scheduler=...)`` is the call the downstream
            migration makes; the backend method, not only the module function, must accept it.
        """
        assert backend.compute(*_doubles()) == (0, 2, 4, 6)
        assert backend.compute(*_doubles(), scheduler="threads") == (0, 2, 4, 6)
        client = _RecordingClient()
        assert backend.compute(*_doubles(), client=client) == (0, 2, 4, 6)

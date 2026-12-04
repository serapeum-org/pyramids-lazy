"""The dask-gateway helper: provision a cluster, set its client default, tear it down.

`gateway_cluster` is a thin context manager over `dask_gateway.Gateway`. The backend's
compute path is scheduler-agnostic (`_reduce.compute` calls `dask.compute(*arrays)` with
no scheduler argument), so the helper's whole job is lifecycle: create the cluster, make
its `distributed.Client` the process-wide default (which `dask.compute` then targets), and
guarantee teardown on exit. These tests mock `dask_gateway` so they run with the extra
absent; the one real round-trip is `live`/`slow`-gated.
"""

from __future__ import annotations

import builtins
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


def _install_fake_gateway(monkeypatch):
    """Put a mock `dask_gateway` in `sys.modules` and return its pieces.

    Returns a namespace with the module, the `Gateway` class mock, the gateway
    instance, the cluster, the client, and an `order` list that records teardown
    order via `close`/`shutdown` side effects.
    """
    module = MagicMock(name="dask_gateway")
    gateway = module.Gateway.return_value
    cluster = gateway.new_cluster.return_value
    client = cluster.get_client.return_value

    order: list[str] = []
    client.close.side_effect = lambda *a, **k: order.append("close")
    cluster.shutdown.side_effect = lambda *a, **k: order.append("shutdown")

    monkeypatch.setitem(sys.modules, "dask_gateway", module)
    return SimpleNamespace(
        module=module,
        Gateway=module.Gateway,
        gateway=gateway,
        cluster=cluster,
        client=client,
        order=order,
    )


@pytest.fixture
def fake_gateway(monkeypatch):
    """A mocked `dask_gateway` so the helper runs with the real extra absent."""
    return _install_fake_gateway(monkeypatch)


class TestGatewayClusterLifecycle:
    """`gateway_cluster` drives the cluster create → default-client → teardown sequence."""

    def test_yields_the_cluster_client(self, fake_gateway):
        """The context manager yields exactly the client `cluster.get_client` returned.

        Test scenario:
            Entering the manager builds a cluster and hands back its client; the yielded
            object is that client, so the caller's `.compute()` runs on those workers.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster() as client:
            assert client is fake_gateway.client, "must yield the cluster's own client"

    def test_sets_the_client_as_the_default_scheduler(self, fake_gateway):
        """`get_client` is called with `set_as_default=True` so `dask.compute` targets it.

        Test scenario:
            The compute path passes no scheduler, so the helper must register the gateway
            client as the process default — the kwarg that does it.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster():
            pass
        fake_gateway.cluster.get_client.assert_called_once_with(set_as_default=True)

    def test_creates_the_cluster_before_yielding(self, fake_gateway):
        """`new_cluster()` runs on entry, before the body sees the client.

        Test scenario:
            The cluster must exist before the yielded client is usable, so `new_cluster`
            is called exactly once during entry.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster():
            fake_gateway.gateway.new_cluster.assert_called_once_with()

    def test_tears_down_client_then_cluster_in_order(self, fake_gateway):
        """On exit the client is closed first, then the cluster is shut down.

        Test scenario:
            Order matters: the client must close before the cluster it talks to is torn
            down. The side-effect recorder proves `close` precedes `shutdown`.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster():
            assert fake_gateway.order == [], "no teardown before exit"
        assert fake_gateway.order == ["close", "shutdown"], (
            f"teardown order wrong: {fake_gateway.order}"
        )

    def test_tears_down_even_when_the_body_raises(self, fake_gateway):
        """A body exception still closes the client and shuts the cluster down.

        Test scenario:
            The `finally` must run on the error path too, or a failed reduction would
            leak a provisioned (billed) cluster.
        """
        from pyramids_lazy import gateway_cluster

        with pytest.raises(ValueError, match="boom"):
            with gateway_cluster():
                raise ValueError("boom")
        assert fake_gateway.order == ["close", "shutdown"], (
            "teardown must run on the error path"
        )

    def test_cluster_is_shut_down_even_if_client_close_raises(self, fake_gateway):
        """If `client.close()` raises, `cluster.shutdown()` still runs (no leaked cluster).

        Test scenario:
            The module promises a failed run never leaks a billed cluster. The *cluster*,
            not the client, is the billed resource, so `shutdown()` must run even when
            `close()` blows up. The close error still propagates (it is not swallowed).
        """
        from pyramids_lazy import gateway_cluster

        fake_gateway.client.close.side_effect = RuntimeError("close failed")
        with pytest.raises(RuntimeError, match="close failed"):
            with gateway_cluster():
                pass
        fake_gateway.cluster.shutdown.assert_called_once_with()

    def test_cluster_is_shut_down_if_get_client_raises(self, fake_gateway):
        """A failure provisioning the client still shuts the already-built cluster down.

        Test scenario:
            `new_cluster()` has provisioned the billed cluster by the time
            `get_client()` runs, so a `get_client()` failure (a realistic connect/auth
            error against a remote gateway) must not leak it. `shutdown()` still runs and
            the original error propagates.
        """
        from pyramids_lazy import gateway_cluster

        fake_gateway.cluster.get_client.side_effect = RuntimeError("auth failed")
        with pytest.raises(RuntimeError, match="auth failed"):
            with gateway_cluster():
                pass
        fake_gateway.cluster.shutdown.assert_called_once_with()

    def test_cluster_is_shut_down_if_adapt_raises(self, fake_gateway):
        """A failure in adaptive scaling still shuts the already-built cluster down.

        Test scenario:
            `adapt()` runs after `new_cluster()` has provisioned the cluster, so an
            `adapt()` failure must not leak it either. `shutdown()` still runs.
        """
        from pyramids_lazy import gateway_cluster

        fake_gateway.cluster.adapt.side_effect = RuntimeError("adapt failed")
        with pytest.raises(RuntimeError, match="adapt failed"):
            with gateway_cluster(minimum=1, maximum=2):
                pass
        fake_gateway.cluster.shutdown.assert_called_once_with()


class TestGatewayClusterArguments:
    """`address`, `minimum`/`maximum`, and `**cluster_options` are forwarded correctly."""

    def test_address_is_passed_to_gateway(self, fake_gateway):
        """A non-None `address` constructs `Gateway(address)`.

        Test scenario:
            The caller points the helper at a specific gateway server by address.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster(address="http://gateway.example.org"):
            pass
        fake_gateway.Gateway.assert_called_once_with("http://gateway.example.org")

    def test_no_address_uses_the_ambient_gateway(self, fake_gateway):
        """`address=None` constructs `Gateway()` with no argument.

        Test scenario:
            In a JupyterHub/Pangeo image the gateway is configured in the environment, so
            the caller passes no address and dask-gateway resolves it itself.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster():
            pass
        fake_gateway.Gateway.assert_called_once_with()

    def test_adapt_is_called_with_the_bounds(self, fake_gateway):
        """`minimum`/`maximum` drive `cluster.adapt(minimum=..., maximum=...)`.

        Test scenario:
            Elastic scale-out: the caller asks for 2–50 workers and the cluster adapts
            between those bounds.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster(minimum=2, maximum=50):
            pass
        fake_gateway.cluster.adapt.assert_called_once_with(minimum=2, maximum=50)

    def test_only_minimum_leaves_maximum_none(self, fake_gateway):
        """Giving only `minimum` adapts with `maximum=None` (no upper cap).

        Test scenario:
            A caller guarantees a floor of workers but lets the cluster grow unbounded;
            the `None` maximum is forwarded verbatim to `adapt`.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster(minimum=3):
            pass
        fake_gateway.cluster.adapt.assert_called_once_with(minimum=3, maximum=None)

    def test_only_maximum_defaults_minimum_to_zero(self, fake_gateway):
        """Giving only `maximum` adapts from a floor of 0.

        Test scenario:
            A cost-capped run bounds the top only; the cluster may scale to zero when idle.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster(maximum=10):
            pass
        fake_gateway.cluster.adapt.assert_called_once_with(minimum=0, maximum=10)

    def test_adapt_is_skipped_without_bounds(self, fake_gateway):
        """With neither bound, `adapt` is never called (the cluster keeps its own size).

        Test scenario:
            A fixed-size gateway cluster is used as-is; the helper must not force adaptive
            scaling the caller did not ask for.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster():
            pass
        fake_gateway.cluster.adapt.assert_not_called()

    def test_cluster_options_are_forwarded_to_new_cluster(self, fake_gateway):
        """Extra keywords pass straight through to `gateway.new_cluster(...)`.

        Test scenario:
            Gateway profiles/auth options (e.g. `worker_cores`, an image name) are
            cluster-specific and belong on `new_cluster`.
        """
        from pyramids_lazy import gateway_cluster

        with gateway_cluster(worker_cores=4, profile="big"):
            pass
        fake_gateway.gateway.new_cluster.assert_called_once_with(
            worker_cores=4, profile="big"
        )


class TestGatewayExtraAbsent:
    """With `dask-gateway` not installed the helper raises a branded, skippable error."""

    @pytest.fixture
    def without_dask_gateway(self, monkeypatch):
        """Make `import dask_gateway` fail and drop any cached copy."""
        monkeypatch.delitem(sys.modules, "dask_gateway", raising=False)
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "dask_gateway":
                raise ImportError("No module named 'dask_gateway'")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", fake_import)

    def test_raises_importerror_naming_the_gateway_extra(self, without_dask_gateway):
        """The error names the missing library and the `pyramids-lazy[gateway]` extra.

        Test scenario:
            A user without the extra calls the helper; the message must tell them exactly
            what to install.
        """
        from pyramids_lazy import gateway_cluster

        with pytest.raises(ImportError, match=r"pyramids-lazy\[gateway\]") as exc:
            with gateway_cluster():
                pass
        assert "dask-gateway" in str(exc.value), (
            f"must name dask-gateway: {exc.value!r}"
        )

    def test_the_error_is_a_module_not_found_error(self, without_dask_gateway):
        """The branded error subclasses ModuleNotFoundError, not merely ImportError.

        Test scenario:
            `pytest.importorskip` and `except ModuleNotFoundError` guards must keep
            treating the absent extra as "not installed", never as a hard breakage.
        """
        from pyramids_lazy import gateway_cluster

        with pytest.raises(ModuleNotFoundError):
            with gateway_cluster():
                pass


class TestGatewayClusterExport:
    """`gateway_cluster` is part of the package's public surface."""

    def test_is_exported_in_all(self):
        """`gateway_cluster` is listed in `pyramids_lazy.__all__`.

        Test scenario:
            The DoD requires it be a documented public name, not an internal import.
        """
        import pyramids_lazy

        assert "gateway_cluster" in pyramids_lazy.__all__, (
            "gateway_cluster must be public"
        )

    def test_is_importable_from_the_package_root(self):
        """`from pyramids_lazy import gateway_cluster` resolves the callable.

        Test scenario:
            The motivating example imports the helper straight off the package.
        """
        from pyramids_lazy import gateway_cluster

        assert callable(gateway_cluster), "gateway_cluster must be callable"


@pytest.mark.live
@pytest.mark.slow
def test_real_gateway_round_trip():
    """One real reduction round-trips through a gateway-provisioned cluster.

    Test scenario:
        Whether this runs is decided by the `live` marker alone (`-m live`), per the
        repo's marker-only convention — never by an env var. `importorskip` skips it when
        `dask-gateway` is absent. Where it does run it provisions a small cluster, runs a
        dask reduction on it, and asserts the numeric result — proving the default-client
        wiring actually routes `dask.compute` to the gateway workers.
    """
    pytest.importorskip("dask_gateway")
    import os

    import dask.array as da

    from pyramids_lazy import gateway_cluster

    # The `live` marker gates execution; the env var is only an OPTIONAL endpoint override.
    # Reading an endpoint from the environment is allowed; gating whether the test *runs* on
    # it is not. When unset, address is None and Gateway() resolves it from dask config (the
    # usual JupyterHub/Pangeo case), so there is no env-based skip here.
    address = os.environ.get("PYRAMIDS_LAZY_GATEWAY_ADDRESS")
    with gateway_cluster(address=address, minimum=1, maximum=2):
        result = da.ones((100, 100), chunks=(10, 10)).sum().compute()
    assert result == 10000.0, f"reduction on the gateway cluster was wrong: {result}"

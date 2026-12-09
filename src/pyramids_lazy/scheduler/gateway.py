"""Provision a dask-gateway cluster for the lazy backend, and tear it down.

In shared cloud/HPC/Kubernetes deployments (DestinE/EUMETSAT, Pangeo-style JupyterHubs)
you do not own a standing cluster: a `dask-gateway <https://gateway.dask.org>`_ server
provisions one on demand, scales it elastically, and tears it down. This module is the one
entry point pyramids-lazy offers for that pattern.

It stays deliberately thin because the backend's compute path is already
scheduler-agnostic: :func:`pyramids_lazy.collection.reduce.compute` calls ``dask.compute(*arrays)``
with no scheduler argument, so it runs on whatever scheduler is ambient in the process. A
``distributed.Client`` registers itself as that process-wide default when constructed with
``set_as_default=True``; :func:`gateway_cluster` creates the cluster, makes its client the
default, and guarantees teardown — nothing in the compute path has to change.

``dask-gateway`` is an optional dependency (the ``[gateway]`` extra); it is imported inside
the context manager so the package imports fine without it, and a caller who lacks it gets
the branded :class:`~pyramids_lazy._bootstrap.optional.LazyExtraNotInstalled` hint.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from distributed import Client


@contextmanager
def gateway_cluster(
    address: str | None = None,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    **cluster_options: Any,
) -> Iterator[Client]:
    """Provision a dask-gateway cluster, yield its default client, shut it down on exit.

    The yielded :class:`distributed.Client` is registered as the process-wide default
    scheduler, so a lazy reduction's ``.compute()`` runs on the gateway-provisioned workers
    without any scheduler argument. On exit — including when the body raises — the client is
    closed and the cluster is shut down, so a failed reduction never leaks a billed cluster.

    Args:
        address: The dask-gateway server to connect to, e.g.
            ``"http://gateway.example.org"``. When ``None`` (the default), ``Gateway()`` is
            constructed with no argument and resolves the address from its own configuration
            — the usual case inside a JupyterHub/Pangeo image.
        minimum: Lower bound for adaptive scaling. When either ``minimum`` or ``maximum`` is
            given, the cluster is set to ``adapt(minimum=minimum or 0, maximum=maximum)``; a
            ``None`` ``minimum`` therefore floors at 0.
        maximum: Upper bound for adaptive scaling (the cap on provisioned workers). When both
            ``minimum`` and ``maximum`` are ``None`` the cluster keeps its own fixed size and
            ``adapt`` is never called.
        **cluster_options: Forwarded verbatim to ``gateway.new_cluster(...)`` — gateway
            profile and per-cluster options such as ``worker_cores`` or an image name.
            Authentication is passed the same way (an authenticated ``Gateway``/auth is a
            separate concern the caller supplies), not packaged here.

    Yields:
        distributed.Client: The cluster's client, already the process-wide default scheduler.

    Raises:
        LazyExtraNotInstalled: When ``dask-gateway`` is not installed, naming
            ``pyramids-lazy[gateway]``. A :class:`ModuleNotFoundError` subclass, so
            optional-import guards and :func:`pytest.importorskip` keep treating it as
            "absent" rather than "broken".

    Examples:
        - Provision a gateway cluster, run a lazy reduction on it, tear it down:
            ```python
            >>> import pyramids_lazy
            >>> with pyramids_lazy.gateway_cluster(  # doctest: +SKIP
            ...     address="http://gateway.example.org", minimum=2, maximum=50
            ... ) as client:
            ...     result = lazy_cube.reduce("time", "mean").compute()
            >>> # the cluster is shut down here

            ```
        - Without the extra installed, the helper names exactly what to install:
            ```python
            >>> import pyramids_lazy
            >>> with pyramids_lazy.gateway_cluster():  # doctest: +SKIP
            ...     pass
            Traceback (most recent call last):
                ...
            pyramids_lazy._bootstrap.optional.LazyExtraNotInstalled: ... pyramids-lazy[gateway] ...

            ```
    """
    try:
        from dask_gateway import Gateway
    except ImportError as exc:
        from pyramids_lazy._bootstrap.optional import (
            LazyExtraNotInstalled,
            gateway_hint,
        )

        raise LazyExtraNotInstalled(
            gateway_hint(
                "The gateway helper requires the optional 'dask-gateway' dependency."
            )
        ) from exc

    gateway = Gateway(address) if address else Gateway()
    cluster = gateway.new_cluster(**cluster_options)
    # new_cluster() has already provisioned the billed cluster, so everything from here is
    # wrapped: cluster.shutdown() must run on every exit or the leak-safety promise above is
    # false. adapt() and get_client() run *inside* the try because either can fail (e.g. a
    # connect/auth error against a remote gateway) after the cluster exists but before the
    # body runs -- without this, that error would leak the cluster.
    try:
        if minimum is not None or maximum is not None:
            cluster.adapt(minimum=minimum or 0, maximum=maximum)
        # set_as_default=True makes this the client dask.compute() picks up with no
        # scheduler argument.
        client = cluster.get_client(set_as_default=True)
        try:
            yield client
        finally:
            client.close()
    finally:
        cluster.shutdown()

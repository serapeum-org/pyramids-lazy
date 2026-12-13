# Minimal dask-gateway-server config for the `live` CI job (tests.yml).
#
# It stands up a single-host gateway so the one `@pytest.mark.live` round-trip in
# tests/test_gateway.py can provision a real cluster and run a dask reduction on it, instead of the
# marker running nowhere. It is CI test infrastructure, not a deployment template:
#
#   * UnsafeLocalBackend launches the scheduler and workers as local processes on the runner (no
#     Kubernetes/YARN/HPC backend), which is what makes a self-contained gateway possible in one job.
#     "Unsafe" means it runs them as the gateway's own user with no isolation — fine for an ephemeral
#     CI runner, never for a shared deployment.
#   * SimpleAuthenticator accepts the client's default BasicAuth (dask config `gateway.auth.type` is
#     `basic`), so `dask_gateway.Gateway(address)` with no auth argument — which is exactly what
#     `pyramids_lazy.gateway_cluster(address=...)` constructs — connects without extra wiring.
#
# The client reaches the proxy at http://127.0.0.1:8000; the live job passes that as
# PYRAMIDS_LAZY_GATEWAY_ADDRESS.
#
# `c` is the traitlets config object dask-gateway-server injects into this file (jupyter-style).

import sys

c.DaskGateway.backend_class = "dask_gateway_server.backends.local.UnsafeLocalBackend"  # noqa: F821
c.DaskGateway.authenticator_class = "dask_gateway_server.auth.SimpleAuthenticator"  # noqa: F821

# The public proxy clients connect to, and the internal gateway API address.
c.Proxy.address = "127.0.0.1:8000"  # noqa: F821
c.DaskGateway.address = "127.0.0.1:8001"  # noqa: F821

# Keep worker/scheduler startup snappy on a small runner; the test only needs 1–2 workers.
c.ClusterConfig.worker_cores = 1  # noqa: F821
c.ClusterConfig.worker_memory = "512 M"  # noqa: F821
c.ClusterConfig.scheduler_cores = 1  # noqa: F821
c.ClusterConfig.scheduler_memory = "512 M"  # noqa: F821

# distributed >=2025 dropped the standalone `dask-scheduler` / `dask-worker` console scripts (the
# UnsafeLocalBackend's default commands) in favour of the `dask scheduler` / `dask worker`
# subcommands, so the bare names are no longer on PATH and the backend fails with
# `FileNotFoundError: 'dask-scheduler'`. Launch them via the interpreter + module instead, which is
# PATH-independent and version-proof (`python -m distributed.cli.dask_scheduler` still exists).
c.ClusterConfig.scheduler_cmd = [sys.executable, "-m", "distributed.cli.dask_scheduler"]  # noqa: F821
c.ClusterConfig.worker_cmd = [sys.executable, "-m", "distributed.cli.dask_worker"]  # noqa: F821

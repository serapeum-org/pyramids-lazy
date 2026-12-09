# Gateway clusters

Provisions a [dask-gateway](https://gateway.dask.org)-managed cluster for elastic scale-out in
shared cloud/HPC/Kubernetes deployments (DestinE/EUMETSAT, Pangeo-style JupyterHubs), where you do
not own a standing cluster — a gateway server provisions one on demand, scales it, and tears it
down.

| | |
|---|---|
| Public name | `pyramids_lazy.gateway_cluster` |
| Module | `pyramids_lazy.scheduler.gateway` |
| Extra | `pip install 'pyramids-lazy[gateway]'` |
| Yields | a `distributed.Client`, set as the process-wide default scheduler |

## Why it is this thin

The backend's compute path is **scheduler-agnostic**: a lazy reduction materialises through
`dask.compute(*arrays)` with no scheduler argument, so it runs on whatever scheduler is ambient in
the process. A `distributed.Client` constructed with `set_as_default=True` *becomes* that ambient
default. So the helper does not touch the compute path at all — it only owns lifecycle: create the
cluster, make its client the default, and guarantee teardown (the client is closed and the cluster
shut down on exit, including when the body raises, so a failed reduction never leaks a billed
cluster).

```python
import pyramids_lazy

with pyramids_lazy.gateway_cluster(
    address="http://gateway.example.org", minimum=2, maximum=50
) as client:
    result = lazy_cube.reduce("time", "mean").compute()  # runs on the gateway workers
# the cluster is shut down here
```

Inside a JupyterHub/Pangeo image where the gateway address is configured in the environment, call
`gateway_cluster()` with no `address`. Authentication and per-cluster profile options
(`worker_cores`, an image name, an authenticated `Gateway`/auth) pass through `**cluster_options` to
`new_cluster()` — packaging a specific auth backend is out of scope here.

## API

::: pyramids_lazy.scheduler.gateway.gateway_cluster
    options:
        show_root_heading: true
        show_source: true
        heading_level: 3

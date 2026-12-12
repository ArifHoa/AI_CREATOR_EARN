# Optional worker deployment

## Celery background-task workers

The `celery_worker` Compose service processes application background tasks. It
is separate from the Django/Gunicorn web process and can be scaled independently
on the same private Compose network:

```bash
sudo docker compose up -d --scale celery_worker=2 celery_worker
sudo docker compose ps
sudo docker compose logs -f --tail=100 celery_worker
```

Tune concurrency and worker count against available memory/CPU and measured queue
latency. Do not scale `celery_beat`; only one scheduler should publish periodic
tasks. This Celery service is not an arbitrary-code execution sandbox.

## Isolated code-execution workers

The current application does **not** include a deployable external execution
worker. The web-process execution adapter intentionally refuses to run submitted
code, and the worker API currently records authenticated job status heartbeats;
it does not provide a complete job-claim, lease, signed-payload, artifact, or
result-delivery protocol. Do not connect a general-purpose host or run submitted
code based only on the current heartbeat endpoint.

Before deploying an execution worker, implement and security-review the complete
protocol, including expiring authenticated job claims, replay protection,
idempotency, cancellation, bounded result upload, secret rotation/revocation,
and auditable state transitions. Treat worker registration and tenant ownership
as security boundaries.

The production topology should then keep execution workers on separate
machines/network segments from the web, database, and Redis. Workers should
initiate outbound connections only to the authenticated application API over
HTTPS or a private VPN. Do not expose PostgreSQL or Redis to worker public
interfaces and never mount the Docker socket into the web or worker control
plane. Execute each job in a disposable, resource-limited isolation boundary
such as gVisor or Firecracker, with network disabled by default, restricted
filesystem access, process/time/memory/disk limits, temporary outputs, and
automatic cleanup. A standard container alone is not a sufficient boundary.

Register and revoke workers through an authenticated administrative process,
store worker credentials outside source control, monitor heartbeats and resource
usage, and test worker loss, timeouts, cancellation, malformed results, and
replay attempts before enabling jobs. Keep execution workers disabled until
these controls and the actual worker implementation are available.

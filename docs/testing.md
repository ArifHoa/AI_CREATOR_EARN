# Automated and deployment tests

## Local checks

Run the Django checks, verify migration state, then execute the full test suite:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

The integration tests use Django's test database and exercise authentication,
organization and project permissions, tenant-isolated reads and writes, problem
submission, attachment type/size validation and private downloads, AI response
validation/failure behavior, solution versions, execution-job submission,
worker heartbeat authentication, test-result/report persistence, API access,
language preference, and the health endpoint.

The untrusted-code test verifies the current web-process boundary: submitted
source is not executed, process-launch functions are not called, and a
host-filesystem marker is not created. It does **not** validate a sandbox or
prove isolation against a future execution worker; no isolated code-execution
worker is currently implemented.

## Deployed smoke check

After deployment, run the external HTTPS smoke script:

```bash
BASE_URL=https://example.com sh scripts/deployment_smoke.sh
```

It verifies the dependency-aware health endpoint and public home page using
normal TLS certificate verification. It requires a live deployment and is not
part of the local Django test suite.

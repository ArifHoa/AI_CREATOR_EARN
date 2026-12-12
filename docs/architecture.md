# Architecture

## Django applications

Implemented Django applications live under `apps/` and are configured using their
`apps.*` Python package names. Their Django app labels remain unchanged so that
`AUTH_USER_MODEL`, foreign-key strings, and existing migrations continue to use
stable identifiers such as `accounts` and `workspace`.

The `workspace` app groups solution versions, code artifacts, execution jobs,
test runs, reviews, reports, and related collaboration records because they
currently share organization and project ownership rules. Extract these into
independent apps only when their models and workflows can evolve independently.

## Shared services

`services/ai/` contains provider-independent AI request and response validation
interfaces. `services/execution/` contains the execution-service contract and
worker boundary. `services/storage/` contains the malware-scanner interface.
These modules are application-independent and are not Django apps.

## Project resources

`config/` owns Django and Celery configuration. Dependencies are maintained in
`requirements/base.txt` and installed through the root `requirements.txt` entry
point. App-local tests stay with each Django app; project-level tests live in
`tests/`. Operational scripts live in `scripts/`, while deployment assets,
templates, static files, and translation catalogs remain in their existing
root-level directories.

PostgreSQL is configured for production, while local development may use
SQLite. Database migrations remain inside their corresponding application
packages and retain their existing app labels.

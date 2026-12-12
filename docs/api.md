# API documentation

The REST API is versioned under `/api/v1/`. The OpenAPI schema and interactive
Swagger UI are served by the running application:

- Schema: `/api/v1/schema/`
- Swagger UI: `/api/v1/docs/`

Use the generated schema as the source of truth for request and response
schemas. OpenAPI generation requires the application dependencies and Django
settings to load successfully.

## Endpoint groups

- `/auth/`: registration, login, logout, current-user, account export, and
  deletion-request endpoints.
- `/organizations/`, `/organizations/members/`,
  `/organizations/invitations/`, `/teams/`, `/projects/`: organization and
  project data. Memberships are added through email invitations and acceptance,
  not direct member-record creation. Organization updates and soft deactivation
  require the owner role; deactivation preserves organization data but removes
  member access.
- `/problem-categories/`, `/problem-catalog/`, `/problems/`,
  `/attachments/`: catalog, submitted problems, and authorized attachment
  upload/list operations.
- `/ai/`: provider configuration, analysis submission/status, and usage records.
- `/solutions/`, `/solutions/versions/`, `/solutions/files/`, `/workspaces/`,
  `/workspaces/files/`: solution and workspace records.
- `/execution/`, `/execution/worker/heartbeat/`: execution-job records and the
  current worker status heartbeat endpoint.
- `/testing/suites/`, `/testing/cases/`, `/testing/runs/`,
  `/testing/results/`: test definitions and stored test results.
- `/reviews/`, `/reports/`, `/notifications/`, `/billing/`: related application
  workflows and usage foundation.
- `/data-analysis/` and `/security/`: current request interfaces for these
  modules.

## Authentication and tenant context

The API uses Django REST Framework session and Basic authentication as
configured by the deployment. Session-authenticated unsafe requests must
include a valid CSRF token. Normal API resources require authentication.

For endpoints that create organization-owned records, select an organization
the current user belongs to using `X-Organization-ID` or the supported
`organization` query parameter. The server independently checks membership,
role, and tenant ownership; a client-supplied organization ID does not grant
access.

Responses are paginated (20 items by default). Filtering, search, ordering, and
throttling are configured in Django REST Framework settings. Errors use the
application's structured error response where handled.

The worker heartbeat endpoint is an exception to normal user authentication:
it uses `X-Worker-ID` and `X-Worker-Secret` for an active registered worker,
then verifies that submitted job status belongs to that worker's organization.

API registration also sends an allauth email verification code and returns
`202`; submit that code to `/api/v1/auth/verify-email/` using the same session
before logging in. The account cannot use the API login endpoint until its
primary email address has been verified. Profile API updates do not permit changing email directly;
use the allauth email-management flow so the new address can be verified.

## Asynchronous work and current limitations

Long-running requests use Celery tasks when the broker and worker are available.
If Redis or Celery is unavailable, an API response or job record must not be
interpreted as proof that the requested work completed. Check job status and
logs.

The worker heartbeat endpoint accepts registered worker credentials and records
job status, but it does not implement job leasing, execution, or artifact
delivery. Do not use it as an executable worker protocol. External AI,
malware-scanning, payment, and isolated execution providers are not active
integrations.

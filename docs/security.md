# Security guide

## Deployment and secrets

- Set `DJANGO_DEBUG=false`, a unique generated `DJANGO_SECRET_KEY`, and exact
  production `DJANGO_ALLOWED_HOSTS`.
- Store `.env` outside source control with restrictive file permissions.
  `.dockerignore` excludes environment files and local data from image builds.
- Serve production traffic through HTTPS at Nginx. Compose publishes only
  Nginx's ports; PostgreSQL, Redis, and Gunicorn are not published to the host.
- Use supported, reviewed container images and apply security updates.
- Restrict SSH to key-based administrative access, keep firewall rules minimal,
  and protect VPS and off-site backups.

See the [deployment guide](deployment.md) for operational setup.

## Authorization and tenant boundaries

Mandatory email verification is enforced by both the authentication flow and
the standard password backend, preventing username/email collisions from
bypassing verification. Superuser accounts created through Django's trusted
administrative commands remain able to authenticate for recovery.

The Django API and views enforce organization membership and role checks on the
backend. Tenant-scoped querysets and organization-consistency model validation
are tested for representative reads and writes. Keep new resources explicitly
linked to an organization (or validate their ownership path), and add negative
cross-tenant tests for every new endpoint. Deactivated organizations are
excluded from member-accessible querysets; platform administrators retain
access for recovery and management.

Session-authenticated unsafe API requests require CSRF protection. API
authentication, rate limits, error handling, and schema routes are described in
the [API guide](api.md).

## Uploads and private data

Problem attachments enforce a 25 MB limit, an allowlist of extensions and MIME
types, and a content hash. Private attachments are served through an
authenticated organization-scoped Django route; Nginx does not expose the media
directory as a public URL.

The malware-scanner interface currently has no configured scanner. Uploaded
files may remain pending review; do not treat the interface as proof that files
were scanned. Validate and quarantine uploads according to the deployment's
storage policy.

Organization invitation links are high-entropy bearer tokens. Only their
SHA-256 digests are stored; accepting a link also requires an authenticated
account with a verified email matching the invitation.

`STORAGE_ENCRYPTION_AT_REST` is a configuration flag, not an encryption
implementation. Protect production media and database volumes with an
infrastructure-supported encrypted storage layer. Encrypt backups before
off-site transfer and test restoration.

## AI and external services

The environment AI provider values are placeholders. No external AI adapter is
currently enabled. Organization-scoped AI configuration must include explicit
authorization and data-processing disclosure before private data is sent to an
external provider. Never put API keys in source code or enable a provider by
pretending that a saved configuration is a successful connection.

## Code execution

The web process does not execute submitted source code. The current execution
service records or queues jobs, and a worker heartbeat endpoint records status;
there is no deployable isolated execution worker or complete job-claim
protocol. Keep execution disabled. A standard Docker container by itself is not
a sufficient security boundary. Production execution requires an independently
reviewed worker protocol, strong isolation such as gVisor or Firecracker,
resource limits, network restrictions, cancellation, cleanup, and failure-mode
tests.

The authenticated Code Review page accepts ZIP uploads up to 20 MB and applies
server-side, pattern-based checks to readable source, configuration, and text
files. It lists files that were skipped and why; binary formats such as PDF
and Word documents are not parsed. The report shows a result for each analyzed
text file, including web-focused checks for common HTML, CSS, and JavaScript
risks and basic HTML readiness. These are configured heuristics, not a complete
JavaScript/CSS parser, build, test, or deployment validation. It does not write
extracted files to disk, execute uploaded code, or retain the archive or report
after the request. The scan is not exhaustive, may produce false positives,
does not check dependency advisories, and is not a substitute for a full
security review.

The tests confirm selected behavior, including tenant-denial paths and that the
current web-process path does not run submitted code. They are not a penetration
test or proof of sandbox isolation. See the [testing guide](testing.md) and
[worker deployment guide](worker-deployment.md).

## Privacy and known limitations

Account deletion currently records a deletion request and suspends the account;
it does not perform final data erasure. Organization export contains a subset of
organization data. Follow the platform's retention policy and complete the
appropriate legal/data-lifecycle review before production use.

Payment processing, a production malware scanner, external AI execution, and
the isolated code-execution worker are not configured integrations.

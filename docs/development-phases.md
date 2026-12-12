# Development phases and verification gates

Implement one bounded phase or vertical slice at a time. A phase is complete
only when every applicable item in the
[Definition of Done](definition-of-done.md) has recorded evidence.

## Status definitions

- **Complete**: the phase's core workflows are implemented and covered by
  automated tests.
- **Foundation**: useful models, interfaces, routes, or UI exist, but required
  integrations or operational validation are still missing.
- **Pending**: implementation has not started.

## Current status

| Phase | Scope | Status | Remaining verification or work |
|---|---|---|---|
| 1 | Django foundation, authentication, organizations, permissions, bilingual interface | Foundation | Core account/reset, role-gated organization, email invitation acceptance, token hashing, and Bengali UI paths now have automated coverage. Still verify MFA and email confirmation end-to-end, visual layouts at supported sizes, and production SMTP before declaring completion. |
| 2 | Problem catalog, 100 seed records, search, details, submission | Foundation | Seed and submission tests exist; verify catalog search, details, filters, form errors, and a complete sample-data demonstration against the DoD. |
| 3 | Secure uploads, AI adapter, problem analysis | Foundation | Connect and test an authorized malware scanner and an approved AI provider; maintain manual analysis when no provider is configured. |
| 4 | Solution builder, code workspace, files, version history | Foundation | A responsive Monaco multi-file editor, sandboxed HTML/CSS/JS preview, immutable versions, collaborator proposals with stale-base protection and diff/accept/reject, submission states, and version-aware review threads now have focused coverage. Restore/rebase UX and browser-level responsive/iframe verification remain. Python/PHP execution remains unavailable until Phase 5. |
| 5 | Internal sandbox, external execution worker, automated testing | Foundation | Job records and test-result models exist, but no sandbox implementation or complete worker protocol is deployable. Do not run untrusted code until this phase passes isolation and failure-mode testing. |
| 6 | Data analysis and specialized solution engines | Foundation | Interfaces exist; implement bounded background-processing workflows and validate supported formats and resource limits. |
| 7 | Collaboration, reports, reviews, integrations | Foundation | Solution-scoped collaboration grants, team membership checks, proposal decisions, reviewer-only approvals, and comment/reply/resolve workflows are implemented and tested. End-to-end notifications, report export, and authorized integrations still require verification. |
| 8 | Security hardening, deployment, monitoring, backups | Foundation | Configuration and runbooks exist; perform a real Ubuntu deployment, HTTPS smoke check, restore drill, and operational monitoring review. |
| 9 | Usage tracking, subscriptions, production scaling | Foundation | Usage/subscription models exist; no payment integration or production-scale load validation is enabled. |

These statuses describe the current codebase, not a claim that every requested
production capability is finished. Phases 1 and 2 have working baseline
implementations but are not certified complete under the stricter DoD until
their remaining evidence is recorded. In particular, execution isolation,
external AI, malware scanning, payment processing, and a live production
deployment have not been established by the current automated test suite.

## Verification gates

For each implementation slice:

1. Define a narrow behavior and its authorization/tenant boundary.
2. Add focused tests for success, invalid input, and relevant cross-tenant or
   role-denial cases.
3. Run `python manage.py check`,
   `python manage.py makemigrations --check --dry-run`, and the relevant test
   suite; run the full suite before marking a phase complete.
4. For deployment-sensitive changes, validate rendered Compose configuration.
   Run `scripts/deployment_smoke.sh` only against a live HTTPS deployment.
5. Record the actual results and demonstration evidence required by the
   [Definition of Done](definition-of-done.md), including integrations or threat
   scenarios that were not tested.

Security-sensitive completion gates require specific evidence. A test confirming
that the web process does not execute submitted code is not proof that an
execution sandbox is isolated. Do not enable a worker until its authenticated
job protocol, resource limits, cleanup, and isolation boundary have been
implemented and tested independently.

## Recommended implementation order

Continue closing the remaining Phase 3 and Phase 4 workflows before building
execution infrastructure. Then implement Phase 5 as a separately reviewed
worker protocol and isolated execution slice. Keep Phases 6–9 deferred until
their direct prerequisites are tested; do not generate or activate all remaining
features in one change.

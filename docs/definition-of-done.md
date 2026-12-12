# Definition of done

A development phase may be marked **Complete** only after every applicable item
below has been implemented and verified. Existing code, a passing subset of
tests, or a generated UI alone is not sufficient evidence.

## Phase completion checklist

- [ ] All required source, migration, configuration, and test files exist.
- [ ] Imports and Django system checks succeed.
- [ ] Migrations apply successfully and no unexpected migrations are pending.
- [ ] Automated unit and integration tests for the phase pass.
- [ ] Relevant UI workflows work at supported screen sizes.
- [ ] Forms and API inputs reject invalid data and report useful errors.
- [ ] Backend permissions and organization isolation are exercised by tests.
- [ ] No placeholder or dead buttons remain within the completed scope.
- [ ] User and operator documentation is current.
- [ ] The feature is demonstrated end-to-end with representative sample data.

Record evidence for each checklist item before changing a roadmap status to
**Complete**. If an item does not apply, document why; do not silently skip it.

## External integrations

When an integration requires credentials:

1. Implement a provider-independent interface and an explicit configuration
   flow.
2. Validate configuration and report actionable errors.
3. Document credential provisioning, secure storage, rotation, and required
   permissions.
4. Report connection state honestly. A mock, saved configuration, or queued job
   must not be presented as a successful external connection.
5. Test failure and retry behavior without exposing credentials or sending
   private tenant data without authorization.

Never commit real credentials. Use test doubles for automated tests and perform
an authorized live integration check before claiming the connection is verified.

## Unavailable infrastructure

If a feature depends on infrastructure that is not available:

- Implement and test the safe interface or integration boundary where possible.
- Document the infrastructure, deployment configuration, and operational
  prerequisites.
- Keep the feature disabled or in a clearly identified pending state.
- Do not claim production readiness, isolation, or successful operation until
  the required infrastructure has been deployed and verified.

For code execution specifically, a test showing that Django does not execute
submitted code is not proof of sandbox isolation. Do not enable execution until
the worker protocol, isolation boundary, resource limits, cleanup, and failure
handling have been independently tested.

## Verification record

For each completed phase, record:

- the user-visible workflow demonstrated and the sample data used;
- commands and test suites run, with their actual results;
- migrations and deployment checks performed;
- permission and tenant-isolation cases covered;
- integrations or infrastructure verified live; and
- known exclusions and remaining risks.

Do not describe a security test, deployment smoke check, or third-party
connection as passed unless that exact check was run.

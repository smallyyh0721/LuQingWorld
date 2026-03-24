# Security Policy

## Supported Versions

This project is currently maintained on the default branch only.

## Reporting a Vulnerability

- Do **not** open a public GitHub issue for sensitive vulnerabilities.
- Report privately to project maintainers with:
  - affected version/commit
  - reproduction steps
  - impact assessment
  - suggested fix (if available)

## Secret Handling

- Never commit `.env` or provider keys.
- If a secret is exposed:
  1. Rotate it immediately.
  2. Remove it from git history.
  3. Document remediation in release notes.

## Hardening Notes

- Set `ENFORCE_TEST_USER_ONLY=false` in non-dev environments.
- Restrict CORS allowlist for production.
- Keep connector signature checks enabled when `CONNECTORS_ENABLED=true`.

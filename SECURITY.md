# Security Policy

## Supported Versions

| Version | Supported      |
| ------- | -------------- |
| 3.x     | Supported      |
| < 3.0   | Not supported  |

## Reporting a Vulnerability

Report vulnerabilities privately to the maintainer through GitHub Security
Advisories on this repository:
[Security > Report a vulnerability](https://github.com/ersaashar/lp-xrai/security/advisories/new).
Do not use email or any other channel.

Please include:

- The affected version.
- Step-by-step reproduction instructions.
- The impact you believe the issue has.

Do not include vulnerability details in public issues, pull requests, or
discussions. We follow a 90-day coordinated-disclosure window: the report stays
private until a fix is released or 90 days have elapsed since the report was
acknowledged, whichever comes first.

## Scope

The application binds only to `127.0.0.1`, so it is not reachable from other
hosts. Its local HTTP API requires the `X-Xrai-Client: electron` header on
`POST /api/shutdown`, which prevents drive-by shutdown from ordinary web pages.

## Out of Scope

- Reports that require local administrator access.
- Denial of service caused by the local user.
- Findings in third-party dependencies; report those upstream to the relevant
  project.

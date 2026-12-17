# Security Policy

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities,
especially issues affecting payment verification, signature checks, secret
storage, or webhook authentication.

Report vulnerabilities privately through
[GitHub Security Advisories](https://github.com/Aryasamadi/Ton-Gram-Payment/security/advisories/new).

Please include:
- A clear description of the vulnerability and its potential impact.
- Steps to reproduce or a proof of concept.
- Any affected configuration (e.g., webhook vs. polling, asset type, quorum setting).

## Threat Model & Controls

See [docs/SECURITY.md](../docs/SECURITY.md) for the full threat model and
cryptographic/operational controls.

# Security policy

## Reporting a vulnerability

Use GitHub's [private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately) for this repository. Select **Security** and **Report a vulnerability** when available. Include the affected version or revision, impact, prerequisites and a minimal synthetic reproduction. Keep details out of public issues and pull requests. Omit credentials and private trace data.

## Trust boundary

The CLI imports the specified detector module before looking up the callable. Both module initialization and detector calls run with the current process's permissions. The same applies to custom operators in the Python API. Review code and dependencies before execution. Do not run untrusted code or expose credentials to a detector.

There is no sandbox, execution timeout or enforced limit on trace size, generated cases or report size. A minimization budget limits deletion attempts only. Use authorized, bounded inputs and an appropriately restricted environment.

Reports can contain full original and transformed traces, reduced pairs and exception messages. Choose a new private output path distinct from the input. Writes can overwrite an existing file and are not atomic. Inspect and redact any output before sharing.

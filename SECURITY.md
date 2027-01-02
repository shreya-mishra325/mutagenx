# Security policy

## Reporting a vulnerability

Use GitHub's [private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately) for this repository. Select **Security** and **Report a vulnerability** when available. Include the affected version or revision, impact, prerequisites and a minimal synthetic reproduction. Keep details out of public issues and pull requests. Omit credentials and private trace data.

## Trust boundary

Install [`mutagnx` from PyPI](README.md#installation) in a fresh environment. The unrelated PyPI project `mutagenx` uses the same import directory. Keep them in separate environments. Pin a reviewed commit for repeatable installations and keep repository credentials out of URLs and reports.

The CLI compiles one snapshot of a trusted `.py` entry point, bypassing its bytecode cache. This does not authenticate the source or control how dependencies are imported or cached. Module initialization, detector calls and custom Python operators run with the current process's permissions. Review code and dependencies before execution. Do not run untrusted code or expose credentials to a detector.

The default in-process mode has no timeout. [Isolated runs and batches](docs/execution.md) support per-worker deadlines and count limits. They do not sandbox code. Workers inherit access to credentials, files and external services. [Response validation](docs/execution.md#worker-response-validation) checks consistency with captured inputs. It cannot authenticate detector behavior or prevent coordinated fabrication of observations and results. Parent input capture and validation are outside the worker deadline. Use authorized, bounded inputs in a restricted environment.

No memory, input-byte, output-byte or disk quota is enforced. Workers and the parent can exhaust resources. Each private worker directory holds copies of the trace and detector source. Responses include execution observations and can contain type names even when public diagnostics are disabled. Protect the temporary directory accordingly. Abrupt termination can leave data behind. POSIX cleanup targets the worker process group. Windows cleanup covers only the direct child. Detached descendants can survive. Do not rely on cleanup after forced termination of the parent.

The CLI omits exception messages and tracebacks from handled trace, loading, internal verification and report errors. Detector call diagnostics omit invalid return values, but type names can still reveal details. In-process code can print sensitive data directly or exit with its own status. Isolated worker stdout and stderr are discarded, but other output channels remain accessible. Argument errors can echo command-line values. Keep secrets out of arguments.

## Report files

Reports can contain full original and transformed traces and reduced pairs. With `--diagnostics` and no `--report`, the full report goes to stdout. Inspect and redact output before sharing.

The [manifest](docs/reproducibility.md) omits paths, environment variables and raw file contents. Its hashes can link identical inputs across reports. Direct import names, distribution names and versions can identify private projects. Treat those fields, fingerprints and callable names as potentially sensitive. Only supply bare distribution names to `--dependency`. The observer omits dynamic import arguments and samples ordinary Python source files after execution. Source hashes cannot authenticate imported code. Empty observations do not establish the absence of dependencies. See [dependency provenance](docs/reproducibility.md#dependency-provenance). Never execute a detector solely because a fingerprint matches.

Use a fresh path in a private, trusted directory. Before detector loading and again before replacement, the CLI checks for aliases of the trace and detector source, including symlinks and hard links. These checks prevent accidental overwrites. Another process can change paths between a check and replacement. The checks cannot constrain detector code or protect other files such as imported dependencies.

Publishing over an independent symlink replaces the link itself. Replacement can change file permissions. Failed runs can leave stale reports. Check the [exit code and run output](docs/verification.md#exit-codes-and-report-handling) before consuming a report.

Temporary files hold report data in the destination directory. A crash or a failed cleanup can leave them behind. Atomic replacement depends on filesystem support and does not ensure persistence after a crash.

## AutoFA callable trust

The [detector bridge](docs/integrations/autofa.md#trusted-detector-bridge) executes trusted Python functions directly with process permissions. Never pass downloaded library code or functions requiring sandbox enforcement. Treat bridge objects, projected items and reports as sensitive. They can contain tool arguments, private output or paths. Use only authorized local data.

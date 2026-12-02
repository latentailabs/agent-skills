# PR Ship Check — Severity & Remediation Reference

Load this file ONLY when `scripts/pr_scan.py` reports one or more `HIGH` severity findings.

## HIGH Severity Rules
- **hardcoded-secret**: Never commit static API keys, passwords, or bearer tokens. Replace with `os.environ["VAR_NAME"]` or a secrets manager lookup, and rotate the exposed credential immediately.
- **subprocess-shell-true**: Replace `subprocess.run("...", shell=True)` with an explicit argument list (`subprocess.run(["cmd", arg1, arg2], check=True)`) to prevent shell injection.
- **unsafe-eval / unsafe-exec**: Replace `eval()` with `ast.literal_eval()` for data parsing or an explicit dispatch table for operations.
- **unsafe-yaml-load**: Replace `yaml.load(stream)` with `yaml.safe_load(stream)` to prevent arbitrary object deserialization.
- **syntax-error**: Fix the syntax error and run the test suite before merging.

## MEDIUM Severity Rules
- **bare-except**: Catch a specific exception class (`except (OSError, ValueError) as exc:`) instead of bare `except:`, which swallows `KeyboardInterrupt` and `SystemExit`.

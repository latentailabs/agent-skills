# PR Severity & Remediation Rules

Read this reference whenever `pr_scan.py` reports `high_count > 0` or `medium_count > 0`.

## HIGH Severity (Blocks Merge — Exit 1)

- **Hardcoded Secrets (`aws-access-key`, `github-token`, `anthropic-key`, `openai-key`, `slack-token`, `private-key-block`, `hardcoded-secret`)**: Remove the secret from source immediately, load via environment variables or a secret manager, and **rotate the exposed credential** if it was ever committed or pushed.
- **`unsafe-eval` / `unsafe-exec` / `js-unsafe-eval`**: Replace with safe parsers (`ast.literal_eval`, `json.loads`, `fractions.Fraction`, or explicit dispatch tables).
- **`subprocess-shell-true` / `os-command-exec` / `js-child-exec`**: Pass an argument array (`subprocess.run(["cmd", arg], shell=False, check=True)` or `execFileSync`) instead of shell string interpolation.
- **`unsafe-yaml-load`**: Replace with `yaml.safe_load(...)` or `yaml.load(..., Loader=yaml.SafeLoader)`.
- **`sql-fstring-injection`**: Switch to parameterized DB-API / prepared statement placeholders (`cursor.execute("SELECT ... WHERE id = ?", (user_id,))`).
- **`js-xss-html`**: Render escaped JSX text or sanitize with DOMPurify before setting HTML.
- **`curl-pipe-shell`**: Download pinned artifacts with checksum verification instead of piping remote URLs into a shell.

## MEDIUM Severity (Fix or Document Before Merge)

- **`bare-except` / `silent-broad-except`**: Catch specific exceptions, log actionable context, or re-raise.
- **`unsafe-pickle`**: Replace with `json`, `safetensors`, or a schema-validated format for untrusted inputs.
- **`debug-leftover` / `js-debug-leftover` / `test-only-leftover`**: Remove `breakpoint()`, `pdb.set_trace()`, `debugger`, and `.only()` before merging.
- **`chmod-777`**: Restrict permissions to least privilege (`755` / `644` / `600`).
- **`python-syntax-error`**: Confirm whether the file is a Jinja/cookie-cutter template or an actual syntax regression.
- **Inline Suppression**: For verified false positives, add `# pr-scan: ignore[<rule-id>]` (Python/YAML/Shell) or `// pr-scan: ignore[<rule-id>]` (JS/TS) with a brief justification.

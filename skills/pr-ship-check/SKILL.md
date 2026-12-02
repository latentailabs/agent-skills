---
name: pr-ship-check
description: Run a diff-aware polyglot pre-merge security, secrets, and code-hygiene audit on changed files before opening a pull request or shipping code. Use when the user asks to review changes, audit a PR, check staged diffs, or verify code before shipping. Do NOT use for general architecture questions, repository mapping, or writing new features from scratch.
---

# PR Ship Check

Execute deterministic checks first as a **baseline floor (not a ceiling)**, then perform targeted human-level code review on what automated scanners cannot see.

## Workflow

1. **Run the Diff-Aware Scanner First**:
   - Execute `scripts/pr_scan.py` (uses `git diff` added lines by default; pass `--staged`, `--base origin/main`, or `--all` as appropriate):
     ```bash
     python3 scripts/pr_scan.py .
     ```
   - Exit codes: `0` = no blocking findings, `1` = `HIGH` findings detected, `2` = invalid path/usage. Never ignore exit code `2` or `files_scanned == 0` when files were expected.
2. **Load Remediation Rules When Findings Fire**:
   - Read `references/severity_rules.md` whenever `high_count > 0` or `medium_count > 0`.
3. **Review Beyond the Scanner Floor**:
   - Read the actual `git diff` for changed files and inspect what static checks miss: authorization/IDOR checks, error-handling paths, edge-case inputs, concurrency/state bugs, and missing tests for changed source files.
   - Verify any `HIGH` finding in context before proposing a fix (use `# pr-scan: ignore[rule-id]` only for proven false positives with a comment explaining why).
4. **Emit a Crisp Ship Verdict**:
   - Output `SHIP`, `SHIP WITH FIXES`, or `BLOCK` with exact `file:line` fixes, test status, and an explicit **Not Covered** section quoting `coverage_gaps` from the scanner.

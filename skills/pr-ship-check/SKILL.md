---
name: pr-ship-check
description: Run a diff-aware polyglot pre-merge security, secrets, and code-hygiene audit on changed files before opening a pull request or shipping code. Use when the user asks to review changes, audit a PR, check staged diffs, or verify code before shipping. Do NOT use for general architecture questions, repository mapping, or writing new features from scratch.
---

# PR Ship Check

Execute deterministic checks first as a **baseline floor (not a ceiling)**, then perform targeted human-level code review on what automated scanners cannot see.

## Workflow

1. **Run the Diff-Aware Scanner First**:
   - The scanner lives in this skill's own folder (`<skill_dir>/scripts/pr_scan.py`, e.g. `.agents/skills/pr-ship-check/` or `.claude/skills/pr-ship-check/`). Run it by that full path from the repository root. `.agents/` is a hidden folder, so `rg --files` will not list it.
   - It scans `git diff` added lines by default and falls back to the whole repo on a clean tree. Pass `--all` for a full-repo review, or `--staged` / `--base origin/main`:
     ```bash
     python3 <skill_dir>/scripts/pr_scan.py --all .
     ```
   - Exit codes: `0` = no blocking findings, `1` = `HIGH` findings detected, `2` = invalid path/usage. Never ignore exit code `2` or `files_scanned == 0` when files were expected.
2. **Load Remediation Rules When Findings Fire**:
   - Read `references/severity_rules.md` whenever `high_count > 0` or `medium_count > 0`.
3. **Review Beyond the Scanner Floor**:
   - Read the actual `git diff` for changed files and inspect what static checks miss: authorization/IDOR checks, error-handling paths, edge-case inputs, concurrency/state bugs, and missing tests for changed source files.
   - Verify any `HIGH` finding in context before proposing a fix (use `# pr-scan: ignore[rule-id]` only for proven false positives with a comment explaining why).
4. **Emit a Crisp Ship Verdict**:
   - Output `SHIP`, `SHIP WITH FIXES`, or `BLOCK` with exact `file:line` fixes, test status, and an explicit **Not Covered** section quoting `coverage_gaps` from the scanner.

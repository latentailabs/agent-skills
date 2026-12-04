---
name: bug-root-cause
description: Reproduce a failing bug, capture project environment diagnostics, trace upstream root cause, and prove the fix with a failing regression test first. Use when debugging a crash, stack trace, flaky test, regression, or broken command. Do NOT use for code style reviews, PR security audits, repository mapping, or greenfield feature design.
---

# Bug Root Cause (4-Phase Discipline)

Never guess patches from an error message alone. Follow all four phases in strict order:

Paths to `scripts/` and `references/` below are inside this skill's folder (`<skill_dir>`, e.g. `.agents/skills/bug-root-cause/` or `.claude/skills/bug-root-cause/`). Run scripts by that full path from the repository root. `.agents/` is a hidden folder, so `rg --files` will not list it.

## Phase 1: Reproduce & Capture Evidence
1. Run `<skill_dir>/scripts/collect_env.py .` to capture the project-local interpreter, lockfile hashes, env vars, and git state.
2. Run `<skill_dir>/scripts/repro.py --expect-fail --runs 1 -- <failing_command>` (use `--runs 3` if flake is suspected) to confirm exact exit code, `signature_hash`, and `innermost_repo_frame`.
   - If the failure cannot be reproduced, STOP editing and report what environment/log evidence is missing.

## Phase 2: Trace Upstream Root Cause (Symptom != Cause)
3. Inspect the `innermost_repo_frame` **and** trace upstream callers/data flow to find where invalid state originated — do not merely silence the crashing line.
4. Check recent history on the suspect file (`git log -p -n 5 -- <file>`) and read `<skill_dir>/references/triage_checklist.md` if the bug involves environment drift, flakiness, or cross-component state.

## Phase 3: Write a Failing Regression Test First
5. Add or identify a minimal test that reproduces the root cause and **verify it fails before changing production code**.

## Phase 4: Minimal Fix, Verification & 3-Strike Stop Rule
6. Apply the smallest root-cause fix and re-run both the regression test and `<skill_dir>/scripts/repro.py -- <original_command>` to confirm exit `0`.
7. **3-Strike Stop Rule**: If three distinct hypotheses fail to resolve the failure, STOP making speculative edits. Summarize all three tested hypotheses, observed evidence, and ask the user before attempting an architectural change.

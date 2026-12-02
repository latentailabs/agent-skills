---
name: repo-context-map
description: Generate a ranked, polyglot architecture map of a codebase with detected entrypoints, build/test commands, and internal dependency fan-in before making edits. Use when onboarding to an unfamiliar repo, locating entrypoints, or tracing module dependencies across multiple files. Do NOT use when the user already named the single file to edit or asked for a security/PR audit.
---

# Repo Context Map

Build a ranked structural overview of a Python, JS/TS, Go, or Rust repository before opening raw source files.

## Workflow

1. **Run the Ranked Mapper First**:
   - Execute `scripts/map_repo.py` with a token budget (default `2200`):
     ```bash
     python3 scripts/map_repo.py . --budget 2200
     ```
   - Narrow to a subsystem or recent branch changes when working in large repos:
     ```bash
     python3 scripts/map_repo.py . --focus src/auth
     python3 scripts/map_repo.py . --changed-since origin/main
     ```
2. **Use Fan-In & Entrypoints to Guide Reads**:
   - Start with files marked `[ENTRY]` or with the highest `fan_in` count in the map, plus the detected build/test commands in the header.
   - Open only the specific line ranges needed to answer the user's question or plan edits.
3. **Report Exact Evidence**:
   - Cite exact `file:line` references from the map and opened slices; if files were omitted by `--budget`, state that explicitly and re-run with `--focus <dir>` if deeper coverage is needed.

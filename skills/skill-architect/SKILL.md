---
name: skill-architect
description: Create, refactor, lint, and trigger-test Agent Skills (SKILL.md) against the open agentskills.io specification using 3-tier progressive disclosure and explicit routing boundaries. Use when the user asks to build a new skill, convert a bloated CLAUDE.md or AGENTS.md into skills, fix a skill that never triggers, or validate a skills directory. Do NOT use for general feature coding, PR security audits, repository mapping, or debugging runtime stack traces.
---

# Skill Architect

Author, scaffold, validate, and empirically test Agent Skills (`SKILL.md`).

## Workflow

Paths to `scripts/` and `references/` below are inside this skill's folder (`<skill_dir>`, e.g. `.agents/skills/skill-architect/` or `.claude/skills/skill-architect/`). Run scripts by that full path from the repository root. `.agents/` is a hidden folder, so `rg --files` will not list it.

1. **Scaffold or Audit First**:
   - Creating a new skill? Run `<skill_dir>/scripts/new_skill.py <kebab-name> --with-script` to generate a spec-compliant skeleton.
   - Auditing an existing folder? Run `<skill_dir>/scripts/skill_lint.py <skills_dir> --strict` to catch invalid YAML, bad names, broken local refs, missing `--help`, and cross-skill description collisions.
2. **Design Using 3-Tier Progressive Disclosure**:
   - **Tier 1 (Frontmatter, `<= 150` approx tokens, `<= 1024` chars)**: Quote descriptions containing colons; include an imperative action, concrete `Use when...` trigger phrases, and an explicit `Do NOT use for...` negative boundary. Use spec fields (`allowed-tools`, `disable-model-invocation`, `paths`, `context`) when scoping tool access or isolation.
   - **Tier 2 (`SKILL.md` body, `< 500` lines)**: Concise numbered workflow steps only. Never instruct an agent to blindly skip checking what a script missed — treat deterministic scripts as a **baseline floor, not a ceiling**.
   - **Tier 3 (`scripts/` & `references/`)**: Bundle deterministic checks in `scripts/` (with `--help` and non-zero exit codes on errors/findings) and move deep lookup checklists into `references/`.
3. **Consult the Spec Rubric When Needed**:
   - Read `<skill_dir>/references/skill_rubric.md` for frontmatter spec rules, cross-tool install notes (including Windows compatibility), and eval dataset format.
4. **Verify With Lint + Trigger Evals**:
   - Run `<skill_dir>/scripts/skill_lint.py <skills_dir> --strict` and verify `0` errors/warnings.
   - Run `<skill_dir>/scripts/skill_eval.py --evals evals/triggers.jsonl --skills-dir <skills_dir> --runner dry-run` (or `--runner claude` for live recall/precision grading).

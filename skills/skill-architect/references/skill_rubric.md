# Agent Skill Engineering Rubric

## 1. Frontmatter Specification (`agentskills.io` + Claude Code / Codex)
- **Required**: `name` (lowercase kebab-case `^[a-z0-9]+(-[a-z0-9]+)*$`, `<= 64` chars, matching parent folder) and `description` (`<= 1024` chars, target `<= 150` approx tokens).
- **YAML Pitfall**: Always quote `description` if it contains `: ` (colon + space), otherwise strict YAML parsers reject the file and the skill fails to load silently.
- **Optional Control Fields**: `license`, `compatibility`, `metadata`, `allowed-tools` (restrict tool surface), `disable-model-invocation` (manual `/skill` only), `paths` (glob scoping), `context: fork` (isolated subagent execution).

## 2. Routing Description Formula
Write `description` as router code, not human marketing copy:
1. **Imperative Action**: What the skill executes or produces.
2. **Positive Triggers**: `Use when the user asks to <phrase 1>, <phrase 2>, or <phrase 3>.`
3. **Negative Boundary**: `Do NOT use for <adjacent task A>, <adjacent task B>.`
4. **Collision Check**: Run `scripts/skill_lint.py` to detect high vocabulary overlap across sibling skills.

## 3. Bundled Script Standards
- Every script must accept `--help`, exit `2` on invalid path/usage, exit `1` on blocking findings, and exit `0` when clean.
- Use relative paths inside the repo (never reject repos located under hidden parent directories like `~/.config/` or `.claude/worktrees/`).
- Treat deterministic scripts as a **baseline floor, not a ceiling**: state coverage gaps explicitly rather than telling agents not to check logic or edge cases.

## 4. Cross-Tool Layout & Eval Harness
- Canonical multi-skill repo layout: `skills/<skill-name>/SKILL.md` (installable via `npx skills add <owner>/<repo>`).
- Project-level sharing between Codex (`.agents/skills/`) and Claude Code (`.claude/skills/`): use a relative symlink on macOS/Linux (`ln -s ../.agents/skills .claude/skills`), or copy into both directories on Windows where symlinks require elevated privileges.
- Validate routing empirically with `scripts/skill_eval.py --evals evals/triggers.jsonl --runner claude`.

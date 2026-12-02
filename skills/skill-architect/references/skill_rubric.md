# Agent Skill Design Rubric (`@LatentAILabs`)

Evidence-backed rules measured live on Claude Code (Sonnet 5.5 & Haiku 5.5) and OpenAI Codex CLI:

## 1. The 3-Part Router Description Formula (`33.3% -> 100%` Recall)
Never write polite vague prose like *"Helps with code reviews and Python quality."*
Always include all 3 clauses:
- **Action**: Start with an imperative verb (*"Run `scripts/pr_scan.py` to audit..."*).
- **Positive Triggers**: `"Use when the user asks to <exact phrase 1>, <exact phrase 2>, or <exact phrase 3>."`
- **Negative Boundary**: `"Do NOT use for <adjacent task A>, <adjacent task B>, or <adjacent task C>."`

## 2. The Trusted Black-Box CLI Rule (`23.8s -> 15.4s`, `2x` Fewer Output Tokens)
When a skill bundles a deterministic script in `scripts/`, always add this sentence in `SKILL.md`:
> Treat `scripts/<tool>.py` as a trusted black-box CLI. Run it directly, trust its structured output for the rules it checks, and do NOT read the script's source code or re-grep the repo to double-check the same rules.

## 3. Lean `CLAUDE.md` Budget
- Keep `CLAUDE.md` / `AGENTS.md` under ~80 lines (build/test commands + top-level repo layout only).
- Keep each `SKILL.md` under 500 lines (target 20–80 lines).
- Push deep reference catalogs into `references/` and read them conditionally.

## 4. Zero-Drift Multi-Tool Repo Setup
- Canonical directory inside git repo: `.agents/skills/` (discovered by OpenAI Codex & `skills.sh`)
- Symlink for Claude Code project discovery: `mkdir -p .claude && ln -s ../.agents/skills .claude/skills`

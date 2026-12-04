# Latent AI Labs — Production Agent Skills (v2)

Polyglot **Agent Skills (`SKILL.md`)** for **Claude Code**, laid out so **OpenAI Codex CLI** can discover them too. Measured live in Claude Code. Each skill also ran its bundled scripts in Codex CLI and Antigravity (one run each, 4 Dec 2026). Not tested in Cursor. Built against the open [`agentskills.io`](https://agentskills.io) spec with 3-tier progressive disclosure, automated adversarial `pytest` tests, GitHub Actions CI, and a reproducible live trigger-eval harness.

Includes **`skill-architect`** — a meta-skill + scaffolder + spec linter + live trigger evaluator for building your own custom skills.

---

## One-Command Install

Install all 4 skills via the open `skills.sh` CLI:

```bash
npx skills add latentailabs/agent-skills
```

Or install a single skill:

```bash
npx skills add latentailabs/agent-skills --skill skill-architect
```

### Zero-Dependency Git + Symlink Install (Claude Code + Codex)

OpenAI Codex discovers repo skills in `.agents/skills/` while Claude Code discovers project skills in `.claude/skills/`. Keep one canonical directory and symlink on macOS/Linux (or copy into both on Windows):

```bash
git clone https://github.com/latentailabs/agent-skills.git /tmp/latent-skills
bash /tmp/latent-skills/install.sh .
```

---

## Included Skills

| Skill | Bundled Scripts | Key Production Features |
| :--- | :--- | :--- |
| **`skill-architect`** *(Meta-Skill)* | `scripts/skill_lint.py`, `scripts/new_skill.py`, `scripts/skill_eval.py` | Scaffolds spec-compliant skills, parses real YAML frontmatter, verifies kebab-case names, broken local refs, script `--help`, cross-skill description collisions, and runs live `claude -p` trigger evals (`evals/triggers.jsonl`). |
| **`pr-ship-check`** | `scripts/pr_scan.py` | **Git-diff-aware** by default (`git diff -U0` added lines only; `--staged`, `--base <ref>`, `--all`). Polyglot secrets (AWS/GitHub/Anthropic/OpenAI/Slack/PEM + high-entropy JSON/YAML/code) + Python AST (`eval`/`exec`, unsafe `yaml.load`, `subprocess shell=True`, `os.system`, SQL f-strings, `except Exception: pass`, `breakpoint`) + JS/TS (`dangerouslySetInnerHTML`, `.only()`, `debugger`) + Shell (`curl \| bash`). Auto-wraps `ruff` when installed, supports `# pr-scan: ignore[rule]`, sorts HIGH before capping, exits `1` on HIGH, and explicitly lists `coverage_gaps`. |
| **`repo-context-map`** | `scripts/map_repo.py` | **Polyglot** (Python AST, JS/TS/TSX, Go, Rust) via `git ls-files` (honors `.gitignore`). Builds a real internal dependency graph, ranks core files by fan-in centrality, detects entrypoints (`if __name__ == "__main__"`, `package.json`, `pyproject.toml`, `Dockerfile`, `Makefile`), and enforces `--budget`, `--focus`, and `--changed-since`. |
| **`bug-root-cause`** | `scripts/collect_env.py`, `scripts/repro.py` | Enforces 4-phase debugging (reproduce → trace upstream root cause → write failing regression test first → minimal fix + 3-strike stop rule). `collect_env.py` detects project-local `.venv`/Node/Go/Rust/Docker, lockfile SHA-256 hashes, env vars, and rich git state. `repro.py` runs commands `N` times to measure flake rate, stderr signature hash, and innermost in-repo stack frame. |

---

## Battle-Testing & Reproducible Verification

Every script in this repository is tested against an adversarial fixture suite (`tests/test_skills_battle.py` — `22` tests covering silent-pass bugs, hidden parent paths like `.claude/worktrees/`, false-positive resistance on `model.eval()` / `yaml.SafeLoader` / `app.run(shell=True)`, broken symlinks, binary files, diff-only hunk scanning, polyglot fan-in graphs, flake detection, BOM-prefixed YAML, and canonical linter sync).

Run all local checks yourself:

```bash
# 1. Strict agentskills.io + routing + collision lint (4/4 pass, 0 warnings)
python3 scripts/skill_lint.py skills --strict

# 2. Adversarial unit & integration battle tests (22 tests)
pytest -v tests/

# 3. Validate the 16-case trigger eval dataset (offline)
python3 skills/skill-architect/scripts/skill_eval.py --evals evals/triggers.jsonl --skills-dir skills --runner dry-run

# 4. Run live Claude Code trigger recall & precision eval (12 positive + 4 negative controls)
python3 skills/skill-architect/scripts/skill_eval.py --evals evals/triggers.jsonl --skills-dir skills --runner claude --model haiku
```

Latest live trigger eval (`evals/triggers.jsonl`, `claude:haiku`, `16` prompts across all `4` skills + `4` negative controls):
- **Recall**: `12/12` (`100%`)
- **Wrong-skill collisions**: `0/12`
- **False positives on non-skill prompts**: `0/4` (`0%`)
- **Overall accuracy**: `16/16` (`100%`)

---

## Companion Frameworks Worth Knowing

- [`anthropics/skills`](https://github.com/anthropics/skills) — Anthropic's official skill collection and `skill-creator` eval methodology.
- [`agentskills/agentskills`](https://github.com/agentskills/agentskills) — Open Agent Skills specification and `skills-ref` validator.
- [`obra/superpowers`](https://github.com/obra/superpowers) — Disciplined multi-phase workflows (`systematic-debugging`, TDD, subagent code review).

---

**By Arun Prabhakaran · [@LatentAILabs](https://www.youtube.com/@LatentAILabs)**  
[YouTube](https://www.youtube.com/@LatentAILabs) · [Hub & Articles](https://latentailabs.github.io/) · [Medium](https://medium.com/@arunp0) · [Hugging Face](https://huggingface.co/LatentAILabs) · [X](https://x.com/LatentAi_Labs) · [LinkedIn](https://www.linkedin.com/in/arunp0/)

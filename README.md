# Latent AI Labs — Production Agent Skills

Battle-tested, benchmarked **Agent Skills (`SKILL.md`)** for **Claude Code**, **OpenAI Codex CLI**, and **Cursor** — built with 3-tier progressive disclosure, explicit trigger + negative boundaries, and zero-token deterministic Python scripts.

Includes **`skill-architect`** — a meta-skill that generates, refactors, and deterministically lints your own custom skills.

---

## One-Command Install

Install all 4 skills via the open `skills.sh` CLI:

```bash
npx skills add latentailabs/agent-skills
```

Or install a single skill (for example, the meta-skill that builds and audits your own skills):

```bash
npx skills add latentailabs/agent-skills --skill skill-architect
```

### Zero-Dependency Git + Symlink Install (Claude Code + Codex Zero Drift)

OpenAI Codex discovers repo skills in `.agents/skills/` while Claude Code discovers project skills in `.claude/skills/`. Keep one canonical folder and symlink the other:

```bash
git clone https://github.com/latentailabs/agent-skills.git /tmp/latent-skills
bash /tmp/latent-skills/install.sh .
```

Or wire the symlink manually in any git repo:

```bash
mkdir -p .claude && ln -s ../.agents/skills .claude/skills
```

---

## Included Skills

| Skill | Bundled Script (`0` prompt cost) | Measured Impact | What It Does |
| :--- | :--- | :--- | :--- |
| **`skill-architect`** *(Meta-Skill)* | `scripts/skill_lint.py` | Enforces 3-part router + `<500` line budget | Generates new `SKILL.md` packs, converts bloated `CLAUDE.md` files into progressive skills, and validates them deterministically. |
| **`repo-context-map`** | `scripts/map_repo.py` | **91.6 ms** · `2,031` tok (**92.4× smaller** than 187.7K raw files) · **17% faster** live on Sonnet | Builds a complete Python AST map of classes, functions, imports, and line numbers before the agent opens raw files. |
| **`pr-ship-check`** | `scripts/pr_scan.py` | **137.1 ms** · `76` tok (**2,469× smaller**) · **23.8s → 15.4s** with trusted black-box rule | Scans Python repos for hardcoded secrets, unsafe `eval()`/`exec()`, `shell=True`, and bare `except:`. Loads `references/severity_rules.md` only on findings. |
| **`bug-root-cause`** | `scripts/collect_env.py` | **73.8 ms** · `58` tok · **0/3 → 3/3** live trigger recall | Captures a compact git/runtime snapshot, enforces reproducing failures before editing, and blocks style-review false triggers. |

---

## Live Benchmark Results (Claude Code & Codex CLI)

All numbers below were measured on real production skills (`43` installed skills, `tiktoken cl100k_base`) and a real `43`-file (`14,296`-line) Python codebase:

- **Progressive Disclosure (`43` real skills)**:
  - All docs pasted in `CLAUDE.md`: **`880,519` tokens** (`4.4×` a 200K context window)
  - Skill bodies only pasted in `CLAUDE.md`: **`91,375` tokens** (`45.7%` of a 200K window)
  - Tier 1 YAML headers (`SKILL.md` startup): **`5,923` tokens** (**`148.7×` leaner**)
- **Live Claude Code Sonnet 5.5 PR Audit (`43`-file repo)**:
  - Bloated `CLAUDE.md`: **`$0.7852`** · `721,496` context tokens · `25.0s`
  - Naive Skill (agent re-read script & re-grepped): **`$0.1383`** · `23.8s` · `2,290` output tokens
  - Skill + **Trusted Black-Box CLI Rule**: **`$0.1118`** (**`7.0×` cheaper**) · **`15.4s`** (**`35%` faster**) · `1,044` output tokens (caught a real built-in `eval()` bug at `make_film.py:104`).
- **Live Claude Code Trigger Recall (`24` live runs across `12` prompts)**:
  - Vague descriptions: **`3/9` (`33.3%`)** — `6` silent misses (`bug-root-cause`: `0/3`)
  - 3-part trigger + negative boundary: **`9/9` (`100%`)** · `0/3` false triggers (`50% → 100%` overall accuracy).

---

## Validate Your Own Skills

Run the deterministic skill linter locally or in CI:

```bash
python3 scripts/skill_lint.py skills/
```

Checks enforced: valid YAML frontmatter, kebab-case name matching directory, description length, explicit trigger clause, explicit negative boundary (`Do NOT use for...`), `< 500` line body limit, and valid `scripts/` & `references/` paths.

---

**By Arun Prabhakaran · [@LatentAILabs](https://www.youtube.com/@LatentAILabs)**  
[YouTube](https://www.youtube.com/@LatentAILabs) · [Hub & Articles](https://latentailabs.github.io/) · [Medium](https://medium.com/@arunp0) · [Hugging Face](https://huggingface.co/LatentAILabs) · [X](https://x.com/LatentAi_Labs) · [LinkedIn](https://www.linkedin.com/in/arunp0/)

#!/usr/bin/env python3
"""Deterministic Agent Skills linter (`SKILL.md` validator).

Audits any `.agents/skills` or `.claude/skills` directory against production best practices:
1. Valid YAML frontmatter with `name` (matching folder name) and `description` (<= 1,024 chars).
2. Explicit trigger clause (`Use when...`, `Use for...`, `Applies when...`, `Triggers on...`).
3. Explicit negative boundary (`Do NOT use for...`, `Not for...`, `Does not cover...`).
4. Body length discipline (`<= 500` lines; heavy docs offloaded to `references/`).
5. Token budget summary (`cl100k_base` if `tiktoken` is installed, else char/4 estimate).
"""
import glob
import json
import os
import re
import sys
from pathlib import Path

try:
    import tiktoken
    _ENC = tiktoken.get_encoding("cl100k_base")
    def count_tokens(s: str) -> int:
        return len(_ENC.encode(s, disallowed_special=()))
except Exception:
    def count_tokens(s: str) -> int:
        return max(1, round(len(s) / 4))

TRIGGER_RE = re.compile(r"\b(use when|use whenever|use for|applies when|triggers on|activates when)\b", re.I)
BOUNDARY_RE = re.compile(r"\b(do not|don't|not for|not applicable|does not cover)\b", re.I)


def parse_frontmatter(txt: str):
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", txt, re.S)
    if not m:
        return None, txt
    return m.group(1), m.group(2)


def lint_skill(skill_md: Path) -> dict:
    sdir = skill_md.parent
    folder = sdir.name
    txt = skill_md.read_text(encoding="utf-8", errors="ignore")
    lines = txt.splitlines()
    fm, body = parse_frontmatter(txt)
    issues = []

    if fm is None:
        issues.append("missing-frontmatter")
        desc = ""
        name = ""
    else:
        nm = re.search(r"(?m)^name:\s*([^\n]+)$", fm)
        name = nm.group(1).strip().strip("\"'") if nm else ""
        if not name:
            issues.append("missing-name")
        elif name != folder:
            issues.append(f"name-mismatch({name}!={folder})")

        dm = re.search(r"(?ms)^description:\s*(.*?)(?=^[a-zA-Z0-9_-]+:\s|\Z)", fm)
        desc = dm.group(1).strip() if dm else ""
        desc = re.sub(r"^[>|]-?\s*", "", desc)
        desc_flat = " ".join(desc.split())
        if not desc_flat:
            issues.append("missing-description")
        else:
            if len(desc_flat) > 1024:
                issues.append(f"description-over-1024-chars({len(desc_flat)})")
            if not TRIGGER_RE.search(desc_flat):
                issues.append("missing-trigger-clause")
            if not BOUNDARY_RE.search(desc_flat):
                issues.append("missing-negative-boundary")

    if len(lines) > 500:
        issues.append(f"body-over-500-lines({len(lines)})")

    return {
        "skill": folder,
        "lines": len(lines),
        "frontmatter_tokens": count_tokens(fm or ""),
        "body_tokens": count_tokens(body),
        "ok": len(issues) == 0,
        "issues": issues,
    }


def main():
    target = Path(sys.argv[1] if len(sys.argv) > 1 else ".agents/skills").resolve()
    skill_files = sorted(target.glob("*/SKILL.md"))
    if not skill_files and (target / "SKILL.md").is_file():
        skill_files = [target / "SKILL.md"]
    results = [lint_skill(p) for p in skill_files]
    passed = sum(1 for r in results if r["ok"])
    report = {
        "target": str(target),
        "total_skills": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "stage1_frontmatter_tokens": sum(r["frontmatter_tokens"] for r in results),
        "total_body_tokens": sum(r["body_tokens"] for r in results),
        "skills": results,
    }
    if "--json" in sys.argv:
        print(json.dumps(report, indent=2))
    else:
        print(f"Skill Lint: {passed}/{len(results)} passed | Stage 1: {report['stage1_frontmatter_tokens']:,d} tok | Bodies: {report['total_body_tokens']:,d} tok")
        for r in results:
            status = "PASS" if r["ok"] else "WARN"
            extra = "" if r["ok"] else " -> " + ", ".join(r["issues"])
            print(f"  [{status}] {r['skill']:30s} ({r['lines']:3d}L, fm:{r['frontmatter_tokens']:3d}t, body:{r['body_tokens']:4d}t){extra}")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()

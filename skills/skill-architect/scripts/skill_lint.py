#!/usr/bin/env python3
"""Spec-compliant Agent Skills linter (agentskills.io + Claude Code / Codex / Cursor).

Checks:
- Non-empty directory & valid paths (exit 2 on missing path or 0 skills found).
- UTF-8 BOM safe (`utf-8-sig`) real YAML frontmatter parsing (catches unquoted `Foo: bar`).
- `name`: lowercase kebab-case `^[a-z0-9]+(-[a-z0-9]+)*$`, <= 64 chars, matches parent folder.
- Known frontmatter keys (`name`, `description`, `license`, `compatibility`, `metadata`,
  `allowed-tools`, `disable-model-invocation`, `paths`, `context`).
- `description`: <= 1024 chars (error), <= 150 approx Stage-1 tokens (warn), concrete action +
  positive trigger clause + negative boundary check (warn, non-trivial phrasing).
- Body-only line count <= 500 lines (excluding frontmatter).
- Broken local references: verifies every `scripts/...` and `references/...` path cited in
  `SKILL.md` actually exists on disk.
- Bundled `.py` scripts compile cleanly (`py_compile`) and accept `--help`.
- Cross-skill description overlap / routing collision warning across skills in the directory.
"""
import argparse
import json
import py_compile
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RESERVED_NAMES = {"all", "default", "skill", "skills", "system", "admin", "root"}
ALLOWED_KEYS = {
    "name", "description", "license", "compatibility", "metadata",
    "allowed-tools", "disable-model-invocation", "paths", "context",
}
TRIGGER_RE = re.compile(r"\b(use (?:when|whenever|for)|triggers? on|activates? when|apply when|invoke when)\b", re.I)
NEGATIVE_RE = re.compile(r"\b(do not use|not for|never use for|does not cover|skip when)\b", re.I)
LOCAL_PATH_RE = re.compile(r"`((?:scripts|references|assets)/[A-Za-z0-9_.\-/]+)`")
STOPWORDS = {
    "a", "an", "and", "or", "the", "to", "for", "of", "in", "on", "with", "when", "use", "user",
    "asks", "do", "not", "is", "are", "from", "into", "by", "this", "that", "your", "before", "only",
}


def approx_tokens(s: str) -> int:
    return max(1, len(s) // 4) if s else 0


def parse_frontmatter(text: str) -> Tuple[Optional[dict], str, List[str]]:
    """Return (frontmatter_dict | None, body_text, errors)."""
    if not text.startswith("---"):
        return None, text, ["missing-frontmatter"]
    lines = text.splitlines()
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return None, text, ["unclosed-frontmatter"]

    fm_raw = "\n".join(lines[1:end_idx])
    body = "\n".join(lines[end_idx + 1 :])

    if yaml is not None:
        try:
            parsed = yaml.safe_load(fm_raw)
        except Exception as e:
            return None, body, [f"invalid-yaml: {str(e).splitlines()[0]}"]
        if not isinstance(parsed, dict):
            return None, body, ["frontmatter-not-mapping"]
        return parsed, body, []

    # Strict fallback parser when PyYAML is absent: catches unquoted `key: foo: bar`!
    data: Dict[str, object] = {}
    i = 0
    fm_lines = fm_raw.splitlines()
    while i < len(fm_lines):
        ln = fm_lines[i]
        if not ln.strip() or ln.strip().startswith("#"):
            i += 1
            continue
        if ln[0].isspace():
            return None, body, [f"invalid-yaml: unexpected indentation at line {i + 2}"]
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$", ln)
        if not m:
            return None, body, [f"invalid-yaml: malformed key line {i + 2}"]
        k, v = m.group(1), m.group(2).strip()
        if v in ("|", ">", "|-", ">-", "|+", ">+"):
            block = []
            i += 1
            while i < len(fm_lines) and (fm_lines[i].startswith((" ", "\t")) or not fm_lines[i].strip()):
                block.append(fm_lines[i].strip())
                i += 1
            data[k] = " ".join(b for b in block if b)
            continue
        # Detect unquoted value containing `: ` (standard YAML mapping syntax error)
        if v and not ((v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'"))):
            if ": " in v:
                return None, body, [f"invalid-yaml: unquoted colon in `{k}` (wrap value in quotes)"]
        data[k] = v.strip("\"'")
        i += 1
    return data, body, []


def content_words(text: str) -> Set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower()) if w not in STOPWORDS}


def lint_skill(skill_dir: Path, max_stage1_tok: int, check_scripts: bool) -> dict:
    errors: List[str] = []
    warnings: List[str] = []
    sm = skill_dir / "SKILL.md"
    if not sm.is_file():
        return {"dir": skill_dir.name, "errors": ["missing-SKILL.md"], "warnings": [], "stage1_approx_tok": 0, "body_lines": 0, "desc_words": set()}

    text = sm.read_text(encoding="utf-8-sig", errors="replace")
    fm, body, fm_errs = parse_frontmatter(text)
    errors.extend(fm_errs)

    name = ""
    desc = ""
    if fm is not None:
        unknown = sorted(set(fm.keys()) - ALLOWED_KEYS)
        if unknown:
            warnings.append(f"unknown-frontmatter-keys:{','.join(unknown)}")

        raw_name = fm.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            errors.append("missing-name")
        else:
            name = raw_name.strip()
            if not NAME_RE.match(name) or len(name) > 64:
                errors.append(f"invalid-name:{name}")
            if name in RESERVED_NAMES:
                errors.append(f"reserved-name:{name}")
            if name != skill_dir.name:
                errors.append(f"name-dir-mismatch:{name}!={skill_dir.name}")

        raw_desc = fm.get("description")
        if not isinstance(raw_desc, str) or not raw_desc.strip():
            errors.append("missing-description")
        else:
            desc = raw_desc.strip()
            if len(desc) > 1024:
                errors.append(f"description-over-1024-chars:{len(desc)}")
            if len(desc) < 40:
                warnings.append(f"description-too-short:{len(desc)}c")
            if not TRIGGER_RE.search(desc):
                warnings.append("missing-trigger-clause")
            else:
                # Ensure trigger clause has substantive words after it (anti-Goodhart)
                after_trig = TRIGGER_RE.split(desc, maxsplit=1)[-1]
                if len(content_words(after_trig.split(".")[0])) < 3:
                    warnings.append("weak-trigger-clause")
            if not NEGATIVE_RE.search(desc):
                warnings.append("missing-negative-boundary")
            else:
                after_neg = NEGATIVE_RE.split(desc, maxsplit=1)[-1]
                if len(content_words(after_neg)) < 2:
                    warnings.append("weak-negative-boundary")

    body_lines = len(body.strip().splitlines()) if body.strip() else 0
    if body_lines > 500:
        errors.append(f"body-over-500-lines:{body_lines}")
    if body_lines == 0:
        errors.append("empty-body")

    stage1_tok = approx_tokens(f"{name}\n{desc}")
    if stage1_tok > max_stage1_tok:
        warnings.append(f"stage1-over-budget:{stage1_tok}>{max_stage1_tok}")

    # Verify every local path referenced in SKILL.md exists on disk
    for rel_ref in sorted(set(LOCAL_PATH_RE.findall(body))):
        if "<" in rel_ref or ">" in rel_ref or "*" in rel_ref or "..." in rel_ref:
            continue
        target = skill_dir / rel_ref
        if not target.exists():
            errors.append(f"broken-local-ref:{rel_ref}")

    # Verify bundled Python scripts compile and support --help
    scripts_dir = skill_dir / "scripts"
    if check_scripts and scripts_dir.is_dir():
        for py in sorted(scripts_dir.glob("*.py")):
            try:
                py_compile.compile(str(py), doraise=True)
            except py_compile.PyCompileError as e:
                errors.append(f"script-syntax-error:{py.name}:{e.msg}")
                continue
            try:
                r = subprocess.run([sys.executable, str(py), "--help"], capture_output=True, text=True, timeout=5)
                if r.returncode != 0:
                    warnings.append(f"script-missing-help:{py.name}")
            except Exception:
                warnings.append(f"script-help-failed:{py.name}")

    return {
        "dir": skill_dir.name,
        "name": name or skill_dir.name,
        "errors": errors,
        "warnings": warnings,
        "stage1_approx_tok": stage1_tok,
        "body_lines": body_lines,
        "desc_words": content_words(desc),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate Agent Skills against agentskills.io & routing quality rules.")
    ap.add_argument("skills_dir", nargs="?", default="skills", help="Directory containing skill folders (default: skills)")
    ap.add_argument("--strict", action="store_true", help="Treat warnings as failures (exit 1)")
    ap.add_argument("--max-stage1-tokens", type=int, default=150, help="Approx Stage-1 token warning budget per skill (default: 150)")
    ap.add_argument("--no-script-check", action="store_true", help="Skip py_compile / --help checks on bundled scripts")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    root = Path(args.skills_dir).resolve()
    if not root.exists() or not root.is_dir():
        msg = f"ERROR: skills directory does not exist: {args.skills_dir}"
        print(json.dumps({"error": msg}) if args.json else msg, file=sys.stderr)
        return 2

    # Allow passing either a single skill directory or a collection directory
    if (root / "SKILL.md").is_file():
        skill_dirs = [root]
    else:
        skill_dirs = sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith(".") and (d / "SKILL.md").is_file())

    if not skill_dirs:
        msg = f"ERROR: 0 skills found in {args.skills_dir}"
        print(json.dumps({"error": msg}) if args.json else msg, file=sys.stderr)
        return 2

    results = [lint_skill(d, args.max_stage1_tokens, not args.no_script_check) for d in skill_dirs]

    # Cross-skill description collision check (Jaccard overlap on positive description words)
    collisions = []
    for i in range(len(results)):
        for j in range(i + 1, len(results)):
            a, b = results[i], results[j]
            wa, wb = a["desc_words"], b["desc_words"]
            if wa and wb:
                jacc = len(wa & wb) / len(wa | wb)
                if jacc >= 0.42:
                    msg = f"high-description-overlap:{a['name']}<->{b['name']}({jacc:.2f})"
                    collisions.append(msg)
                    a["warnings"].append(msg)
                    b["warnings"].append(msg)

    err_skills = sum(1 for r in results if r["errors"])
    warn_skills = sum(1 for r in results if r["warnings"])
    total_stage1 = sum(r["stage1_approx_tok"] for r in results)

    if args.json:
        clean_res = [{k: v for k, v in r.items() if k != "desc_words"} for r in results]
        print(json.dumps({
            "skills_checked": len(results),
            "error_count": sum(len(r["errors"]) for r in results),
            "warning_count": sum(len(r["warnings"]) for r in results),
            "approx_stage1_tokens_total": total_stage1,
            "collisions": collisions,
            "results": clean_res,
        }, indent=2))
    else:
        print(f"Skill Lint: {len(results) - err_skills}/{len(results)} valid | warnings: {warn_skills} | approx Stage-1: ~{total_stage1} tok")
        for r in results:
            status = "FAIL" if r["errors"] else ("WARN" if r["warnings"] else "PASS")
            issues = [f"ERR:{e}" for e in r["errors"]] + [f"WARN:{w}" for w in r["warnings"]]
            suffix = " | " + ", ".join(issues) if issues else ""
            print(f"  [{status}] {r['name']:28s} ({r['body_lines']:3d} bodyL, ~{r['stage1_approx_tok']:3d}t){suffix}")

    if err_skills > 0:
        return 1
    if args.strict and warn_skills > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

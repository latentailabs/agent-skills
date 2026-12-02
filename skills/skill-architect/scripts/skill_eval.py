#!/usr/bin/env python3
"""Reproducible trigger-accuracy evaluation harness for Agent Skills.

Reads a JSONL dataset (`{"prompt": "...", "expected_skill": "<name>" | null}`) and either:
- `--dry-run`: validates dataset schema & checks every expected skill exists in `--skills-dir`.
- Live mode (`--runner claude`): invokes `claude -p` on each prompt with the skill catalog
  and measures Recall, Precision, False Positive Rate, and exact Confusion Pairs.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional


def load_catalog(skills_dir: Path) -> Dict[str, str]:
    catalog: Dict[str, str] = {}
    for sm in sorted(skills_dir.glob("*/SKILL.md")):
        txt = sm.read_text(encoding="utf-8-sig", errors="replace")
        if txt.startswith("---"):
            parts = txt.split("---", 2)
            if len(parts) >= 3:
                catalog[sm.parent.name] = parts[1].strip()
    return catalog


def run_claude_router(prompt: str, catalog: Dict[str, str], model: str) -> Optional[str]:
    cat_lines = [f"- {name}:\n  {fm.replace(chr(10), ' | ')}" for name, fm in catalog.items()]
    sys_prompt = (
        "You are an Agent Skill router. Given the available skills below and a user prompt, "
        "reply with ONLY a single JSON object: {\"skill\": \"<exact_skill_name_or_null>\"}.\n"
        "Select a skill ONLY if its description clearly matches the prompt and does NOT violate its negative boundary.\n\n"
        "Available skills:\n" + "\n".join(cat_lines)
    )
    cmd = [
        "claude", "-p", f"User prompt: {prompt}",
        "--append-system-prompt", sys_prompt,
        "--model", model,
        "--tools", "",
        "--permission-mode", "bypassPermissions",
        "--no-session-persistence",
        "--output-format", "text",
    ]
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=45)
    raw = (r.stdout or "").strip()
    # Extract JSON object from response
    s = raw.find("{")
    e = raw.rfind("}")
    if s != -1 and e != -1 and e > s:
        try:
            obj = json.loads(raw[s : e + 1])
            val = obj.get("skill")
            return None if (val is None or str(val).lower() in ("null", "none", "")) else str(val)
        except Exception:
            pass
    for name in catalog:
        if name in raw:
            return name
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Evaluate Agent Skill trigger recall & precision.")
    ap.add_argument("--evals", default="evals/triggers.jsonl", help="Path to JSONL eval dataset")
    ap.add_argument("--skills-dir", default="skills", help="Directory containing skill folders")
    ap.add_argument("--runner", choices=["dry-run", "claude"], default="dry-run", help="Execution mode (default: dry-run)")
    ap.add_argument("--model", default="haiku", help="Claude model for live routing eval (default: haiku)")
    args = ap.parse_args()

    skills_dir = Path(args.skills_dir).resolve()
    evals_path = Path(args.evals).resolve()
    if not skills_dir.is_dir():
        print(json.dumps({"error": f"skills_dir not found: {args.skills_dir}"}), file=sys.stderr)
        return 2
    if not evals_path.is_file():
        print(json.dumps({"error": f"evals file not found: {args.evals}"}), file=sys.stderr)
        return 2

    catalog = load_catalog(skills_dir)
    if not catalog:
        print(json.dumps({"error": f"0 skills found in {args.skills_dir}"}), file=sys.stderr)
        return 2

    cases: List[dict] = []
    for i, line in enumerate(evals_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        exp = item.get("expected_skill")
        if exp is not None and exp not in catalog:
            print(json.dumps({"error": f"Line {i}: unknown expected_skill '{exp}'"}), file=sys.stderr)
            return 2
        cases.append(item)

    if args.runner == "dry-run":
        pos = sum(1 for c in cases if c.get("expected_skill") is not None)
        neg = len(cases) - pos
        print(json.dumps({
            "mode": "dry-run",
            "skills": sorted(catalog.keys()),
            "total_cases": len(cases),
            "positive_cases": pos,
            "negative_cases": neg,
            "valid": True,
        }, indent=2))
        return 0

    if not shutil.which("claude"):
        print(json.dumps({"error": "`claude` CLI not found on PATH"}), file=sys.stderr)
        return 2

    tp = fn = fp = tn = wrong_skill = 0
    failures = []
    for idx, c in enumerate(cases, 1):
        exp = c.get("expected_skill")
        pred = run_claude_router(c["prompt"], catalog, args.model)
        if exp is None:
            if pred is None:
                tn += 1
            else:
                fp += 1
                failures.append({"case": idx, "type": "false_positive", "expected": None, "got": pred, "prompt": c["prompt"]})
        else:
            if pred == exp:
                tp += 1
            elif pred is None:
                fn += 1
                failures.append({"case": idx, "type": "silent_miss", "expected": exp, "got": None, "prompt": c["prompt"]})
            else:
                wrong_skill += 1
                failures.append({"case": idx, "type": "wrong_skill", "expected": exp, "got": pred, "prompt": c["prompt"]})

    pos_total = tp + fn + wrong_skill
    neg_total = tn + fp
    recall = round(tp / pos_total, 4) if pos_total else 1.0
    precision = round(tp / (tp + fp + wrong_skill), 4) if (tp + fp + wrong_skill) else 1.0
    acc = round((tp + tn) / len(cases), 4) if cases else 1.0

    summary = {
        "mode": f"claude:{args.model}",
        "total_cases": len(cases),
        "tp": tp, "fn": fn, "wrong_skill": wrong_skill, "tn": tn, "fp": fp,
        "recall": recall,
        "precision": precision,
        "accuracy": acc,
        "failures": failures,
    }
    print(json.dumps(summary, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())

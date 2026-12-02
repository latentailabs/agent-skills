#!/usr/bin/env python3
"""Scaffold a spec-compliant Agent Skill directory that passes `skill_lint.py --strict`."""
import argparse
import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

SKILL_TEMPLATE = """---
name: {name}
description: {action} Use when the user asks to {triggers}. Do NOT use for {negative}.
---

# {title}

## Workflow

1. **Gather Deterministic Context First**:
   - Run `{script_line}` to inspect the target without wasting context tokens.
2. **Execute Targeted Steps**:
   - Apply the minimum verified change needed for the user's request.
   - Consult `references/checklist.md` only when edge cases or blockers arise.
3. **Verify Before Finishing**:
   - Confirm tests/checks pass and state explicitly what was and was not verified.
"""

SCRIPT_TEMPLATE = '''#!/usr/bin/env python3
"""Deterministic helper script for {name}."""
import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Helper CLI for {name}.")
    ap.add_argument("target", nargs="?", default=".", help="Target path (default: .)")
    args = ap.parse_args()
    p = Path(args.target).resolve()
    if not p.exists():
        print(json.dumps({{"error": f"Path not found: {{args.target}}"}}))
        return 2
    print(json.dumps({{"skill": "{name}", "target": str(p), "ok": True}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def main() -> int:
    ap = argparse.ArgumentParser(description="Scaffold a spec-compliant Agent Skill folder.")
    ap.add_argument("name", help="Kebab-case skill name (e.g. sql-migration-check)")
    ap.add_argument("--out", default="skills", help="Parent skills directory (default: skills)")
    ap.add_argument("--action", default="Run deterministic checks and report actionable file:line findings.", help="Imperative action sentence")
    ap.add_argument("--triggers", default="audit or validate this workflow before shipping", help="Positive trigger phrases")
    ap.add_argument("--negative", default="unrelated coding tasks or general architecture Q&A", help="Explicit negative boundary")
    ap.add_argument("--with-script", action="store_true", help="Include a starter Python CLI in scripts/run.py")
    args = ap.parse_args()

    if not NAME_RE.match(args.name) or len(args.name) > 64:
        print(f"ERROR: invalid skill name '{args.name}' (must be lowercase kebab-case <= 64 chars)", file=sys.stderr)
        return 2

    sdir = Path(args.out) / args.name
    if sdir.exists():
        print(f"ERROR: skill directory already exists: {sdir}", file=sys.stderr)
        return 2

    (sdir / "references").mkdir(parents=True, exist_ok=True)
    title = " ".join(w.capitalize() for w in args.name.split("-"))
    script_line = "python3 scripts/run.py ." if args.with_script else "the relevant repository check command"

    (sdir / "SKILL.md").write_text(
        SKILL_TEMPLATE.format(
            name=args.name,
            title=title,
            action=args.action,
            triggers=args.triggers,
            negative=args.negative,
            script_line=script_line,
        ),
        encoding="utf-8",
    )
    (sdir / "references" / "checklist.md").write_text(
        f"# {title} Checklist\n\n- Document domain-specific edge cases and remediation steps here.\n",
        encoding="utf-8",
    )
    if args.with_script:
        (sdir / "scripts").mkdir(parents=True, exist_ok=True)
        (sdir / "scripts" / "run.py").write_text(SCRIPT_TEMPLATE.format(name=args.name), encoding="utf-8")

    print(f"Created skill scaffold: {sdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

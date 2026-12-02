#!/usr/bin/env python3
"""Deterministic pre-PR Python code scanner (AST + regex).
Catches mechanical reliability & security smells in milliseconds without spending LLM tokens reading clean files.
"""
import ast
import json
import re
import sys
from pathlib import Path

SECRET_RE = re.compile(r"""(?:api[_-]?key|secret|token|password)\s*=\s*["'][A-Za-z0-9_\-]{12,}["']""", re.I)


def scan_file(path: Path, root: Path) -> list:
    findings = []
    rel = path.relative_to(root).as_posix()
    src = path.read_text(encoding="utf-8", errors="ignore")

    for i, line in enumerate(src.splitlines(), 1):
        if SECRET_RE.search(line):
            findings.append({"severity": "HIGH", "rule": "hardcoded-secret", "loc": f"{rel}:{i}"})

    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as e:
        findings.append({"severity": "HIGH", "rule": "syntax-error", "loc": f"{rel}:{e.lineno}"})
        return findings

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append({"severity": "MEDIUM", "rule": "bare-except", "loc": f"{rel}:{node.lineno}"})
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in ("eval", "exec"):
                findings.append({"severity": "HIGH", "rule": f"unsafe-{fn.id}", "loc": f"{rel}:{node.lineno}"})
            fn_name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if fn_name in ("run", "Popen", "call", "check_output"):
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        findings.append({"severity": "HIGH", "rule": "subprocess-shell-true", "loc": f"{rel}:{node.lineno}"})
            if isinstance(fn, ast.Attribute) and fn.attr == "load" and isinstance(fn.value, ast.Name) and fn.value.id == "yaml":
                findings.append({"severity": "HIGH", "rule": "unsafe-yaml-load", "loc": f"{rel}:{node.lineno}"})
    return findings


def main():
    target = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    files = [target] if target.is_file() else sorted(
        p for p in target.rglob("*.py")
        if not any(part.startswith(".") or part in ("__pycache__", "venv", ".venv") for part in p.parts)
    )
    all_findings = []
    for f in files:
        all_findings.extend(scan_file(f, target if target.is_dir() else target.parent))
    summary = {
        "files_scanned": len(files),
        "total_findings": len(all_findings),
        "high_count": sum(1 for x in all_findings if x["severity"] == "HIGH"),
        "medium_count": sum(1 for x in all_findings if x["severity"] == "MEDIUM"),
        "findings": all_findings[:30],
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

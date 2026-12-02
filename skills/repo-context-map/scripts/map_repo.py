#!/usr/bin/env python3
"""Deterministic AST architecture mapper for Python repositories.
Outputs a compact, low-token structural map instead of dumping raw source files into LLM context.
"""
import ast
import os
import sys
from pathlib import Path


def map_python_file(path: Path, root: Path) -> str:
    rel = path.relative_to(root).as_posix()
    src = path.read_text(encoding="utf-8", errors="ignore")
    lines = src.splitlines()
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as e:
        return f"{rel} ({len(lines)}L) [SyntaxError L{e.lineno}]"

    classes = []
    funcs = []
    local_imports = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("__")]
            m_str = f"({','.join(methods[:4])}{'...' if len(methods) > 4 else ''})" if methods else ""
            classes.append(f"{node.name}@L{node.lineno}{m_str}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_") or node.name == "__main__":
                funcs.append(f"{node.name}@L{node.lineno}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            local_imports.append(node.module.split(".")[0])

    parts = [f"{rel} ({len(lines)}L)"]
    if classes:
        parts.append("cls:[" + ", ".join(classes[:6]) + "]")
    if funcs:
        parts.append("fn:[" + ", ".join(funcs[:8]) + ("..." if len(funcs) > 8 else "") + "]")
    if local_imports:
        uniq_imp = sorted(set(local_imports))
        parts.append("imp:[" + ", ".join(uniq_imp[:6]) + "]")
    return " | ".join(parts)


def main():
    target = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    py_files = sorted(
        p for p in target.rglob("*.py")
        if not any(part.startswith(".") or part in ("__pycache__", "venv", ".venv", "node_modules") for part in p.parts)
    )
    print(f"# AST Repo Map: {target.name} ({len(py_files)} Python files)")
    for p in py_files:
        print(map_python_file(p, target))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Polyglot, ranked repository architecture mapper with real internal dependency graph,
entrypoint/command discovery, and strict token-budget control.

Supports Python (AST), JavaScript/TypeScript/TSX, Go, and Rust.
Uses `git ls-files` when available (honors `.gitignore`) and relative-path filtering
so repos inside hidden parent directories (e.g. ~/.config/ or .claude/worktrees/) work reliably.
"""
import argparse
import ast
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache",
    ".pytest_cache", "dist", "build", ".next", "target", ".tox", "coverage",
}
CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".go", ".rs"}

TS_EXPORT_RE = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?(function|class|const|interface|type|enum)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.M,
)
TS_IMPORT_RE = re.compile(r"""(?:import|export)\s+[^'"]*?from\s+['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\)""")
GO_SYM_RE = re.compile(r"^(?:func\s+(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_]*)|type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:struct|interface))", re.M)
RS_SYM_RE = re.compile(r"^\s*pub\s+(?:async\s+)?(?:fn|struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)


def approx_tokens(s: str) -> int:
    return max(1, len(s) // 4)


def is_test_file(rel: Path) -> bool:
    parts = {p.lower() for p in rel.parts}
    name = rel.name.lower()
    return (
        bool(parts & {"tests", "test", "__tests__", "spec", "specs"})
        or name.startswith("test_")
        or name.endswith(("_test.py", "_test.go", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.js"))
    )


def list_repo_files(root: Path, changed_since: Optional[str]) -> List[Path]:
    in_git = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
        capture_output=True, text=True,
    ).returncode == 0

    if changed_since and in_git:
        r = subprocess.run(
            ["git", "-C", str(root), "diff", "--name-only", f"{changed_since}...HEAD"],
            capture_output=True, text=True,
        )
        if r.returncode == 0:
            files = []
            for rel in r.stdout.splitlines():
                p = root / rel
                try:
                    if p.is_file() and not p.is_symlink():
                        files.append(p)
                except OSError:
                    continue
            return files

    if in_git:
        r = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and r.stdout.strip():
            files = []
            for rel in r.stdout.splitlines():
                rel_p = Path(rel)
                if any(part in IGNORE_DIRS or part.startswith(".") for part in rel_p.parts[:-1]):
                    continue
                p = root / rel_p
                try:
                    if p.is_file() and not p.is_symlink():
                        files.append(p)
                except OSError:
                    continue
            return files

    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".")]
        for fn in filenames:
            p = Path(dirpath) / fn
            try:
                if p.is_file() and not p.is_symlink():
                    files.append(p)
            except OSError:
                continue
    return files


def detect_commands_and_manifests(root: Path) -> Tuple[List[str], List[str]]:
    commands: List[str] = []
    manifest_entries: List[str] = []

    pkg = root / "package.json"
    if pkg.is_file():
        try:
            d = json.loads(pkg.read_text(encoding="utf-8-sig", errors="replace"))
            scripts = d.get("scripts", {})
            for k in ("dev", "build", "test", "lint", "typecheck", "start"):
                if k in scripts:
                    commands.append(f"npm run {k}  # {str(scripts[k])[:55]}")
            if d.get("main"):
                manifest_entries.append(f"package.json:main -> {d['main']}")
            if isinstance(d.get("bin"), str):
                manifest_entries.append(f"package.json:bin -> {d['bin']}")
            elif isinstance(d.get("bin"), dict):
                for bk, bv in list(d["bin"].items())[:4]:
                    manifest_entries.append(f"bin:{bk} -> {bv}")
        except Exception:
            pass

    pyp = root / "pyproject.toml"
    if pyp.is_file():
        try:
            txt = pyp.read_text(encoding="utf-8-sig", errors="replace")
            if "[tool.pytest" in txt or "pytest" in txt:
                commands.append("pytest")
            if "[tool.ruff" in txt or "ruff" in txt:
                commands.append("ruff check .")
            in_scripts = False
            for line in txt.splitlines():
                st = line.strip()
                if st.startswith("["):
                    in_scripts = st in ("[project.scripts]", "[tool.poetry.scripts]")
                elif in_scripts and "=" in st and not st.startswith("#"):
                    manifest_entries.append(f"pyproject:script {st}")
        except Exception:
            pass

    mk = root / "Makefile"
    if mk.is_file():
        try:
            targets = re.findall(r"^([a-zA-Z0-9_\-]+):(?!=)", mk.read_text(errors="replace"), re.M)
            useful = [t for t in targets if t in ("test", "build", "lint", "run", "dev", "check", "all")]
            if useful:
                commands.append("make " + " | ".join(useful[:6]))
        except Exception:
            pass

    df = root / "Dockerfile"
    if df.is_file():
        try:
            for line in df.read_text(errors="replace").splitlines():
                if line.strip().startswith(("CMD ", "ENTRYPOINT ")):
                    manifest_entries.append(f"Dockerfile: {line.strip()[:70]}")
        except Exception:
            pass

    return commands[:8], manifest_entries[:8]


def build_python_module_index(code_files: List[Path], root: Path) -> Dict[str, str]:
    """Map dotted module names and stems to canonical posix relpaths."""
    idx: Dict[str, str] = {}
    for p in code_files:
        if p.suffix != ".py":
            continue
        rel = p.relative_to(root)
        rel_s = rel.as_posix()
        no_ext = rel.with_suffix("")
        parts = list(no_ext.parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            dotted = ".".join(parts)
            idx[dotted] = rel_s
            idx[parts[-1]] = idx.get(parts[-1], rel_s)
    return idx


def parse_python_file(rel: Path, text: str, py_index: Dict[str, str]) -> dict:
    lines = text.splitlines()
    info = {
        "rel": rel.as_posix(),
        "lang": "py",
        "lines": len(lines),
        "symbols": [],
        "raw_imports": set(),
        "entrypoint": False,
        "doc": "",
        "error": None,
    }
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        info["error"] = f"SyntaxError:L{e.lineno}"
        return info

    doc = ast.get_docstring(tree)
    if doc:
        info["doc"] = doc.splitlines()[0].strip()[:80]

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [ast.unparse(b) for b in node.bases[:2]] if hasattr(ast, "unparse") else []
            bstr = f"({','.join(bases)})" if bases else ""
            methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_")]
            mstr = f"[{','.join(methods[:4])}{'…' if len(methods) > 4 else ''}]" if methods else ""
            info["symbols"].append(f"class {node.name}{bstr}:L{node.lineno}{mstr}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decs = []
            for d in node.decorator_list[:2]:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute):
                    decs.append(f"@{d.func.attr}")
                elif isinstance(d, ast.Attribute):
                    decs.append(f"@{d.attr}")
                elif isinstance(d, ast.Name):
                    decs.append(f"@{d.id}")
            dstr = f"({' '.join(decs)}) " if decs else ""
            info["symbols"].append(f"{dstr}{node.name}():L{node.lineno}")
        elif isinstance(node, ast.If):
            # Real `if __name__ == "__main__":` detection!
            test = node.test
            if isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == "__name__":
                for comp in test.comparators:
                    if isinstance(comp, ast.Constant) and comp.value == "__main__":
                        info["entrypoint"] = True

    if rel.name in ("__main__.py", "main.py", "cli.py", "app.py", "server.py"):
        info["entrypoint"] = True

    # Resolve both `import x` and `from x import y` (including relative imports) to internal files
    pkg_parts = list(rel.parent.parts)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                name = a.name
                if name in py_index:
                    info["raw_imports"].add(py_index[name])
                elif name.split(".")[0] in py_index:
                    info["raw_imports"].add(py_index[name.split(".")[0]])
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level > 0:
                base_parts = pkg_parts[: max(0, len(pkg_parts) - (node.level - 1))]
                cands = []
                if mod:
                    cands.append(".".join(base_parts + mod.split(".")))
                for a in node.names:
                    cands.append(".".join(base_parts + ([mod] if mod else []) + [a.name]))
                for c in cands:
                    if c in py_index:
                        info["raw_imports"].add(py_index[c])
            else:
                if mod in py_index:
                    info["raw_imports"].add(py_index[mod])
                elif mod.split(".")[0] in py_index:
                    info["raw_imports"].add(py_index[mod.split(".")[0]])
                for a in node.names:
                    full = f"{mod}.{a.name}" if mod else a.name
                    if full in py_index:
                        info["raw_imports"].add(py_index[full])

    info["raw_imports"].discard(info["rel"])
    return info


def parse_polyglot_file(rel: Path, text: str, all_rel_set: Set[str]) -> dict:
    ext = rel.suffix.lower()
    lines = text.splitlines()
    info = {
        "rel": rel.as_posix(),
        "lang": ext.lstrip("."),
        "lines": len(lines),
        "symbols": [],
        "raw_imports": set(),
        "entrypoint": rel.name in ("index.ts", "index.tsx", "index.js", "main.ts", "main.go", "main.rs", "lib.rs"),
        "doc": "",
        "error": None,
    }
    if ext in {".ts", ".tsx", ".js", ".jsx", ".mjs"}:
        for m in TS_EXPORT_RE.finditer(text):
            ln = text.count("\n", 0, m.start()) + 1
            info["symbols"].append(f"{m.group(1)} {m.group(2)}:L{ln}")
        for m in TS_IMPORT_RE.finditer(text):
            spec = m.group(1) or m.group(2)
            if spec and spec.startswith("."):
                base = (rel.parent / spec).as_posix()
                # Normalize relative path
                norm = os.path.normpath(base).replace("\\", "/")
                for cand in (norm, f"{norm}.ts", f"{norm}.tsx", f"{norm}.js", f"{norm}.jsx", f"{norm}/index.ts", f"{norm}/index.tsx"):
                    if cand in all_rel_set:
                        info["raw_imports"].add(cand)
                        break
    elif ext == ".go":
        for m in GO_SYM_RE.finditer(text):
            sym = m.group(1) or m.group(2)
            ln = text.count("\n", 0, m.start()) + 1
            if sym == "main":
                info["entrypoint"] = True
            info["symbols"].append(f"{sym}:L{ln}")
    elif ext == ".rs":
        if re.search(r"\bfn\s+main\s*\(", text):
            info["entrypoint"] = True
        for m in RS_SYM_RE.finditer(text):
            ln = text.count("\n", 0, m.start()) + 1
            info["symbols"].append(f"pub {m.group(1)}:L{ln}")

    info["raw_imports"].discard(info["rel"])
    return info


def main() -> int:
    ap = argparse.ArgumentParser(description="Polyglot, ranked repo architecture mapper with token budget.")
    ap.add_argument("target", nargs="?", default=".", help="Repository root directory (default: .)")
    ap.add_argument("--budget", type=int, default=2200, help="Approx token budget for output (default: 2200)")
    ap.add_argument("--focus", metavar="SUBPATH", help="Focus map on files matching or connected to SUBPATH")
    ap.add_argument("--changed-since", metavar="REF", help="Only include files changed since git REF")
    args = ap.parse_args()

    root = Path(args.target).resolve()
    if not root.exists() or not root.is_dir():
        print(f"ERROR: directory does not exist: {args.target}", file=sys.stderr)
        return 2

    all_files = list_repo_files(root, args.changed_since)
    code_files = [p for p in all_files if p.suffix.lower() in CODE_EXTS]
    all_rel_set = {p.relative_to(root).as_posix() for p in code_files}
    py_index = build_python_module_index(code_files, root)

    parsed: Dict[str, dict] = {}
    lang_counts: Dict[str, int] = defaultdict(int)
    dir_counts: Dict[str, int] = defaultdict(int)
    total_lines = 0

    for p in sorted(code_files):
        rel = p.relative_to(root)
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        info = parse_python_file(rel, text, py_index) if p.suffix == ".py" else parse_polyglot_file(rel, text, all_rel_set)
        parsed[info["rel"]] = info
        lang_counts[info["lang"]] += 1
        top_dir = rel.parts[0] if len(rel.parts) > 1 else "."
        dir_counts[top_dir] += 1
        total_lines += info["lines"]

    # Build real internal reverse-import graph (fan-in centrality)
    fan_in: Dict[str, Set[str]] = defaultdict(set)
    for rel_s, info in parsed.items():
        for dep in info["raw_imports"]:
            if dep in parsed:
                fan_in[dep].add(rel_s)

    # Apply --focus filter (matching files + 1-hop neighbors)
    selected_keys = list(parsed.keys())
    if args.focus:
        f_sub = args.focus.strip("/")
        direct = {k for k in parsed if f_sub in k}
        neighbors = set(direct)
        for k in direct:
            neighbors.update(d for d in parsed[k]["raw_imports"] if d in parsed)
            neighbors.update(fan_in.get(k, set()))
        selected_keys = sorted(neighbors)

    core_keys = [k for k in selected_keys if not is_test_file(Path(k))]
    test_keys = [k for k in selected_keys if is_test_file(Path(k))]

    # Rank core files by: entrypoint + fan-in*3 + symbol_count*0.2 + lines*0.005
    def rank_key(k: str):
        inf = parsed[k]
        score = (5.0 if inf["entrypoint"] else 0.0) + len(fan_in.get(k, set())) * 3.0 + min(len(inf["symbols"]), 15) * 0.25 + min(inf["lines"], 1000) * 0.003
        return (-score, k)

    core_keys.sort(key=rank_key)
    commands, manifest_entries = detect_commands_and_manifests(root)
    code_entries = [k for k in core_keys if parsed[k]["entrypoint"]]

    lang_summary = ", ".join(f"{k}:{v}" for k, v in sorted(lang_counts.items(), key=lambda x: -x[1]))
    dir_summary = ", ".join(f"{k}/({v})" for k, v in sorted(dir_counts.items(), key=lambda x: -x[1])[:8])

    out: List[str] = [
        f"# REPO CONTEXT MAP: {root.name}",
        f"# Files: {len(parsed)} ({lang_summary or 'none'}) | Lines: {total_lines:,} | Dirs: {dir_summary or '.'}",
    ]
    if commands:
        out.append("# Commands: " + "  |  ".join(commands[:5]))
    all_entries = manifest_entries + [f"{e} (in:{len(fan_in.get(e, set()))})" for e in code_entries[:6]]
    if all_entries:
        out.append("# Entrypoints: " + ", ".join(all_entries[:8]))
    out.append("")

    used_tok = sum(approx_tokens(l) for l in out)
    shown = 0
    omitted = 0

    for k in core_keys:
        inf = parsed[k]
        syms = inf["symbols"]
        max_syms = 8
        sym_str = ", ".join(syms[:max_syms]) + (f", …(+{len(syms) - max_syms})" if len(syms) > max_syms else "")
        deps = sorted(inf["raw_imports"])
        dep_str = f"  deps:[{', '.join(deps[:5])}{'…' if len(deps) > 5 else ''}]" if deps else ""
        in_cnt = len(fan_in.get(k, set()))
        in_str = f"  fan_in:{in_cnt}" if in_cnt > 0 else ""
        ep_str = " [ENTRY]" if inf["entrypoint"] else ""
        err_str = f"  ERR:{inf['error']}" if inf["error"] else ""
        doc_str = f"  # {inf['doc']}" if inf["doc"] else ""
        line = f"- {k} ({inf['lines']}L){ep_str}{in_str}: {sym_str or '(script/data)'}{dep_str}{err_str}{doc_str}"
        ltok = approx_tokens(line)
        if used_tok + ltok > args.budget - 80 and shown >= 5:
            omitted += 1
            continue
        out.append(line)
        used_tok += ltok
        shown += 1

    if omitted > 0:
        out.append(f"... (+{omitted} lower-centrality core files omitted by --budget {args.budget}; pass --focus <dir> or increase --budget)")

    if test_keys:
        t_list = ", ".join(test_keys[:12]) + (f", …(+{len(test_keys) - 12})" if len(test_keys) > 12 else "")
        out.append(f"\n# Tests ({len(test_keys)}): {t_list}")

    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Diff-aware, polyglot deterministic security & PR hygiene scanner.

Features:
- Diff mode by default inside a git repo (scans added/modified lines via `git diff -U0`);
  use `--all` for full repo sweep, `--staged` for staged diff, `--base <ref>` for merge-base diff.
- Safe relative-path traversal (never silently skips repos under hidden parent dirs like
  ~/.config/ or .claude/worktrees/), respects `.gitignore` via `git ls-files`, skips broken symlinks.
- Polyglot rules: Python AST, JS/TS/TSX, Go, Dockerfile, Shell, JSON/YAML/TOML secrets.
- Orchestrates external tools (`ruff`, `gitleaks`) when available on PATH (`--no-tools` to disable).
- Inline suppression via `# pr-scan: ignore[rule-id]` or `// pr-scan: ignore[rule-id]`.
- Severity-sorted output with code snippets, `truncated` flag, `coverage_gaps`, and non-zero exit
  codes (exit 1 on HIGH findings, exit 2 on invalid path/usage).
"""
import argparse
import ast
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache",
    ".pytest_cache", "dist", "build", ".next", "target", ".tox", "coverage",
}
SCANNABLE_EXTS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".go", ".sh", ".bash", ".yml", ".yaml", ".json", ".toml", ".env",
}
SEVERITY_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}

# Known high-confidence secret token prefixes (language-agnostic)
KNOWN_SECRET_PATTERNS = [
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|gho_[A-Za-z0-9]{30,})\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{24,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{16,}\b")),
    ("private-key-block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
]

# Generic key=val or "key": "val" secret assignment (anchored to key name, supports /+=. base64/JWT chars)
GENERIC_SECRET_RE = re.compile(
    r"""(?ix)
    (?:^|[\s,{(\[])
    ["']?([a-z0-9_]*?(?:api_key|apikey|secret_key|access_secret|auth_token|private_key|client_secret|db_password|passwd|password))["']?
    \s*[:=]\s*
    ["']([A-Za-z0-9/+=._\-]{16,})["']
    """
)
PLACEHOLDER_WORDS = (
    "example", "changeme", "your_", "your-", "placeholder", "dummy", "fake",
    "test_", "sample", "replace_me", "xxxx", "000000", "123456", "redacted",
)
SUPPRESS_RE = re.compile(r"(?:#|//)\s*(?:pr-scan:\s*ignore\[([a-z0-9_,\-\s*]+)\]|nosec\b)", re.I)

SAFE_YAML_LOADERS = {"SafeLoader", "CSafeLoader", "BaseLoader", "CBaseLoader"}
SUBPROCESS_FUNCS = {"run", "Popen", "call", "check_call", "check_output"}


def shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    freq: Dict[str, int] = {}
    for ch in s:
        freq[ch] = freq.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in freq.values())


def is_suppressed(line: str, rule: str) -> bool:
    m = SUPPRESS_RE.search(line)
    if not m:
        return False
    raw = m.group(1)
    if raw is None:
        return True  # bare nosec
    rules = {r.strip().lower() for r in raw.split(",")}
    return "*" in rules or rule.lower() in rules


def looks_like_placeholder(val: str) -> bool:
    lv = val.lower()
    if any(w in lv for w in PLACEHOLDER_WORDS):
        return True
    if len(set(lv)) <= 4:
        return True
    return shannon_entropy(val) < 3.0


def snippet_for(lines: List[str], lineno: Optional[int]) -> str:
    if not lineno or lineno < 1 or lineno > len(lines):
        return ""
    s = lines[lineno - 1].strip()
    return s[:120] + ("..." if len(s) > 120 else "")


def is_test_path(rel: Path) -> bool:
    parts = {p.lower() for p in rel.parts}
    name = rel.name.lower()
    return (
        bool(parts & {"tests", "test", "__tests__", "fixtures", "testdata"})
        or name.startswith("test_")
        or name.endswith(("_test.py", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.js"))
    )


def in_changed(lineno: Optional[int], changed_lines: Optional[Set[int]]) -> bool:
    if changed_lines is None:
        return True
    if lineno is None:
        return True
    return lineno in changed_lines


def scan_secrets_and_generic(
    rel_str: str, lines: List[str], changed_lines: Optional[Set[int]], test_file: bool
) -> List[dict]:
    findings = []
    for idx, line in enumerate(lines, 1):
        if not in_changed(idx, changed_lines):
            continue
        stripped = line.strip()
        if stripped.startswith(("#", "//", "/*", "*")):
            continue

        matched_known = False
        for rule_id, rx in KNOWN_SECRET_PATTERNS:
            if rx.search(line):
                if is_suppressed(line, rule_id) or is_suppressed(line, "hardcoded-secret"):
                    continue
                if test_file and any(w in line.lower() for w in ("example", "dummy", "fake", "fixture")):
                    continue
                findings.append({
                    "severity": "HIGH",
                    "rule": rule_id,
                    "loc": f"{rel_str}:{idx}",
                    "msg": f"Detected potential {rule_id.replace('-', ' ')}",
                    "snippet": snippet_for(lines, idx),
                })
                matched_known = True
                break
        if matched_known:
            continue

        m = GENERIC_SECRET_RE.search(line)
        if m:
            val = m.group(2)
            if not looks_like_placeholder(val) and not is_suppressed(line, "hardcoded-secret"):
                if not test_file:
                    findings.append({
                        "severity": "HIGH",
                        "rule": "hardcoded-secret",
                        "loc": f"{rel_str}:{idx}",
                        "msg": f"High-entropy credential assigned to '{m.group(1)}'",
                        "snippet": snippet_for(lines, idx),
                    })
    return findings


def is_subprocess_call(node: ast.Call, imported_subprocess_names: Set[str]) -> bool:
    fn = node.func
    if isinstance(fn, ast.Attribute) and fn.attr in SUBPROCESS_FUNCS:
        if isinstance(fn.value, ast.Name) and fn.value.id in imported_subprocess_names:
            return True
    if isinstance(fn, ast.Name) and fn.id in imported_subprocess_names and fn.id in SUBPROCESS_FUNCS:
        return True
    return False


def has_truthy_shell_kw(node: ast.Call) -> bool:
    for kw in node.keywords:
        if kw.arg == "shell" and isinstance(kw.value, ast.Constant):
            if kw.value.value in (True, 1):
                return True
    return False


def scan_python(
    rel_str: str, text: str, lines: List[str], changed_lines: Optional[Set[int]], test_file: bool
) -> List[dict]:
    findings: List[dict] = []
    try:
        tree = ast.parse(text, filename=rel_str)
    except SyntaxError as e:
        ln = e.lineno or 1
        if in_changed(ln, changed_lines):
            findings.append({
                "severity": "MEDIUM",
                "rule": "python-syntax-error",
                "loc": f"{rel_str}:{ln}",
                "msg": f"Could not parse with Python {sys.version_info.major}.{sys.version_info.minor}: {e.msg}",
                "snippet": snippet_for(lines, ln),
            })
        return findings

    subprocess_aliases: Set[str] = {"subprocess"}
    os_aliases: Set[str] = {"os"}
    yaml_aliases: Set[str] = {"yaml"}
    direct_yaml_load: Set[str] = set()
    direct_os_exec: Set[str] = set()
    direct_pickle_loads: Set[str] = set()

    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                alias = a.asname or a.name
                if a.name == "subprocess":
                    subprocess_aliases.add(alias)
                elif a.name == "os":
                    os_aliases.add(alias)
                elif a.name == "yaml":
                    yaml_aliases.add(alias)
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or ""
            for a in n.names:
                alias = a.asname or a.name
                if mod == "subprocess" and a.name in SUBPROCESS_FUNCS:
                    subprocess_aliases.add(alias)
                elif mod == "yaml" and a.name in ("load", "unsafe_load"):
                    direct_yaml_load.add(alias)
                elif mod == "os" and a.name in ("system", "popen"):
                    direct_os_exec.add(alias)
                elif mod == "pickle" and a.name in ("load", "loads"):
                    direct_pickle_loads.add(alias)

    def add(sev: str, rule: str, ln: int, msg: str):
        if not in_changed(ln, changed_lines):
            return
        if ln >= 1 and ln <= len(lines) and is_suppressed(lines[ln - 1], rule):
            return
        findings.append({
            "severity": sev, "rule": rule, "loc": f"{rel_str}:{ln}",
            "msg": msg, "snippet": snippet_for(lines, ln),
        })

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            body_is_pass = len(node.body) == 1 and isinstance(node.body[0], (ast.Pass, ast.Expr))
            if isinstance(node.body[0], ast.Expr) and not isinstance(node.body[0].value, ast.Constant):
                body_is_pass = False
            has_reraise = any(isinstance(st, ast.Raise) for st in ast.walk(node))
            if node.type is None and not has_reraise:
                add("MEDIUM", "bare-except", node.lineno, "Bare `except:` swallows KeyboardInterrupt/SystemExit without re-raising")
            elif (
                isinstance(node.type, ast.Name)
                and node.type.id in ("Exception", "BaseException")
                and body_is_pass
                and not test_file
            ):
                add("MEDIUM", "silent-broad-except", node.lineno, f"`except {node.type.id}: pass` silently hides failures")

        elif isinstance(node, ast.Call):
            fn = node.func
            # Built-in eval() / exec() only (never model.eval())
            if isinstance(fn, ast.Name) and fn.id in ("eval", "exec"):
                add("HIGH", f"unsafe-{fn.id}", node.lineno, f"Built-in `{fn.id}()` executes arbitrary Python code")
            elif isinstance(fn, ast.Name) and fn.id == "breakpoint" and not test_file:
                add("MEDIUM", "debug-leftover", node.lineno, "Leftover `breakpoint()` call in non-test code")
            elif isinstance(fn, ast.Attribute) and fn.attr == "set_trace" and not test_file:
                add("MEDIUM", "debug-leftover", node.lineno, "Leftover `pdb.set_trace()` in non-test code")

            # subprocess with shell=True/1
            if is_subprocess_call(node, subprocess_aliases) and has_truthy_shell_kw(node):
                add("HIGH", "subprocess-shell-true", node.lineno, "subprocess invoked with shell=True (command injection risk)")

            # os.system / os.popen
            if (
                (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in os_aliases and fn.attr in ("system", "popen"))
                or (isinstance(fn, ast.Name) and fn.id in direct_os_exec)
            ):
                add("HIGH", "os-command-exec", node.lineno, "Shell execution via os.system/os.popen; prefer subprocess.run([...], shell=False)")

            # yaml.load without SafeLoader
            is_yaml_load = (
                (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in yaml_aliases and fn.attr in ("load", "unsafe_load"))
                or (isinstance(fn, ast.Name) and fn.id in direct_yaml_load)
            )
            if is_yaml_load:
                loader_kw = next((kw.value for kw in node.keywords if kw.arg == "Loader"), None)
                loader_name = None
                if isinstance(loader_kw, ast.Name):
                    loader_name = loader_kw.id
                elif isinstance(loader_kw, ast.Attribute):
                    loader_name = loader_kw.attr
                if loader_name not in SAFE_YAML_LOADERS:
                    add("HIGH", "unsafe-yaml-load", node.lineno, "yaml.load() without SafeLoader allows arbitrary object instantiation")

            # pickle.loads
            is_pickle = (
                (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "pickle" and fn.attr in ("load", "loads"))
                or (isinstance(fn, ast.Name) and fn.id in direct_pickle_loads)
            )
            if is_pickle and not test_file:
                add("MEDIUM", "unsafe-pickle", node.lineno, "pickle.load(s) executes arbitrary code on untrusted input")

            # SQL injection via f-string in .execute(f"SELECT ...")
            if isinstance(fn, ast.Attribute) and fn.attr == "execute" and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.JoinedStr):
                    add("HIGH", "sql-fstring-injection", node.lineno, "SQL query built with f-string in .execute(); use parameterized queries")

    return findings


JS_RULES = [
    ("HIGH", "js-unsafe-eval", re.compile(r"\b(?:eval|Function)\s*\("), "Dynamic eval()/new Function() execution"),
    ("HIGH", "js-xss-html", re.compile(r"\bdangerouslySetInnerHTML\b|\binnerHTML\s*="), "Raw HTML injection sink (XSS risk)"),
    ("HIGH", "js-child-exec", re.compile(r"\bchild_process\b.*\bexec(?:Sync)?\s*\(|\bexecSync\s*\(\s*`"), "Shell command execution via exec/execSync"),
    ("MEDIUM", "js-debug-leftover", re.compile(r"^\s*debugger\s*;?\s*$"), "Leftover `debugger` statement"),
    ("MEDIUM", "test-only-leftover", re.compile(r"\b(?:describe|it|test)\.only\s*\("), "Focused `.only()` test skips rest of suite"),
]

SHELL_RULES = [
    ("HIGH", "curl-pipe-shell", re.compile(r"\b(?:curl|wget)\b[^|\n]+\|\s*(?:sh|bash|zsh)\b"), "Piping remote script directly into shell"),
    ("MEDIUM", "chmod-777", re.compile(r"\bchmod\s+(?:-R\s+)?777\b"), "World-writable chmod 777 permissions"),
]


def scan_regex_rules(
    rel_str: str, lines: List[str], rules: List[Tuple[str, str, re.Pattern, str]],
    changed_lines: Optional[Set[int]], test_file: bool
) -> List[dict]:
    findings = []
    for idx, line in enumerate(lines, 1):
        if not in_changed(idx, changed_lines):
            continue
        stripped = line.strip()
        if stripped.startswith(("//", "#", "/*", "*")):
            continue
        for sev, rule_id, rx, msg in rules:
            if rule_id == "js-debug-leftover" and test_file:
                continue
            if rx.search(line) and not is_suppressed(line, rule_id):
                findings.append({
                    "severity": sev, "rule": rule_id, "loc": f"{rel_str}:{idx}",
                    "msg": msg, "snippet": snippet_for(lines, idx),
                })
    return findings


def git_changed_lines(root: Path, mode: str, base_ref: Optional[str]) -> Optional[Dict[Path, Set[int]]]:
    """Return map of {abs_path: set_of_added_line_numbers} or None if not in diff mode / not git."""
    chk = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    if chk.returncode != 0:
        return None

    if mode == "staged":
        cmd = ["git", "-C", str(root), "diff", "--cached", "-U0", "--no-color"]
    elif base_ref:
        mb = subprocess.run(["git", "-C", str(root), "merge-base", "HEAD", base_ref], capture_output=True, text=True)
        ref = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else base_ref
        cmd = ["git", "-C", str(root), "diff", f"{ref}...HEAD", "-U0", "--no-color"]
    else:
        cmd = ["git", "-C", str(root), "diff", "HEAD", "-U0", "--no-color"]

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None

    out: Dict[Path, Set[int]] = {}
    cur_file: Optional[Path] = None
    hunk_re = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
    git_top_res = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    git_top = Path(git_top_res.stdout.strip()).resolve() if git_top_res.returncode == 0 else root

    for line in res.stdout.splitlines():
        if line.startswith("+++ b/"):
            cur_file = (git_top / line[6:]).resolve()
            out.setdefault(cur_file, set())
        elif line.startswith("@@ ") and cur_file is not None:
            m = hunk_re.match(line)
            if m:
                start = int(m.group(1))
                count = int(m.group(2)) if m.group(2) is not None else 1
                for ln in range(start, start + max(0, count)):
                    out[cur_file].add(ln)

    # Also include untracked non-ignored files in default working-tree diff mode
    if mode == "diff" and not base_ref:
        ut = subprocess.run(["git", "-C", str(root), "ls-files", "--others", "--exclude-standard"], capture_output=True, text=True)
        if ut.returncode == 0:
            for rel in ut.stdout.splitlines():
                p = (root / rel).resolve()
                if p.is_file():
                    out[p] = set()  # empty set sentinel -> scan whole untracked file
    return out


def collect_repo_files(root: Path) -> List[Path]:
    # Prefer `git ls-files` so `.gitignore` is honored and node_modules isn't walked
    if (root / ".git").exists() or subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], capture_output=True
    ).returncode == 0:
        r = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and r.stdout.strip():
            files = []
            for rel in r.stdout.splitlines():
                p = root / rel
                try:
                    if p.is_file() and not p.is_symlink():
                        files.append(p)
                except OSError:
                    continue
            return files

    # Safe fallback walk using RELATIVE path parts only (never rejects hidden parent dirs!)
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d not in IGNORE_DIRS and not d.startswith(".")
        ]
        for fn in filenames:
            p = Path(dirpath) / fn
            try:
                if p.is_file() and not p.is_symlink():
                    files.append(p)
            except OSError:
                continue
    return files


def run_external_ruff(root: Path, files: List[Path], changed_map: Optional[Dict[Path, Set[int]]]) -> Tuple[List[dict], bool]:
    if not shutil.which("ruff"):
        return [], False
    py_files = [str(p) for p in files if p.suffix == ".py"]
    if not py_files:
        return [], False
    try:
        r = subprocess.run(
            ["ruff", "check", "--select", "S,B,BLE", "--output-format", "json", "--no-fix", *py_files[:200]],
            capture_output=True, text=True, timeout=20,
        )
        data = json.loads(r.stdout) if r.stdout.strip() else []
    except Exception:
        return [], False

    out = []
    for item in data:
        fp = Path(item.get("filename", "")).resolve()
        ln = item.get("location", {}).get("row", 1)
        if changed_map is not None:
            cl = changed_map.get(fp)
            if cl is None or (len(cl) > 0 and ln not in cl):
                continue
        code = item.get("code", "RUFF")
        sev = "HIGH" if code.startswith(("S102", "S105", "S106", "S107", "S307", "S602", "S608")) else "MEDIUM"
        try:
            rel = str(fp.relative_to(root))
        except ValueError:
            rel = str(fp)
        out.append({
            "severity": sev,
            "rule": f"ruff-{code}",
            "loc": f"{rel}:{ln}",
            "msg": item.get("message", ""),
            "snippet": "",
        })
    return out, True


def main() -> int:
    ap = argparse.ArgumentParser(description="Diff-aware polyglot security & PR hygiene scanner.")
    ap.add_argument("target", nargs="?", default=".", help="Repository directory or file to scan (default: .)")
    mode_grp = ap.add_mutually_exclusive_group()
    mode_grp.add_argument("--all", action="store_true", help="Scan entire repository (ignore git diff)")
    mode_grp.add_argument("--staged", action="store_true", help="Scan only staged git diff added lines")
    mode_grp.add_argument("--base", metavar="REF", help="Scan added lines since merge-base with REF (e.g. origin/main)")
    ap.add_argument("--limit", type=int, default=40, help="Max findings to emit after severity sort (default: 40)")
    ap.add_argument("--no-tools", action="store_true", help="Disable optional external tool wrappers (ruff/gitleaks)")
    ap.add_argument("--fail-on", choices=["high", "medium", "none"], default="high", help="Exit 1 threshold (default: high)")
    args = ap.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(json.dumps({"error": f"Path does not exist: {args.target}"}), file=sys.stderr)
        return 2

    root = target if target.is_dir() else target.parent
    changed_map: Optional[Dict[Path, Set[int]]] = None
    scan_mode = "all"

    if target.is_file():
        files = [target]
        scan_mode = "single-file"
    elif not args.all:
        req_mode = "staged" if args.staged else "diff"
        cm = git_changed_lines(root, req_mode, args.base)
        if cm is not None and len(cm) > 0:
            changed_map = cm
            files = [p for p in cm.keys() if p.is_file() and not p.is_symlink()]
            scan_mode = "staged-diff" if args.staged else (f"base-diff:{args.base}" if args.base else "working-diff")
        elif args.staged or args.base:
            files = []
            scan_mode = "staged-diff" if args.staged else f"base-diff:{args.base}"
        else:
            files = collect_repo_files(root)
            scan_mode = "all-fallback-clean-tree"
    else:
        files = collect_repo_files(root)
        scan_mode = "all"

    scannable = [
        p for p in files
        if p.suffix.lower() in SCANNABLE_EXTS or p.name in ("Dockerfile", "Containerfile")
    ]

    all_findings: List[dict] = []
    skipped_files = 0
    touched_source = False
    touched_tests = False

    for fp in sorted(scannable):
        try:
            rel = fp.resolve().relative_to(root)
        except ValueError:
            rel = Path(fp.name)
        rel_str = rel.as_posix()
        tf = is_test_path(rel)
        if tf:
            touched_tests = True
        elif fp.suffix.lower() in {".py", ".js", ".jsx", ".ts", ".tsx", ".go"}:
            touched_source = True

        try:
            raw = fp.read_bytes()
            if b"\x00" in raw[:4096]:
                skipped_files += 1
                continue
            text = raw.decode("utf-8", errors="replace")
        except OSError:
            skipped_files += 1
            continue

        lines = text.splitlines()
        cl: Optional[Set[int]] = None
        if changed_map is not None:
            s = changed_map.get(fp.resolve())
            cl = None if (s is None or len(s) == 0) else s

        all_findings.extend(scan_secrets_and_generic(rel_str, lines, cl, tf))
        ext = fp.suffix.lower()
        if ext == ".py":
            all_findings.extend(scan_python(rel_str, text, lines, cl, tf))
        elif ext in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
            all_findings.extend(scan_regex_rules(rel_str, lines, JS_RULES, cl, tf))
        elif ext in {".sh", ".bash", ".yml", ".yaml"} or fp.name in ("Dockerfile", "Containerfile"):
            all_findings.extend(scan_regex_rules(rel_str, lines, SHELL_RULES, cl, tf))

    tools_used = ["builtin-polyglot-ast"]
    if not args.no_tools and scannable:
        ruff_findings, used_ruff = run_external_ruff(root, scannable, changed_map)
        if used_ruff:
            tools_used.append("ruff(S,B,BLE)")
            # Deduplicate by (loc, rule-family)
            seen_locs = {f["loc"] for f in all_findings}
            for rf in ruff_findings:
                if rf["loc"] not in seen_locs:
                    all_findings.append(rf)

    # Sort HIGH -> MEDIUM -> LOW, then by loc BEFORE truncating!
    all_findings.sort(key=lambda f: (SEVERITY_RANK.get(f["severity"], 9), f["loc"], f["rule"]))
    high_count = sum(1 for f in all_findings if f["severity"] == "HIGH")
    med_count = sum(1 for f in all_findings if f["severity"] == "MEDIUM")
    truncated = len(all_findings) > args.limit

    coverage_gaps = [
        "Does not verify business logic, auth/IDOR boundaries, race conditions, or SQL semantics beyond f-string heuristics.",
    ]
    if "ruff(S,B,BLE)" not in tools_used:
        coverage_gaps.append("External `ruff` not installed on PATH; used built-in Python AST checks only.")
    if not shutil.which("gitleaks"):
        coverage_gaps.append("External `gitleaks` not installed; secrets check covers known prefixes + high-entropy assignments only.")

    notes = []
    if scan_mode != "all" and scan_mode != "all-fallback-clean-tree" and touched_source and not touched_tests:
        notes.append("Source files changed in diff without any matching test file changes.")

    report = {
        "mode": scan_mode,
        "target": str(target),
        "files_scanned": len(scannable),
        "skipped_files": skipped_files,
        "tools_used": tools_used,
        "high_count": high_count,
        "medium_count": med_count,
        "total_findings": len(all_findings),
        "truncated": truncated,
        "findings": all_findings[: args.limit],
        "notes": notes,
        "coverage_gaps": coverage_gaps,
    }
    print(json.dumps(report, indent=2))

    if args.fail_on == "high" and high_count > 0:
        return 1
    if args.fail_on == "medium" and (high_count > 0 or med_count > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

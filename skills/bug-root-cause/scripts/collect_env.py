#!/usr/bin/env python3
"""Polyglot, project-venv-aware environment & git diagnostics snapshot for bug triage.

Detects project-local Python interpreters (.venv, venv, VIRTUAL_ENV), Node/Go/Rust/Docker,
lockfile SHA-256 fingerprints, key runtime env vars, and rich git state without swallowing
errors into ambiguous nulls.
"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional


def run_cmd(cmd: List[str], cwd: Path, timeout: int = 5) -> dict:
    if not shutil.which(cmd[0]):
        return {"ok": False, "reason": "binary_not_found", "out": None}
    try:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or r.stderr or "").strip()
        if r.returncode != 0:
            return {"ok": False, "reason": f"exit_{r.returncode}", "out": out[:200]}
        return {"ok": True, "out": out}
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": "timeout", "out": None}
    except OSError as e:
        return {"ok": False, "reason": str(e), "out": None}


def detect_project_python(root: Path) -> dict:
    candidates = []
    if os.environ.get("VIRTUAL_ENV"):
        ve = Path(os.environ["VIRTUAL_ENV"])
        candidates.append(("VIRTUAL_ENV", ve / "bin" / "python"))
        candidates.append(("VIRTUAL_ENV", ve / "Scripts" / "python.exe"))
    for name in (".venv", "venv", ".venv-manim", "env"):
        candidates.append((name, root / name / "bin" / "python"))
        candidates.append((name, root / name / "Scripts" / "python.exe"))

    for label, py in candidates:
        if py.is_file():
            r = subprocess.run([str(py), "--version"], capture_output=True, text=True, timeout=3)
            ver = (r.stdout or r.stderr).strip()
            return {"source": label, "path": str(py), "version": ver}

    return {"source": "invoker_python", "path": sys.executable, "version": f"Python {sys.version.split()[0]}"}


def lockfile_hashes(root: Path) -> Dict[str, str]:
    locks = [
        "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb",
        "poetry.lock", "uv.lock", "Pipfile.lock", "requirements.txt",
        "go.sum", "Cargo.lock",
    ]
    out = {}
    for name in locks:
        p = root / name
        if p.is_file():
            try:
                h = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
                out[name] = h
            except OSError:
                out[name] = "unreadable"
    return out


def collect_git(root: Path) -> dict:
    chk = run_cmd(["git", "rev-parse", "--is-inside-work-tree"], root)
    if not chk["ok"]:
        return {"is_git_repo": False, "reason": chk["reason"]}

    branch = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], root)["out"]
    sha = run_cmd(["git", "rev-parse", "--short", "HEAD"], root)["out"]
    st = run_cmd(["git", "status", "--porcelain"], root)["out"] or ""
    dirty_lines = [l for l in st.splitlines() if l.strip()]
    diff_stat = run_cmd(["git", "diff", "--stat"], root)["out"] or ""
    log5 = run_cmd(["git", "log", "-5", "--oneline"], root)["out"] or ""
    ahead_behind = run_cmd(["git", "rev-list", "--left-right", "--count", "HEAD...@{upstream}"], root)

    return {
        "is_git_repo": True,
        "branch": branch,
        "detached_head": branch == "HEAD",
        "head_sha": sha,
        "ahead_behind": ahead_behind["out"] if ahead_behind["ok"] else None,
        "dirty_count": len(dirty_lines),
        "dirty_files": dirty_lines[:15],
        "diff_stat": diff_stat.splitlines()[:10],
        "recent_commits": log5.splitlines()[:5],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Capture project-aware runtime, lockfile, env, and git diagnostics.")
    ap.add_argument("target", nargs="?", default=".", help="Project root directory (default: .)")
    args = ap.parse_args()

    root = Path(args.target).resolve()
    if not root.exists() or not root.is_dir():
        print(json.dumps({"error": f"Directory does not exist: {args.target}"}), file=sys.stderr)
        return 2

    runtimes = {"python": detect_project_python(root)}
    for tool, cmd in (
        ("node", ["node", "--version"]),
        ("go", ["go", "version"]),
        ("rustc", ["rustc", "--version"]),
        ("docker", ["docker", "--version"]),
    ):
        r = run_cmd(cmd, root)
        if r["ok"]:
            runtimes[tool] = r["out"]

    env_keys = ("TZ", "LANG", "LC_ALL", "NODE_ENV", "PYTHONHASHSEED", "VIRTUAL_ENV", "CONDA_DEFAULT_ENV")
    env_vars = {k: os.environ[k] for k in env_keys if k in os.environ}

    snapshot = {
        "cwd": str(root),
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "runtimes": runtimes,
        "lockfiles_sha256": lockfile_hashes(root),
        "env_vars": env_vars,
        "git": collect_git(root),
    }
    print(json.dumps(snapshot, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

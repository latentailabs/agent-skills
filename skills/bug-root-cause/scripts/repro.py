#!/usr/bin/env python3
"""Deterministic bug reproducer & flake detector.

Runs a failing command N times, captures exit codes, durations, failure rate (detecting flaky vs
deterministic failures), normalized stderr signature hash, and extracts the innermost in-repo
stack-trace frame (Python, Node/JS/TS, Go).

Exit codes:
  0 = command behaved as expected (reproduced failure when --expect-fail is set, or passed otherwise)
  1 = did NOT reproduce failure under --expect-fail (or command failed when not expecting failure)
  2 = invalid arguments / missing cwd
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

PY_FRAME_RE = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')
JS_FRAME_RE = re.compile(r"at\s+(?:(\S+)\s+\()?([^():\s]+\.[jt]sx?):(\d+):(\d+)\)?")
GO_FRAME_RE = re.compile(r"^\s*([^\s:]+\.go):(\d+)\b", re.M)


def find_innermost_repo_frame(output: str, repo_root: Path) -> Optional[str]:
    root_str = str(repo_root.resolve())
    frames: List[str] = []

    for fpath, ln, fn in PY_FRAME_RE.findall(output):
        p = Path(fpath)
        abs_p = str((repo_root / p).resolve()) if not p.is_absolute() else str(p.resolve())
        if abs_p.startswith(root_str) and "site-packages" not in abs_p and ".venv" not in abs_p:
            rel = Path(abs_p).relative_to(repo_root.resolve()).as_posix()
            frames.append(f"{rel}:{ln} ({fn})")

    if frames:
        return frames[-1]  # Python tracebacks print innermost frame last

    for fn, fpath, ln, _col in JS_FRAME_RE.findall(output):
        if "node_modules" in fpath or fpath.startswith("node:"):
            continue
        p = Path(fpath)
        abs_p = str((repo_root / p).resolve()) if not p.is_absolute() else str(p.resolve())
        if abs_p.startswith(root_str):
            rel = Path(abs_p).relative_to(repo_root.resolve()).as_posix()
            return f"{rel}:{ln}" + (f" ({fn})" if fn else "")

    for fpath, ln in GO_FRAME_RE.findall(output):
        p = Path(fpath)
        abs_p = str((repo_root / p).resolve()) if not p.is_absolute() else str(p.resolve())
        if abs_p.startswith(root_str):
            rel = Path(abs_p).relative_to(repo_root.resolve()).as_posix()
            return f"{rel}:{ln}"

    return None


def signature_hash(stderr_or_out: str) -> str:
    # Strip volatile memory addresses, timestamps, and line numbers to group identical errors
    tail = "\n".join(stderr_or_out.strip().splitlines()[-12:])
    norm = re.sub(r"0x[0-9a-fA-F]+", "0xADDR", tail)
    norm = re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?", "TIMESTAMP", norm)
    return hashlib.sha256(norm.encode("utf-8", errors="replace")).hexdigest()[:12]


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Run a repro command N times, measure flake rate, and extract the innermost in-repo frame."
    )
    ap.add_argument("--cwd", default=".", help="Working directory (default: .)")
    ap.add_argument("--runs", type=int, default=1, help="Number of executions to detect flakiness (default: 1)")
    ap.add_argument("--timeout", type=int, default=60, help="Per-run timeout in seconds (default: 60)")
    ap.add_argument("--expect-fail", action="store_true", help="Exit 1 if command fails to reproduce a non-zero exit")
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="Command to run after `--`")
    args = ap.parse_args()

    cmd = args.cmd[1:] if args.cmd and args.cmd[0] == "--" else args.cmd
    if not cmd:
        print(json.dumps({"error": "No command provided. Usage: repro.py [--runs 3] -- <cmd>"}), file=sys.stderr)
        return 2

    cwd = Path(args.cwd).resolve()
    if not cwd.is_dir():
        print(json.dumps({"error": f"Working directory does not exist: {args.cwd}"}), file=sys.stderr)
        return 2

    runs_data = []
    fail_count = 0
    last_frame = None
    last_sig = None
    last_tail = ""

    for i in range(1, max(1, args.runs) + 1):
        t0 = time.perf_counter()
        try:
            r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=args.timeout)
            dur_ms = round((time.perf_counter() - t0) * 1000, 1)
            combined = (r.stderr or "") + ("\n" + r.stdout if r.stdout else "")
            if r.returncode != 0:
                fail_count += 1
                last_frame = find_innermost_repo_frame(combined, cwd) or last_frame
                last_sig = signature_hash(combined)
                last_tail = "\n".join(combined.strip().splitlines()[-10:])[:600]
            runs_data.append({"run": i, "exit_code": r.returncode, "duration_ms": dur_ms})
        except subprocess.TimeoutExpired:
            fail_count += 1
            runs_data.append({"run": i, "exit_code": -1, "duration_ms": args.timeout * 1000, "timeout": True})
        except FileNotFoundError:
            print(json.dumps({"error": f"Executable not found: {cmd[0]}"}), file=sys.stderr)
            return 2

    fail_rate = round(fail_count / len(runs_data), 3)
    classification = (
        "passed_all" if fail_count == 0
        else ("deterministic_failure" if fail_count == len(runs_data) else "flaky_failure")
    )

    out = {
        "cmd": cmd,
        "runs": len(runs_data),
        "fail_count": fail_count,
        "fail_rate": fail_rate,
        "classification": classification,
        "signature_hash": last_sig,
        "innermost_repo_frame": last_frame,
        "error_tail": last_tail,
        "per_run": runs_data,
    }
    print(json.dumps(out, indent=2))

    if args.expect_fail:
        return 0 if fail_count > 0 else 1
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

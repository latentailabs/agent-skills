#!/usr/bin/env python3
"""Minimal deterministic environment snapshot for bug reproduction."""
import json
import platform
import subprocess
import sys


def safe_cmd(cmd):
    try:
        return subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True, timeout=5).strip()
    except Exception:
        return None


def main():
    info = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "git_branch": safe_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
        "git_head": safe_cmd(["git", "rev-parse", "--short", "HEAD"]),
        "dirty_files": len((safe_cmd(["git", "status", "--porcelain"]) or "").splitlines()),
    }
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()

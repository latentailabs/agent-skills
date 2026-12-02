# Root-Cause Triage Checklist

Consult this reference when `repro.py` shows a flaky failure, an environment mismatch, or when the first hypothesis does not explain the crash.

1. **Interpreter & Lockfile Drift**: Compare `collect_env.py` output (`runtimes.python.source`, `lockfiles_sha256`, `env_vars`) against CI or the reporter's environment (`TZ`, `LANG`, `PYTHONHASHSEED`, `NODE_ENV`).
2. **Recent Regression Bisect**: If the bug used to pass on a known commit `<good_sha>`, run `git bisect start HEAD <good_sha>` with `git bisect run python3 scripts/repro.py -- <failing_cmd>`.
3. **Flake Isolation**: Re-run with `scripts/repro.py --runs 5 -- <cmd>`. Check shared mutable state, unseeded RNG, wall-clock dependence, port collisions, or async race conditions.
4. **Symptom vs. Root Cause Check**: Before editing, ask: *"If I fix this line, could bad data from an upstream caller still crash somewhere else?"* Fix the producer/invariant, not just the crash site.
5. **Can't-Reproduce Protocol**: If `repro.py --expect-fail` exits `1` (passes locally), request exact input payload, env vars, and production log timestamps rather than guessing a fix.

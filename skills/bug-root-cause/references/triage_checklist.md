# Non-Deterministic & Environment-Specific Bug Triage Checklist

Load this file ONLY when a bug passes locally but fails in CI, or fails intermittently.

1. **Pin seeds and timezone**: Check `PYTHONHASHSEED`, `TZ`, locale, and random seeds.
2. **Check dependency drift**: Diff `pip freeze` or lockfile hashes between passing and failing environments.
3. **Check shared state & temp paths**: Look for hardcoded `/tmp` paths, port collisions, or test-order dependencies (`pytest --randomly`).
4. **Check async/timing assumptions**: Replace fixed `sleep()` waits with explicit readiness checks or timeouts.

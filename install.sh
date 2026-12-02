#!/usr/bin/env bash
set -euo pipefail

# Zero-dependency installer for @LatentAILabs Agent Skills
# Installs canonical skills into .agents/skills/ and creates .claude/skills symlink
# so Claude Code, OpenAI Codex CLI, and Cursor share one source of truth.

TARGET_DIR="${1:-.}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$TARGET_DIR/.agents/skills" "$TARGET_DIR/.claude"
cp -R "$SCRIPT_DIR/skills/"* "$TARGET_DIR/.agents/skills/"

if [ ! -e "$TARGET_DIR/.claude/skills" ]; then
  ln -s ../.agents/skills "$TARGET_DIR/.claude/skills"
  echo "Created symlink: $TARGET_DIR/.claude/skills -> ../.agents/skills"
else
  echo "Note: $TARGET_DIR/.claude/skills already exists (left untouched)."
fi

echo "Installed skills into $TARGET_DIR/.agents/skills:"
ls -1 "$TARGET_DIR/.agents/skills"
echo ""
echo "Validating with skill_lint.py --strict..."
python3 "$SCRIPT_DIR/scripts/skill_lint.py" "$TARGET_DIR/.agents/skills" --strict

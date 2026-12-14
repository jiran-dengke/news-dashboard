#!/bin/zsh
# 由 launchd 每天早上调用;也可以手动执行 ./run.sh
cd "$(dirname "$0")" || exit 1
mkdir -p logs
if [ -f .env ]; then set -a; source .env; set +a; fi
{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') ==="
  "$HOME/.local/bin/uv" run --script build.py "$@"
} >> logs/build.log 2>&1

#!/usr/bin/env bash
# 前台启动 Web 控制台（本地演示或容器内使用）；服务器上由 systemd 托管，见 deploy/。
set -euo pipefail

cd "$(dirname "$0")/.."

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8100}"

if [ -x .venv/bin/python ]; then
  PYTHON=.venv/bin/python
else
  PYTHON=python3
fi

exec "$PYTHON" -m uvicorn web.app:app --host "$HOST" --port "$PORT" --workers 1

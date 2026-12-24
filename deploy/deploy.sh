#!/usr/bin/env bash
# 本地发布脚本：rsync 代码到服务器 → 远端执行 install.sh → 回显健康检查。
# 用法：
#   HOST=root@124.220.162.201 KEY=~/.ssh/id_ed25519 ./deploy/deploy.sh
# 默认值与课程演示环境一致；不改动服务器上的其他项目与 1Panel。
set -euo pipefail

HOST="${HOST:-root@124.220.162.201}"
KEY="${KEY:-$HOME/Downloads/songjiawei.pem}"
APP_DIR="${APP_DIR:-/opt/alert-copilot}"
PORT="${PORT:-8100}"

cd "$(dirname "$0")/.."

echo "==> 同步代码到 $HOST:$APP_DIR"
ssh -i "$KEY" "$HOST" "mkdir -p '$APP_DIR'"
rsync -az --delete -e "ssh -i $KEY" \
  --exclude '.git' --exclude '.venv' --exclude '__pycache__' \
  --exclude '.DS_Store' --exclude 'runs' \
  ./ "$HOST:$APP_DIR/"

echo "==> 远端安装并重启服务"
ssh -i "$KEY" "$HOST" "bash '$APP_DIR/deploy/install.sh'"

echo "==> 本机可访问性（服务器侧）"
ssh -i "$KEY" "$HOST" "curl -sS -o /dev/null -w 'GET / → %{http_code}\n' http://127.0.0.1:$PORT/"

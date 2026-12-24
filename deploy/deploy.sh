#!/usr/bin/env bash
# 本地发布脚本：rsync 代码到服务器 → 远端执行 install.sh → 回显健康检查。
# 用法：KEY=/path/to/private_key [HOST=root@1.2.3.4] [APP_DIR=/opt/alert-copilot] ./deploy/deploy.sh
# KEY 必须显式传入，脚本不内置任何私钥路径；不改动服务器上的其他项目与 1Panel。
set -euo pipefail

HOST="${HOST:-root@124.220.162.201}"
APP_DIR="${APP_DIR:-/opt/alert-copilot}"
PORT="${PORT:-8100}"

if [ -z "${KEY:-}" ]; then
  cat >&2 <<'EOF'
缺少私钥：请显式传入 KEY（脚本不再内置任何私钥路径）

  KEY=/path/to/private_key ./deploy/deploy.sh
  KEY=/path/to/private_key HOST=root@1.2.3.4 APP_DIR=/opt/alert-copilot ./deploy/deploy.sh
EOF
  exit 2
fi

if [ ! -r "${KEY}" ]; then
  echo "私钥不可读：${KEY}（检查路径与权限，通常是 chmod 600）" >&2
  exit 2
fi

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

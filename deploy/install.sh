#!/usr/bin/env bash
# 服务器端安装/更新脚本：在 /opt/alert-copilot 下建独立 venv 并托管 systemd 服务。
# 只用系统自带的 python3 -m venv，不编译重型依赖；不碰 8000(wms-mvp) 与 80/443/8090(1Panel)。
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/alert-copilot}"
SERVICE="${SERVICE:-alert-copilot}"
PORT="${PORT:-8100}"
VENV="$APP_DIR/.venv"

cd "$APP_DIR"

if [ ! -x "$VENV/bin/python" ]; then
  echo "==> 创建独立 venv：$VENV"
  python3 -m venv "$VENV"
fi

echo "==> 安装依赖"
"$VENV/bin/python" -m pip install --upgrade pip -q
"$VENV/bin/python" -m pip install -q -r requirements.txt

echo "==> 安装 systemd 单元：$SERVICE"
install -m 0644 "$APP_DIR/deploy/$SERVICE.service" "/etc/systemd/system/$SERVICE.service"
systemctl daemon-reload
systemctl enable "$SERVICE" >/dev/null
systemctl restart "$SERVICE"

echo "==> 等待服务就绪"
for _ in $(seq 1 20); do
  if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

systemctl --no-pager --full status "$SERVICE" | head -n 12 || true
echo "==> 健康检查"
curl -fsS "http://127.0.0.1:$PORT/healthz"
echo
echo "完成：http://127.0.0.1:$PORT/ （端口以 systemd 单元里的 --port 为准，默认 8100）"

#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

echo "[1/4] 安装依赖（已安装会跳过）"
$PY -m pip install -q -r requirements.txt

[ -f .env ] || cp .env.example .env

echo "[2/4] 检查数据库"
if [ ! -f data/tea_platform.sqlite ]; then
  $PY init_db.py --force
else
  echo "      已存在 data/tea_platform.sqlite，跳过建库（需要重建请运行 $PY init_db.py --force）"
fi

echo "[3/4] 启动后端（后台，前端由同一进程托管在 /app）"
mkdir -p logs
nohup $PY app.py > logs/server.log 2>&1 &
echo $! > logs/server.pid

echo "[4/4] 冒烟测试"
$PY deploy/smoke_test.py --wait 60

PORT="$($PY -c 'from config import PORT;print(PORT)')"
echo
echo "已启动：http://127.0.0.1:${PORT}/app"
echo "日志：logs/server.log    停止：kill \$(cat logs/server.pid)"
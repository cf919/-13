#!/usr/bin/env bash
# 统一平台 07 版部署脚本（Ubuntu 22.04+ / 华为云 ECS）
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/tea-platform}"
SERVICE=tea-platform
PYTHON="${PYTHON:-python3}"
PORT="${PORT:-8000}"
cd "$APP_DIR"

echo "== 1/8 检查代码目录 =="
test -f app.py || { echo "缺少 $APP_DIR/app.py，请先上传 07 包内容"; exit 1; }

echo "== 2/8 系统依赖 =="
apt-get update -y
apt-get install -y "$PYTHON" "${PYTHON}-venv" python3-pip nginx fonts-wqy-zenhei

echo "== 3/8 虚拟环境与依赖 =="
[ -d .venv ] || "$PYTHON" -m venv .venv
.venv/bin/pip install --upgrade pip -i https://mirrors.huaweicloud.com/repository/pypi/simple
.venv/bin/pip install -r requirements.txt -i https://mirrors.huaweicloud.com/repository/pypi/simple

echo "== 4/8 配置与建库 =="
[ -f .env ] || cp .env.example .env
.venv/bin/python init_db.py --force
rm -rf /root/.cache/matplotlib "$HOME/.cache/matplotlib"
.venv/bin/python - <<'PY' || true
import shutil
try:
    import matplotlib
    shutil.rmtree(matplotlib.get_cachedir(), ignore_errors=True)
    print("已清理 matplotlib 字体缓存:", matplotlib.get_cachedir())
except Exception as exc:
    print("跳过 matplotlib 缓存清理:", exc)
PY

echo "== 5/8 日志目录与权限 =="
mkdir -p /var/log/tea-platform
id teauser >/dev/null 2>&1 || useradd -r -s /sbin/nologin teauser
chown -R teauser:teauser /var/log/tea-platform "$APP_DIR"
chmod 750 /var/log/tea-platform

echo "== 6/8 systemd 与 Nginx =="
cp deploy/tea-platform.service /etc/systemd/system/tea-platform.service
cp deploy/nginx_tea.conf /etc/nginx/sites-available/tea-platform.conf
ln -sf /etc/nginx/sites-available/tea-platform.conf /etc/nginx/sites-enabled/tea-platform.conf
rm -f /etc/nginx/sites-enabled/default
systemctl daemon-reload
systemctl enable "$SERVICE"
systemctl restart "$SERVICE"
nginx -t
systemctl reload nginx

echo "== 7/8 冒烟测试 =="
sleep 2
.venv/bin/python deploy/smoke_test.py --wait 60 --base-url "http://127.0.0.1:${PORT}"

echo "== 8/8 状态 =="
systemctl --no-pager --full status "$SERVICE" | head -12
echo "部署完成：站点 http://<公网IP>/    新版前端 /app    经典视图 /classic"
echo "建议下一步：配置 HTTPS 与域名，并按需执行 deploy/migrate_sqlite_to_mysql.py 切 MySQL。"
@echo off
chcp 65001 >nul
cd /d "%~dp0backend"
echo 启动本地页面：http://127.0.0.1:8083/
echo 本脚本不会重建数据库。关闭窗口可停止服务。
start "" "http://127.0.0.1:8083/"
python server.py 8083
pause

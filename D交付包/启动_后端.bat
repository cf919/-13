@echo off
chcp 65001 >nul
cd /d "%~dp0backend"
if not exist "data\api.db" (
  echo 未发现 api.db，正在从 04_数据 重建...
  python build_db.py
  if errorlevel 1 (
    echo 数据库重建失败，请确认已安装 Python 3。
    pause
    exit /b 1
  )
)
echo 启动本地页面：http://127.0.0.1:8083/
echo 关闭窗口可停止服务。
start "" "http://127.0.0.1:8083/"
python server.py 8083
pause

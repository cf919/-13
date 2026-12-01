@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo [1/4] 安装依赖（已安装会跳过）
python -m pip install -q -r requirements.txt
if errorlevel 1 goto :fail

if not exist ".env" copy ".env.example" ".env" >nul

echo [2/4] 检查数据库
if not exist "data\tea_platform.sqlite" (
  python init_db.py --force
  if errorlevel 1 goto :fail
) else (
  echo      已存在 data\tea_platform.sqlite，跳过建库（需要重建请运行 python init_db.py --force）
)

echo [3/4] 启动后端（新窗口，前端由同一进程托管在 /app）
if not exist "logs" mkdir "logs"
start "tea-platform" cmd /c "python app.py > logs\server.log 2>&1"

echo [4/4] 冒烟测试
python deploy\smoke_test.py --wait 60
if errorlevel 1 goto :fail

set PORT=5000
for /f "delims=" %%p in ('python -c "from config import PORT;print(PORT)"') do set PORT=%%p
start "" "http://127.0.0.1:%PORT%/app"
echo.
echo 已启动：http://127.0.0.1:%PORT%/app
echo 日志：logs\server.log    停止：关闭 "tea-platform" 窗口
exit /b 0

:fail
echo.
echo 启动失败，请检查上面的错误信息（常见原因：Python 未加入 PATH、依赖安装失败、端口被占用）
exit /b 1
@echo off
setlocal
title RocoLab

set "APP_DIR=%~dp0D2"
if not exist "%APP_DIR%\workbench.py" goto no_app

set "PY_CMD="
where python >nul 2>&1
if not errorlevel 1 set "PY_CMD=python -B"
if not defined PY_CMD (
    where py >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3 -B"
)
if not defined PY_CMD goto no_python

cd /d "%APP_DIR%"
echo 正在启动 RocoLab 洛克对战实验室...
echo 关闭界面窗口约 150 秒后服务会自动退出，也可直接关闭本窗口停止服务。
if "%1"=="--check" goto check_ok
%PY_CMD% workbench.py
if errorlevel 1 goto run_err
exit /b 0

:check_ok
%PY_CMD% -c "import workbench; print('BAT_LAUNCH_CHECK_OK')"
exit /b %errorlevel%

:no_app
echo [错误] 未找到 "%APP_DIR%\workbench.py"，请确认脚本位于项目根目录。
pause
exit /b 1

:no_python
echo [错误] 未检测到可用的 Python 环境，请先安装 Python 3.10 或更高版本。
pause
exit /b 1

:run_err
echo.
echo [错误] RocoLab 启动或运行异常。
pause
exit /b 1

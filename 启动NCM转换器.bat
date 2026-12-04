@echo off
chcp 65001 >nul 2>&1
title NCM Unlocker
cd /d "%~dp0"

echo ==============================================
echo   NCM Unlocker - 网易云 .ncm 音频解密转换
echo   纯离线处理，文件不出本机
echo ==============================================
echo.

rem 优先使用 py 启动器
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 app.py
    goto :eof
)

where python >nul 2>nul
if %errorlevel%==0 (
    python app.py
    goto :eof
)

echo [错误] 未找到 Python，请先安装 Python 3.10+
echo 下载: https://www.python.org/downloads/
pause
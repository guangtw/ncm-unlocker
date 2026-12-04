@echo off
chcp 65001 >nul 2>&1
title NCM Unlocker 构建
cd /d "%~dp0"

echo ================================================
echo   NCM Unlocker 单体 exe 一键构建
echo   产物: dist\NCM Unlocker.exe
echo ================================================
echo.

set PY=py -3
where py >nul 2>nul || set PY=python

echo [1/4] 安装打包依赖...
%PY% -m pip install -q pyinstaller pywebview pycryptodome pillow
if errorlevel 1 goto :err

echo [2/4] 检查内置 ffmpeg...
if exist bundle\ffmpeg.exe goto :ff_have
set "OK=0"
echo   源1: 本项目 Release（GitHub 托管，稳定）...
curl -sL --retry 2 -o _ff.zip https://github.com/guangtw/ncm-unlocker/releases/download/v1.0.0/ffmpeg-essentials.zip
%PY% -c "import zipfile;z=zipfile.ZipFile('_ff.zip');n=[x for x in z.namelist() if x.endswith('bin/ffmpeg.exe')][0];z.extract(n,'_ff')" 2>nul && set OK=1
if %OK%==1 goto :ff_got
echo   源2: gyan.dev 官方站...
curl -sL --retry 2 -o _ff.zip https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip
%PY% -c "import zipfile;z=zipfile.ZipFile('_ff.zip');n=[x for x in z.namelist() if x.endswith('bin/ffmpeg.exe')][0];z.extract(n,'_ff')" 2>nul && set OK=1
if %OK%==1 goto :ff_got
echo [错误] ffmpeg 下载失败（两个源都不可用）
goto :err
:ff_got
if not exist bundle mkdir bundle
move /y _ff\ffmpeg-*_build\bin\ffmpeg.exe bundle\ffmpeg.exe >nul
rmdir /s /q _ff
del _ff.zip
bundle\ffmpeg.exe -version >nul 2>&1
if errorlevel 1 (
    echo [错误] ffmpeg 不可执行
    goto :err
)
:ff_have
echo   ffmpeg 就绪

echo [3/4] 生成图标...
%PY% make_icon.py

echo [4/4] PyInstaller 构建...
%PY% -m PyInstaller NCM_Unlocker.spec --noconfirm
if errorlevel 1 goto :err

echo.
echo ================================================
echo   构建成功: dist\NCM Unlocker.exe
echo   分发: 单文件拷到任意 Win10/11 x64 即可运行
echo ================================================
pause
exit /b 0

:err
echo.
echo [错误] 构建失败，请检查上方日志
pause
exit /b 1
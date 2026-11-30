@echo off
chcp 65001 >nul
title WASAPI Mic Doctor
set UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
if exist "%USERPROFILE%\.local\bin\uv.exe" set "PATH=%USERPROFILE%\.local\bin;%PATH%"
cd /d "%~dp0"
uv run mic_doctor.py
echo.
echo 按任意键打开经典录音控制面板 (mmsys.cpl) 关闭音频增强与检查单声道格式...
pause >nul
control.exe mmsys.cpl,,1

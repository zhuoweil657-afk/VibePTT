@echo off
chcp 65001 >nul
title VibePTT - Local SenseVoice Coding Engine
set UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
where uv >nul 2>nul
if errorlevel 1 (
    if exist "%USERPROFILE%\.local\bin\uv.exe" set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)
where uv >nul 2>nul
if errorlevel 1 (
    echo [提示] 未检测到 uv 环境，正在自动安装 astral-sh/uv ...
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)
cd /d "%~dp0"
uv run vibe_ptt.py --hotkey f8 %*
pause

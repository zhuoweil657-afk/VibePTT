@echo off
chcp 65001 >nul
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'vibe_ptt\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo 已停止后台 VibePTT 语音引擎。
timeout /t 2 >nul

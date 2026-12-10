@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python -m blendr_core.launch %*
) else (
  py -3 -m blendr_core.launch %*
)
if errorlevel 1 pause

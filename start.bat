@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  py -3 setup_windows.py %*
) else (
  python setup_windows.py %*
)
if errorlevel 1 pause

@echo off
setlocal
cd /d "%~dp0"
if not exist "windows\.venv\Scripts\python.exe" (
  echo Run Setup.bat first.
  pause
  exit /b 1
)
"windows\.venv\Scripts\python.exe" "windows\deck.py" unpair
if errorlevel 1 pause

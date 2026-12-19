@echo off
setlocal
cd /d "%~dp0"
echo Dekvoro - Optional Discord accessibility launch
echo This launches your existing Discord desktop app with a session-only
echo accessibility flag. No Discord files, settings or account tokens are edited.
echo Quit Discord completely from its tray icon BEFORE running this helper.
echo This does not terminate Discord or change focus during deck actions.
if not exist "windows\.venv\Scripts\python.exe" (
  echo Run Setup.bat first.
  pause
  exit /b 1
)
choice /C YN /M "Launch Discord with accessibility enabled for this session"
if errorlevel 2 exit /b 0
"windows\.venv\Scripts\python.exe" "windows\discord_controls.py" launch-accessible
pause

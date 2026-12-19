@echo off
setlocal
cd /d "%~dp0"
if not exist "windows\.venv\Scripts\python.exe" (
  echo Run Setup.bat first.
  pause
  exit /b 1
)
echo Reinstalling media metadata dependencies and refreshing Windows audio bindings...
"windows\.venv\Scripts\python.exe" -m pip install --upgrade "pycaw>=20240210" "comtypes>=1.4" "winrt-Windows.Media.Control[all]" "winrt-Windows.Foundation" "winrt-Windows.Foundation.Collections" "winrt-Windows.Media" "winrt-Windows.Storage.Streams"
if errorlevel 1 (
  echo Some optional Windows media dependencies could not be installed. Media keys remain available.
  echo Check Python 3.11 or newer and internet access.
  pause
  exit /b 1
)
echo Media dependencies installed. Restart StartDeck.bat.
pause

@echo off
cd /d "%~dp0"
if not exist "platform-tools\adb.exe" (
  echo Run Setup.bat first.
  pause
  exit /b 1
)
if not exist "android\app\build\outputs\apk\debug\app-debug.apk" (
  echo Build the optional APK first, or use the browser version with PairPhone.bat.
  pause
  exit /b 1
)
"platform-tools\adb.exe" install -r "android\app\build\outputs\apk\debug\app-debug.apk"
pause

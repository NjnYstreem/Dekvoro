@echo off
setlocal
cd /d "%~dp0"
echo Dekvoro - First time setup
echo.
where py >nul 2>&1
if errorlevel 1 (
  echo Please install Python 3.11 or newer from python.org with the launcher enabled.
  pause
  exit /b 1
)
if not exist "windows\.venv\Scripts\python.exe" (
  py -3 -m venv "windows\.venv"
  if errorlevel 1 goto fail
)
"windows\.venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto fail
"windows\.venv\Scripts\python.exe" -m pip install "psutil>=5.9,<8" "pycaw>=20240210" "comtypes>=1.4"
if errorlevel 1 goto fail
"windows\.venv\Scripts\python.exe" -m pip install "winrt-Windows.Media.Control[all]" "winrt-Windows.Foundation" "winrt-Windows.Foundation.Collections" "winrt-Windows.Media" "winrt-Windows.Storage.Streams"
if errorlevel 1 echo Optional media metadata failed to install. Playback keys will still work.
if not exist "platform-tools\adb.exe" (
  echo Downloading official Android Platform Tools from Google...
  powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $zip=Join-Path $env:TEMP ('dekvoro-platform-tools-'+[guid]::NewGuid()+'.zip'); try { Invoke-WebRequest -Uri 'https://dl.google.com/android/repository/platform-tools-latest-windows.zip' -OutFile $zip; Expand-Archive -LiteralPath $zip -DestinationPath (Get-Location) -Force } finally { Remove-Item -LiteralPath $zip -ErrorAction SilentlyContinue }"
  if errorlevel 1 goto fail
)
if not exist "platform-tools\adb.exe" goto fail
echo.
echo Setup complete. Enable USB debugging, connect your phone, then run PairPhone.bat.
pause
exit /b 0
:fail
echo Setup failed. Check the error above. Ensure Python and Internet access are available.
pause
exit /b 1

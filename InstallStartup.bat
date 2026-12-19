@echo off
setlocal
cd /d "%~dp0"
echo Create a current-user startup shortcut for Dekvoro?
choice /C YN /N /M "Start automatically after sign-in [Y/N]: "
if errorlevel 2 exit /b
powershell.exe -NoProfile -Command "$root=(Get-Location).Path; $ws=New-Object -ComObject WScript.Shell; $startup=[Environment]::GetFolderPath('Startup'); $s=$ws.CreateShortcut((Join-Path $startup 'Dekvoro.lnk')); $s.TargetPath=(Join-Path $root 'StartDeck.bat'); $s.WorkingDirectory=$root; $s.WindowStyle=7; $s.Save(); Remove-Item -LiteralPath (Join-Path $startup 'Ystreem Deck.lnk') -ErrorAction SilentlyContinue"
echo Startup shortcut created. It stays in your user account and requires no administrator access.
pause

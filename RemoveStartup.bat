@echo off
powershell.exe -NoProfile -Command "$startup=[Environment]::GetFolderPath('Startup'); foreach($name in @('Dekvoro.lnk','Ystreem Deck.lnk')) { Remove-Item -LiteralPath (Join-Path $startup $name) -ErrorAction SilentlyContinue }"
echo Startup shortcut removed.
pause

@echo off
rem Install varianview on Windows (once, after build_windows.bat):
rem   - a Start-menu entry "varianview"
rem   - the command  varianview [folder ...]  for Command Prompt / PowerShell, e.g.  varianview .
rem The command is a small file varianview.cmd in %LOCALAPPDATA%\Microsoft\WindowsApps, which is on the
rem user PATH of Windows 10/11 by default. Run this again if you move the varianview folder.
setlocal
set "EXE=%~dp0apps\windows\varianview.exe"
if not exist "%EXE%" (
  echo %EXE% not found - run build_windows.bat first.
  pause
  exit /b 1
)
set "BIN=%LOCALAPPDATA%\Microsoft\WindowsApps"
if not exist "%BIN%" mkdir "%BIN%"
> "%BIN%\varianview.cmd" (
  echo @echo off
  echo rem varianview - open Varian study / scan folders:  varianview [folder ...]
  echo start "" "%EXE%" %%*
)
echo Installed the command:  %BIN%\varianview.cmd
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Programs') + '\varianview.lnk');" ^
  "$s.TargetPath = '%EXE%'; $s.WorkingDirectory = [Environment]::GetFolderPath('MyDocuments'); $s.Save()" ^
  && echo Installed the Start-menu entry:  varianview
echo.
echo Open a new Command Prompt and try:  varianview .
pause

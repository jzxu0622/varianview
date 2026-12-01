@echo off
rem Build the Windows app:  apps\windows\varianview.exe  (one self-contained file; double-click to run).
rem Double-click this file. Needs conda (Anaconda / Miniconda / Miniforge) or Python 3.10+ from python.org
rem (tick "Add python.exe to PATH"). Everything else is downloaded into a private build environment in
rem %LOCALAPPDATA%\varianview-build.
rem
rem With conda, the build uses its own conda-forge env, never a venv made from Anaconda's Python: such a venv
rem picks up Anaconda's Qt DLLs, PyQt6 then fails to load, and PyInstaller makes an .exe without Qt that cannot start.
setlocal
cd /d "%~dp0"
set "WORK=%LOCALAPPDATA%\varianview-build"
set "PY="
set "CONDA="

rem 1. a conda env named "varian" (made from environment.yml), if there is one
for %%B in ("%USERPROFILE%\miniconda3" "%USERPROFILE%\anaconda3" "%USERPROFILE%\miniforge3" "%LOCALAPPDATA%\miniconda3" "%ProgramData%\miniconda3" "%ProgramData%\anaconda3") do (
  if not defined PY if exist "%%~B\envs\varian\python.exe" set "PY=%%~B\envs\varian\python.exe"
)
if defined PY goto :have_python

rem 2. the private conda env of an earlier build, or a new one if conda is installed
if exist "%WORK%\env\python.exe" set "PY=%WORK%\env\python.exe"
if defined PY goto :have_python
if defined CONDA_EXE if exist "%CONDA_EXE%" set "CONDA=%CONDA_EXE%"
for %%B in ("%USERPROFILE%\miniconda3" "%USERPROFILE%\anaconda3" "%USERPROFILE%\miniforge3" "%LOCALAPPDATA%\miniconda3" "%ProgramData%\miniconda3" "%ProgramData%\anaconda3") do (
  if not defined CONDA if exist "%%~B\Scripts\conda.exe" set "CONDA=%%~B\Scripts\conda.exe"
)
if not defined CONDA for /f "delims=" %%C in ('where conda.exe 2^>nul') do if not defined CONDA set "CONDA=%%C"
if not defined CONDA goto :venv
echo Creating the build environment with conda (first run only, takes a minute) ...
"%CONDA%" create -y -q -p "%WORK%\env" --override-channels -c conda-forge python=3.12 pip || goto :fail
set "PY=%WORK%\env\python.exe"
goto :have_python

:venv
rem 3. no conda: a venv made from a python.org Python
if not exist "%WORK%\venv\Scripts\python.exe" (
  where py >nul 2>nul && py -3 -m venv "%WORK%\venv"
  if not exist "%WORK%\venv\Scripts\python.exe" python -m venv "%WORK%\venv"
)
set "PY=%WORK%\venv\Scripts\python.exe"

:have_python
if exist "%PY%" goto :python_ok
echo Python 3.10 or newer is required. Install Miniconda (https://docs.conda.io/en/latest/miniconda.html)
echo or Python from https://www.python.org/downloads/ (tick "Add python.exe to PATH") and run this file again.
pause
exit /b 1

:python_ok
echo Using Python:  %PY%
rem Keep other installs' DLLs (e.g. Anaconda's Library\bin, which has its own Qt) out of the build.
for %%P in ("%PY%") do set "PYDIR=%%~dpP"
set "PATH=%PYDIR%;%PYDIR%Library\bin;%PYDIR%Scripts;%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
"%PY%" -m pip install --upgrade --quiet --no-warn-script-location pip
"%PY%" -m pip install --quiet --no-warn-script-location -r source\requirements.txt pyinstaller pillow || goto :fail
"%PY%" -c "from PyQt6 import QtWidgets" && goto :qt_ok
echo.
echo PyQt6 is installed but cannot be loaded by this Python, so the app would not start.
echo Delete the folder %WORK% and run this file again.
goto :fail

:qt_ok
"%PY%" -m PyInstaller --noconfirm --clean --log-level WARN --distpath apps\windows --workpath "%WORK%\work" source\packaging\varianview.spec || goto :fail
echo.
echo Done:  %CD%\apps\windows\varianview.exe
echo Optional, once: double-click install_command.bat  (Start-menu entry and the 'varianview' command)
pause
exit /b 0

:fail
echo Build failed - see the messages above.
pause
exit /b 1

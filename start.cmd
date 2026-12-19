@echo off
setlocal
pushd "%~dp0"
set "PYW=pythonw.exe"
if exist "%USERPROFILE%\miniconda3\pythonw.exe" set "PYW=%USERPROFILE%\miniconda3\pythonw.exe"
if exist "D:\Users\%USERNAME%\miniconda3\pythonw.exe" set "PYW=D:\Users\%USERNAME%\miniconda3\pythonw.exe"
if exist "D:\Users\%USERNAME%\miniconda3\envs\aisec\pythonw.exe" set "PYW=D:\Users\%USERNAME%\miniconda3\envs\aisec\pythonw.exe"
if /i "%~1"=="--demo" goto test
start "" "%PYW%" -I -B -X utf8 "%~dp0ctf-sprint\scripts\sprint.py" --gui
popd
exit /b
:test
set "PYC=%PYW:pythonw.exe=python.exe%"
"%PYC%" -I -B -X utf8 "%~dp0ctf-sprint\scripts\sprint.py" --demo
set "rc=%errorlevel%"
popd
exit /b %rc%

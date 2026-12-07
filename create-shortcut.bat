@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
if exist "%USERPROFILE%\miniconda3\python.exe" set "PY=%USERPROFILE%\miniconda3\python.exe"
"%PY%" saia.py --shortcut
pause

@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" (
  echo Please download jzxz-assistant-windows-x64.zip from GitHub Releases.
  exit /b 1
)
"runtime\python.exe" -X utf8 install.py %*
if errorlevel 1 (
  if "%~1"=="" pause
  exit /b 1
)
if "%~1"=="" pause

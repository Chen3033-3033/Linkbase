@echo off
setlocal
chcp 65001 >nul
set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
if not exist "%~dp0資料庫.sqlite3" (
  "%runtime%" -X utf8 -B "%~dp0database.py" init --models
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
"%runtime%" -X utf8 -B "%~dp0server.py"
if errorlevel 1 pause

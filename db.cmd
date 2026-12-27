@echo off
setlocal
set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%runtime%" set "runtime=python"
if "%~1"=="" goto preview
"%runtime%" -X utf8 "%~dp0database.py" %*
exit /b %errorlevel%

:preview
"%runtime%" -X utf8 "%~dp0database.py" check
if errorlevel 1 goto done
echo.
"%runtime%" -X utf8 "%~dp0database.py" demo
:done
pause

@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [FAIL] .venv is missing. Run setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" verify.py
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" (
  echo Verification passed.
) else (
  echo Verification failed. See the FAIL lines above.
)
pause
exit /b %RESULT%

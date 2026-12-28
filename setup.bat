@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==================================================
echo        Memory Palace - Windows Setup
echo ==================================================
echo.

rem Require the Windows Python launcher with Python 3.11.
py -3.11 --version >nul 2>&1
if errorlevel 1 (
  if not exist "logs" mkdir "logs"
  powershell -NoProfile -Command "$t=[DateTimeOffset]::Now.ToString('yyyy-MM-ddTHH:mm:ss.fffzzz'); Add-Content -Path 'logs\memory_palace.log' -Value ($t + ' | ERROR | setup.bat | python_3_11_missing')" >nul 2>&1
  echo [ERROR] Python 3.11 was not found.
  echo.
  echo Install Python 3.11, enable the Python launcher, and retry.
  echo Verify it with: py -3.11 --version
  echo.
  pause
  exit /b 1
)
py -3.11 log_event.py INFO setup.bat setup_invoked >nul 2>&1

rem Create the project-local virtual environment before installing anything.
if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating .venv with Python 3.11...
  py -3.11 log_event.py INFO setup.bat venv_create_start >nul 2>&1
  py -3.11 -m venv ".venv"
  if errorlevel 1 (
    py -3.11 log_event.py ERROR setup.bat venv_create_failed >nul 2>&1
    echo [ERROR] Could not create .venv.
    pause
    exit /b 1
  )
  py -3.11 log_event.py INFO setup.bat venv_create_complete >nul 2>&1
) else (
  echo [1/3] Existing .venv found.
  py -3.11 log_event.py INFO setup.bat venv_reused >nul 2>&1
)

echo [2/3] Installing project dependencies inside .venv...
py -3.11 log_event.py INFO setup.bat dependency_install_start >nul 2>&1
py -3.11 setup_venv.py %*
if errorlevel 1 (
  py -3.11 log_event.py ERROR setup.bat setup_failed >nul 2>&1
  echo.
  echo [ERROR] Setup failed. Review the error above.
  echo To rebuild from scratch, run: setup.bat --recreate
  pause
  exit /b 1
)

echo [3/3] Verifying the virtual-environment interpreter...
".venv\Scripts\python.exe" --version
if errorlevel 1 (
  py -3.11 log_event.py ERROR setup.bat venv_verification_failed >nul 2>&1
  echo [ERROR] .venv was created but its Python interpreter is unavailable.
  pause
  exit /b 1
)
py -3.11 log_event.py INFO setup.bat setup_complete >nul 2>&1

echo.
echo ==================================================
echo Setup complete. The project is isolated in .venv.
echo Timestamped log: logs\memory_palace.log
echo 1. Run start.bat
echo 2. Open http://localhost:3000
echo 3. In Settings, add your AI provider key and type a model name
echo ==================================================
echo.
if defined MEMORY_PALACE_AUTO_START (
  endlocal
  exit /b 0
)
choice /C YN /N /M "Start Memory Palace now? [Y/N]: "
if errorlevel 2 (
  echo Run start.bat when you are ready.
  pause
  endlocal
  exit /b 0
)
echo.
echo Launching start.bat...
call "%~dp0start.bat"
endlocal

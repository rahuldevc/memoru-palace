@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem First launch is self-bootstrapping: create Python and Next.js dependencies if needed.
if not exist ".venv\Scripts\python.exe" goto :AUTO_SETUP
if not exist "frontend\node_modules\next" goto :AUTO_SETUP
rem Keep new downloadable PDF, Word, and PowerPoint exports available after updates.
".venv\Scripts\python.exe" -c "import docx, pptx, reportlab" >nul 2>&1
if errorlevel 1 goto :AUTO_SETUP
goto :START_SERVERS

:AUTO_SETUP
py -3.11 log_event.py INFO start.bat dependencies_missing_auto_setup >nul 2>&1
echo Memory Palace dependencies are incomplete.
echo Running setup.bat first...
echo.
set MEMORY_PALACE_AUTO_START=1
call setup.bat
if errorlevel 1 (
  py -3.11 log_event.py ERROR start.bat automatic_setup_failed >nul 2>&1
  echo [ERROR] Automatic setup failed.
  exit /b 1
)

:START_SERVERS
set "REUSE_API="
set "API_ARGS=%*"
if /i "%~1"=="--restart" (
  set "API_ARGS="
  goto :CHECK_API
)
rem Explicit launch arguments may target a different host or port.
if not "%~1"=="" goto :START_WEB
:CHECK_API
powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; try{$c.Connect('127.0.0.1',8000)}catch{exit 0}finally{$c.Dispose()}; try{$a=Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 3 -MaximumRedirection 0 -ErrorAction Stop; if($a.service -eq 'memory-palace-api' -and $a.status -eq 'ok'){exit 10}}catch{}; exit 20"
if errorlevel 20 (
  echo [ERROR] Port 8000 is busy and Memory Palace did not report healthy.
  echo If it is still starting, wait and retry. To identify the listener, run netstat -ano ^| findstr :8000
  pause
  exit /b 1
)
if errorlevel 10 (
  powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $owner=(Get-NetTCPConnection -LocalPort 8000 -State Listen).OwningProcess; $proc=Get-CimInstance Win32_Process -Filter ('ProcessId='+$owner); $parent=Get-Process -Id $proc.ParentProcessId; if($parent.Path -ne (Resolve-Path '.venv\Scripts\python.exe').Path -or $proc.CommandLine -notmatch 'run\.py\s*$'){Write-Host '[ERROR] Another installation owns port 8000. Stop that backend first.'; exit 1}; if('%~1' -eq '--restart'){Stop-Process -Id $owner -ErrorAction Stop; Wait-Process -Id $owner -Timeout 10 -ErrorAction SilentlyContinue}; exit 0"
  if errorlevel 1 exit /b 1
  if /i not "%~1"=="--restart" set "REUSE_API=1"
)

:START_WEB
".venv\Scripts\python.exe" log_event.py INFO start.bat servers_start_requested frontend=3000 backend=8000 >nul 2>&1
powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; try{$c.Connect('127.0.0.1',3000); exit 0}catch{exit 1}finally{$c.Dispose()}" >nul 2>&1
if errorlevel 1 (
  echo Starting Next.js on http://localhost:3000 ...
  start "Memory Palace Web" /D "%~dp0frontend" cmd /c "npm run dev"
) else (
  echo Next.js is already running on http://localhost:3000 - reusing it.
)
if defined REUSE_API (
  echo Memory Palace API is already healthy on port 8000 - reusing it.
) else (
  echo Starting FastAPI on http://127.0.0.1:8000 ...
)
echo The browser opens after both services are ready.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "$api='http://127.0.0.1:8000/health'; $web='http://127.0.0.1:3000'; for($i=0; $i -lt 240; $i++){ try { $a=Invoke-WebRequest -UseBasicParsing -Uri $api -TimeoutSec 1; $w=Invoke-WebRequest -UseBasicParsing -Uri $web -TimeoutSec 1; if($a.StatusCode -eq 200 -and $w.StatusCode -eq 200){ Start-Process 'http://localhost:3000'; break } } catch {}; Start-Sleep -Milliseconds 500 }"
if defined REUSE_API exit /b 0
".venv\Scripts\python.exe" run.py %API_ARGS%
if errorlevel 1 (
  ".venv\Scripts\python.exe" log_event.py ERROR start.bat backend_stopped_with_error >nul 2>&1
  echo.
  echo [ERROR] FastAPI stopped with an error.
  echo Run verify.py for diagnostics.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" log_event.py INFO start.bat backend_stopped >nul 2>&1
endlocal

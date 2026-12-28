@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem First launch is self-bootstrapping: create Python and Next.js dependencies if needed.
if not exist ".venv\Scripts\python.exe" goto :AUTO_SETUP
if not exist "frontend\node_modules\next" goto :AUTO_SETUP
rem A half-finished install must not pass. find_spec checks presence without the slow imports.
".venv\Scripts\python.exe" -c "import sys; from importlib.util import find_spec; sys.exit(any(find_spec(m) is None for m in ('fastapi','uvicorn','chromadb','sentence_transformers','whisper','fitz','docx','pptx','reportlab')))" >nul 2>&1
if errorlevel 1 goto :AUTO_SETUP
goto :START_SERVERS

:AUTO_SETUP
py -3.11 log_event.py INFO start.bat dependencies_missing_auto_setup >nul 2>&1
echo Memory Palace dependencies are incomplete.
echo Running setup.bat first...
echo.
set MEMORY_PALACE_AUTO_START=1
call "%~dp0setup.bat"
if errorlevel 1 (
  py -3.11 log_event.py ERROR start.bat automatic_setup_failed >nul 2>&1
  set "REASON=Automatic setup failed. Review the messages above."
  goto :FAIL
)

:START_SERVERS
set "REUSE_API="
set "REUSE_WEB="
set "API_ARGS=%*"
if /i "%~1"=="--restart" set "API_ARGS="

rem Port 3000: exit 0 = free, 10 = our frontend, 20 = something else. 30 s allows a first dev compile.
powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; try{$c.Connect('127.0.0.1',3000)}catch{exit 0}finally{$c.Dispose()}; try{$r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3000' -TimeoutSec 30; if($r.Content -match 'Memory Palace'){exit 10}}catch{}; exit 20"
if errorlevel 20 (
  set "REASON=Port 3000 is used by a program that did not answer as Memory Palace. Close it and retry."
  goto :FAIL
)
if errorlevel 10 set "REUSE_WEB=1"
if defined REUSE_WEB goto :CHECK_API
where npm >nul 2>&1
if errorlevel 1 (
  set "REASON=npm was not found. Install Node.js 20 or newer and retry."
  goto :FAIL
)

:CHECK_API
rem Explicit launch arguments may target a different host or port.
if /i not "%~1"=="--restart" if not "%~1"=="" goto :LAUNCH
powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; try{$c.Connect('127.0.0.1',8000)}catch{exit 0}finally{$c.Dispose()}; try{$a=Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 3 -MaximumRedirection 0 -ErrorAction Stop; if($a.service -eq 'memory-palace-api' -and $a.status -eq 'ok'){exit 10}}catch{}; exit 20"
if errorlevel 20 (
  echo To identify the listener, run: netstat -ano ^| findstr :8000
  set "REASON=Port 8000 is busy and Memory Palace did not report healthy. If it is still starting, wait and retry."
  goto :FAIL
)
if not errorlevel 10 goto :LAUNCH
rem Reuse or restart only a backend started by this folder's .venv.
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $owner=(Get-NetTCPConnection -LocalPort 8000 -State Listen).OwningProcess; $proc=Get-CimInstance Win32_Process -Filter ('ProcessId='+$owner); $parent=Get-Process -Id $proc.ParentProcessId; if($parent.Path -ne (Resolve-Path '.venv\Scripts\python.exe').Path -or $proc.CommandLine -notmatch 'run\.py(\s|$)'){Write-Host '[ERROR] Another installation owns port 8000.'; exit 1}; if('%~1' -eq '--restart'){Stop-Process -Id $owner -ErrorAction Stop; Wait-Process -Id $owner -Timeout 10 -ErrorAction SilentlyContinue}; exit 0"
if errorlevel 1 (
  set "REASON=Could not use the backend on port 8000. Stop that backend first, then retry."
  goto :FAIL
)
if /i not "%~1"=="--restart" set "REUSE_API=1"

:LAUNCH
".venv\Scripts\python.exe" log_event.py INFO start.bat servers_start_requested frontend=3000 backend=8000 >nul 2>&1
if defined REUSE_WEB (
  echo Next.js is already running on http://localhost:3000 - reusing it.
) else (
  echo Starting Next.js on http://localhost:3000 ...
  start "Memory Palace Web" /D "%~dp0frontend" cmd /k "npm run dev"
)
if defined REUSE_API (
  echo Memory Palace API is already healthy on port 8000 - reusing it.
) else (
  echo Starting FastAPI on http://127.0.0.1:8000 ...
)
echo The browser opens after both services are ready.
rem No -WindowStyle Hidden here: with /b it would hide this console window too.
start "" /b powershell -NoProfile -Command "$api='http://127.0.0.1:8000/health'; $web='http://127.0.0.1:3000'; for($i=0; $i -lt 240; $i++){ try { $a=Invoke-WebRequest -UseBasicParsing -Uri $api -TimeoutSec 1; $w=Invoke-WebRequest -UseBasicParsing -Uri $web -TimeoutSec 30; if($a.StatusCode -eq 200 -and $w.StatusCode -eq 200){ Start-Process 'http://localhost:3000'; break } } catch {}; Start-Sleep -Milliseconds 500 }"
if defined REUSE_API exit /b 0
".venv\Scripts\python.exe" run.py %API_ARGS%
set "API_EXIT=%ERRORLEVEL%"
rem -1 is how a backend ends when --restart in another window stops it.
if "%API_EXIT%"=="0" goto :STOPPED
if "%API_EXIT%"=="-1" goto :STOPPED
".venv\Scripts\python.exe" log_event.py ERROR start.bat backend_stopped_with_error >nul 2>&1
set "REASON=FastAPI stopped with an error."
goto :FAIL

:STOPPED
".venv\Scripts\python.exe" log_event.py INFO start.bat backend_stopped >nul 2>&1
exit /b 0

:FAIL
echo.
echo [ERROR] %REASON%
echo Run verify.bat to check the installation.
pause
exit /b 1

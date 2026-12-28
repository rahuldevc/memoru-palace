@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo .venv is missing. Running the main setup first...
  set MEMORY_PALACE_AUTO_START=1
  call "%~dp0setup.bat" --cpu
  if errorlevel 1 exit /b 1
)

echo Installing Kokoro-82M local TTS support...
".venv\Scripts\python.exe" -m pip install -r backend\requirements-kokoro.txt
if errorlevel 1 (
  echo [ERROR] Kokoro installation failed.
  echo Install eSpeak NG for Windows and retry.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" backend\scripts\configure_local_audio.py
if errorlevel 1 exit /b 1

echo.
echo Kokoro is configured for local speech with automatic script fallback.
echo Restart start.bat to use it.
echo For fully no-Gemini audio, select Local extractive in Settings.
echo If phonemization fails, install eSpeak NG and add it to PATH.
pause
endlocal

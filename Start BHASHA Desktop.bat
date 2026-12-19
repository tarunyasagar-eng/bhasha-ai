@echo off
rem Starts the BHASHA AI desktop assistant: the backend (if it isn't already running) and the assistant window.
cd /d "%~dp0"
powershell -NoProfile -Command "if (-not (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)) { Write-Host 'Starting the BHASHA backend (models load in about 20 s)...'; Start-Process -WindowStyle Minimized -WorkingDirectory 'backend' -FilePath 'backend\venv\Scripts\python.exe' -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000' } else { Write-Host 'Backend already running.' }"
echo Starting the assistant window. Keep this window open; close it to stop the assistant.
backend\venv\Scripts\python.exe desktop\bhasha_desktop.py
if errorlevel 1 pause

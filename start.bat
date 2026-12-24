@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv || exit /b 1
)
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt || exit /b 1
echo Open http://localhost:8000 after the server starts.
.venv\Scripts\python.exe -m backend.server
pause

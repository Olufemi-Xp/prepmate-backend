@echo off
cd /d "%~dp0"
echo Starting PrepMate FastAPI backend on http://127.0.0.1:8000...
".\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --port 8000


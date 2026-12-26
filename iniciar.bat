@echo off
REM Arranque de desarrollo en Windows: API (8000) + Web (5173). Usa SQLite, cola inline y PAC sandbox.
setlocal
cd /d "%~dp0backend"
if not exist .venv (
  echo Creando entorno de Python...
  python -m venv .venv && .venv\Scripts\pip install -r ..\requirements\backend-dev.txt
)
.venv\Scripts\python -m app.cli init-db
if not exist fulvera.db.seeded (
  .venv\Scripts\python -m app.cli seed-demo && echo ok> fulvera.db.seeded
)
start "Fulvera API" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --reload --port 8000"
cd /d "%~dp0frontend"
if not exist node_modules call npm install
start "Fulvera Web" cmd /k "npm run dev"
timeout /t 4 >nul
start http://localhost:5173

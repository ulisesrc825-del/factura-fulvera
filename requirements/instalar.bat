@echo off
REM Instala TODO lo necesario para desarrollar Fulvera en Windows.
REM Uso:  requirements\instalar.bat          (versiones compatibles mas recientes)
REM       requirements\instalar.bat --lock   (versiones exactas probadas)
setlocal
set "REQ=%~dp0backend-dev.txt"
if /i "%~1"=="--lock" set "REQ=%~dp0backend-lock.txt"

echo == 1/5 Revisando Python y Node ==
where python >nul 2>nul
if errorlevel 1 (
  echo [X] Python no esta en el PATH. Instala Python 3.11+ desde https://www.python.org/downloads/
  exit /b 1
)
python "%~dp0verificar.py" --solo-sistema
if errorlevel 1 exit /b 1

echo == 2/5 Entorno virtual de Python ==
cd /d "%~dp0..\backend"
if not exist .venv (
  python -m venv .venv
  if errorlevel 1 exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r "%REQ%"
if errorlevel 1 exit /b 1

echo == 3/5 Base de datos local (SQLite) y datos demo ==
.venv\Scripts\python -m app.cli init-db
if errorlevel 1 exit /b 1
.venv\Scripts\python -m app.cli seed-demo
if errorlevel 1 exit /b 1

echo == 4/5 Dependencias del frontend ==
cd /d "%~dp0..\frontend"
call npm ci
if errorlevel 1 exit /b 1

echo == 5/5 Verificacion final ==
cd /d "%~dp0.."
backend\.venv\Scripts\python "%~dp0verificar.py"
if errorlevel 1 exit /b 1
echo.
echo Instalacion completa. Ejecuta iniciar.bat para arrancar el sitio.

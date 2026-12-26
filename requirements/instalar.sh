#!/usr/bin/env bash
# Instala TODO lo necesario para desarrollar Fulvera en Linux o macOS.
# Uso:  bash requirements/instalar.sh          (versiones compatibles más recientes)
#       bash requirements/instalar.sh --lock   (versiones exactas probadas)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
REQ="$HERE/backend-dev.txt"
[ "${1:-}" = "--lock" ] && REQ="$HERE/backend-lock.txt"
PY="$(command -v python3 || command -v python || true)"
[ -z "$PY" ] && { echo "[X] Instala Python 3.11+ (ver requirements/sistema.txt)"; exit 1; }

echo "== 1/5 Revisando Python y Node =="
"$PY" "$HERE/verificar.py" --solo-sistema

echo "== 2/5 Entorno virtual de Python =="
cd "$ROOT/backend"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r "$REQ"

echo "== 3/5 Base de datos local (SQLite) y datos demo =="
.venv/bin/python -m app.cli init-db
.venv/bin/python -m app.cli seed-demo

echo "== 4/5 Dependencias del frontend =="
cd "$ROOT/frontend"
npm ci

echo "== 5/5 Verificación final =="
cd "$ROOT"
backend/.venv/bin/python "$HERE/verificar.py"
echo
echo "Instalación completa. Arranca con:"
echo "  (cd backend && .venv/bin/python -m uvicorn app.main:app --reload --port 8000)"
echo "  (cd frontend && npm run dev)      # luego abre http://localhost:5173"

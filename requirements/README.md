# Requisitos e instalación

Esta carpeta tiene todo lo necesario para instalar Fulvera en una computadora nueva después de clonar el repositorio.

| Archivo | Para qué sirve |
|---|---|
| [sistema.txt](sistema.txt) | Programas que necesitas tener instalados antes: Python, Node y Git |
| [backend.txt](backend.txt) | Paquetes de Python para ejecutar el backend. Apunta a `backend/requirements.txt`, que también usa Docker |
| [backend-dev.txt](backend-dev.txt) | Lo anterior más las herramientas de pruebas (pytest). **Es el que usan los colaboradores** |
| [backend-lock.txt](backend-lock.txt) | Versiones exactas con las que se probó el proyecto. Úsalo si algo se rompe con versiones nuevas |
| `frontend/package.json` y `package-lock.json` | Dependencias del frontend. Se instalan con `npm ci` |
| [instalar.bat](instalar.bat) / [instalar.sh](instalar.sh) | Instalan todo de una vez en Windows o en Linux/macOS |
| [verificar.py](verificar.py) | Revisa qué falta y dice cómo arreglarlo |

## Opción 1: automática (recomendada)

1. Instala lo que pide [sistema.txt](sistema.txt): **Python 3.11 o superior** y **Node.js 20 o 22**.
2. Desde la raíz del proyecto, ejecuta el script de tu sistema:

   ```bat
   :: Windows
   requirements\instalar.bat
   ```
   ```bash
   # Linux / macOS
   bash requirements/instalar.sh
   ```

   Agrega `--lock` al final para instalar las versiones exactas probadas.
3. Arranca el sitio con `iniciar.bat` (Windows) y abre http://localhost:5173.

## Opción 2: manual

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate                      # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r ../requirements/backend-dev.txt
python -m app.cli init-db                   # crea la base SQLite y aplica las migraciones
python -m app.cli seed-demo                 # empresa, usuarios y catálogo de demostración
python -m uvicorn app.main:app --reload --port 8000

# Frontend (en otra terminal)
cd frontend
npm ci
npm run dev                                 # http://localhost:5173
```

Comprueba la instalación con:

```bash
python requirements/verificar.py
cd backend && .venv\Scripts\python -m pytest -q   # deben pasar todas las pruebas
```

Los usuarios demo y sus contraseñas están en el [README principal](../README.md#1-arranque-rápido-desarrollo-en-windows).

## Opción 3: pedírselo a una IA

Abre el proyecto en tu editor con un asistente (Claude Code, Cursor, Copilot, Codex…) y pégale esto:

> Instala todos los requisitos de este proyecto siguiendo `requirements/README.md`. Revisa primero que tenga los programas de `requirements/sistema.txt`. Ejecuta el script de instalación de mi sistema operativo, luego `python requirements/verificar.py` y las pruebas del backend. Si algo falla, explícame el error y corrígelo sin modificar el código de la aplicación.

El archivo [AGENTS.md](../AGENTS.md) en la raíz le da a la IA los pasos exactos y las reglas del proyecto. Casi todos los asistentes lo leen solos.

## Problemas comunes

| Síntoma | Solución |
|---|---|
| `python` no se reconoce (Windows) | Reinstala Python marcando **Add python.exe to PATH**, o usa `py -3` en lugar de `python` |
| `.venv\Scripts\activate` está bloqueado en PowerShell | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, o no actives el entorno y usa `.venv\Scripts\python` directamente |
| `npm ci` falla por `package-lock.json` | Usa `npm install`. Si cambiaste dependencias, sube el `package-lock.json` actualizado |
| Error al compilar `lxml`, `cryptography` o `asyncpg` | Tu versión de Python es demasiado nueva y no hay ruedas precompiladas. Usa Python 3.12 o 3.13 |
| El puerto 8000 o 5173 está ocupado | Cierra la otra instancia o cambia el puerto (`--port 8001`; en el frontend, edita el proxy de `vite.config.ts`) |

## Si agregas una dependencia

- **Python:** agrégala a `backend/requirements.txt`, o a `requirements/backend-dev.txt` si solo sirve para desarrollo. Después regenera el lock:
  `backend\.venv\Scripts\python -m pip freeze > requirements\backend-lock.txt`
- **Frontend:** usa `npm install paquete` dentro de `frontend/` y sube el `package.json` junto con el `package-lock.json`.

Nunca subas `.env`, `backend/.secrets/`, `backend/.venv/` ni `node_modules/`. Ya están en el `.gitignore`. Cada colaborador genera sus propias llaves de desarrollo automáticamente la primera vez que arranca el backend.

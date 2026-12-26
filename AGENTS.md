# Instrucciones para asistentes de IA

Fulvera es un sistema de facturación CFDI 4.0 para una sola empresa (single-tenant). El backend usa FastAPI y está en `backend/`. El frontend usa React, Vite y TypeScript y está en `frontend/`. Las reglas de negocio están en `documentacion/` y la guía general en `README.md`.

## Instalar requisitos

La guía completa está en `requirements/README.md`.

1. Revisa los requisitos de `requirements/sistema.txt`: Python 3.11 o superior y Node 18 o superior. Si falta alguno, díselo al usuario. No lo instales a nivel sistema sin su permiso.
2. Ejecuta el script del sistema operativo desde la raíz:
   - Windows: `requirements\instalar.bat` (con `--lock` instala las versiones exactas probadas)
   - Linux/macOS: `bash requirements/instalar.sh`
3. Verifica la instalación:
   - `python requirements/verificar.py` debe terminar en "Todo listo".
   - `cd backend` y luego `.venv/Scripts/python -m pytest -q` (en Linux/macOS: `.venv/bin/python`) deben pasar todas las pruebas.
4. Para arrancar en Windows usa `iniciar.bat`. En Linux/macOS usa `uvicorn app.main:app --reload --port 8000` dentro de `backend/` y `npm run dev` dentro de `frontend/`. El sitio queda en http://localhost:5173.

## Reglas del proyecto

- Los montos usan siempre `decimal.Decimal`, nunca `float`.
- Una factura timbrada es inmutable: lo impiden triggers en la base de datos.
- `audit_log` es append-only.
- Instala las dependencias de Python dentro de `backend/.venv` y nunca a nivel global.
- Las dependencias nuevas van en `backend/requirements.txt`. Las de desarrollo van en `requirements/backend-dev.txt`.
- Nunca subas a git ni muestres el contenido de `.env`, `backend/.secrets/` o archivos `.key`/`.cer` reales.
- El modo de desarrollo no necesita PostgreSQL, Redis ni Docker: usa SQLite, una cola inline y el PAC sandbox.
- Después de cambiar el backend, corre `pytest`. Después de cambiar el frontend, corre `npm run build`, que también revisa los tipos.

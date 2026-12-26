"""Verifica que la máquina tenga todo lo necesario para correr Fulvera.

Uso (desde la raíz del proyecto, con cualquier Python 3):
    python requirements/verificar.py                 # revisión completa
    python requirements/verificar.py --solo-sistema  # solo Python y Node

Sale con código 0 si todo está bien y 1 si falta algo. Solo usa la librería estándar.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
MIN_PY = (3, 11)
MIN_NODE = 18
MODULES = [
    "fastapi", "uvicorn", "pydantic", "pydantic_settings", "sqlalchemy", "aiosqlite",
    "asyncpg", "alembic", "argon2", "jwt", "pyotp", "cryptography", "lxml", "reportlab",
    "celery", "redis", "boto3", "httpx", "multipart", "email_validator", "pytest", "pytest_asyncio",
]

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

errores: list[str] = []


def ok(msg: str) -> None:
    print(f"  [OK] {msg}")


def fallo(msg: str, ayuda: str) -> None:
    print(f"  [X]  {msg}\n       -> {ayuda}")
    errores.append(msg)


def run(cmd: list[str], cwd: Path | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def venv_python() -> Path:
    sub = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return BACKEND / ".venv" / sub


def check_sistema() -> None:
    print("Sistema")
    v = sys.version_info
    if (v.major, v.minor) >= MIN_PY:
        ok(f"Python {v.major}.{v.minor}.{v.micro}")
    else:
        fallo(f"Python {v.major}.{v.minor} es muy viejo", "Instala Python 3.11 o superior (ver requirements/sistema.txt)")

    node = shutil.which("node")
    if not node:
        fallo("Node.js no está instalado", "Instala Node.js 20 o 22 LTS desde https://nodejs.org/")
    else:
        _, out = run([node, "--version"])
        try:
            major = int(out.lstrip("v").split(".")[0])
        except ValueError:
            major = 0
        if major >= MIN_NODE:
            ok(f"Node.js {out}")
        else:
            fallo(f"Node.js {out} es muy viejo", "Actualiza a Node.js 20 o 22 LTS")
    if shutil.which("npm"):
        ok("npm disponible")
    else:
        fallo("npm no está en el PATH", "Reinstala Node.js (incluye npm)")


def check_backend() -> None:
    print("Backend")
    py = venv_python()
    if not py.exists():
        fallo("No existe backend/.venv", "Ejecuta requirements/instalar.bat (Windows) o requirements/instalar.sh (Linux/macOS)")
        return
    ok("Entorno virtual backend/.venv")
    code = "import importlib,sys\nm=[x for x in sys.argv[1:] if not importlib.util.find_spec(x)]\nprint(' '.join(m))"
    rc, out = run([str(py), "-c", "import importlib.util\n" + code, *MODULES])
    if rc != 0:
        fallo("No se pudo revisar el entorno virtual", out[-300:])
    elif out:
        fallo(f"Faltan paquetes de Python: {out}", "pip install -r requirements/backend-dev.txt (con el .venv activo)")
    else:
        ok(f"{len(MODULES)} paquetes de Python importables")
    rc, out = run([str(py), "-c", "import app.main"], cwd=BACKEND)
    if rc == 0:
        ok("La app FastAPI carga sin errores")
    else:
        fallo("La app FastAPI no carga", out.splitlines()[-1] if out else "error desconocido")


def check_frontend() -> None:
    print("Frontend")
    bin_vite = FRONTEND / "node_modules" / ".bin" / ("vite.cmd" if os.name == "nt" else "vite")
    if bin_vite.exists():
        ok("Dependencias de npm instaladas (frontend/node_modules)")
    else:
        fallo("Faltan las dependencias del frontend", "cd frontend && npm ci")


def main() -> int:
    print("== Verificación de requisitos de Fulvera ==")
    check_sistema()
    if "--solo-sistema" not in sys.argv:
        check_backend()
        check_frontend()
    print()
    if errores:
        print(f"Faltan {len(errores)} cosa(s). Corrige lo marcado con [X] y vuelve a correr este script.")
        return 1
    print("Todo listo. Arranca con iniciar.bat (Windows) o con los comandos de requirements/README.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

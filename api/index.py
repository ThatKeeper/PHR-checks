"""Punto de entrada para Vercel: expone la aplicación ASGI de FastAPI.

vercel.json redirige TODAS las rutas aquí (la app sirve también /, /login y /static). En el servidor local no se usa:
allí arranca uvicorn desde scripts/entrypoint.sh."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402,F401

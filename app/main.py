"""Punto de entrada de PHR Contable."""
import logging
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.api.v1.router import api_router
from app.api.deps import get_client_ip
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import register_error_handlers
from app.core.logging import setup_logging
from app.core.ratelimit import Limits, SlidingWindowLimiter, classify
from app.services import auth as auth_service
from app import __version__

BASE_DIR = Path(__file__).resolve().parent
logger = logging.getLogger("phr.http")

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
DOCS_PATHS = ("/api/docs", "/api/openapi.json")


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    prod = settings.is_production

    app = FastAPI(
        title="PHR Contable",
        version=__version__,
        docs_url=None if prod else "/api/docs",
        redoc_url=None,
        openapi_url=None if prod else "/api/openapi.json",
    )
    register_error_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    limiter = SlidingWindowLimiter()
    limits = Limits(settings.rate_limit_api_per_min, settings.rate_limit_upload_per_min, settings.rate_limit_export_per_min)

    def _early_error(status_code: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message, "details": None}}, status_code=status_code, headers=headers)

    def guard(request: Request) -> JSONResponse | None:
        """Rechaza antes de procesar: cuerpo declarado demasiado grande o demasiadas peticiones desde la misma IP."""
        path = request.url.path
        if not path.startswith("/api/"):
            return None
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > settings.max_request_size:
            return _early_error(413, "payload_too_large", "La solicitud supera el tamaño máximo permitido.")
        if settings.rate_limit_enabled:
            rule = classify(request.method, path, limits)
            if rule:
                group, maximum = rule
                ip = get_client_ip(request) or "desconocida"
                allowed, retry_after = limiter.hit(f"{group}:{ip}", maximum)
                if not allowed:
                    return _early_error(429, "rate_limited", f"Demasiadas solicitudes. Vuelve a intentarlo en {retry_after} s.",
                                        {"Retry-After": str(retry_after)})
        return None

    @app.middleware("http")
    async def http_middleware(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        status = 500
        try:
            if settings.should_auto_migrate:
                from app.core.bootstrap import ensure_ready

                ensure_ready()   # solo hace algo en la primera petición de cada instancia
            early = guard(request)
            response = early if early is not None else await call_next(request)
            status = response.status_code
        finally:
            logger.info(
                "request",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
        path = request.url.path
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        if path not in DOCS_PATHS:  # Swagger (solo desarrollo) carga recursos externos
            response.headers["Content-Security-Policy"] = CSP
            response.headers["X-Frame-Options"] = "DENY"
        if not path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        elif path.startswith(("/static/fonts/", "/static/images/")):
            response.headers["Cache-Control"] = "public, max-age=604800"   # no cambian entre versiones
        else:
            # JS/CSS: el navegador guarda la copia pero la revalida (ETag -> 304). Tras actualizar, nunca queda código viejo.
            response.headers["Cache-Control"] = "no-cache"
        if settings.session_cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    app.include_router(api_router, prefix="/api/v1")
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=BASE_DIR / "templates")
    page_context = {
        "app_name": "PHR Contable", "version": __version__, "serverless": settings.serverless,
        # Límites reales del servidor: el navegador avisa ANTES de subir (en Vercel son menores que en el servidor local)
        "limits": {"upload": settings.max_upload_size, "request": settings.max_request_size, "scan_pages": settings.max_scan_pages},
    }

    def has_session(request: Request, db: Session) -> bool:
        return auth_service.resolve_session(db, request.cookies.get(settings.session_cookie_name)) is not None

    @app.get("/", include_in_schema=False)
    def index(request: Request, db: Session = Depends(get_db)):
        if not has_session(request, db):
            return RedirectResponse("/login", status_code=303)
        return templates.TemplateResponse(request, "app.html", page_context)

    def registration_open(db: Session) -> bool:
        from app.services import registration
        return registration.get_config(db)["enabled"]

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request, db: Session = Depends(get_db)):
        if has_session(request, db):
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "login.html", {**page_context, "registration_enabled": registration_open(db)})

    @app.get("/registro", include_in_schema=False)
    def register_page(request: Request, db: Session = Depends(get_db)):
        if has_session(request, db):
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "registro.html", {**page_context, "registration_enabled": registration_open(db)})

    @app.get("/aprobar", include_in_schema=False)
    def approve_page(request: Request):
        # Página estática: el token viaja en la URL del correo y se valida al pulsar (POST), nunca al abrirla
        # (los antivirus de correo abren los enlaces por su cuenta y no deben poder aprobar nada).
        return templates.TemplateResponse(request, "aprobar.html", page_context)

    return app


app = create_app()

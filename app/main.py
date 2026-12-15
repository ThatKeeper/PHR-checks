"""Punto de entrada de PHR Consultas."""
import asyncio
import logging
import time
from contextlib import asynccontextmanager
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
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

# 'wasm-unsafe-eval' solo permite compilar WebAssembly (el OCR del escáner, servido desde /static/vendor); no habilita
# eval() de JavaScript. worker-src 'self': el OCR corre en un Web Worker del mismo origen.
CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; style-src 'self'; "
    "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
DOCS_PATHS = ("/api/docs", "/api/openapi.json")
MAX_QUERY_LENGTH = 4096          # ningún filtro legítimo necesita más; corta abusos antes de validar
GATEWAY_MAX_UPLOAD = 4_194_304    # 4 MiB por archivo cuando se entra por la pasarela de Vercel
GATEWAY_MAX_REQUEST = 4_500_000
CLOUD_REFUSED = (
    "<!DOCTYPE html><html lang=es><meta charset=utf-8><title>PHR Consultas</title>"
    "<body style='font:16px system-ui;max-width:40rem;margin:4rem auto;padding:0 1rem'>"
    "<h1 style='color:#1E5290'>Esta versión no guarda datos en Vercel</h1>"
    "<p>Los datos de PHR Consultas viven en la computadora de la oficina. En Vercel solo se despliega la pasarela: "
    "en el proyecto, <b>Settings → Build and Deployment → Root Directory</b> = <code>vercel-gateway</code>, y vuelve a desplegar.</p>"
    "<p>Guía: docs/pasarela-vercel.md</p></body></html>"
)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """En el servidor local (no en Vercel ni en pruebas) programa la copia diaria en Google Drive."""
    settings = get_settings()
    task = None
    if not settings.serverless and settings.app_env != "test" and settings.drive_backup_hour >= 0:
        from app.services.gdrive.scheduler import daily_backup_loop

        task = asyncio.create_task(daily_backup_loop(settings.drive_backup_hour))
    try:
        yield
    finally:
        if task:
            task.cancel()


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    prod = settings.is_production

    app = FastAPI(
        lifespan=_lifespan,
        title="PHR Consultas",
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
        """Rechaza antes de procesar: entrada directa al túnel sin pasar por la pasarela, cuerpo declarado demasiado
        grande o demasiadas peticiones desde la misma IP."""
        from app.core.gateway import blocked_direct_access, is_https

        if blocked_direct_access(request):
            return _early_error(403, "gateway_only", "Entra por la dirección oficial de PHR Consultas.")
        path = request.url.path
        if len(request.url.query) > MAX_QUERY_LENGTH:
            return _early_error(414, "query_too_long", "La dirección es demasiado larga.")
        if settings.https_required and path != "/api/v1/health" and not is_https(request):
            # HTTPS obligatorio: las páginas se redirigen; la API rechaza (nunca se reenvía un cuerpo por HTTP)
            if request.method in ("GET", "HEAD") and not path.startswith("/api/"):
                target = request.url.replace(scheme="https")
                return RedirectResponse(str(target), status_code=308)
            return _early_error(403, "https_required", "Esta dirección solo funciona con HTTPS.")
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
            if settings.serverless and not settings.allow_cloud_database:
                status = 503
                return HTMLResponse(CLOUD_REFUSED, status_code=503, headers={"Cache-Control": "no-store"})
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
        from app.core.gateway import is_https

        secure_request = is_https(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        if path not in DOCS_PATHS:  # Swagger (solo desarrollo) carga recursos externos
            response.headers["Content-Security-Policy"] = CSP + ("; upgrade-insecure-requests" if secure_request else "")
            response.headers["X-Frame-Options"] = "DENY"
        if not path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        elif path.startswith(("/static/fonts/", "/static/images/")):
            response.headers["Cache-Control"] = "public, max-age=604800"   # no cambian entre versiones
        else:
            # JS/CSS: el navegador guarda la copia pero la revalida (ETag -> 304). Tras actualizar, nunca queda código viejo.
            response.headers["Cache-Control"] = "no-cache"
        if settings.session_cookie_secure or secure_request:   # HSTS solo tiene efecto (y sentido) sobre HTTPS
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
        return response

    app.include_router(api_router, prefix="/api/v1")
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=BASE_DIR / "templates")
    page_context = {
        "app_name": "PHR Consultas", "version": __version__, "serverless": settings.serverless,
        # Límites reales del servidor: el navegador avisa ANTES de subir (en Vercel son menores que en el servidor local)
        "limits": {"upload": settings.max_upload_size, "request": settings.max_request_size, "scan_pages": settings.max_scan_pages},
    }

    def has_session(request: Request, db: Session) -> bool:
        return auth_service.resolve_session(db, request.cookies.get(settings.session_cookie_name)) is not None

    @app.get("/", include_in_schema=False)
    def index(request: Request, db: Session = Depends(get_db)):
        if not has_session(request, db):
            return RedirectResponse("/login", status_code=303)
        from app.core.gateway import via_gateway

        if via_gateway(request):  # por Vercel cada petición admite ~4.5 MB: se avisa antes de subir algo más grande
            limits = page_context["limits"]
            return templates.TemplateResponse(request, "app.html", {**page_context, "limits": {
                **limits, "upload": min(limits["upload"], GATEWAY_MAX_UPLOAD), "request": min(limits["request"], GATEWAY_MAX_REQUEST)}})
        return templates.TemplateResponse(request, "app.html", page_context)

    def registration_open(db: Session) -> bool:
        from app.services import registration
        return registration.get_config(db)["enabled"]

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request, db: Session = Depends(get_db)):
        if has_session(request, db):
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "login.html", {**page_context, "registration_enabled": registration_open(db),
                                                                  "site_verification": settings.google_site_verification})

    @app.get("/registro", include_in_schema=False)
    def register_page(request: Request, db: Session = Depends(get_db)):
        if has_session(request, db):
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "registro.html", {**page_context, "registration_enabled": registration_open(db)})

    # ---------------------------------------------------------------- páginas públicas (Google las pide para publicar la app)
    legal_context = {**page_context, "contact_email": settings.contact_email, "site_verification": settings.google_site_verification}

    @app.get("/acerca", include_in_schema=False)
    def about_page(request: Request):
        return templates.TemplateResponse(request, "acerca.html", legal_context)

    @app.get("/privacidad", include_in_schema=False)
    def privacy_page(request: Request):
        return templates.TemplateResponse(request, "privacidad.html", legal_context)

    @app.get("/terminos", include_in_schema=False)
    def terms_page(request: Request):
        return templates.TemplateResponse(request, "terminos.html", legal_context)

    if settings.google_site_verification_file:   # archivo de verificación de Google Search Console (nombre validado)
        verification_name = settings.google_site_verification_file

        @app.get(f"/{verification_name}", include_in_schema=False)
        def google_site_verification_file():
            return PlainTextResponse(f"google-site-verification: {verification_name}")

    @app.get("/aprobar", include_in_schema=False)
    def approve_page(request: Request):
        # Página estática: el token viaja en la URL del correo y se valida al pulsar (POST), nunca al abrirla
        # (los antivirus de correo abren los enlaces por su cuenta y no deben poder aprobar nada).
        return templates.TemplateResponse(request, "aprobar.html", page_context)

    return app


app = create_app()

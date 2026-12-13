"""Errores de aplicación con formato de respuesta consistente.

Formato: {"error": {"code": "...", "message": "...", "details": ...}}
"""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("phr.errors")


class AppError(Exception):
    status_code = 400
    code = "bad_request"
    message = "La solicitud no se pudo procesar."

    def __init__(self, message: str | None = None, *, details=None, headers: dict | None = None, code: str | None = None):
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details
        self.headers = headers
        if code:
            self.code = code


class Unauthorized(AppError):
    status_code = 401
    code = "not_authenticated"
    message = "Debes iniciar sesión."


class InvalidCredentials(AppError):
    status_code = 401
    code = "invalid_credentials"
    message = "Correo o contraseña incorrectos."


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"
    message = "No tienes permiso para realizar esta acción."


class NotFound(AppError):
    status_code = 404
    code = "not_found"
    message = "No se encontró el recurso solicitado."


class Conflict(AppError):
    status_code = 409
    code = "conflict"
    message = "La operación entra en conflicto con datos existentes."


class PayloadTooLarge(AppError):
    status_code = 413
    code = "payload_too_large"
    message = "El archivo supera el tamaño máximo permitido."


class UnsupportedMedia(AppError):
    status_code = 415
    code = "unsupported_media"
    message = "Este tipo de archivo no tiene vista previa."


class ValidationFailed(AppError):
    """Regla de negocio incumplida en un campo concreto (se muestra junto al campo en el formulario)."""

    status_code = 422
    code = "validation_error"
    message = "Los datos enviados no son válidos."

    def __init__(self, field: str, message: str):
        super().__init__(self.message, details=[{"field": field, "message": message}])


class TooManyAttempts(AppError):
    status_code = 429
    code = "too_many_attempts"

    def __init__(self, retry_after_seconds: int):
        minutes = max(1, -(-retry_after_seconds // 60))
        super().__init__(
            f"Demasiados intentos fallidos. Vuelve a intentarlo en {minutes} min.",
            details={"retry_after_seconds": retry_after_seconds},
            headers={"Retry-After": str(retry_after_seconds)},
        )


def _body(code: str, message: str, details=None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse(
            _body(exc.code, exc.message, exc.details), status_code=exc.status_code, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # Nunca devolver "input": podría contener contraseñas u otros datos sensibles.
        details = [
            {"field": ".".join(str(p) for p in e.get("loc", ()) if p != "body"), "message": e.get("msg", "")}
            for e in exc.errors()
        ]
        return JSONResponse(
            _body("validation_error", "Los datos enviados no son válidos.", details), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        message = "No se encontró el recurso solicitado." if exc.status_code == 404 else "Error en la solicitud."
        return JSONResponse(_body("http_error", message), status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError):
        logger.warning("Conflicto de integridad en %s %s", request.method, request.url.path)
        return JSONResponse(
            _body("conflict", "No se pudo completar la operación: el registro entra en conflicto con otros datos."),
            status_code=409,
        )

    from app.services.gdrive.client import DriveAuthError, DriveError

    @app.exception_handler(DriveError)
    async def _drive(request: Request, exc: DriveError):
        # Fallo al hablar con Google Drive: se informa sin detalles internos (el motivo de Google sí es útil).
        logger.warning("Google Drive respondió %s (%s) en %s %s", exc.status, exc.reason, request.method, request.url.path)
        if isinstance(exc, DriveAuthError):
            return JSONResponse(_body("drive_auth", "Google Drive retiró el acceso. Vuelve a conectarlo en Configuración → Google Drive."), status_code=503)
        if exc.reason in ("storageQuotaExceeded", "quotaExceeded"):
            return JSONResponse(_body("drive_full", "Tu Google Drive no tiene espacio libre. Libera espacio o amplía el almacenamiento."), status_code=507)
        return JSONResponse(_body("drive_error", f"Google Drive no pudo completar la operación: {exc}"), status_code=502)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.exception("Error no controlado en %s %s", request.method, request.url.path)
        return JSONResponse(
            _body("internal_error", "Ocurrió un error interno. Inténtalo de nuevo."), status_code=500
        )

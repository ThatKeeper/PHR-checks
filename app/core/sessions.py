"""Cookie de sesión y etiqueta legible del dispositivo."""
from fastapi import Response

from app.core.config import get_settings


def _secure(request) -> bool:
    """Secure siempre en HTTPS público (configuración) y también cuando la petición llega por la pasarela de Vercel,
    aunque la PC atienda la red local por HTTP."""
    if get_settings().session_cookie_secure:
        return True
    if request is None:
        return False
    from app.core.gateway import via_gateway
    return via_gateway(request)


def set_session_cookie(response: Response, token: str, request=None) -> None:
    s = get_settings()
    response.set_cookie(
        key=s.session_cookie_name,
        value=token,
        max_age=s.session_max_days * 86400,
        path="/",
        httponly=True,
        secure=_secure(request),
        samesite="lax",
    )


def clear_session_cookie(response: Response, request=None) -> None:
    s = get_settings()
    response.delete_cookie(
        key=s.session_cookie_name, path="/", httponly=True, secure=_secure(request), samesite="lax"
    )


def device_label_from_ua(user_agent: str | None) -> str:
    if not user_agent:
        return "Dispositivo desconocido"
    ua = user_agent.lower()
    if "iphone" in ua:
        system = "iPhone"
    elif "ipad" in ua:
        system = "iPad"
    elif "android" in ua:
        system = "Android"
    elif "windows" in ua:
        system = "Windows"
    elif "macintosh" in ua or "mac os" in ua:
        system = "Mac"
    elif "linux" in ua:
        system = "Linux"
    else:
        system = "otro sistema"

    if "edg/" in ua or "edga/" in ua or "edgios/" in ua:
        browser = "Edge"
    elif "opr/" in ua or "opera" in ua:
        browser = "Opera"
    elif "firefox" in ua or "fxios" in ua:
        browser = "Firefox"
    elif "chrome" in ua or "crios" in ua:
        browser = "Chrome"
    elif "safari" in ua:
        browser = "Safari"
    else:
        browser = "Navegador"
    return f"{browser} en {system}"

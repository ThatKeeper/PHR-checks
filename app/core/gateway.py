"""Pasarela Vercel → PC (v1.6).

Vercel recibe al visitante con HTTPS y reenvía la petición a esta PC por el túnel (Tailscale Funnel), añadiendo:
- `X-PHR-Gateway`: la clave compartida (GATEWAY_SECRET). Prueba que la petición viene de NUESTRA pasarela.
- `X-PHR-Client-IP`: la IP real del visitante (Vercel la conoce; el túnel no).
- `X-PHR-Forwarded-Host`: la dirección pública (p. ej. phr-consultas.vercel.app), para validar el Origin y los enlaces.

Esas cabeceras solo se creen si la clave coincide (comparación en tiempo constante). Sin pasarela configurada, nada
cambia respecto al servidor local de siempre.
"""
import hmac

from starlette.requests import HTTPConnection

from app.core.config import get_settings

SECRET_HEADER = "x-phr-gateway"
IP_HEADER = "x-phr-client-ip"
HOST_HEADER = "x-phr-forwarded-host"


def via_gateway(request: HTTPConnection) -> bool:
    secret = get_settings().gateway_secret
    sent = request.headers.get(SECRET_HEADER)
    return bool(secret and sent) and hmac.compare_digest(sent.encode(), secret.encode())


def gateway_client_ip(request: HTTPConnection) -> str | None:
    if not via_gateway(request):
        return None
    value = request.headers.get(IP_HEADER, "").split(",")[0].strip()
    return value[:64] or None


def public_host(request: HTTPConnection) -> str | None:
    if not via_gateway(request):
        return None
    value = request.headers.get(HOST_HEADER, "").strip().lower()
    return value if value and all(c.isalnum() or c in ".-:" for c in value) else None


def blocked_direct_access(request: HTTPConnection) -> bool:
    """True si se entró por la dirección del túnel sin pasar por la pasarela (la del túnel no debe usarse directamente)."""
    hosts = get_settings().gateway_only_hosts_list
    if not hosts:
        return False
    host = request.headers.get("host", "").split(":")[0].lower()
    return host in hosts and not via_gateway(request)


def request_base_url(request: HTTPConnection) -> str:
    """Dirección base que ve el visitante: la pública de Vercel si vino por la pasarela; si no, la de la petición."""
    host = public_host(request)
    return f"https://{host}" if host else str(request.base_url).rstrip("/")


def is_https(request: HTTPConnection) -> bool:
    """La petición llegó al navegador por HTTPS: directa, tras Vercel/Caddy (X-Forwarded-Proto) o por la pasarela."""
    if request.url.scheme == "https" or via_gateway(request):
        return True
    return request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"

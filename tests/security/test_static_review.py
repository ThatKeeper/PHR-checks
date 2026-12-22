"""Revisión estática de seguridad. No arranca la aplicación (solo lee el código), así que corre en cualquier entorno.

1. Inventario de rutas: toda ruta de la API exige sesión (`require_auth`/`require_client`) salvo una lista cerrada.
2. Las rutas de datos de negocio exigen cliente activo (`require_client`) o están en una lista explícita de excepciones.
3. Sin `innerHTML`, `eval`, `document.write`… en el JavaScript (XSS).
4. Sin SQL construido con texto dinámico.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "app"
ENDPOINTS = ROOT / "api" / "v1" / "endpoints"
HTTP = {"get", "post", "put", "patch", "delete"}

# Rutas sin sesión (cada una justificada). Cualquier ruta nueva sin auth hace fallar la prueba.
# register: solicitud de acceso (queda pendiente; no da acceso). registration_lookup/decide: autorizadas por el token
# de un solo uso del enlace enviado al aprobador. drive/backup_cron: copia diaria de Vercel Cron, autorizada por
# «Authorization: Bearer CRON_SECRET» (sin CRON_SECRET no hace nada) y sin datos en la respuesta salvo el resultado.
PUBLIC = {("health", "health"), ("auth", "login"), ("auth", "register"), ("auth", "registration_lookup"), ("auth", "registration_decide"),
          ("drive", "backup_cron")}
# Rutas con sesión pero SIN cliente activo: son de la cuenta, no de un cliente contable.
# drive: conexión con Google Drive y copias de seguridad (de toda la oficina; solo el propietario la cambia).
ACCOUNT_LEVEL_MODULES = {"auth", "settings", "health", "users", "drive", "roles"}
# Módulos que gestionan clientes (el cliente es el propio recurso, se valida por pertenencia al administrador).
CLIENT_MANAGEMENT = {"clients"}
# Excepciones puntuales dentro de módulos de negocio.
# Las categorías documentales son de la cuenta (tabla sin client_id), no de un cliente contable.
NO_CLIENT_ROUTES = {("documents", "list_categories"), ("documents", "create_category"), ("documents", "update_category"),
                    # Catálogos DGII y directorio de contribuyentes (RNC → nombre): son de la oficina, sin client_id.
                    ("dgii", "catalogs"), ("dgii", "list_taxpayers"), ("dgii", "get_taxpayer"), ("dgii", "save_taxpayer"),
                    ("dgii", "delete_taxpayer"), ("dgii", "import_taxpayers"),
                    ("dgii", "create_taxpayer"), ("dgii", "suggest_taxpayers"), ("dgii", "import_taxpayer_batch"),
                    # Estado del almacenamiento de archivos (si Drive está conectado): es de la oficina, no de un cliente.
                    ("documents", "storage_status")}


def _routes():
    for path in sorted(ENDPOINTS.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            verbs = [d.func.attr for d in node.decorator_list
                     if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in HTTP]
            if not verbs:
                continue
            deps = {n.id for n in ast.walk(node.args) if isinstance(n, ast.Name)}
            yield path.stem, node.name, verbs[0], deps


def test_there_are_routes_to_check():
    assert len(list(_routes())) > 40


def test_every_route_requires_a_session_except_the_closed_public_list():
    unprotected = [(m, f) for m, f, _, src in _routes() if (m, f) not in PUBLIC and not (src & {"require_auth", "require_client"})]
    assert unprotected == [], f"Rutas sin autenticación: {unprotected}"


def test_public_routes_are_exactly_the_expected_ones():
    open_routes = {(m, f) for m, f, _, src in _routes() if not (src & {"require_auth", "require_client"})}
    assert open_routes == PUBLIC


def test_business_routes_are_scoped_to_the_active_client():
    missing = [(m, f) for m, f, _, src in _routes()
               if m not in ACCOUNT_LEVEL_MODULES | CLIENT_MANAGEMENT and (m, f) not in NO_CLIENT_ROUTES and "require_client" not in src]
    assert missing == [], f"Rutas de negocio sin require_client: {missing}"


def test_client_management_routes_check_ownership_through_the_repository():
    text = (ENDPOINTS / "clients.py").read_text(encoding="utf-8")
    assert "require_auth" in text and "can_access_client" in text and text.count("_accessible(") >= 5


def test_javascript_has_no_dangerous_sinks():
    banned = re.compile(r"\.innerHTML\b|\.outerHTML\b|insertAdjacentHTML|document\.write|\beval\s*\(|new Function\s*\(|setTimeout\(\s*['\"]|\.srcdoc\b")
    hits = []
    for path in (ROOT / "static" / "js").rglob("*.js"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0]
            if banned.search(code):
                hits.append(f"{path.relative_to(ROOT)}:{n}")
    assert hits == [], hits


def test_javascript_does_not_keep_secrets_in_web_storage():
    hits = [p.name for p in (ROOT / "static" / "js").rglob("*.js")
            if re.search(r"(localStorage|sessionStorage)\.setItem\([^)]*(token|password|session|csrf)", p.read_text(encoding="utf-8"), re.I)]
    assert hits == []


def test_html_templates_have_no_inline_scripts_or_handlers():
    bad = []
    for path in list((ROOT / "templates").rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        if re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text) or re.search(r"\son(click|load|error|submit)\s*=", text, re.I):
            bad.append(path.name)
    assert bad == []


def test_no_sql_built_with_string_formatting_in_application_code():
    offenders = []
    for path in ROOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in {"text", "execute", "exec_driver_sql"}:
                arg = node.args[0] if node.args else None
                if isinstance(arg, (ast.JoinedStr, ast.BinOp)) or (isinstance(arg, ast.Call) and getattr(arg.func, "attr", "") == "format"):
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert offenders == [], offenders


def test_session_cookie_is_httponly_and_samesite():
    text = (ROOT / "core" / "sessions.py").read_text(encoding="utf-8").replace(" ", "")
    assert text.count("httponly=True") >= 2 and 'samesite="lax"' in text and text.count("secure=_secure(request)") == 2
    assert "ifget_settings().session_cookie_secure:\nreturnTrue" in text   # la configuración HTTPS siempre manda


def test_drafts_never_keep_passwords_or_files():
    form = (ROOT / "static" / "js" / "components" / "form.js").read_text(encoding="utf-8")
    assert "NOT_DRAFTED = new Set(['file', 'password'])" in form
    assert "c.field.type === 'password')" in form      # un formulario con contraseña no guarda borrador
    register = (ROOT / "static" / "js" / "pages" / "register.js").read_text(encoding="utf-8")
    saved = re.search(r"saveDraft\(DRAFT, (\{.*?\})\)", register).group(1)
    assert "password" not in saved

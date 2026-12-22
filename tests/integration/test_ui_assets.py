"""Interfaz v1.1: plantillas, recursos estáticos y cabeceras de caché."""
import re


def test_login_page_has_version_theme_script_and_manifest(client):
    r = client.get("/login")
    assert r.status_code == 200
    html = r.text
    assert '<script src="/static/js/theme-init.js' in html                       # tema antes de pintar, sin script en línea
    assert 'rel="manifest" href="/static/manifest.webmanifest"' in html
    assert re.search(r'login\.js\?v=\d+\.\d+\.\d+', html)
    assert "Content-Security-Policy" in r.headers and "'unsafe-inline'" not in r.headers["Content-Security-Policy"]


def test_static_code_is_revalidated_and_fonts_are_cached(client):
    js = client.get("/static/js/core/app.js")
    assert js.status_code == 200 and js.headers["cache-control"] == "no-cache" and "etag" in js.headers
    assert client.get("/static/js/core/app.js", headers={"If-None-Match": js.headers["etag"]}).status_code == 304
    font = client.get("/static/fonts/ibm-plex-sans-latin-var.woff2")
    assert font.status_code == 200 and "max-age=604800" in font.headers["cache-control"]


def test_manifest_and_icons_exist(client):
    m = client.get("/static/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["start_url"] == "/"
    for icon in m.json()["icons"]:
        assert client.get(icon["src"]).status_code == 200
    assert client.get("/static/images/icon-180.png").status_code == 200


def test_both_typefaces_are_bundled_and_served(client):
    for font in ("ibm-plex-sans-latin-var.woff2", "source-serif-4-latin-var.woff2"):
        r = client.get(f"/static/fonts/{font}")
        assert r.status_code == 200 and r.content[:4] == b"wOF2"
    assert client.get("/static/fonts/inter-latin-var.woff2").status_code == 404   # la fuente anterior ya no se envía


def test_app_shell_scripts_for_shortcuts_and_mobile_tabbar_are_served(client):
    shortcuts = client.get("/static/js/components/shortcuts.js").text
    assert "GO_KEYS" in shortcuts and "isTyping" in shortcuts               # los atajos nunca roban teclas al escribir
    assert "'/documentos/escaner'" in client.get("/static/js/components/tabbar.js").text


def test_public_legal_pages_for_google_publishing(make_client, monkeypatch):
    """Google pide página principal, política de privacidad y condiciones públicas (sin iniciar sesión)."""
    from app.core.config import get_settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    c = make_client()
    for path, text in (("/acerca", "drive.file"), ("/privacidad", "Uso limitado".lower()), ("/terminos", "Condiciones del servicio")):
        r = c.get(path)
        assert r.status_code == 200 and text.lower() in r.text.lower(), path
        assert "phrconsultas@gmail.com" in r.text
    assert 'href="/privacidad"' in c.get("/login").text
    monkeypatch.setenv("GOOGLE_SITE_VERIFICATION", "abcDEF123_-xyz")
    monkeypatch.setenv("GOOGLE_SITE_VERIFICATION_FILE", "google1234abcd5678ef90.html")
    get_settings.cache_clear()
    try:
        app = TestClient(create_app())
        assert 'name="google-site-verification" content="abcDEF123_-xyz"' in app.get("/acerca").text
        r = app.get("/google1234abcd5678ef90.html")
        assert r.status_code == 200 and r.text == "google-site-verification: google1234abcd5678ef90.html"
        assert app.get("/google0000.html").status_code == 404
    finally:
        monkeypatch.delenv("GOOGLE_SITE_VERIFICATION"); monkeypatch.delenv("GOOGLE_SITE_VERIFICATION_FILE"); get_settings.cache_clear()


def test_site_verification_values_are_validated():
    import pytest

    from app.core.config import Settings

    base = dict(app_secret_key="k" * 40, database_url="sqlite://")
    with pytest.raises(ValueError):
        Settings(**base, google_site_verification='"><script>')
    with pytest.raises(ValueError):
        Settings(**base, google_site_verification_file="../etc/passwd")


def test_seasonal_ambience_is_served_and_never_blocks_the_form(client):
    assert "/static/css/ambience.css" in client.get("/login").text
    for path in ("core/season.js", "core/fall.js", "components/ambience.js"):
        assert client.get(f"/static/js/{path}").status_code == 200
    css = client.get("/static/css/ambience.css").text
    assert css.count("pointer-events: none") >= 2 and "prefers-reduced-motion" in css

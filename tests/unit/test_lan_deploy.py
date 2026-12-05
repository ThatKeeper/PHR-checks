"""Servidor local (LAN): revisión estática de los archivos de despliegue y de los scripts de Windows.

No arranca Docker ni Windows; protege contra regresiones que solo se notarían en el PC del cliente.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8-sig")


def test_https_caddyfile_uses_internal_ca_and_no_domain():
    c = _read("deploy/Caddyfile.lan-https")
    assert "local_certs" in c and "{$LAN_HOSTS}" in c
    assert "acme" not in c.lower() and "{$APP_DOMAIN}" not in c      # sin Let's Encrypt ni dominio
    assert "auto_https disable_redirects" in c                         # el redireccionamiento lo hacemos nosotros (puerto personalizado)
    assert "default_sni {$LAN_PRIMARY_IP}" in c                        # sin SNI (acceso por IP) Caddy fallaría con ERR_SSL_PROTOCOL_ERROR
    assert "redir https://{host}:{$HTTPS_PORT}{uri}" in c


def test_https_caddyfile_only_exposes_public_root_certificate():
    c = _read("deploy/Caddyfile.lan-https")
    assert "rewrite * /root.crt" in c                                  # ruta fija: no se puede salir de la carpeta ni llegar a root.key
    assert "root.key" not in c and "browse" not in c
    assert c.count("/data/caddy/pki") == 1


def test_http_caddyfile_has_no_tls():
    c = _read("deploy/Caddyfile.lan-http")
    assert "auto_https off" in c and "reverse_proxy app:8000" in c


def test_overlays_publish_only_what_they_need():
    https, http = _read("compose.lan-https.yaml"), _read("compose.lan-http.yaml")
    assert "${HTTP_PORT:-80}:80" in https and "${HTTPS_PORT:-443}:443" in https
    assert "Caddyfile.lan-https:/etc/caddy/Caddyfile" in https and "./deploy/lan:/srv/lan:ro" in https
    assert "443" not in http and "Caddyfile.lan-http:/etc/caddy/Caddyfile" in http
    for overlay in (https, http):
        assert "db:" not in overlay and "5432" not in overlay          # PostgreSQL nunca se publica


def test_certificate_page_template_has_its_placeholders():
    t = _read("deploy/lan/certificado.template.html")
    assert "__FINGERPRINT__" in t and "__APP_URL__" in t
    assert "/certificado/PHR-Contable-CA.crt" in t
    assert not re.search(r"https?://(?!__)", t)                        # sin recursos externos (el celular puede no tener Internet)


def test_windows_scripts_have_bom_and_batch_files_crlf():
    # Sin BOM, Windows PowerShell 5.1 lee los .ps1 como ANSI y rompe los acentos; los .bat con LF fallan en etiquetas/goto.
    for p in (ROOT / "windows").glob("*.ps1"):
        assert p.read_bytes().startswith(b"\xef\xbb\xbf"), p.name
    assert (ROOT / "installer/PHR-Contable-Setup.iss").read_bytes().startswith(b"\xef\xbb\xbf")
    for rel in ("INSTALAR.bat", "installer/construir-instalador.bat"):
        data = (ROOT / rel).read_bytes()
        assert b"\r\n" in data and not re.search(rb"(?<!\r)\n", data), rel
        data.decode("ascii")                                            # sin acentos en .bat (la consola usa otra página de códigos)


def test_installer_never_packages_secrets_or_data():
    iss = _read("installer/PHR-Contable-Setup.iss")
    excludes = re.search(r'Excludes: "([^"]+)"', iss).group(1).split(",")
    for must in (".env", "backups", "storage\\*", ".git"):
        assert must in excludes, must


def test_installer_scripts_do_not_put_the_password_on_a_command_line():
    s = _read("windows/instalar.ps1")
    assert "--password-stdin" in s and "--password " not in s
    assert "Read-Host 'Contraseña (mínimo 12 caracteres)' -AsSecureString" in s


def test_lan_host_list_never_contains_host_port():
    # Caddy escucha siempre en 80/443 DENTRO del contenedor: si LAN_HOSTS llevara el puerto del anfitrión, el sitio quedaría inalcanzable.
    lib = _read("windows/lib.ps1")
    assert '$names | ForEach-Object { "https://$_" }' in lib


def test_setup_exe_runs_powershell_hidden_inside_its_own_window():
    iss = _read("installer/PHR-Contable-Setup.iss")
    assert "-WindowStyle Hidden" in iss and "SW_HIDE" in iss and "-Ventana" in iss     # sin consola visible
    assert "TNewMemo" in iss and "NeedRestart" in iss and "/RESUME=1" in _read("windows/instalar.ps1")
    assert ".install-admin.dat" in iss and "S-1-5-32-544" in iss                         # el archivo con la contraseña se protege y no se empaqueta
    assert "[Run]" not in iss                                                            # ya no se abre ninguna ventana de PowerShell


def test_ventana_mode_never_asks_questions_on_the_console():
    s = _read("windows/instalar.ps1")
    assert "if (-not $Ventana) { Read-Host" in s and "if (-not $Ventana) { Clear-Host }" in s
    assert "Write-Result 'REBOOT'" in s and "Write-Result 'ERROR'" in s and "Write-Result 'OK'" in s

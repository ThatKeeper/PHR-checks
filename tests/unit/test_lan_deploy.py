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
    assert "/certificado/PHR-Consultas-CA.crt" in t
    assert not re.search(r"https?://(?!__)", t)                        # sin recursos externos (el celular puede no tener Internet)


def test_windows_scripts_have_bom_and_batch_files_crlf():
    # Sin BOM, Windows PowerShell 5.1 lee los .ps1 como ANSI y rompe los acentos; los .bat con LF fallan en etiquetas/goto.
    for p in (ROOT / "windows").glob("*.ps1"):
        assert p.read_bytes().startswith(b"\xef\xbb\xbf"), p.name
    assert (ROOT / "installer/PHR-Consultas-Setup.iss").read_bytes().startswith(b"\xef\xbb\xbf")
    for rel in ("INSTALAR.bat", "PHR-Consultas.bat", "ACTUALIZAR-CONFIGURACION.bat", "installer/construir-instalador.bat"):
        data = (ROOT / rel).read_bytes()
        assert b"\r\n" in data and not re.search(rb"(?<!\r)\n", data), rel
        data.decode("ascii")                                            # sin acentos en .bat (la consola usa otra página de códigos)


def test_installer_never_packages_secrets_or_data():
    iss = _read("installer/PHR-Consultas-Setup.iss")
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
    iss = _read("installer/PHR-Consultas-Setup.iss")
    assert "-WindowStyle Hidden" in iss and "SW_HIDE" in iss and "-Ventana" in iss     # sin consola visible
    assert "TNewMemo" in iss and "NeedRestart" in iss and "/RESUME=1" in _read("windows/instalar.ps1")
    assert ".install-admin.dat" in iss and "S-1-5-32-544" in iss                         # el archivo con la contraseña se protege y no se empaqueta
    assert "[Run]" not in iss                                                            # ya no se abre ninguna ventana de PowerShell


def test_ventana_mode_never_asks_questions_on_the_console():
    s = _read("windows/instalar.ps1")
    assert "if (-not $Ventana) { Read-Host" in s and "if (-not $Ventana) { Clear-Host }" in s
    assert "Write-Result 'REBOOT'" in s and "Write-Result 'ERROR'" in s and "Write-Result 'OK'" in s


def test_admin_credentials_are_stored_before_any_reboot_can_happen():
    # Si el PC reinicia antes de guardar la contraseña (reinicio pendiente de Windows), el asistente ya no la tendría.
    s = _read("windows/instalar.ps1")
    assert s.index("Save-AdminSecret @{ Email = $lines[0]") < s.index("1/9  Comprobando el equipo")
    assert "Get-ServicingCpu" in _read("windows/lib.ps1")        # un DISM trabajando en silencio no se cancela por error


def test_iphone_profile_is_served_inline_and_android_cert_has_no_attachment():
    c = _read("deploy/Caddyfile.lan-https")
    assert "/certificado/PHR-Consultas.mobileconfig" in c and "application/x-apple-aspen-config" in c
    assert "Content-Disposition" not in c           # con "attachment" iOS guarda el archivo en vez de ofrecer instalar el perfil
    lib = _read("windows/lib.ps1")
    assert "com.apple.security.root" in lib and "function Sync-Certificate" in lib and "function Test-ServerCertificate" in lib


def test_powershell_has_no_backslash_escaped_quotes():
    # En PowerShell \" NO escapa la comilla (rompe el script); se usa `" o comillas simples.
    for p in (ROOT / "windows").glob("*.ps1"):
        for n, line in enumerate(p.read_text(encoding="utf-8-sig").splitlines(), 1):
            code = line.split("#")[0] if line.strip().startswith("#") else line
            if re.search(r'(?<!\\)\\"', code) and "Remove-Item" not in code:
                if not re.search(r"'[^']*\\\"[^']*'", code):   # permitido solo dentro de cadenas con comillas simples
                    raise AssertionError(f"{p.name}:{n}: {line.strip()[:80]}")


def test_single_launcher_installs_first_and_then_opens_the_panel():
    bat = _read("PHR-Consultas.bat")
    assert 'if not exist "%~dp0.env"' in bat and "INSTALAR.bat" in bat and "phr.ps1\" menu" in bat
    phr = _read("windows/phr.ps1")
    assert "'menu'" in phr and "'actualizar'" in phr and "function Update-App" in phr and "--remove-orphans" in phr


def test_console_install_creates_shortcuts_and_setup_uses_the_icon():
    assert "New-AppShortcuts" in _read("windows/instalar.ps1") and "function New-AppShortcuts" in _read("windows/lib.ps1")
    iss = _read("installer/PHR-Consultas-Setup.iss")
    assert "phr.ico" in iss and "phr.ps1\"\" menu" in iss
    assert (ROOT / "windows/phr.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"   # cabecera ICO


def test_unix_launcher_never_reads_the_password_from_arguments():
    sh = _read("phr.sh")
    assert "--password-stdin" in sh and "read -rsp" in sh and "umask 077" in sh
    assert "q() { compose \"$@\" </dev/null; }" in sh            # docker no consume lo que el usuario escribe después

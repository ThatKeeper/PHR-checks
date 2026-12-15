"""Envío de correo por SMTP (Gmail u otro proveedor). Nunca lanza: un correo que no sale no debe tumbar la operación;
se registra el motivo y la interfaz sigue ofreciendo la acción dentro de la app (p. ej. aprobar desde Configuración)."""
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from app.core.config import get_settings

logger = logging.getLogger("phr.mail")

# Las pruebas sustituyen esta lista para inspeccionar los correos sin enviarlos.
outbox: list[EmailMessage] | None = None


def send(to: str, subject: str, text: str, html: str | None = None) -> bool:
    s = get_settings()
    sender = s.smtp_from or s.smtp_user
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("PHR Consultas", sender)) if sender else "PHR Consultas"
    msg["To"] = to
    msg["Message-ID"] = make_msgid(domain=(sender.split("@")[-1] if sender and "@" in sender else "phr.local"))
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")

    if outbox is not None:
        outbox.append(msg)
        return True
    if not s.mail_configured:
        logger.warning("Correo no enviado (SMTP sin configurar): %s", subject)
        return False
    try:
        context = ssl.create_default_context()
        if s.smtp_port == 465:
            server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15)
            if s.smtp_starttls:
                server.starttls(context=context)
        with server:
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException) as exc:   # credenciales, red, rechazo del servidor…
        logger.error("No se pudo enviar el correo «%s»: %s", subject, exc.__class__.__name__)
        return False

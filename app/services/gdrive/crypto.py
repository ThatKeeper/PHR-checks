"""Cifrado del token de Google (en la base de datos) y de las copias de seguridad que se suben a Drive."""
import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from app.core.config import get_settings

BACKUP_MAGIC = b"PHRBK1"


class CryptoError(ValueError):
    pass


def _fernet() -> Fernet:
    key = hashlib.sha256(b"phr-gdrive-token:" + get_settings().app_secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str:
    """Si APP_SECRET_KEY cambió, el token guardado ya no se puede leer: hay que volver a conectar Drive."""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise CryptoError("No se pudo descifrar el acceso a Google Drive (¿cambió APP_SECRET_KEY?).") from exc


def _backup_key(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())


def encrypt_backup(data: bytes, passphrase: str) -> bytes:
    """AES-256-GCM con clave derivada por scrypt: PHRBK1 | sal (16) | nonce (12) | datos cifrados + etiqueta."""
    salt, nonce = os.urandom(16), os.urandom(12)
    return BACKUP_MAGIC + salt + nonce + AESGCM(_backup_key(passphrase, salt)).encrypt(nonce, data, BACKUP_MAGIC)


def is_encrypted_backup(data: bytes) -> bool:
    return data.startswith(BACKUP_MAGIC)


def decrypt_backup(data: bytes, passphrase: str) -> bytes:
    if not is_encrypted_backup(data):
        raise CryptoError("El archivo no es una copia cifrada de PHR Consultas.")
    if not passphrase:
        raise CryptoError("La copia está cifrada y no hay BACKUP_PASSPHRASE configurada.")
    head = len(BACKUP_MAGIC)
    salt, nonce, body = data[head:head + 16], data[head + 16:head + 28], data[head + 28:]
    try:
        return AESGCM(_backup_key(passphrase, salt)).decrypt(nonce, body, BACKUP_MAGIC)
    except Exception as exc:  # InvalidTag
        raise CryptoError("No se pudo descifrar la copia: la frase BACKUP_PASSPHRASE no coincide con la que la cifró.") from exc

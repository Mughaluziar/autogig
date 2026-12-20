"""Field-level encryption for the most sensitive things a member writes or uploads in the Protection & Benefits Center
(R10.11): assistance and claim documents, claim descriptions and incident notes.

The key is TOKEN_ENCRYPTION_KEY (app/crypto.py: Fernet, rotatable). A sealed text is stored as "enc:v1:<token>"; a sealed
file body as {"enc": "v1", "token": "<token>"}. Reads accept both forms and legacy plaintext, so records written before
encryption keep working. Without a configured key the value is stored as it is (marked `encrypted: False` by callers
that track it) rather than refusing the member's request; production configuration requires the key for the features
that store credentials, and the reconcile view lists records stored without it.

Encrypted text can't be searched or matched. Nothing here needs to: duplicate-document detection uses the SHA-256 of
the plaintext file, computed before sealing.
"""
import base64

from .. import crypto

PREFIX = "enc:v1:"


def available() -> bool:
    return crypto.configured()


def seal_text(value: str | None) -> str | None:
    if not value or not available() or value.startswith(PREFIX):
        return value
    return PREFIX + crypto.encrypt(value)


def open_text(value):
    """The plaintext of a sealed text; legacy plaintext and non-strings come back unchanged. A value that can't be
    decrypted (a key rotated out) reads as a placeholder rather than failing the whole page."""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value
    try:
        return crypto.decrypt(value[len(PREFIX):])
    except (crypto.DecryptError, RuntimeError):
        return "[encrypted: unreadable with the current key]"


def is_sealed(value) -> bool:
    return (isinstance(value, str) and value.startswith(PREFIX)) or (isinstance(value, dict) and value.get("enc") == "v1")


def seal_bytes(data: bytes):
    if not available():
        return data
    return {"enc": "v1", "token": crypto.encrypt(base64.b64encode(data).decode())}


def open_bytes(value) -> bytes:
    if isinstance(value, dict) and value.get("enc") == "v1":
        return base64.b64decode(crypto.decrypt(value["token"]))
    return bytes(value or b"")


def open_fields(row: dict | None, *fields: str) -> dict | None:
    if row is None:
        return None
    return {**row, **{f: open_text(row[f]) for f in fields if f in row}}


def open_rows(rows: list[dict], *fields: str) -> list[dict]:
    return [open_fields(r, *fields) for r in rows]


__all__ = ["seal_text", "open_text", "seal_bytes", "open_bytes", "open_fields", "open_rows", "is_sealed", "available"]

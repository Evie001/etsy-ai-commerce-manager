import base64
import hashlib
import hmac
import json
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from .config import get_config
from .errors import AppError

_ph = PasswordHasher()
# Verified against when the account does not exist so timing does not reveal valid emails.
_DUMMY = _ph.hash("timing-equaliser")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(hashed: str | None, pw: str) -> bool:
    try:
        ok = _ph.verify(hashed or _DUMMY, pw)
        return ok and hashed is not None
    except (Argon2Error, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hmac.new(get_config().secret_key.encode(), token.encode(), hashlib.sha256).hexdigest()


def _fernet() -> MultiFernet:
    cfg = get_config()
    keys = [k.strip() for k in cfg.encryption_key.split(",") if k.strip()]
    if not keys:  # development only; production refuses to start without a key
        keys = [base64.urlsafe_b64encode(hashlib.sha256(b"acm-enc:" + cfg.secret_key.encode()).digest()).decode()]
    return MultiFernet([Fernet(k) for k in keys])


def encrypt_json(data: dict) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt_json(token: str) -> dict:
    try:
        return json.loads(_fernet().decrypt(token.encode()))
    except InvalidToken as e:
        raise AppError("credential_unreadable",
                       "Stored secret cannot be decrypted; the encryption key changed. Re-enter it.") from e

"""Audit trail, notifications, credentials and file storage."""
import hashlib
import io
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.encoders import jsonable_encoder
from PIL import Image
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.config import DEV_SECRET, get_config
from ..core.errors import AppError, NotFound
from ..core.logging import redact
from ..core.security import decrypt_json, encrypt_json
from ..models import Asset, AuditLog, Credential, Notification, new_id

Image.MAX_IMAGE_PIXELS = 120_000_000  # decompression-bomb guard; large enough for 24x36in @ 300dpi


# ---- audit & notifications -----------------------------------------------------------------------
def audit(db: Session, category: str, action: str, *, actor: str = "system", entity: Any = None, summary: str = "",
          details: dict | None = None, outcome: str = "ok") -> None:
    db.add(AuditLog(actor=actor, category=category, action=action, summary=redact(summary), outcome=outcome,
                    entity_type=entity.__tablename__ if entity is not None else "",
                    entity_id=entity.id if entity is not None else "", details=jsonable_encoder(details or {})))


def notify(db: Session, title: str, body: str = "", level: str = "info", link: str = "", dedupe: str | None = None) -> None:
    db.execute(insert(Notification).values(
        id=new_id(), title=title[:200], body=body, level=level, link=link, dedupe_key=dedupe,
        created_at=datetime.now(UTC), updated_at=datetime.now(UTC)).on_conflict_do_nothing())


# ---- credentials ---------------------------------------------------------------------------------
# Field names each provider accepts. Etsy account passwords are deliberately not representable here.
CREDENTIAL_FIELDS: dict[str, list[str]] = {
    "openai": ["api_key"], "anthropic": ["api_key"], "gemini": ["api_key"],
    "etsy": ["keystring", "shared_secret", "redirect_uri"],
    "printify": ["api_token", "shop_id"], "printful": ["api_token", "store_id"], "gelato": ["api_key"],
    "alura": ["api_key"], "dataforseo": ["login", "password"],
    "pinterest": ["access_token", "refresh_token", "app_id", "app_secret"],
}
OPTIONAL_FIELDS = {"store_id", "refresh_token", "app_id", "app_secret"}


def set_credential(db: Session, provider: str, values: dict[str, str]) -> Credential:
    fields = CREDENTIAL_FIELDS.get(provider)
    if not fields:
        raise AppError("unknown_provider", f"Unknown provider '{provider}'")
    unknown = set(values) - set(fields)
    if unknown:
        raise AppError("unknown_field", f"Unexpected fields: {', '.join(sorted(unknown))}")
    cfg = get_config()
    if cfg.environment != "test" and not cfg.encryption_key and cfg.secret_key == DEV_SECRET:
        raise AppError("insecure_key", "Set ACM_SECRET_KEY and ACM_ENCRYPTION_KEY in .env before storing credentials. "
                       "The default key is public.", status=409)
    clean = {k: v.strip() for k, v in values.items() if v and v.strip()}
    missing = [f for f in fields if f not in clean and f not in OPTIONAL_FIELDS]
    if missing:
        raise AppError("missing_field", f"Missing: {', '.join(missing)}")
    row = db.scalar(select(Credential).where(Credential.provider == provider))
    hint = "•••• " + clean[fields[0]][-4:]
    if row is None:
        row = Credential(provider=provider, secret="", hint=hint)
        db.add(row)
    row.secret, row.hint, row.status, row.status_message = encrypt_json(clean), hint, "untested", ""
    row.last_tested_at = None
    db.flush()
    return row


def get_credential(db: Session, provider: str) -> dict[str, str] | None:
    row = db.scalar(select(Credential).where(Credential.provider == provider))
    return decrypt_json(row.secret) if row else None


def require_credential(db: Session, provider: str) -> dict[str, str]:
    c = get_credential(db, provider)
    if not c:
        raise AppError("not_configured", f"{provider.title()} is not configured. Add its credentials in Settings.",
                       status=409)
    return c


# ---- storage -------------------------------------------------------------------------------------
class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root):
            raise AppError("bad_key", "Invalid storage key")
        return p

    def put(self, key: str, data: bytes, mime: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as e:
            raise NotFound("Stored file") from e


class S3Storage:
    def __init__(self):
        import boto3
        c = get_config()
        self.bucket = c.s3_bucket
        self.client = boto3.client("s3", endpoint_url=c.s3_endpoint_url or None, region_name=c.s3_region,
                                   aws_access_key_id=c.s3_access_key or None,
                                   aws_secret_access_key=c.s3_secret_key or None)

    def put(self, key: str, data: bytes, mime: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=mime)

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()


_storage: LocalStorage | S3Storage | None = None


def storage() -> LocalStorage | S3Storage:
    global _storage
    if _storage is None:
        cfg = get_config()
        _storage = S3Storage() if cfg.storage_backend == "s3" else LocalStorage(cfg.storage_path)
    return _storage


EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "application/pdf": "pdf",
       "image/svg+xml": "svg", "application/zip": "zip", "text/csv": "csv",
       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx"}


def safe_filename(name: str, default: str = "file") -> str:
    name = re.sub(r"[^A-Za-z0-9._ -]+", "", name.replace("\\", "/").split("/")[-1]).strip(" .")
    return (name or default)[:120]


def save_asset(db: Session, data: bytes, filename: str, mime: str, meta: dict | None = None) -> Asset:
    w = h = None
    if mime in ("image/png", "image/jpeg", "image/webp"):
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
    key = f"{datetime.now(UTC):%Y/%m}/{new_id()}.{EXT.get(mime, 'bin')}"
    storage().put(key, data, mime)
    a = Asset(storage_key=key, filename=safe_filename(filename), mime=mime, size=len(data),
              sha256=hashlib.sha256(data).hexdigest(), width=w, height=h, meta=meta or {})
    db.add(a)
    db.flush()
    return a


def read_asset(a: Asset) -> bytes:
    return storage().get(a.storage_key)


_IMAGE_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


def validate_upload_image(data: bytes) -> tuple[str, bytes]:
    """Trust content, not the client's filename or MIME header. Returns (mime, data)."""
    if len(data) > get_config().max_upload_mb * 1024 * 1024:
        raise AppError("file_too_large", f"Maximum upload size is {get_config().max_upload_mb} MB", status=413)
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = im.format
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
    except Exception as e:
        raise AppError("invalid_image", "The file is not a readable PNG, JPEG or WebP image") from e
    if fmt not in _IMAGE_FORMATS:
        raise AppError("unsupported_image", f"{fmt} images are not supported")
    return _IMAGE_FORMATS[fmt], data


def validate_upload_file(data: bytes, filename: str) -> str:
    """Signature check for deliverable files. Returns the MIME type."""
    if len(data) > get_config().max_upload_mb * 1024 * 1024:
        raise AppError("file_too_large", f"Maximum upload size is {get_config().max_upload_mb} MB", status=413)
    ext = filename.lower().rsplit(".", 1)[-1]
    if ext == "pdf" and data[:5] == b"%PDF-":
        return "application/pdf"
    if ext in ("zip", "xlsx") and data[:4] == b"PK\x03\x04":
        return "application/zip" if ext == "zip" else \
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if ext in ("png", "jpg", "jpeg", "webp"):
        return validate_upload_image(data)[0]
    # SVG uploads are refused: they can carry script. The app generates its own SVGs.
    raise AppError("unsupported_file", "Allowed: PDF, ZIP, XLSX, PNG, JPEG, WebP (content must match extension)")

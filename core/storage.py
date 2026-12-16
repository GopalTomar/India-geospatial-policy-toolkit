"""Evidence file storage: content checks on arrival, then a private store.

Keys are ``assessment/<id>/<sha256>``. Production uses a **private** Supabase Storage
bucket (service-role key, server-side only); downloads are short-lived signed URLs
issued only after the service layer has authorised the user. Local mode stores files
under ``storage/`` (git-ignored). API verified against storage3 (supabase 2.34.1):
``from_(bucket).upload(path, bytes, file_options)``, ``create_signed_url(path, expires_in)``,
``download(path)``.
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import filetype

import config

SIGNED_URL_SECONDS = 120
ALLOWED = {
    "application/pdf": "PDF",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "XLSX",
    "text/csv": "CSV",
    "image/png": "PNG",
    "image/jpeg": "JPG",
}
EXT_FOR = {"PDF": ".pdf", "DOCX": ".docx", "XLSX": ".xlsx", "CSV": ".csv", "PNG": ".png",
           "JPG": ".jpg"}
PERSONAL_DATA_WARNING = (
    "Do not upload personal or beneficiary-level data (for example lists of names, "
    "Aadhaar numbers, land-owner records or household data). Upload the instrument or "
    "an extract with personal details removed, or give a link instead.")


class UploadError(ValueError):
    """User-facing upload error."""


@dataclass(frozen=True)
class CheckedFile:
    data: bytes
    sha256: str
    mime: str
    size: int
    kind: str  # PDF, DOCX, ...


def _office_kind(data: bytes) -> str | None:
    """Distinguish DOCX/XLSX by their package parts (filetype also checks this)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
    except zipfile.BadZipFile:
        return None
    if "word/document.xml" in names:
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if "xl/workbook.xml" in names:
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return None


_CSV_SAFE = re.compile(r"^[\t\r\n\x20-\x7e -￿]*$")


def _looks_like_csv(data: bytes, filename: str) -> bool:
    if not filename.lower().endswith(".csv"):
        return False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return bool(text.strip()) and bool(_CSV_SAFE.match(text[:20000])) and "," in text[:5000]


def check_upload(data: bytes, filename: str, max_mb: int) -> CheckedFile:
    """Size limit, then type by content (not by the name or the browser's claim)."""
    size = len(data)
    if size == 0:
        raise UploadError("The file is empty.")
    if size > max_mb * 1024 * 1024:
        raise UploadError(f"The file is larger than {max_mb} MB.")
    kind = filetype.guess(data)
    mime = kind.mime if kind else None
    if mime in ("application/zip", None) or (mime and "openxmlformats" in mime):
        office = _office_kind(data)
        if office:
            mime = office
    if mime is None and _looks_like_csv(data, filename):
        mime = "text/csv"
    if mime not in ALLOWED:
        raise UploadError("Only PDF, DOCX, XLSX, CSV, PNG and JPG files are accepted "
                          "(checked from the file's contents).")
    return CheckedFile(data=data, sha256=hashlib.sha256(data).hexdigest(), mime=mime,
                       size=size, kind=ALLOWED[mime])


def object_key(assessment_id: int, sha256: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("Invalid SHA-256")
    return f"assessment/{int(assessment_id)}/{sha256}"


class LocalStorage:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("Invalid storage key")
        return p

    def put(self, key: str, data: bytes, mime: str) -> None:
        p = self._path(key)
        if p.exists():
            return  # same content (key is the SHA-256)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def signed_url(self, key: str) -> str | None:
        return None  # local: bytes are served by the app after authorisation


class SupabaseStorage:
    def __init__(self, settings: config.Settings):
        if not (settings.supabase_url and settings.supabase_service_role_key
                and settings.storage_bucket):
            raise RuntimeError("Supabase storage is not configured.")
        self._url = settings.supabase_url
        self._key = settings.supabase_service_role_key
        self._bucket = settings.storage_bucket

    def _bucket_api(self):
        from supabase import ClientOptions, create_client

        client = create_client(self._url, self._key,
                               ClientOptions(auto_refresh_token=False, persist_session=False))
        return client.storage.from_(self._bucket)

    def put(self, key: str, data: bytes, mime: str) -> None:
        try:
            self._bucket_api().upload(key, data, {"content-type": mime, "upsert": "false"})
        except Exception as exc:  # noqa: BLE001 — storage client errors vary by version
            if "exists" in str(exc).lower() or "duplicate" in str(exc).lower():
                return  # an existing object with this key has identical content
            raise UploadError("The file could not be stored. Try again.") from None

    def get(self, key: str) -> bytes:
        return self._bucket_api().download(key)

    def signed_url(self, key: str) -> str | None:
        return self._bucket_api().create_signed_url(key, SIGNED_URL_SECONDS).get("signedURL")


_STORE = None


def store(settings: config.Settings | None = None):
    global _STORE
    settings = settings or config.get_settings()
    if _STORE is None:
        _STORE = SupabaseStorage(settings) if settings.is_production \
            else LocalStorage(config.LOCAL_STORAGE_DIR)
    return _STORE


def set_store(s) -> None:
    """Tests: inject a store (e.g. LocalStorage on a temp folder)."""
    global _STORE
    _STORE = s

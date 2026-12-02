"""Saving attachments: size limit while the bytes arrive, a safe file name, the real type of images, and the
activity entry. Used by the upload API and by the importers."""
import hashlib
import re
import tempfile
import unicodedata
import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import BinaryIO

from sqlalchemy.orm import Session

from .config import get_settings
from .models import Activity, Attachment, Issue, utcnow
from .storage import get_storage

SPOOL = 1024 * 1024  # bigger uploads go to a temporary file, not memory
TYPE = re.compile(r"^[a-z0-9][a-z0-9!#$&^_.+-]{0,63}/[a-z0-9][a-z0-9!#$&^_.+-]{0,63}$")


class TooLarge(Exception):
    pass


def max_bytes() -> int:
    return get_settings().attachments_max_mb * 1024 * 1024


def clean_name(name: str) -> str:
    """The last path part, without control characters, at most 255 characters with the extension kept."""
    name = unicodedata.normalize("NFC", re.split(r"[\\/]", name or "")[-1])
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip().strip(".") or "file"
    if len(name) > 255:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:250 - len(ext)] + dot + ext) if dot and len(ext) <= 10 else name[:255]
    return name


def sniff(head: bytes) -> str | None:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def content_type(declared: str | None, head: bytes) -> str:
    """Images by their bytes. Anything else keeps the declared type, minus the ones that say "image" untruthfully,
    so that only real raster images are ever shown inline."""
    found = sniff(head)
    if found:
        return found
    t = (declared or "").split(";")[0].strip().lower()
    if not TYPE.match(t) or t.startswith("image/") and t != "image/svg+xml":
        return "application/octet-stream"
    return t


class Spooled:
    """Bytes collected up to the limit, with their size, hash and the first bytes for sniffing."""

    def __init__(self, limit: int | None = None):
        self.limit = max_bytes() if limit is None else limit
        self.file: BinaryIO = tempfile.SpooledTemporaryFile(max_size=SPOOL)
        self.size, self.head, self._hash = 0, b"", hashlib.sha256()

    def write(self, chunk: bytes):
        self.size += len(chunk)
        if self.size > self.limit:
            raise TooLarge(f"File is larger than {self.limit // (1024 * 1024)} MB")
        if len(self.head) < 16:
            self.head += chunk[:16 - len(self.head)]
        self._hash.update(chunk)
        self.file.write(chunk)

    def feed(self, chunks: Iterable[bytes]) -> "Spooled":
        for c in chunks:
            self.write(c)
        return self

    @property
    def sha256(self) -> str:
        return self._hash.hexdigest()

    def close(self):
        self.file.close()


def store(db: Session, issue: Issue, data: Spooled, name: str, declared_type: str | None,
          uploaded_by_id: uuid.UUID | None, actor_id: uuid.UUID | None = None,
          created_at: datetime | None = None) -> Attachment:
    """Puts the bytes into the storage and adds the row (not committed). If the commit fails afterwards, the file is
    an orphan in the storage, never a row without a file."""
    att = Attachment(id=uuid.uuid4(), project_id=issue.project_id, issue_id=issue.id, name=clean_name(name),
                     content_type=content_type(declared_type, data.head), size=data.size, sha256=data.sha256,
                     uploaded_by_id=uploaded_by_id, created_at=created_at or utcnow())
    att.storage_key = f"{issue.project_id}/{att.id}"
    data.file.seek(0)
    get_storage().put(att.storage_key, data.file, att.content_type)
    db.add(att)
    db.add(Activity(issue_id=issue.id, actor_id=actor_id if actor_id is not None else uploaded_by_id,
                    field="attachment", new_value=att.name, created_at=att.created_at))
    db.flush()
    return att

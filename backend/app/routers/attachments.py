"""Files and screenshots on issues.

Upload is the raw request body (not multipart), so the size limit is enforced while the bytes arrive:
    curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: image/png" --data-binary @shot.png \
         "https://tracker/api/issues/OPS-12/attachments?name=shot.png"
"""
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import attachments, rbac
from ..db import get_db, session_factory
from ..deps import current_user
from ..models import INLINE_TYPES, Activity, Attachment, Project, User
from ..schemas import AttachmentOut
from ..storage import StorageError, delete_quietly, get_storage
from .issues import _load

router = APIRouter(prefix="/api", tags=["attachments"])


@router.get("/issues/{key}/attachments", response_model=list[AttachmentOut])
def list_attachments(key: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    issue, _ = _load(db, key, user)
    return db.scalars(select(Attachment).options(selectinload(Attachment.uploaded_by))
                      .where(Attachment.issue_id == issue.id).order_by(Attachment.created_at, Attachment.id)).all()


@router.post("/issues/{key}/attachments", response_model=AttachmentOut, status_code=201)
async def upload(key: str, request: Request, name: str = Query(min_length=1, max_length=1000),
                 user: User = Depends(current_user)):
    limit = attachments.max_bytes()
    too_large = HTTPException(413, f"File is larger than {limit // (1024 * 1024)} MB")
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > limit:
        raise too_large

    def check():
        with session_factory()() as db:
            _load(db, key, user, rbac.ATTACHMENTS_UPLOAD)

    await run_in_threadpool(check)  # no bytes are read from people who may not upload
    data = attachments.Spooled(limit)
    try:
        try:
            async for chunk in request.stream():
                data.write(chunk)
        except attachments.TooLarge:
            raise too_large from None
        if not data.size:
            raise HTTPException(422, "The file is empty")

        def save():
            with session_factory()() as db:
                issue, _ = _load(db, key, user, rbac.ATTACHMENTS_UPLOAD)
                att = attachments.store(db, issue, data, name, request.headers.get("content-type"), user.id)
                db.commit()
                db.refresh(att, ["uploaded_by"])
                return AttachmentOut.model_validate(att)

        return await run_in_threadpool(save)
    finally:
        data.close()


def _attachment(db: Session, att_id: uuid.UUID, user: User) -> tuple[Attachment, set[str]]:
    att = db.get(Attachment, att_id)
    if not att:
        raise HTTPException(404, "Attachment not found")
    perms = rbac.project_permissions(db, db.get(Project, att.project_id), user)
    if rbac.PROJECT_READ not in perms:
        raise HTTPException(404, "Attachment not found")
    return att, perms


def _disposition(kind: str, name: str) -> str:
    ascii_name = name.encode("ascii", "replace").decode().replace('"', "'").replace("?", "_")
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


@router.get("/attachments/{att_id}")
def download(att_id: uuid.UUID, download: bool = False, db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    att, _ = _attachment(db, att_id, user)
    try:
        chunks = get_storage().open(att.storage_key)
    except StorageError:
        raise HTTPException(404, "The file is missing from the storage") from None
    inline = att.content_type in INLINE_TYPES and not download
    return StreamingResponse(chunks, media_type=att.content_type, headers={
        "Content-Length": str(att.size),
        "Content-Disposition": _disposition("inline" if inline else "attachment", att.name),
        # a file never runs as a page of this site, whatever is inside
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox",
        "Cache-Control": "private, max-age=86400",  # an attachment never changes; access is checked per request
        "ETag": f'"{att.sha256}"',
    })


@router.delete("/attachments/{att_id}", status_code=204)
def delete(att_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    att, perms = _attachment(db, att_id, user)
    own = att.uploaded_by_id == user.id and rbac.ATTACHMENTS_UPLOAD in perms
    if not own and rbac.ISSUES_DELETE not in perms:
        raise HTTPException(403, "Only the uploader or a project admin can delete an attachment")
    db.add(Activity(issue_id=att.issue_id, actor_id=user.id, field="attachment", old_value=att.name))
    key = att.storage_key
    db.delete(att)
    db.commit()
    delete_quietly([key])

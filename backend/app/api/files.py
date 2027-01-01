"""Files a business keeps here. They are sent and fetched in parts, because some hosts refuse big requests."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.api.deps import Db, require
from app.core.errors import AppError
from app.core.permissions import RECORDS_IMPORT
from app.database.models import FilePart, StoredFile, User
from app.services import audit_service

router = APIRouter(prefix="/api/files", tags=["Files"])
Keeper = Annotated[User, require(RECORDS_IMPORT)]

MB = 1024 * 1024
MAX_BYTES = 30 * MB
PART_BYTES = 3 * MB  # Vercel refuses requests and answers over 4.5 MB
ORGANISATION_BYTES = 200 * MB
SITE_BYTES = 600 * MB  # the free database holds 1 GB, and the business records need room too
UNFINISHED_FOR = timedelta(hours=1)
LOCK = 30_000_001  # any fixed number: uploads take turns while space is counted


class NewFile(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200,
                                           pattern=r"^[^\x00-\x1f\x7f/\\]+$")]
    size: int = Field(gt=0)


class FileOut(BaseModel):
    id: int
    name: str
    size: int
    uploaded_by: str
    created_at: datetime


class Started(BaseModel):
    id: int
    part_bytes: int
    parts: int


class FilesOut(BaseModel):
    files: list[FileOut]
    used_bytes: int
    limit_bytes: int
    max_file_bytes: int
    part_bytes: int


def part_count(size: int) -> int:
    return -(-size // PART_BYTES)


def find(db: Session, user: User, file_id: int, finished: bool) -> StoredFile:
    file = db.scalar(select(StoredFile).where(
        StoredFile.organisation_id == user.organisation_id, StoredFile.id == file_id,
        StoredFile.finished.is_(finished)))
    if not file:
        raise AppError(404, "not_found", "That file is no longer there.")
    return file


def used(db: Session, organisation_id: int | None = None) -> int:
    total = select(func.coalesce(func.sum(StoredFile.size), 0))
    if organisation_id is not None:
        total = total.where(StoredFile.organisation_id == organisation_id)
    return int(db.scalar(total))


@router.get("")
def list_files(db: Db, user: Keeper) -> FilesOut:
    rows = db.scalars(select(StoredFile).where(
        StoredFile.organisation_id == user.organisation_id, StoredFile.finished,
    ).order_by(StoredFile.id.desc()))
    return FilesOut(
        files=[FileOut.model_validate(row, from_attributes=True) for row in rows],
        used_bytes=used(db, user.organisation_id), limit_bytes=ORGANISATION_BYTES,
        max_file_bytes=MAX_BYTES, part_bytes=PART_BYTES)


@router.post("", status_code=201)
def start(body: NewFile, db: Db, user: Keeper) -> Started:
    if user.organisation.is_demo:
        raise AppError(403, "demo", "The demo shop can't keep files. Create your organisation to add them.")
    if body.size > MAX_BYTES:
        raise AppError(413, "too_big", "That file is over 30 MB. Choose a smaller one.")
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK})
    db.execute(delete(StoredFile).where(
        StoredFile.finished.is_(False), StoredFile.created_at < datetime.now(UTC) - UNFINISHED_FOR))
    if used(db, user.organisation_id) + body.size > ORGANISATION_BYTES:
        raise AppError(409, "full", "Your 200 MB for files is full. Delete some files first.")
    if used(db) + body.size > SITE_BYTES:
        raise AppError(507, "site_full", "This site has no room for more files right now.")
    file = StoredFile(organisation_id=user.organisation_id, name=body.name, size=body.size,
                      uploaded_by=user.full_name, finished=False)
    db.add(file)
    db.commit()
    return Started(id=file.id, part_bytes=PART_BYTES, parts=part_count(file.size))


@router.put("/{file_id}/parts/{position}", status_code=204)
async def save_part(file_id: int, position: int, request: Request, db: Db, user: Keeper) -> None:
    file = find(db, user, file_id, finished=False)
    if not 0 <= position < part_count(file.size):
        raise AppError(422, "wrong_part", "That part doesn't belong to this file.")
    expected = min(PART_BYTES, file.size - position * PART_BYTES)
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > expected:
            break
    if len(data) != expected:
        raise AppError(422, "wrong_size", "Part of the file didn't arrive whole. Try again.")
    db.merge(FilePart(file_id=file.id, position=position, data=bytes(data)))  # a retry replaces it
    db.commit()


@router.post("/{file_id}/finish")
def finish(file_id: int, db: Db, user: Keeper) -> FileOut:
    file = find(db, user, file_id, finished=False)
    arrived = db.scalar(select(func.count()).select_from(FilePart).where(FilePart.file_id == file.id))
    if arrived != part_count(file.size):
        raise AppError(409, "incomplete", "Some of the file didn't arrive. Upload it again.")
    file.finished = True
    audit_service.record(db, user.organisation_id, "file.added", f"{file.name} was added to Files", actor=user)
    db.commit()
    return FileOut.model_validate(file, from_attributes=True)


@router.get("/{file_id}/parts/{position}")
def get_part(file_id: int, position: int, db: Db, user: Keeper) -> Response:
    file = find(db, user, file_id, finished=True)
    data = db.scalar(select(FilePart.data).where(FilePart.file_id == file.id, FilePart.position == position))
    if data is None:
        raise AppError(404, "not_found", "That part of the file is no longer there.")
    # Never shown as a page of this site, whatever the file holds.
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": "attachment", "Cache-Control": "private, no-store"})


@router.delete("/{file_id}", status_code=204)
def remove(file_id: int, db: Db, user: Keeper) -> None:
    file = find(db, user, file_id, finished=True)
    audit_service.record(db, user.organisation_id, "file.deleted", f"{file.name} was deleted from Files", actor=user)
    db.delete(file)
    db.commit()

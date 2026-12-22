"""Resumable upload endpoints (see ``upload_service`` for how resuming works)."""

from __future__ import annotations

import asyncio
from collections import OrderedDict

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from app.api.deps import CurrentUser, DbSession
from app.api.routes.files import (
    check_upload_target,
    get_folder,
    publish_upload,
)
from app.schemas.auth import MessageResponse
from app.schemas.files import FileOut
from app.services import files_service, storage, upload_service
from app.services.upload_service import OffsetMismatchError, UploadNotFoundError, UploadSession

router = APIRouter(prefix="/uploads", tags=["uploads"])

# Recently finished uploads, so a client whose connection dropped just as we answered can ask
# again and get the same result instead of an error.
_finished: OrderedDict[tuple[int, str], FileOut] = OrderedDict()


class StartUploadRequest(BaseModel):
    folder_id: int
    filename: str = Field(min_length=1, max_length=1024)
    size: int = Field(ge=0)
    # Identifies the local file (name + size + modified time) so re-picking it resumes.
    fingerprint: str = Field(default="", max_length=512)


class UploadStatus(BaseModel):
    id: str
    received: int
    size: int
    chunk_bytes: int = upload_service.CHUNK_BYTES


def _load(upload_id: str, user_id: int) -> UploadSession:
    try:
        return upload_service.get(upload_id, user_id=user_id)
    except UploadNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found or expired"
        ) from None


def _mismatch(exc: OffsetMismatchError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Upload is out of step",
        headers={"X-Upload-Received": str(exc.received)},
    )


@router.post("", response_model=UploadStatus, status_code=status.HTTP_201_CREATED)
def start_upload(payload: StartUploadRequest, user: CurrentUser, db: DbSession) -> UploadStatus:
    folder = get_folder(db, payload.folder_id)
    name = files_service.sanitize_filename(payload.filename)
    check_upload_target(user, folder, name, size=payload.size)
    try:
        session = upload_service.start(
            user_id=user.id,
            folder_id=folder.id,
            filename=name,
            size=payload.size,
            fingerprint=payload.fingerprint,
        )
    except storage.StorageFullError as exc:
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE, detail=str(exc)
        ) from exc
    return UploadStatus(
        id=session.id, received=upload_service.received(session.id), size=session.size
    )


@router.get("/{upload_id}", response_model=UploadStatus)
def upload_status(upload_id: str, user: CurrentUser) -> UploadStatus:
    session = _load(upload_id, user.id)
    return UploadStatus(
        id=session.id, received=upload_service.received(session.id), size=session.size
    )


@router.put("/{upload_id}", response_model=UploadStatus)
async def append_chunk(
    upload_id: str,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    offset: int = Query(ge=0),
) -> UploadStatus:
    session = _load(upload_id, user.id)
    db.close()  # don't hold a pooled DB connection for the length of the transfer
    try:
        received = await upload_service.append(session, offset, request.stream())
    except OffsetMismatchError as exc:
        raise _mismatch(exc) from exc
    except storage.UploadTooLargeError:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="More data was sent than the file's size",
        ) from None
    except (ClientDisconnect, UploadNotFoundError):
        # The client is gone (it will resume), or the upload was cancelled meanwhile.
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Interrupted") from None
    except asyncio.CancelledError:
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise  # the server itself is shutting down
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Continued on another connection"
        ) from None
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail="The server could not write to its storage disk",
        ) from exc
    return UploadStatus(id=session.id, received=received, size=session.size)


@router.post("/{upload_id}/complete", response_model=FileOut)
async def complete_upload(
    upload_id: str, request: Request, user: CurrentUser, db: DbSession
) -> FileOut:
    if done := _finished.get((user.id, upload_id)):
        return done
    session = _load(upload_id, user.id)
    # Access may have changed during a long upload; check again before publishing the file.
    folder = get_folder(db, session.folder_id)
    check_upload_target(user, folder, session.filename, size=session.size)
    try:
        blob = await upload_service.finish(session)
    except OffsetMismatchError as exc:
        raise _mismatch(exc) from exc
    except UploadNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found or expired"
        ) from None
    out = publish_upload(db, request, user, folder, session.filename, blob)
    _finished[(user.id, upload_id)] = out
    while len(_finished) > 500:
        _finished.popitem(last=False)
    return out


@router.delete("/{upload_id}", response_model=MessageResponse)
async def cancel_upload(upload_id: str, user: CurrentUser) -> MessageResponse:
    await upload_service.cancel(_load(upload_id, user.id))
    return MessageResponse(message="Upload cancelled")

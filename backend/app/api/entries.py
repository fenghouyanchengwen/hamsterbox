from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.adapters.cover_store import MAX_COVER_BYTES
from app.api.dependencies import get_entry_service
from app.application.entry_service import EntryService
from app.application.errors import (
    CodedApplicationError,
    EntryCoverTooLargeError,
    NotFoundError,
)
from app.domain.entry import EntryCreate, EntryDetail, EntryRead, EntryUpdate


router = APIRouter(
    prefix="/entries",
    tags=["entries"],
)


def not_found_response(entry_id: int) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content={
            "code": "ENTRY_NOT_FOUND",
            "message": f"条目 {entry_id} 不存在",
            "details": {
                "entry_id": entry_id,
            },
        },
    )


@router.post("", response_model=EntryRead, status_code=201)
def create_entry(
    payload: EntryCreate,
    service: EntryService = Depends(get_entry_service),
) -> EntryRead:
    return service.create_entry(payload)


class EntryPromoteRequest(BaseModel):
    """临时条目转正时可选带入评价；不传则保留临时条目原有评价。"""

    review: str | None = Field(default=None, max_length=10_000)


@router.post("/temporary", response_model=EntryRead, status_code=201)
def create_temporary_entry(
    payload: EntryCreate,
    service: EntryService = Depends(get_entry_service),
) -> EntryRead:
    """新建"仅用于分享"的临时条目：不出现在列表与检索里。"""
    return service.create_temporary_entry(payload)


@router.post("/{entry_id}/promote", response_model=EntryRead)
def promote_temporary_entry(
    entry_id: int,
    payload: EntryPromoteRequest | None = Body(default=None),
    service: EntryService = Depends(get_entry_service),
) -> EntryRead | JSONResponse:
    """分享完成后把临时条目保存为正式库条目。"""
    try:
        if payload is not None and "review" in payload.model_fields_set:
            return service.promote_temporary_entry(entry_id, review=payload.review)
        return service.promote_temporary_entry(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)


@router.delete("/{entry_id}/temporary", status_code=204, response_model=None)
def discard_temporary_entry(
    entry_id: int,
    service: EntryService = Depends(get_entry_service),
) -> Response:
    """丢弃临时条目；正式条目不可通过该接口删除。"""
    try:
        service.discard_temporary_entry(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)
    return Response(status_code=204)


@router.get("/{entry_id}", response_model=EntryDetail)
def get_entry(
    entry_id: int,
    service: EntryService = Depends(get_entry_service),
) -> EntryDetail | JSONResponse:
    try:
        return service.get_entry(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)


@router.patch("/{entry_id}", response_model=EntryRead)
def update_entry(
    entry_id: int,
    payload: EntryUpdate,
    service: EntryService = Depends(get_entry_service),
) -> EntryRead | JSONResponse:
    try:
        return service.update_entry(entry_id, payload)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)


@router.delete("/{entry_id}", status_code=204, response_model=None)
def remove_entry(
    entry_id: int,
    service: EntryService = Depends(get_entry_service),
) -> Response:
    try:
        service.remove_entry(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)

    return Response(status_code=204)


@router.get("/{entry_id}/cover", response_model=None)
def get_entry_cover(
    entry_id: int,
    request: Request,
    service: EntryService = Depends(get_entry_service),
) -> Response:
    try:
        cover = service.get_entry_cover(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)

    etag = f'"{cover.sha256}"'
    headers = {
        "ETag": etag,
        "Cache-Control": "no-cache",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)

    return Response(
        content=cover.content,
        media_type=cover.media_type,
        headers=headers,
    )


@router.put("/{entry_id}/cover", response_model=EntryRead)
async def upload_entry_cover(
    entry_id: int,
    request: Request,
    service: EntryService = Depends(get_entry_service),
) -> EntryRead | JSONResponse:
    raw_length = request.headers.get("content-length")
    if raw_length is not None:
        try:
            if int(raw_length) > MAX_COVER_BYTES:
                raise EntryCoverTooLargeError(
                    f"封面图片不能超过 {MAX_COVER_BYTES // (1024 * 1024)} MiB",
                    details={"max_bytes": MAX_COVER_BYTES},
                )
        except ValueError:
            pass

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_COVER_BYTES:
            raise EntryCoverTooLargeError(
                f"封面图片不能超过 {MAX_COVER_BYTES // (1024 * 1024)} MiB",
                details={"max_bytes": MAX_COVER_BYTES},
            )
        chunks.append(chunk)

    try:
        return service.set_entry_cover(entry_id, b"".join(chunks))
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)


@router.delete("/{entry_id}/cover", status_code=204, response_model=None)
def delete_entry_cover(
    entry_id: int,
    service: EntryService = Depends(get_entry_service),
) -> Response:
    try:
        service.delete_entry_cover(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)

    return Response(status_code=204)

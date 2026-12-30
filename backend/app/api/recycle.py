"""回收站接口：管理从库中移出（lifecycle_state=removed）的条目。"""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response

from app.api.dependencies import get_entry_service
from app.application.entry_service import EntryService
from app.application.errors import CodedApplicationError, NotFoundError
from app.domain.entry import EntryRead


router = APIRouter(prefix="/recycle", tags=["recycle"])


def not_found_response(entry_id: int) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content={
            "code": "ENTRY_NOT_FOUND",
            "message": f"条目 {entry_id} 不存在",
            "details": {"entry_id": entry_id},
        },
    )


@router.get("")
def list_recycle_bin(
    service: EntryService = Depends(get_entry_service),
) -> dict:
    items = service.list_removed_entries()
    return {"items": [item.model_dump(mode="json") for item in items], "total": len(items)}


@router.post("/{entry_id}/restore", response_model=EntryRead)
def restore_entry(
    entry_id: int,
    service: EntryService = Depends(get_entry_service),
) -> EntryRead | JSONResponse:
    try:
        return service.restore_entry(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)


@router.delete("/{entry_id}", status_code=204, response_model=None)
def purge_entry(
    entry_id: int,
    service: EntryService = Depends(get_entry_service),
) -> Response:
    try:
        service.purge_entry(entry_id)
    except CodedApplicationError:
        raise
    except NotFoundError:
        return not_found_response(entry_id)
    return Response(status_code=204)


@router.delete("", status_code=204, response_model=None)
def empty_recycle_bin(
    service: EntryService = Depends(get_entry_service),
) -> Response:
    service.empty_recycle_bin()
    return Response(status_code=204)

"""搜索历史接口。"""

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import get_search_history_service
from app.application.search_history_service import SearchHistoryService
from app.domain.search import SearchHistoryCreate, SearchHistoryRead


router = APIRouter(prefix="/search-history", tags=["search"])


@router.get("", response_model=SearchHistoryRead)
def list_history(
    service: SearchHistoryService = Depends(get_search_history_service),
) -> SearchHistoryRead:
    return SearchHistoryRead(items=service.list_queries())


@router.post("", response_model=SearchHistoryRead, status_code=201)
def record_history(
    payload: SearchHistoryCreate,
    service: SearchHistoryService = Depends(get_search_history_service),
) -> SearchHistoryRead:
    return SearchHistoryRead(items=service.record(payload.q))


@router.delete("", status_code=204, response_model=None)
def clear_history(
    service: SearchHistoryService = Depends(get_search_history_service),
) -> Response:
    service.clear()
    return Response(status_code=204)

"""统计看板接口。"""

from fastapi import APIRouter, Depends

from app.api.dependencies import get_stats_service
from app.application.stats_service import StatsService
from app.domain.stats import StatsOverview


router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("", response_model=StatsOverview)
def stats_overview(
    service: StatsService = Depends(get_stats_service),
) -> StatsOverview:
    return service.overview()

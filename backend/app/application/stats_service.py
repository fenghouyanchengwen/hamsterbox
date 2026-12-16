"""统计看板的聚合编排。"""

from app.application.ports import StatsRepository
from app.domain.stats import StatsOverview, TagStats, TypeStats


class StatsService:
    def __init__(self, repository: StatsRepository) -> None:
        self.repository = repository

    def overview(self) -> StatsOverview:
        counts = dict(self.repository.entries_by_type())
        sizes = self.repository.size_by_type()
        total_resources, total_size, missing = self.repository.resource_summary()

        by_type = [
            TypeStats(type=entry_type, count=count, size_bytes=sizes.get(entry_type, 0))
            for entry_type, count in counts.items()
        ]
        by_tag = [
            TagStats(tag_id=tag_id, name=name, count=count)
            for tag_id, name, count in self.repository.tags_by_count()
        ]

        return StatsOverview(
            total_entries=sum(counts.values()),
            total_resources=total_resources,
            total_size_bytes=total_size,
            missing_resources=missing,
            by_type=by_type,
            by_tag=by_tag,
        )

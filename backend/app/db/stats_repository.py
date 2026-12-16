"""统计看板的 SQLite 聚合查询。"""

from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.models import EntryModel, EntryTagModel, ResourceModel, TagModel

TAG_LIMIT = 20


class SqliteStatsRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def entries_by_type(self) -> list[tuple[str, int]]:
        statement = (
            select(EntryModel.type, func.count())
            .where(EntryModel.lifecycle_state == "library")
            .group_by(EntryModel.type)
        )
        rows = self.session.execute(statement).all()
        return sorted(((row[0], int(row[1])) for row in rows), key=lambda item: (-item[1], item[0]))

    def size_by_type(self) -> dict[str, int]:
        statement = (
            select(
                EntryModel.type,
                func.coalesce(func.sum(ResourceModel.size_bytes), 0),
            )
            .join(ResourceModel, ResourceModel.entry_id == EntryModel.id)
            .where(EntryModel.lifecycle_state == "library")
            .where(ResourceModel.availability == "present")
            .group_by(EntryModel.type)
        )
        return {row[0]: int(row[1]) for row in self.session.execute(statement)}

    def tags_by_count(self, limit: int = TAG_LIMIT) -> list[tuple[int, str, int]]:
        statement = (
            select(TagModel.id, TagModel.name, func.count())
            .join(EntryTagModel, EntryTagModel.tag_id == TagModel.id)
            .join(EntryModel, EntryModel.id == EntryTagModel.entry_id)
            .where(EntryModel.lifecycle_state == "library")
            .group_by(TagModel.id, TagModel.name)
            .order_by(func.count().desc(), TagModel.id)
            .limit(limit)
        )
        return [
            (row[0], row[1], int(row[2]))
            for row in self.session.execute(statement)
        ]

    def resource_summary(self) -> tuple[int, int, int]:
        statement = (
            select(
                func.count(),
                func.coalesce(
                    func.sum(
                        case(
                            (ResourceModel.availability == "present", ResourceModel.size_bytes),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(case((ResourceModel.availability == "missing", 1), else_=0)),
                    0,
                ),
            )
            .join(EntryModel, EntryModel.id == ResourceModel.entry_id)
            .where(EntryModel.lifecycle_state == "library")
        )
        row = self.session.execute(statement).one()
        return int(row[0]), int(row[1]), int(row[2])

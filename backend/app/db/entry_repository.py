from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import EntryModel, EntryTypeModel
from app.domain.entry import EntryRead, EntryType, LifecycleState


class SqliteEntryRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        *,
        share_id: str,
        title: str,
        entry_type: EntryType,
        description: str | None,
        cover_path: str | None,
        created_at: datetime,
        updated_at: datetime,
        review: str | None = None,
        lifecycle_state: LifecycleState | str = LifecycleState.LIBRARY,
        entry_types: list[EntryType] | None = None,
    ) -> EntryRead:
        state_value = (
            lifecycle_state.value
            if isinstance(lifecycle_state, LifecycleState)
            else str(lifecycle_state)
        )
        normalized_types = self._normalize_types(entry_type, entry_types)
        primary_type = normalized_types[0]
        model = EntryModel(
            share_id=share_id,
            title=title,
            type=primary_type.value,
            description=description,
            review=review,
            lifecycle_state=state_value,
            cover_path=cover_path,
            created_at=created_at,
            updated_at=updated_at,
        )

        self.session.add(model)
        self.session.flush()
        for position, item in enumerate(normalized_types):
            self.session.add(
                EntryTypeModel(
                    entry_id=model.id,
                    type=item.value,
                    position=position,
                )
            )
        self.session.commit()
        self.session.refresh(model)

        return self._to_read(model, normalized_types)

    def get(self, entry_id: int) -> EntryRead | None:
        model = self.session.get(EntryModel, entry_id)

        if model is None:
            return None

        return self._to_read(model, self._list_types(model.id, model.type))

    def get_cover_path(self, entry_id: int) -> str | None:
        model = self.session.get(EntryModel, entry_id)
        return None if model is None else model.cover_path

    def count_by_cover_path(self, cover_path: str) -> int:
        statement = (
            select(func.count())
            .select_from(EntryModel)
            .where(EntryModel.cover_path == cover_path)
        )
        return int(self.session.scalar(statement) or 0)

    def update(
        self,
        entry_id: int,
        values: dict[str, object],
    ) -> EntryRead | None:
        model = self.session.get(EntryModel, entry_id)

        if model is None:
            return None

        new_types: list[EntryType] | None = None
        if "types" in values or "type" in values:
            raw_types = values.get("types")
            raw_type = values.get("type")
            if isinstance(raw_types, list) and raw_types:
                parsed = [
                    item if isinstance(item, EntryType) else EntryType(str(item))
                    for item in raw_types
                ]
                primary = (
                    raw_type
                    if isinstance(raw_type, EntryType)
                    else (EntryType(str(raw_type)) if raw_type is not None else parsed[0])
                )
                new_types = self._normalize_types(primary, parsed)
            elif raw_type is not None:
                primary = (
                    raw_type
                    if isinstance(raw_type, EntryType)
                    else EntryType(str(raw_type))
                )
                new_types = [primary]

        for field, value in values.items():
            if field == "types":
                continue
            if field == "type" and isinstance(value, EntryType):
                value = value.value
            elif field == "lifecycle_state" and isinstance(value, LifecycleState):
                value = value.value

            setattr(model, field, value)

        if new_types is not None:
            model.type = new_types[0].value
            self.session.execute(
                delete(EntryTypeModel).where(EntryTypeModel.entry_id == entry_id)
            )
            for position, item in enumerate(new_types):
                self.session.add(
                    EntryTypeModel(
                        entry_id=entry_id,
                        type=item.value,
                        position=position,
                    )
                )

        self.session.commit()
        self.session.refresh(model)

        resolved_types = (
            new_types
            if new_types is not None
            else self._list_types(model.id, model.type)
        )
        return self._to_read(model, resolved_types)

    def delete(self, entry_id: int) -> bool:
        model = self.session.get(EntryModel, entry_id)

        if model is None:
            return False

        self.session.delete(model)
        self.session.commit()
        return True

    def list_removed(self) -> list[EntryRead]:
        """回收站里的条目（lifecycle_state=removed），最近移出的在前。"""
        models = self.session.scalars(
            select(EntryModel)
            .where(EntryModel.lifecycle_state == LifecycleState.REMOVED.value)
            .order_by(EntryModel.updated_at.desc(), EntryModel.id.desc())
        ).all()
        return [
            self._to_read(model, self._list_types(model.id, model.type))
            for model in models
        ]

    def _list_types(self, entry_id: int, primary_type: str) -> list[EntryType]:
        rows = self.session.scalars(
            select(EntryTypeModel.type)
            .where(EntryTypeModel.entry_id == entry_id)
            .order_by(EntryTypeModel.position, EntryTypeModel.type)
        ).all()
        if not rows:
            return [EntryType(primary_type)]
        result = [EntryType(item) for item in rows]
        primary = EntryType(primary_type)
        if primary not in result:
            result.insert(0, primary)
        return result

    @staticmethod
    def _normalize_types(
        primary: EntryType,
        entry_types: list[EntryType] | None,
    ) -> list[EntryType]:
        raw = entry_types if entry_types else [primary]
        deduplicated: list[EntryType] = []
        seen: set[EntryType] = set()
        for item in raw:
            if item not in seen:
                seen.add(item)
                deduplicated.append(item)
        if primary not in seen:
            deduplicated.insert(0, primary)
        return deduplicated

    @staticmethod
    def _to_read(
        model: EntryModel,
        entry_types: list[EntryType] | None = None,
    ) -> EntryRead:
        primary = EntryType(model.type)
        resolved = entry_types if entry_types else [primary]
        return EntryRead(
            id=model.id,
            share_id=model.share_id,
            title=model.title,
            type=primary,
            types=resolved,
            description=model.description,
            review=model.review,
            lifecycle_state=LifecycleState(model.lifecycle_state),
            has_cover=bool(model.cover_path),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
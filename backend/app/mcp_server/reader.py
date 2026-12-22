from sqlalchemy.orm import Session

from app.application.entry_service import EntryService
from app.application.errors import EntryNotFoundError
from app.application.rating_service import RatingService
from app.application.search_service import SearchService
from app.application.tag_service import TagService
from app.db.entry_query_repository import SqliteEntryQueryRepository
from app.db.entry_repository import SqliteEntryRepository
from app.db.entry_tag_repository import SqliteEntryTagRepository
from app.db.resource_repository import SqliteResourceRepository
from app.db.tag_category_repository import SqliteTagCategoryRepository
from app.db.tag_repository import SqliteTagRepository
from app.domain.entry import EntryDetail, LifecycleState
from app.domain.search import EntryQuery

from .schemas import (
    EntryDetailResult,
    EntryTagItem,
    ResourceMetaItem,
    SearchEntriesResult,
    SearchEntryItem,
    TagCategoryItem,
    TagCategoryListResult,
    TagListItem,
    TagListResult,
)

class LibraryReader:
    def __init__(self, session: Session) -> None:
        entry_repository = SqliteEntryRepository(session)
        resource_repository = SqliteResourceRepository(session)
        tag_category_repository = SqliteTagCategoryRepository(session)
        tag_repository = SqliteTagRepository(session)
        entry_tag_repository = SqliteEntryTagRepository(session)

        self._search = SearchService(
            repository=SqliteEntryQueryRepository(session)
        )
        self._entries = EntryService(
            repository=entry_repository,
            resource_repository=resource_repository,
        )
        self._ratings = RatingService(
            entry_repository=entry_repository,
            tag_repository=tag_repository,
            entry_tag_repository=entry_tag_repository,
        )
        self._tags = TagService(
            category_repository=tag_category_repository,
            tag_repository=tag_repository,
            entry_tag_repository=entry_tag_repository,
        )

    def search_entries(self, query: EntryQuery) -> SearchEntriesResult:
        page = self._search.search_entries(query)

        items: list[SearchEntryItem] = []
        for entry in page.items:
            items.append(
                SearchEntryItem(
                    id=entry.id,
                    title=entry.title,
                    type=entry.type,
                    types=list(entry.types),
                    tag_ids=list(entry.tag_ids),
                )
            )

        return SearchEntriesResult(
            items=items,
            total=page.total,
            page=page.page,
            page_size=page.page_size,
            has_more=page.page * page.page_size < page.total,
        )

    def get_entry(self, entry_id: int) -> EntryDetailResult:
        detail = self._entries.get_entry(entry_id)

        # 检索不返回 temporary；按 ID 读取时也不能绕过这个边界。
        if detail.lifecycle_state != LifecycleState.LIBRARY:
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )

        category_names = {
            category.id: category.name
            for category in self._tags.list_categories()
        }
        relations = self._ratings.list_entry_tags(entry_id)
        tags = [
            EntryTagItem(
                tag_id=relation.tag_id,
                tag_name=relation.tag_name,
                category_id=relation.category_id,
                category_name=category_names.get(relation.category_id, ""),
                rating=relation.rating,
            )
            for relation in relations
        ]

        resources = detail.resources if isinstance(detail, EntryDetail) else []
        resource_items = [
            ResourceMetaItem(
                resource_id=resource.id,
                extension=resource.extension,
                size_bytes=resource.size_bytes,
                availability=resource.availability,
            )
            for resource in resources
        ]

        return EntryDetailResult(
            id=detail.id,
            title=detail.title,
            type=detail.type,
            types=list(detail.types),
            description=detail.description,
            review=detail.review,
            created_at=detail.created_at,
            updated_at=detail.updated_at,
            tags=tags,
            resources=resource_items,
        )

    def list_tags(self, category_id: int | None = None) -> TagListResult:
        return TagListResult(
            items=[
                TagListItem(
                    id=tag.id,
                    category_id=tag.category_id,
                    name=tag.name,
                )
                for tag in self._tags.list_tags(category_id)
            ]
        )

    def list_categories(self) -> TagCategoryListResult:
        return TagCategoryListResult(
            items=[
                TagCategoryItem(
                    id=category.id,
                    name=category.name,
                    color=category.color,
                    sort_order=category.sort_order,
                    is_system=category.system_key is not None,
                    tag_count=category.tag_count,
                )
                for category in self._tags.list_categories()
            ]
        )

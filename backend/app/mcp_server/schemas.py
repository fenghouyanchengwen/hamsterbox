from datetime import datetime

from pydantic import BaseModel, Field

from app.domain.entry import EntryType


class SearchEntryItem(BaseModel):
    id: int
    title: str
    type: EntryType
    types: list[EntryType]
    tag_ids: list[int]


class SearchEntriesResult(BaseModel):
    items: list[SearchEntryItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    has_more: bool


class EntryTagItem(BaseModel):
    tag_id: int
    tag_name: str
    category_id: int
    category_name: str
    rating: int | None


class ResourceMetaItem(BaseModel):
    resource_id: int
    extension: str
    size_bytes: int | None
    availability: str


class EntryDetailResult(BaseModel):
    id: int
    title: str
    type: EntryType
    types: list[EntryType]
    description: str | None
    review: str | None
    created_at: datetime
    updated_at: datetime
    tags: list[EntryTagItem]
    resources: list[ResourceMetaItem]


class TagCategoryItem(BaseModel):
    id: int
    name: str
    color: str | None
    sort_order: int
    is_system: bool
    tag_count: int


class TagCategoryListResult(BaseModel):
    items: list[TagCategoryItem]


class TagListItem(BaseModel):
    id: int
    category_id: int
    name: str


class TagListResult(BaseModel):
    items: list[TagListItem]

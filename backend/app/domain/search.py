"""条目检索的查询条件与分页结果。"""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.entry import EntryType, ensure_utc


class SortKey(str, Enum):
    UPDATED_DESC = "updated_desc"
    CREATED_DESC = "created_desc"
    TITLE_ASC = "title_asc"
    RATING_DESC = "rating_desc"


class TagMode(str, Enum):
    AND = "and"
    OR = "or"


class EntryQuery(BaseModel):
    q: str | None = Field(default=None, max_length=200)
    types: list[EntryType] = Field(default_factory=list)
    type_mode: TagMode = TagMode.OR
    tag_ids: list[int] = Field(default_factory=list)
    tag_mode: TagMode = TagMode.AND
    rating_min: int | None = Field(default=None, ge=1, le=10)
    rating_max: int | None = Field(default=None, ge=1, le=10)
    sort: SortKey = SortKey.UPDATED_DESC
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=200)

    @field_validator("q")
    @classmethod
    def strip_keyword(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class EntryListItem(BaseModel):
    """列表项。只暴露列表需要的字段，不包含本地路径与分享标识。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    type: EntryType
    types: list[EntryType] = Field(default_factory=list)
    description: str | None
    created_at: datetime
    updated_at: datetime
    tag_ids: list[int] = Field(default_factory=list)

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def ensure_utc_timestamps(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @model_validator(mode="after")
    def ensure_types_populated(self) -> "EntryListItem":
        if not self.types:
            self.types = [self.type]
        return self


class EntryPage(BaseModel):
    items: list[EntryListItem] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 50


class SearchHistoryRead(BaseModel):
    items: list[str] = Field(default_factory=list)


class SearchHistoryCreate(BaseModel):
    q: str = Field(min_length=1, max_length=200)

    @field_validator("q")
    @classmethod
    def strip_query(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("关键词不能为空")
        return value

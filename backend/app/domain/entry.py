from datetime import datetime, timezone
from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _validate_resource_ids(values: list[StrictInt]) -> list[int]:
    deduplicated: list[int] = []
    seen: set[int] = set()
    for item in values:
        if item <= 0:
            raise ValueError("资源 ID 必须为正整数")
        value = int(item)
        if value not in seen:
            seen.add(value)
            deduplicated.append(value)
    return deduplicated


class EntryType(str, Enum):
    GAME = "game"
    BOOK = "book"
    VIDEO = "video"
    AUDIO = "audio"
    IMAGE = "image"
    MODEL = "model"
    OTHER = "other"


def _normalize_entry_types(values: list[EntryType]) -> list[EntryType]:
    deduplicated: list[EntryType] = []
    seen: set[EntryType] = set()
    for item in values:
        if item not in seen:
            seen.add(item)
            deduplicated.append(item)
    if not deduplicated:
        raise ValueError("至少需要选择一个条目类型")
    return deduplicated


class LifecycleState(str, Enum):
    LIBRARY = "library"
    TEMPORARY = "temporary"
    # 从库中移出、进入回收站的条目：不出现在列表/检索/统计，可在回收站里恢复或彻底删除
    REMOVED = "removed"


class EntryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    type: EntryType | None = None
    types: list[EntryType] | None = None
    description: str | None = Field(default=None, max_length=20_000)
    review: str | None = Field(default=None, max_length=10_000)
    cover_path: str | None = None

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("标题不能为空")
        return value

    @model_validator(mode="after")
    def normalize_type_and_types(self) -> "EntryCreate":
        if self.types is not None:
            normalized = _normalize_entry_types(self.types)
            if self.type is not None and self.type not in normalized:
                normalized = [self.type, *normalized]
            self.types = normalized
            self.type = normalized[0]
            return self

        if self.type is None:
            raise ValueError("条目类型不能为空")
        self.types = [self.type]
        return self


class EntryUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    type: EntryType | None = None
    types: list[EntryType] | None = None
    description: str | None = Field(default=None, max_length=20_000)
    review: str | None = Field(default=None, max_length=10_000)
    cover_path: str | None = None

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("标题不能为空")
        return value

    @model_validator(mode="after")
    def validate_non_empty_and_required_fields(self) -> "EntryUpdate":
        if not self.model_fields_set:
            raise ValueError("至少需要提供一个修改字段")
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("标题不能为空")
        if "type" in self.model_fields_set and self.type is None:
            raise ValueError("条目类型不能为空")
        if "types" in self.model_fields_set:
            if self.types is None:
                raise ValueError("条目类型不能为空")
            normalized = _normalize_entry_types(self.types)
            if self.type is not None and self.type not in normalized:
                normalized = [self.type, *normalized]
            self.types = normalized
            self.type = normalized[0]
        return self


class ResourceCreate(BaseModel):
    path: str
    file_name: str | None = None


class ResourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    share_id: str
    entry_id: int
    file_name: str
    extension: str
    size_bytes: int | None
    mtime_ns: int | None
    sha256: str | None
    availability: str


class ResourceList(BaseModel):
    items: list[ResourceRead]
    total: int


class ResourceRecheck(ResourceRead):
    changed: bool


class ResourceSharedEntryRef(BaseModel):
    entry_id: int
    entry_title: str
    resource_id: int


class ResourceDeletePreviewRequest(BaseModel):
    resource_ids: list[StrictInt] = Field(min_length=1, max_length=500)

    @field_validator("resource_ids")
    @classmethod
    def normalize_ids(cls, values: list[StrictInt]) -> list[int]:
        return _validate_resource_ids(values)


class ResourceDeletePreviewItem(BaseModel):
    resource_id: int
    entry_id: int
    file_name: str
    extension: str
    size_bytes: int | None
    availability: str
    shared: bool
    affected_entries: list[ResourceSharedEntryRef] = Field(default_factory=list)


class ResourceDeletePreview(BaseModel):
    items: list[ResourceDeletePreviewItem] = Field(default_factory=list)
    has_shared_files: bool = False
    total_files: int = 0
    total_affected_links: int = 0


class ResourceDeleteRequest(BaseModel):
    resource_ids: list[StrictInt] = Field(min_length=1, max_length=500)
    confirmed: StrictBool = False
    acknowledge_shared: StrictBool = False

    @field_validator("resource_ids")
    @classmethod
    def normalize_ids(cls, values: list[StrictInt]) -> list[int]:
        return _validate_resource_ids(values)


class ResourceDeleteResult(BaseModel):
    deleted_resource_ids: list[int] = Field(default_factory=list)
    affected_entry_ids: list[int] = Field(default_factory=list)
    recycled_count: int = 0


class EntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    share_id: str
    title: str
    type: EntryType
    types: list[EntryType] = Field(default_factory=list)
    description: str | None
    review: str | None = None
    lifecycle_state: LifecycleState = LifecycleState.LIBRARY
    has_cover: bool = False
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def ensure_utc_timestamps(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @model_validator(mode="after")
    def ensure_types_populated(self) -> "EntryRead":
        if not self.types:
            self.types = [self.type]
        else:
            normalized = _normalize_entry_types(self.types)
            if self.type not in normalized:
                normalized = [self.type, *normalized]
            self.types = normalized
        return self


class EntryDetail(EntryRead):
    resources: list[ResourceRead] = Field(default_factory=list)

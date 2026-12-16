"""统计看板的响应模型。"""

from pydantic import BaseModel, Field


class TypeStats(BaseModel):
    type: str
    count: int
    size_bytes: int = 0


class TagStats(BaseModel):
    tag_id: int
    name: str
    count: int


class StatsOverview(BaseModel):
    total_entries: int = 0
    total_resources: int = 0
    total_size_bytes: int = 0
    missing_resources: int = 0
    by_type: list[TypeStats] = Field(default_factory=list)
    by_tag: list[TagStats] = Field(default_factory=list)

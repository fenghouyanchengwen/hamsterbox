"""十万条目检索性能基线，可重复执行。

用法：python tests/perf/bench_search.py [条目数]
"""

import os
import random
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine, insert, select, text
from sqlalchemy.orm import Session

from app.application.search_service import SearchService
from app.db.base import Base
from app.db.entry_query_repository import SqliteEntryQueryRepository
from app.db.models import EntryModel, EntryTagModel, TagCategoryModel, TagModel
from app.domain.search import EntryQuery, SortKey, TagMode

TOTAL = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
DB = os.environ.get("HAMSTERBOX_BENCH_DB") or os.path.join(
    tempfile.gettempdir(), "hamsterbox-bench.db"
)
NOW = datetime(2026, 11, 1, tzinfo=timezone.utc)
WORDS = ["塞尔达", "传说", "王国之泪", "幻想", "冒险", "战争", "三体", "黑暗森林",
         "原神", "千星", "沙箱", "动作", "解谜", "模拟", "独立", "剧情"]
TYPES = ["game", "book", "video", "audio", "image", "model", "other"]

if os.path.exists(DB):
    os.remove(DB)

engine = create_engine(f"sqlite:///{DB}", connect_args={"check_same_thread": False})
Base.metadata.create_all(engine)
session = Session(engine)
random.seed(19)

start = time.perf_counter()
category_id = session.execute(
    insert(TagCategoryModel).values(
        name="类型", color=None, sort_order=0, system_key=None,
        created_at=NOW, updated_at=NOW,
    )
).inserted_primary_key[0]
session.execute(
    insert(TagModel),
    [
        {"id": index + 1, "category_id": category_id, "name": f"标签{index}",
         "normalized_name": f"标签{index}", "created_at": NOW, "updated_at": NOW}
        for index in range(20)
    ],
)

buffer = []
for index in range(1, TOTAL + 1):
    moment = NOW + timedelta(minutes=index)
    buffer.append({
        "id": index,
        "share_id": f"share-{index}",
        "title": "".join(random.choice(WORDS) for _ in range(random.randint(2, 4))) + str(index),
        "type": random.choice(TYPES),
        "description": f"{random.choice(WORDS)}风格的简介 {index}",
        "review": None,
        "lifecycle_state": "library",
        "cover_path": None,
        "created_at": moment,
        "updated_at": moment,
    })
    if len(buffer) >= 5000:
        session.execute(insert(EntryModel), buffer)
        buffer.clear()
if buffer:
    session.execute(insert(EntryModel), buffer)

buffer = []
for index in range(1, TOTAL + 1):
    for tag_id in random.sample(range(1, 21), random.randint(1, 3)):
        buffer.append({
            "entry_id": index, "tag_id": tag_id, "rating": random.randint(1, 10),
            "created_at": NOW, "updated_at": NOW,
        })
    if len(buffer) >= 20000:
        session.execute(insert(EntryTagModel), buffer)
        buffer.clear()
if buffer:
    session.execute(insert(EntryTagModel), buffer)

session.commit()
entries = len(session.execute(select(EntryModel.id)).all())
relations = len(session.execute(select(EntryTagModel.entry_id)).all())
print(f"构建 {time.perf_counter() - start:.1f}s  条目 {entries}  关系 {relations}  "
      f"库 {os.path.getsize(DB) / 1024 / 1024:.1f}MB")

service = SearchService(SqliteEntryQueryRepository(session))


def measure(label, query, repeat=7):
    service.search_entries(query)

    params = {
        "keyword": query.q,
        "types": tuple(item.value for item in query.types),
        "tag_ids": tuple(query.tag_ids),
        "match_all_tags": query.tag_mode.value == "and",
        "rating_min": query.rating_min,
        "rating_max": query.rating_max,
    }
    start = time.perf_counter()
    service.repository.count(**params)
    count_ms = (time.perf_counter() - start) * 1000

    samples = []
    for _ in range(repeat):
        start = time.perf_counter()
        result = service.search_entries(query)
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()

    print(f"{label:<24} 命中 {result.total:>6}  "
          f"P50 {statistics.median(samples):7.2f}ms  "
          f"P95 {samples[min(len(samples) - 1, int(len(samples) * 0.95))]:7.2f}ms  "
          f"count {count_ms:7.2f}ms")


print("\n查询                         命中数  端到端                   计数")
print("-" * 82)
measure("首屏无筛选", EntryQuery())
measure("关键词 2 字", EntryQuery(q="塞尔"))
measure("关键词 4 字", EntryQuery(q="王国之泪"))
measure("单标签", EntryQuery(tag_ids=[1]))
measure("双标签 AND", EntryQuery(tag_ids=[1, 2]))
measure("双标签 OR", EntryQuery(tag_ids=[1, 2], tag_mode=TagMode.OR))
measure("类型筛选", EntryQuery(types=["game"]))
measure("评分区间", EntryQuery(rating_min=8, rating_max=10))
measure("评分排序", EntryQuery(sort=SortKey.RATING_DESC))
measure("最重组合", EntryQuery(q="塞尔", tag_ids=[1, 2], tag_mode=TagMode.OR,
                              rating_min=6, rating_max=10, sort=SortKey.RATING_DESC))
measure("深层翻页 page=1000", EntryQuery(page=1000))

print("\n执行计划（最重组合）:")
statement = select(EntryModel).where(*service.repository._conditions(
    keyword="塞尔", types=(), tag_ids=(1, 2), match_all_tags=False,
    rating_min=6, rating_max=10,
))
for row in session.execute(text(
    "EXPLAIN QUERY PLAN "
    + str(statement.compile(engine, compile_kwargs={"literal_binds": True}))
)).all():
    print(" ", row[-1])

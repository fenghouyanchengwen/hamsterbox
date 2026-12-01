"""搜索历史：保存在应用设置中的最近关键词列表。"""

import json

from app.application.ports import AppSettingRepository

KEY = "search.history"
LIMIT = 10


class SearchHistoryService:
    def __init__(self, repository: AppSettingRepository) -> None:
        self.repository = repository

    def list_queries(self) -> list[str]:
        raw = self.repository.get_value(KEY)

        if not raw:
            return []

        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            return []

        if not isinstance(items, list):
            return []

        return [item for item in items if isinstance(item, str)][:LIMIT]

    def record(self, query: str) -> list[str]:
        query = query.strip()
        items = [item for item in self.list_queries() if item != query]

        if query:
            items.insert(0, query)

        items = items[:LIMIT]
        self.repository.set(KEY, json.dumps(items, ensure_ascii=False))
        return items

    def clear(self) -> None:
        self.repository.set(KEY, "[]")

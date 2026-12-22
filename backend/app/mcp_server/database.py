"""MCP 专用只读数据库访问：不建库、不迁移、不设置 WAL。"""

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import database_url


class McpConfigError(RuntimeError):
    """MCP 数据库配置或环境不可用。"""


def _set_readonly(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout = 5000")
        cursor.execute("PRAGMA query_only = ON")
    finally:
        cursor.close()


class ReadOnlyDatabase:
    """只负责给现有仓储提供只读 Session，不实现业务查询。"""

    def __init__(self, url: str | None = None) -> None:
        parsed = make_url(url or database_url())

        if parsed.get_backend_name() != "sqlite":
            raise McpConfigError("MCP 首版只支持本地 SQLite 数据库")

        raw_path = parsed.database
        if (
            not raw_path
            or raw_path == ":memory:"
            or raw_path.startswith("file:")
        ):
            raise McpConfigError("请用 HAMSTERBOX_DB_PATH 指向已有的 SQLite 文件")

        path = Path(raw_path).expanduser().resolve()
        if not path.is_file():
            # 不能直接连接：SQLite 会顺手创建一个空数据库文件。
            raise McpConfigError("数据库不存在，请检查 HAMSTERBOX_DB_PATH")

        parsed = parsed.set(database=path.as_posix())
        self._engine = create_engine(
            parsed,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        event.listen(self._engine, "connect", _set_readonly)
        self._session_factory = sessionmaker(
            bind=self._engine,
            autoflush=False,
            expire_on_commit=False,
        )

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
        finally:
            session.close()

    def dispose(self) -> None:
        self._engine.dispose()

import os
import sys
from pathlib import Path

import anyio
import pytest
from mcp import Client, StdioServerParameters
from sqlalchemy import create_engine

from app.db.base import Base
from app.db import models  # noqa: F401 注册所有表


def test_stdio_initialize_list_tools_and_call(tmp_path):
    backend = Path(__file__).resolve().parents[2] / "backend"
    db_file = tmp_path / "library.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=engine)
    engine.dispose()

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp_server"],
            env={
                **os.environ,
                "PYTHONPATH": str(backend),
                "HAMSTERBOX_DB_PATH": str(db_file),
            },
        )
        async with Client(params) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools.tools} == {
                "search_entries",
                "get_entry",
                "list_tags",
                "list_categories",
            }

            result = await client.call_tool("list_categories", {})
            assert result.is_error is False
            assert result.structured_content == {"items": []}

    anyio.run(run)

import json
import logging
import time
from typing import Annotated, NoReturn

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from pydantic import ValidationError as PydanticValidationError

from app.application.errors import CodedApplicationError
from app.domain.entry import EntryType
from app.domain.search import EntryQuery, SortKey, TagMode

from sqlalchemy.exc import OperationalError

from .database import McpConfigError, ReadOnlyDatabase
from .reader import LibraryReader
from .schemas import (
    EntryDetailResult,
    SearchEntriesResult,
    TagCategoryListResult,
    TagListResult,
)

logger = logging.getLogger("hamsterbox.mcp")

mcp = MCPServer(
    "hamsterbox",
    instructions=(
        "仓鼠盒本地收藏的只读接口。只能检索、读取条目与标签；"
        "不能修改数据、读取原文件或访问任意路径。"
        "先用 list_tags 获取 tag_id，再用 search_entries 筛选。"
    ),
)

_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_database: ReadOnlyDatabase | None = None


def _get_database() -> ReadOnlyDatabase:
    global _database
    if _database is None:
        _database = ReadOnlyDatabase()
    return _database


def _fail(code: str, message: str, details: dict | None = None) -> NoReturn:
    raise ToolError(
        json.dumps(
            {"code": code, "message": message, "details": details or {}},
            ensure_ascii=False,
            default=str,
        )
    )


def _invalid_argument(exc: PydanticValidationError) -> NoReturn:
    errors = [
        {
            "loc": list(error.get("loc", ())),
            "type": error.get("type"),
            "message": error.get("msg"),
        }
        for error in exc.errors(include_url=False)
    ]
    _fail("INVALID_ARGUMENT", "参数校验失败", {"errors": errors})

def _database_error(tool: str, exc: OperationalError, started: float) -> NoReturn:
    text = str(exc).lower()
    duration_ms = (time.perf_counter() - started) * 1000

    if "no such table" in text or "no such column" in text:
        logger.warning(
            "mcp tool=%s status=schema_outdated error_code=DB_SCHEMA_OUT_OF_DATE duration_ms=%.1f",
            tool,
            duration_ms,
        )
        _fail(
            "DB_SCHEMA_OUT_OF_DATE",
            "数据库结构过旧，请先启动桌面端完成数据库升级后再使用 MCP",
        )

    logger.exception(
        "mcp tool=%s status=database_error error_code=DB_UNAVAILABLE duration_ms=%.1f",
        tool,
        duration_ms,
    )
    _fail(
        "DB_UNAVAILABLE",
        "数据库暂时无法读取，请检查数据库文件是否完整、可访问",
    )

@mcp.tool(title="检索收藏条目", annotations=_READ_ONLY)
def search_entries(
    q: Annotated[
        str | None,
        Field(max_length=200, description="关键词；只匹配标题和简介，不含评价或标签名"),
    ] = None,
    types: Annotated[
        list[EntryType] | None,
        Field(description="条目类型过滤，可多选；多个类型如何组合由 type_mode 决定"),
    ] = None,
    type_mode: Annotated[
        TagMode,
        Field(
            description="多个类型之间的组合方式：OR=至少匹配一种（默认）；AND=必须同时具备所选的全部类型"
        ),
    ] = TagMode.OR,
    tag_ids: Annotated[
        list[int] | None,
        Field(max_length=50, description="标签 ID 列表；先调用 list_tags 获取"),
    ] = None,
    tag_mode: Annotated[
        TagMode,
        Field(description="AND=必须同时拥有全部所选标签；OR=至少一个"),
    ] = TagMode.AND,
    rating_min: Annotated[
        int | None,
        Field(
            ge=1,
            le=10,
            description="评分下界；至少有一个标签的评分落在区间内即命中，不是平均分",
        ),
    ] = None,
    rating_max: Annotated[
        int | None,
        Field(ge=1, le=10, description="评分上界；与 rating_min 配套理解"),
    ] = None,
    sort: Annotated[
        SortKey,
        Field(
            description="updated_desc / created_desc / title_asc / rating_desc；rating_desc 按已评分标签的平均分，未评分排最后"
        ),
    ] = SortKey.UPDATED_DESC,
    page: Annotated[int, Field(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[
        int,
        Field(
            ge=1,
            le=200,
            description="每页返回数量，范围 1~200，默认 50，与现有 API 一致",
        ),
    ] = 50,
) -> SearchEntriesResult:
    """检索仓鼠盒正式收藏条目。只读，不返回临时条目、资源本地路径或原文件内容。"""
    started = time.perf_counter()
    try:
        query = EntryQuery(
            q=q,
            types=types or [],
            type_mode=type_mode,
            tag_ids=tag_ids or [],
            tag_mode=tag_mode,
            rating_min=rating_min,
            rating_max=rating_max,
            sort=sort,
            page=page,
            page_size=page_size,
        )
        with _get_database().session() as session:
            result = LibraryReader(session).search_entries(query)
        logger.info(
            "mcp tool=search_entries status=ok duration_ms=%.1f result_count=%d",
            (time.perf_counter() - started) * 1000,
            result.total,
        )
        return result
    except CodedApplicationError as exc:
        logger.warning(
            "mcp tool=search_entries status=error error_code=%s duration_ms=%.1f",
            exc.code,
            (time.perf_counter() - started) * 1000,
        )
        _fail(exc.code, str(exc), exc.details)
    except PydanticValidationError as exc:
        logger.warning(
            "mcp tool=search_entries status=error error_code=INVALID_ARGUMENT duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _invalid_argument(exc)
    except McpConfigError as exc:
        logger.warning(
            "mcp tool=search_entries status=error error_code=DB_UNAVAILABLE duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("DB_UNAVAILABLE", str(exc))
    except OperationalError as exc:
        _database_error("search_entries", exc, started)
    except Exception:
        logger.exception(
            "mcp tool=search_entries status=error error_code=INTERNAL_ERROR duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("INTERNAL_ERROR", "服务内部错误，请查看 MCP 服务端日志")


@mcp.tool(title="读取条目详情", annotations=_READ_ONLY)
def get_entry(
    entry_id: Annotated[int, Field(ge=1, description="仓鼠盒条目 ID")],
) -> EntryDetailResult:
    """读取一个正式条目的详情、标签分类及各自评分、资源基础元数据。只读；不返回本地路径、封面或原文件内容。"""
    started = time.perf_counter()
    try:
        with _get_database().session() as session:
            result = LibraryReader(session).get_entry(entry_id)
        logger.info(
            "mcp tool=get_entry status=ok duration_ms=%.1f result_count=1",
            (time.perf_counter() - started) * 1000,
        )
        return result
    except CodedApplicationError as exc:
        logger.warning(
            "mcp tool=get_entry status=error error_code=%s duration_ms=%.1f",
            exc.code,
            (time.perf_counter() - started) * 1000,
        )
        _fail(exc.code, str(exc), exc.details)
    except PydanticValidationError as exc:
        logger.warning(
            "mcp tool=get_entry status=error error_code=INVALID_ARGUMENT duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _invalid_argument(exc)
    except McpConfigError as exc:
        logger.warning(
            "mcp tool=get_entry status=error error_code=DB_UNAVAILABLE duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("DB_UNAVAILABLE", str(exc))
    except OperationalError as exc:
        _database_error("get_entry", exc, started)
    except Exception:
        logger.exception(
            "mcp tool=get_entry status=error error_code=INTERNAL_ERROR duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("INTERNAL_ERROR", "服务内部错误，请查看 MCP 服务端日志")


@mcp.tool(title="列出标签", annotations=_READ_ONLY)
def list_tags(
    category_id: Annotated[
        int | None, Field(ge=1, description="可选：只返回该分类下的标签")
    ] = None,
) -> TagListResult:
    """列出仓鼠盒的标签集合，可按分类筛选。只读。"""
    started = time.perf_counter()
    try:
        with _get_database().session() as session:
            result = LibraryReader(session).list_tags(category_id)
        logger.info(
            "mcp tool=list_tags status=ok duration_ms=%.1f result_count=%d",
            (time.perf_counter() - started) * 1000,
            len(result.items),
        )
        return result
    except CodedApplicationError as exc:
        logger.warning(
            "mcp tool=list_tags status=error error_code=%s duration_ms=%.1f",
            exc.code,
            (time.perf_counter() - started) * 1000,
        )
        _fail(exc.code, str(exc), exc.details)
    except PydanticValidationError as exc:
        logger.warning(
            "mcp tool=list_tags status=error error_code=INVALID_ARGUMENT duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _invalid_argument(exc)
    except McpConfigError as exc:
        logger.warning(
            "mcp tool=list_tags status=error error_code=DB_UNAVAILABLE duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("DB_UNAVAILABLE", str(exc))
    except OperationalError as exc:
        _database_error("list_tags", exc, started)
    except Exception:
        logger.exception(
            "mcp tool=list_tags status=error error_code=INTERNAL_ERROR duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("INTERNAL_ERROR", "服务内部错误，请查看 MCP 服务端日志")


@mcp.tool(title="列出标签分类", annotations=_READ_ONLY)
def list_categories() -> TagCategoryListResult:
    """列出全部标签分类以及每个分类的标签数量。只读。"""
    started = time.perf_counter()
    try:
        with _get_database().session() as session:
            result = LibraryReader(session).list_categories()
        logger.info(
            "mcp tool=list_categories status=ok duration_ms=%.1f result_count=%d",
            (time.perf_counter() - started) * 1000,
            len(result.items),
        )
        return result
    except CodedApplicationError as exc:
        logger.warning(
            "mcp tool=list_categories status=error error_code=%s duration_ms=%.1f",
            exc.code,
            (time.perf_counter() - started) * 1000,
        )
        _fail(exc.code, str(exc), exc.details)
    except PydanticValidationError as exc:
        logger.warning(
            "mcp tool=list_categories status=error error_code=INVALID_ARGUMENT duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _invalid_argument(exc)
    except McpConfigError as exc:
        logger.warning(
            "mcp tool=list_categories status=error error_code=DB_UNAVAILABLE duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("DB_UNAVAILABLE", str(exc))
    except OperationalError as exc:
        _database_error("list_categories", exc, started)
    except Exception:
        logger.exception(
            "mcp tool=list_categories status=error error_code=INTERNAL_ERROR duration_ms=%.1f",
            (time.perf_counter() - started) * 1000,
        )
        _fail("INTERNAL_ERROR", "服务内部错误，请查看 MCP 服务端日志")

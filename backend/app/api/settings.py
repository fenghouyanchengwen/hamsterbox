"""应用设置接口：目前提供库文件位置（SQLite 数据库文件）的只读查询。"""

from fastapi import APIRouter

from app.db.session import database_path


router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
def read_settings() -> dict:
    """返回当前库文件（library.db）的绝对路径。"""
    return {"library_path": str(database_path())}

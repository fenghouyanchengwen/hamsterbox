import re
from pathlib import Path
from app.adapters.enums import EntryType


class SteamAdapter:
    # 拦截 Steam 的清单文件后缀
    extensions = (".acf",)

    def detect_type(self, path: Path) -> EntryType:
        # 映射为 GAME 类型，前端会渲染游戏图标
        return EntryType.GAME

    def read_metadata(self, path: Path) -> dict[str, object]:
        meta: dict[str, object] = {"file_size": path.stat().st_size}

        try:
            # 读取 ACF 文件内容（本质上是类 VDF 格式的文本）
            content = path.read_text(encoding="utf-8", errors="ignore")

            # 用正则提取游戏名称和安装大小
            name_match = re.search(r'"name"\s+"([^"]+)"', content)
            size_match = re.search(r'"SizeOnDisk"\s+"(\d+)"', content)

            if name_match:
                meta["game_title"] = name_match.group(1)
            if size_match:
                # 将字节转换为 GB 方便展示
                meta["install_size_gb"] = round(int(size_match.group(1)) / (1024 ** 3), 2)

            meta["platform"] = "Steam"

        except Exception:
            meta["parse_status"] = "failed"

        return meta

    def supports_preview(self) -> bool:
        return False

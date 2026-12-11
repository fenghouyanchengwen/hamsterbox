from pathlib import Path
import os
from .registry import TypeRegistry
from .enums import EntryType
from .builtin.image import ImageAdapter
from .builtin.video import VideoAdapter
from .builtin.ebook import EbookAdapter
from .builtin.fallback import FallbackAdapter

from .plugin_loader import inspect_plugins
##

def build_builtin_registry(plugins_dir: Path | None = None) -> TypeRegistry:
    """
    构建并返回一个包含所有内置适配器的类型注册表。
    在应用启动时（如 FastAPI 的 lifespan）调用此函数。
    """
    registry = TypeRegistry()

    # 1. 注册三大核心真实适配器
    registry.register(ImageAdapter())
    registry.register(VideoAdapter())
    registry.register(EbookAdapter())

    # 2. 注册占位/兜底适配器
    # 游戏/可执行文件
    registry.register(FallbackAdapter(EntryType.GAME, extensions=(".exe", ".lnk")))

    # 3D 模型
    registry.register(FallbackAdapter(EntryType.MODEL, extensions=(".glb", ".gltf", ".obj")))

    # 其他文件
    registry.register(FallbackAdapter(EntryType.OTHER), is_default=True)

    '''beta二阶段，此代码段无法得到异常和冲突的具体情况，内置注册，插件加载和错误处理全在一个函数里，且插件加载是批量的
    ，不利于调试和实现后续功能，因此将其转为通过函数细化实现
    if plugins_dir is not None:
        # 1. 扫描插件目录，获取外部插件实例列表
        external_adapters = load_external_plugins(plugins_dir)

        for adapter in external_adapters:
            try:
                # 2. 尝试注册到注册表
                # registry.register 内部已经实现了重名和扩展名冲突检测
                registry.register(adapter)
            except ValueError as e:
                # 3. 核心防崩溃：如果插件注册冲突（如扩展名被内置适配器占用）
                # 绝不能抛出异常导致主程序启动失败，只打印警告并跳过该插件
                print(f"[Plugin Warning] 插件被拒绝加载: {e}")
            except Exception as e:
                print(f"[Plugin Error] 插件注册时发生未知错误: {e}")
    '''

    return registry


def plugin_dir() -> Path:
    #按优先级解析插件目录，返回一个绝对路径
    """插件目录：HAMSTERBOX_PLUGINS_DIR > 数据库同级 plugins > 仓库 data/plugins。"""

    #第一优先级：显式环境变量
    env_path = os.environ.get("HAMSTERBOX_PLUGINS_DIR")
    if env_path:
        return Path(env_path).expanduser().resolve()
    '''
    os.environ.get 返回 None 或字符串。
    if env_path 同时过滤了 None 和空字符串。
    Path(env_path)：把字符串转成 Path
    .expanduser()：展开 ~。.resolve()：转成绝对路径并解析符号链接和 ..。
    靠这两个函数保证返回的是规范化的绝对路径，后续 inspect_plugins 不会因为相对路径产生歧义
    '''

    #第二优先级：数据库同级 plugins
    db_path = os.environ.get("HAMSTERBOX_DB_PATH")
    if db_path:
        return (Path(db_path).expanduser().parent / "plugins").resolve()

    #第三优先级：仓库 data/plugins
    return (Path(__file__).resolve().parents[3] / "data" / "plugins").resolve()
    '''Path(__file__)：当前模块文件路径,.parents[3]：向上跳 4 层（parents[0] 是父目录adapters，
    parents[1] 是祖父目录app，依此类推）。
    最后"data" / "plugins"：拼到仓库的 data/plugins'''


def build_registry(plugins_dir: Path | None = None) -> TypeRegistry:
    """装配内置适配器 + 外部插件。

    ``plugins_dir`` 缺省时用 :func:`plugin_dir`；参数名与 Beta 1 保持一致，
    既有调用方（测试、dependencies.get_type_detector）不用改。
    """
    registry = build_builtin_registry()
    # 目标目录解析
    target_dir = plugin_dir() if plugins_dir is None else Path(plugins_dir)

    # 加载与校验在inspect_plugins里完成，注册决策在build_registry里完成
    for inspection in inspect_plugins(target_dir):
        #校验失败分支
        if not inspection.ok:
            print(f"[Plugin Skip] {inspection.folder.name} 校验失败: "
                  f"{[(problem.code, problem.detail) for problem in inspection.problems]}")
            continue

        #冲突预检分支
        #调用conflicts(adapter) 做只读预检，如果非空，说明插件的某个后缀已被内置适配器或其他已注册插件占用
        #设计意图：插件不能覆盖已有后缀。冲突时跳过整个插件，而不是部分注册。避免注册表处于半注册状态
        conflicts = registry.conflicts(inspection.adapter)
        if conflicts:
            detail = ", ".join(f".{extension} 已被 {owner} 占用" for extension, owner in conflicts)
            print(f"[Plugin Skip] {inspection.folder.name} 后缀冲突: {detail}")
            continue

        #注册分支
        try:
            registry.register(inspection.adapter)
            print(f"[Plugin] 成功加载插件: {inspection.folder.name}")
        except ValueError as exc:
            print(f"[Plugin Error] 注册失败: {exc}")

    return registry


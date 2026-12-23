# -*- coding: utf-8 -*-
"""A94：Screens.kt 拆分后的源码读取统一入口。

拆分前守卫读单个 ui/Screens.kt 做字符串断言。拆分后 UI 按功能域分为
Screens.kt / ScreensHome.kt / ScreensResults.kt / ScreensCloud.kt / ScreensGuide.kt，
断言目标散落在不同文件。本 helper 把全部 Screens*.kt 源码拼成一个字符串，
让原有断言继续成立——断言逻辑与措辞完全不变，只换读取来源。

用法：
    from _screens_src import SCREENS_SRC, screens_src
    assert "xxx" in screens_src()
"""
from pathlib import Path

UI_DIR = Path(__file__).resolve().parents[2] / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui"
# 固定顺序：主文件在前，其余按功能域；顺序不影响断言，只保证可复现
# 顺序：主文件(含 TaskEditScreen) 后紧跟 ScreensResults.kt(含 ResultsScreen)，
# 保证旧守卫 `s[index("fun TaskEditScreen("):index("fun ResultsScreen(")]` 切片仍精确。
SCREEN_FILES = ("Screens.kt", "ScreensResults.kt", "ScreensHome.kt", "ScreensCloud.kt", "ScreensGuide.kt",
                "ScreensCategory.kt")
# 注：HomeScreen 切片守卫需要 HomeScreen 在 TaskEditScreen 之后（当前顺序满足：
# Screens.kt 含 TaskEditScreen 在前，ScreensHome.kt 含 HomeScreen 在后）——
# 这类"顺序倒挂"的守卫改用独立 helper 从单文件读取。


def screens_src() -> str:
    """返回所有 Screens*.kt 的拼接源码（不存在的文件跳过，兼容拆分前）。"""
    parts = []
    for name in SCREEN_FILES:
        p = UI_DIR / name
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8"))
    return "\n".join(parts)


SCREENS_SRC = screens_src()

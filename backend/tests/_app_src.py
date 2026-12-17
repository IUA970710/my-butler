"""A141 拆分后 MainActivity 相关源码的统一读取口径。

A141 把云同步拆到 CloudSync.kt、主题色/通知详情弹层拆到 MainTheme.kt。
守卫若要检查"Activity 整体行为"，必须读三份拼接，不能只读 MainActivity.kt，
否则代码搬个文件就假红。三份文件都在同一包 com.example.butler。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def read(name: str) -> str:
    return (APP / name).read_text(encoding="utf-8")


def activity_all() -> str:
    """MainActivity + 拆出的 CloudSync/MainTheme，拼接为完整 Activity 行为源。"""
    return "\n".join(read(f) for f in ("MainActivity.kt", "CloudSync.kt", "MainTheme.kt"))


# 供守卫直接引用
MAIN = APP / "MainActivity.kt"
CLOUD_SYNC = APP / "CloudSync.kt"
MAIN_THEME = APP / "MainTheme.kt"

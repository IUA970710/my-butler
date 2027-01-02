"""A141 拆分后 MainActivity 相关源码的统一读取口径。

A141 把云同步拆到 CloudSync.kt、主题色/通知详情弹层拆到 MainTheme.kt。
守卫若要检查"Activity 整体行为"，必须读三份拼接，不能只读 MainActivity.kt，
否则代码搬个文件就假红。三份文件都在同一包 com.example.butler。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def read(name: str) -> str:
    src = (APP / name).read_text(encoding="utf-8")
    if name == "MainActivity.kt":
        # A379 解耦：AppRoot 编排已上提到 presentation，行为守卫口径必须含控制器。
        pres = sorted((APP / "presentation").rglob("*.kt"))
        src += "\n" + "\n".join(p.read_text(encoding="utf-8") for p in pres)
    return src


def activity_all() -> str:
    """MainActivity + 拆出的 CloudSync/MainTheme/presentation 控制器，拼接为完整 Activity 行为源。"""
    pres = sorted((APP / "presentation").rglob("*.kt"))
    return "\n".join(read(f) for f in ("MainActivity.kt", "CloudSync.kt", "MainTheme.kt")) + "\n" + "\n".join(p.read_text(encoding="utf-8") for p in pres)


def ui_all(name: str) -> str:
    """单个界面文件 + presentation 控制器：代码搬家不让行为守卫假红。"""
    pres = sorted((APP / "presentation").rglob("*.kt"))
    return read(name) + "\n" + "\n".join(p.read_text(encoding="utf-8") for p in pres)


def pres_all() -> str:
    """所有 presentation 控制器源码拼接（行为守卫统一补充口径）。"""
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((APP / "presentation").rglob("*.kt")))


# 供守卫直接引用
MAIN = APP / "MainActivity.kt"
CLOUD_SYNC = APP / "CloudSync.kt"
MAIN_THEME = APP / "MainTheme.kt"

# --- A379 解耦后 AppRootController 的行为片段（供跳转/路由守卫解析）---
def approuter_effect() -> str:
    """通知直达 effect 对应的控制器方法体。"""
    src = read("presentation/app/AppRootController.kt")
    return src[src.index("fun handleIncomingNotice()"):src.index("fun maybeShowPushGuide()")]

def approuter_card() -> str:
    """首页通知卡点击对应的控制器方法体。"""
    src = read("presentation/app/AppRootController.kt")
    return src[src.index("fun openNoticeCard("):src.index("// ---- 报告刷新 ----")]

def approuter_when() -> str:
    """MainActivity AppRoot 顶层 when 分支源码。"""
    src = read("MainActivity.kt")
    return src[src.index("Box(Modifier.fillMaxSize()) {"):src.index("c.lastDeleted?.let")]


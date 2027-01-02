# -*- coding: utf-8 -*-
"""A331 全量按钮路由行为守卫（对象×层级×路径×边界 + 故障注入）。

事故背景（2026-12-23 首页 4 大类重构后）：
  - categoryRoute 分支排在 showResults 之前，但三个跳 Results 的回调未清 categoryRoute
    → 从大类页点天气/ETF/机票/云端任务「点了没反应」；
  - showUpdate / showCloudEdit / showEdit 原本排在 categoryRoute 之后
    → 从大类页/子页点检查更新/新建/编辑「点了没反应」；
  - 子页「本地任务」「身体数据」复用顶层 onBack（清 categoryRoute）
    → 返回直接跳首页「乱跳转」。

本守卫不用源码文本断言，而是从源码解析出真实分支优先级与回调语义，
用纯函数状态机跑全量点击序列，并对三类旧实现做故障注入验证守卫会变红。
"""
import re
from pathlib import Path
import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
MAIN = (ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt").read_text(encoding="utf-8")
HUB = (ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt").read_text(encoding="utf-8")

BRANCH_TOKENS = {
    "showGold": "c.showGold ->",
    "showLocalConfig": "c.showLocalConfig ->",
    "showFinance": "c.showFinance ->",
    "showUpdate": "c.showUpdate && c.updateInfo != null ->",
    "showCloudEdit": "c.showCloudEdit ->",
    "showEdit": "c.showEdit ->",
    "categoryRoute": "c.categoryRoute != null ->",
    "showResults": "c.showResults ->",
}


# [GUARD-UPDATED 2027-01-02] A380 UI 大改：用户拍板取消首页（HomeScreen 退出路由，
# 顶层默认分支改为 HxHomeShell 6 Tab 横滑外壳）。守卫矩阵与覆盖层优先级不变，
# 仅同步锚点与默认屏名；旧锚点 HomeScreen 仍在源码中（快照测试引用）但不再路由。
def parse_branch_order(main: str) -> list:
    """从真实 when 块解析分支优先级（按出现顺序）。"""
    seg = main[main.index("Box(Modifier.fillMaxSize()) {"):main.index("else -> HxHomeShell(")]
    found = [(seg.index(tok), name) for name, tok in BRANCH_TOKENS.items() if tok in seg]
    assert len(found) == len(BRANCH_TOKENS), "顶层 when 分支缺失，无法判定优先级"
    return [name for _, name in sorted(found)]


def parse_category_callbacks(main: str) -> dict:
    """解析 categoryRoute 分支各回调是否清 categoryRoute。"""
    seg = main[main.index("c.categoryRoute != null -> CategoryRouteScreen("):main.index("c.showResults -> ResultsScreen(")]
    # A379：回调体已上提 AppRootController；先确认界面回调确实转发到对应方法，再解析真实状态变更。
    ctrl = _app_src_mod.read("presentation/app/AppRootController.kt")
    mapping = {
        "onOpenResults": ("c.openCategoryResults(", "fun openCategoryResults("),
        "onOpenPage": ("c.openCategoryResults(", "fun openCategoryResults("),
        "onOpenCloudTasks": ("c.openCategoryCloudTasks()", "fun openCategoryCloudTasks()"),
        "onOpenFinance": ("c.openFinance()", "fun openFinance()"),
        "onOpenGold": ("c.openGold()", "fun openGold()"),
        "onOpenLocalConfig": ("c.openLocalConfig()", "fun openLocalConfig()"),
        "onOpenUpdate": ("c.openUpdate()", "fun openUpdate()"),
        "onCheckUpdate": ("c.checkUpdateNow()", "fun checkUpdateNow()"),
        "onAddLocal": ("c.openAddLocal()", "fun openAddLocal()"),
        "onEditLocal": ("c.openEditLocal(", "fun openEditLocal("),
        "onOpenAutoBook": ("c.openAutoBookSettings()", "fun openAutoBookSettings()"),
        "onBack": ("c.categoryRoute = null", None),
    }
    out = {}
    for name, (call, sig) in mapping.items():
        m = re.search(rf"{name}\s*=\s*(?:\{{|\{{ p ->)(.*?)\}}\s*(?:,|\n)", seg, re.S)
        cb = m.group(1) if m else ""
        assert call in cb, f"大类页 {name} 未转发到 {call}"
        if sig is None:
            out[name] = cb
        else:
            start = ctrl.index(sig)
            end = ctrl.find("\n    fun ", start + 1)
            out[name] = ctrl[start:end if end > 0 else len(ctrl)]
    return out


def parse_sub_back_is_local(hub: str) -> bool:
    """子页返回是否只清局部 subRoute（而非顶层 onBack）。"""
    start = hub.index("fun CategoryRouteScreen(")
    end = hub.index("/** 原首页「事项提醒」")
    seg = hub[start:end]
    return ('val subBack = { subRoute = null }' in seg
            and 'LocalTasksScreen(localTasks, subBack' in seg
            and '"身体数据" -> HealthBodyScreen(onBack = subBack)' in seg
            and 'onOpenLocalTasks = { subRoute = "本地任务" }' in seg
            and 'onOpenBody = { subRoute = "身体数据" }' in seg)


def top_screen(state: dict, order: list) -> str:
    """纯函数：给定顶层互斥态与分支顺序，返回实际渲染的页面。"""
    for branch in order:
        if branch == "showUpdate":
            if state["showUpdate"] and state["updateInfo"]:
                return "UpdateScreen"
        elif state.get(branch):
            return branch
    return "HxHomeShell"


def apply_callback(state: dict, cb: str, order: list, update_info: bool = False) -> str:
    """纯函数：执行一次点击回调，返回点击后实际渲染的页面。"""
    if "categoryRoute = null" in cb:
        state["categoryRoute"] = None
    if "showResults = true" in cb:
        state["showResults"] = True
    if "showFinance = true" in cb:
        state["showFinance"] = True
    if "showGold = true" in cb:
        state["showGold"] = True
    if "showLocalConfig = true" in cb:
        state["showLocalConfig"] = True
    if "showEdit = true" in cb:
        state["showEdit"] = True
    if "showCloudEdit = true" in cb:
        state["showCloudEdit"] = True
    if "showUpdate = true" in cb or "checkUpdateNow()" in cb:
        state["showUpdate"] = True
        state["updateInfo"] = update_info
    if "categoryRoute = it" in cb or "categoryRoute = X" in cb:
        state["categoryRoute"] = "财务"
    return top_screen(state, order)


def fresh_state() -> dict:
    return dict(showGold=False, showLocalConfig=False, showFinance=False,
                showUpdate=False, showCloudEdit=False, showEdit=False,
                showResults=False, categoryRoute=None, updateInfo=False)


# ---------- 行为覆盖矩阵 ----------

def test_category_to_results_all_four_entries_respond():
    order = parse_branch_order(MAIN)
    cbs = parse_category_callbacks(MAIN)
    for name, expect in [("onOpenResults", "showResults"),
                         ("onOpenPage", "showResults"),
                         ("onOpenCloudTasks", "showResults")]:
        s = fresh_state(); s["categoryRoute"] = "情报"
        assert apply_callback(s, cbs[name], order) == expect, \
            f"A331 大类页 {name} 点了没反应（categoryRoute 未清）"


def test_category_overlays_and_update_priority():
    order = parse_branch_order(MAIN)
    cbs = parse_category_callbacks(MAIN)
    for name, expect in [("onCheckUpdate", "UpdateScreen"), ("onOpenUpdate", "UpdateScreen"),
                         ("onAddLocal", "showEdit"), ("onEditLocal", "showEdit")]:
        s = fresh_state(); s["categoryRoute"] = "设置"
        assert apply_callback(s, cbs[name], order, update_info=True) == expect, \
            f"A331 大类页 {name} 被 CategoryRouteScreen 截住"
    # 覆盖层关闭后自然回到原分类页（categoryRoute 保留）
    s["showEdit"] = False; s["showUpdate"] = False; s["updateInfo"] = False
    assert top_screen(s, order) == "categoryRoute"


def test_subpage_back_returns_to_parent_category():
    order = parse_branch_order(MAIN)
    assert parse_sub_back_is_local(HUB), \
        "A331 子页返回必须清局部 subRoute，不得复用顶层 onBack 直接回首页"
    s = fresh_state(); s["categoryRoute"] = "健康"
    assert top_screen(s, order) == "categoryRoute"
    s["categoryRoute"] = None
    assert top_screen(s, order) == "HxHomeShell"


def test_home_entries_unchanged():
    order = parse_branch_order(MAIN)
    for key, expect in [("showFinance", "showFinance"), ("showGold", "showGold"),
                        ("showLocalConfig", "showLocalConfig"), ("showEdit", "showEdit"),
                        ("showCloudEdit", "showCloudEdit"), ("showResults", "showResults")]:
        s = fresh_state(); s[key] = True
        assert top_screen(s, order) == expect, f"首页入口 {key} 回归"
    s = fresh_state()
    assert top_screen(s, order) == "HxHomeShell"


# ---------- 故障注入：旧实现必须让守卫变红 ----------

def test_fault_injection_old_routing_turns_red():
    order = parse_branch_order(MAIN)
    cbs = parse_category_callbacks(MAIN)

    # 故障 1：去掉 onOpenResults 的 categoryRoute = null（A331 修前状态）
    assert "categoryRoute = null; " in cbs["onOpenResults"], "回调未清 categoryRoute，故障注入前提不成立"
    bad = cbs["onOpenResults"].replace("categoryRoute = null; ", "")
    s = fresh_state(); s["categoryRoute"] = "情报"
    assert apply_callback(s, bad, order) == "categoryRoute", "故障注入：旧回调必须停在分类页"

    # 故障 2：把 showEdit / showUpdate 排回 categoryRoute 之后（A331 修前顺序）
    old_order = ["showGold", "showLocalConfig", "showFinance", "categoryRoute",
                 "showUpdate", "showCloudEdit", "showEdit", "showResults"]
    s = fresh_state(); s["categoryRoute"] = "设置"
    assert apply_callback(s, cbs["onAddLocal"], old_order) == "categoryRoute", \
        "故障注入：旧优先级必须吞掉新建本地任务"
    s2 = fresh_state(); s2["categoryRoute"] = "设置"
    assert apply_callback(s2, cbs["onOpenUpdate"], old_order, update_info=True) == "categoryRoute", \
        "故障注入：旧优先级必须吞掉发现新版本"

    # 故障 3：子页 onBack 复用顶层 onBack（A331 修前状态）
    bad_hub = HUB.replace("LocalTasksScreen(localTasks, subBack", "LocalTasksScreen(localTasks, onBack")
    assert not parse_sub_back_is_local(bad_hub), "故障注入：旧子页返回必须被检出"

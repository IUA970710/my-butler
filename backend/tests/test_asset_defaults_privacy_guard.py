"""A313（2026-12-21）：新安装财务页必须为空账本，APK 不得内置真实/样例财务数据。

背景：用户在虚拟机新装 APK 后看到与真机接近的资产数字。根因是 AssetStore.DEFAULTS
把 12/5 截图写死成预填默认；新装无 SharedPreferences 记录时 load() 直接返回它。
本守卫锁死：默认值空、默认截止日空、源码无硬编码账目字面量、已有本机数据不被升级清除。
注意：守卫本身不含任何真实金额/姓名（公开仓库 PII 门禁要求）。
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "data" / "AssetStore.kt"
MAIN = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"

# 结构性可疑模式：硬编码账目项 / 大额金额字面量 / 旧预填注释。不写真实值本身。
ITEM_LITERAL = re.compile(r'Item\("[^"]*"\s*,\s*-?\d')
BIG_MONEY = re.compile(r'(?<![\d.])\d{5,}(?:\.\d{1,2})?(?![\d.])')
OLD_MARKER = re.compile(r"预填默认|12/5|样例截图|手动更新")


def _enforce(src: str) -> None:
    """纯函数：喂源码文本即可判定，便于故障注入。"""
    assert re.search(r"val DEFAULTS\s*:\s*List<Item>\s*=\s*emptyList\(\)", src), \
        "DEFAULTS 必须显式为空列表（禁止再内置样例数据）"
    assert 'const val DEFAULT_AS_OF = ""' in src, "默认截止日必须为空"
    assert not ITEM_LITERAL.search(src), "源码残留硬编码账目项 Item(\"名称\", 数字, ...)"
    assert not BIG_MONEY.search(src), "源码残留大额金额字面量"
    assert not OLD_MARKER.search(src), "源码残留旧预填截图标记"
    assert 'getString(KEY_ITEMS, null)' in src, "必须优先读已保存明细"
    assert "if (raw.isNullOrBlank()) DEFAULTS" in src, "仅无记录/空白记录才回退空默认"


def test_fresh_install_defaults_are_empty():
    _enforce(STORE.read_text(encoding="utf-8"))


def test_no_hardcoded_account_literals_anywhere_in_apk_source():
    """举一反三：不只 AssetStore，app/src/main 全量 .kt 都不得藏账目字面量。"""
    for path in MAIN.rglob("*.kt"):
        text = path.read_text(encoding="utf-8")
        assert not ITEM_LITERAL.search(text), f"{path.name} 残留硬编码账目项"
        # 大额金额只禁数据层；其他层的业务常量可能有 5 位以上数字，避免误伤。
        if path == STORE:
            assert not BIG_MONEY.search(text), f"{path.name} 残留金额字面量"


def test_existing_local_data_survives_app_update():
    """更新只换 APK，不动 SharedPreferences；老用户已保存数据照常读回。"""
    src = STORE.read_text(encoding="utf-8")
    assert 'getSharedPreferences(PREF, Context.MODE_PRIVATE)' in src
    for path in MAIN.rglob("*.kt"):
        assert "AssetStore.reset(" not in path.read_text(encoding="utf-8"), \
            f"{path.name} 存在自动清除资产数据的调用"


def test_fault_injection_old_defaults_must_fail():
    """故障注入：把带金额的预填快照塞回去，守卫必须红。"""
    good = STORE.read_text(encoding="utf-8")
    _enforce(good)
    bad = good.replace(
        "val DEFAULTS: List<Item> = emptyList()",
        'val DEFAULTS: List<Item> = listOf(Item("样例账户", 123456.78, "投资账户"))',
    )
    with pytest.raises(AssertionError):
        _enforce(bad)

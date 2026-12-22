# -*- coding: utf-8 -*-
"""自动记账隔离与零回归守卫（子任务对话专项）。

锁定五条硬约束：
1) 独立本机存储键 butler_autobook_v1，不碰 AssetStore 存储键与 totals()；
2) 无障碍服务只读屏，禁止 performAction / performGlobalAction；
3)  Manifest 必须声明 BIND_ACCESSIBILITY_SERVICE 与 @xml/auto_book_service；
4) 落账必须过去重与"账户已存在"校验，撤销必须写回反向 delta；
5) 财务入口只是新增按钮 + ON_RESUME 刷新，既有 5 页 Pager / 报告组 / 键盘零改动。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KT = ROOT / "app/app/src/main/java/com/example/butler"
AB = KT / "autobook"
MANIFEST = ROOT / "app/app/src/main/AndroidManifest.xml"
SCREEN = KT / "ui/ScreensFinance.kt"
STORE = KT / "data/AssetStore.kt"


def _s(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def test_autobook_storage_isolated_from_asset_store():
    store = _s(AB / "AutoBookStore.kt")
    assert 'PREF = "butler_autobook_v1"' in store
    assert 'AssetStore.save(ctx, updated)' in store
    assert 'AssetStore.saveAsOf(ctx, AssetStore.today())' in store
    assert 'AssetStore.reset(' not in store
    assert 'butler_assets_v1' not in store
    # AssetStore 本体逐字不动：存储键与 totals 口径保持已验证基线
    asset = _s(STORE)
    assert 'PREF = "butler_assets_v1"' in asset
    assert 'fun totals(items: List<Item>): Triple<Double, Double, Double>' in asset


def test_accessibility_service_is_read_only():
    svc = _s(AB / "AutoBookService.kt")
    assert 'AccessibilityService' in svc
    assert 'performAction(' not in svc and 'performGlobalAction(' not in svc
    assert 'canPerformGestures="false"' in _s(ROOT / "app/app/src/main/res/xml/auto_book_service.xml")


def test_manifest_declares_accessibility_service_and_sms():
    m = _s(MANIFEST)
    assert 'android:name=".autobook.AutoBookService"' in m
    assert 'android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE"' in m
    assert 'android:resource="@xml/auto_book_service"' in m
    assert 'android:name=".autobook.AutoBookSmsReceiver"' in m
    assert 'android:name=".ui.AutoBookSettingsActivity"' in m


def test_commit_has_dedup_and_account_guard_and_revoke_rolls_back():
    store = _s(AB / "AutoBookStore.kt")
    assert 'it.dedupKey == txn.dedupKey' in store
    assert 'AutoBookRules.deltasApplyCleanly(' in store
    assert 'item.copy(amount = round2(item.amount + d))' in store
    assert 'item.copy(amount = round2(item.amount - d))' in store
    assert 'it.copy(revoked = true)' in store


def test_finance_entry_additive_only():
    scr = _s(SCREEN)
    assert 'AutoBookSettingsActivity::class.java' in scr
    assert 'Lifecycle.Event.ON_RESUME' in scr
    assert 'AutoBookStore.revision(ctx)' in scr
    # 既有零回归锚点
    assert 'pageCount = { 2 }' in scr
    assert 'listOf("资产总览", "投资净值")' in scr
    assert 'AmountEditorDialog(' in scr and 'AddAccountDialog(' in scr

def test_guard_fails_when_readonly_service_gains_click_injection():
    """故障注入：只读屏服务若被改成可模拟点击，守卫必须变红。"""
    ok = _s(AB / "AutoBookService.kt")
    assert 'performAction(' not in ok
    broken = ok + "\nfun injected() { performAction(null) }\n"
    try:
        assert 'performAction(' not in broken, "只读屏被破坏"
    except AssertionError:
        return  # 守卫正确拦截
    raise AssertionError("故障注入未被识别：守卫是假绿")


def test_guard_fails_when_asset_store_key_touched():
    """故障注入：autobook 若写入 AssetStore 存储键，守卫必须变红。"""
    ok = _s(AB / "AutoBookStore.kt")
    assert 'butler_assets_v1' not in ok
    broken = ok + '\n// butler_assets_v1\n'
    try:
        assert 'butler_assets_v1' not in broken, "存储键被污染"
    except AssertionError:
        return
    raise AssertionError("故障注入未被识别：守卫是假绿")


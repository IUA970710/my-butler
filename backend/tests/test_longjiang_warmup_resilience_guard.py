# -*- coding: utf-8 -*-
"""龙江预热阶段韧性守卫（2026-12-10 用户截图「渠道降级提醒」事故）。

事故：01:02 云端龙江状态 = ``异常 TimeoutError：Locator.click: Timeout
8000ms exceeded ... waiting for locator("input[placeholder=出发城市")``，整源
0 条、降级横幅亮。根因：_warm_headers 的 click 在 HTTP 请求之前，A99 的重建
只包住 HTTP 循环，预热异常直接冒泡到 fetch 最外层 except 吞掉，没有重试。
本机同代码 21s 抓到 58 天 → 瞬时预热抖动。

修法：新增 _warm_with_retry，预热异常也重建 ctx 重试（共用 MAX_CTX_REBUILD），
耗尽才返回空 headers 让横幅亮（A73 铁律不破）。本守卫锁四条回归。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LJ = ROOT / "backend/scripts/rebuild/flight/sources/longjiang.py"


def _import_lj():
    sys.path.insert(0, str(LJ.parent))
    import longjiang
    return longjiang


def test_warmup_retry_helper_exists_and_is_used():
    src = LJ.read_text(encoding="utf-8")
    assert "def _warm_with_retry" in src, "缺预热重试函数"
    assert "_warm_with_retry(" in src.replace("def _warm_with_retry", ""), \
        "预热重试函数未被 fetch 调用（只定义不接线）"
    assert "MAX_CTX_REBUILD" in src, "预热重试未用统一上限"


def test_warmup_retry_rebuilds_on_click_timeout():
    """故障注入：预热 click 超时 → 必须重建 ctx 重试，不是直接放弃。"""
    lj = _import_lj()
    calls = {'open': 0, 'warm': 0}

    class FakeCtx:
        pass

    class FakeBrowser:
        def close(self):
            pass

        def new_context(self, **kwargs):
            return object()   # A299：重建复用 browser 只换 context

    def fake_warm(ctx, frm, to, probe):
        calls['warm'] += 1
        if calls['warm'] == 1:
            raise Exception('Locator.click: Timeout 8000ms exceeded.')
        return {'X-Fake': 'header'}

    orig_open, orig_warm = lj._open_ctx, lj._warm_headers
    try:
        lj._open_ctx = lambda p: (FakeBrowser(), object())
        lj._warm_headers = fake_warm
        notes = []
        b, ctx, hdrs, rb = lj._warm_with_retry(
            None, FakeBrowser(), FakeCtx(), 'SZX', 'HRB', '2026-12-10', notes)
        assert hdrs == {'X-Fake': 'header'}, "重试后未拿到请求头"
        assert rb == 1, "重建次数应记为 1"
        assert any('重建' in n for n in notes), notes
        assert not any('Timeout 8000' in n for n in notes), \
            "恢复成功却留超时字样 → 降级横幅误亮"
    finally:
        lj._open_ctx, lj._warm_headers = orig_open, orig_warm


class FakeBrowser:
    def close(self):
        pass

    def new_context(self, **kwargs):
        return object()   # A299：重建复用 browser 只换 context


class FakeCtx:
    pass


def test_warmup_exhausted_leaves_timeout_for_banner():
    """重建上限用尽必须留 Timeout 字样让降级横幅亮（A73 铁律）。"""
    lj = _import_lj()

    def always_fail(ctx, frm, to, probe):
        raise Exception('Locator.click: Timeout 8000ms exceeded.')

    orig_open, orig_warm = lj._open_ctx, lj._warm_headers
    try:
        lj._open_ctx = lambda p: (FakeBrowser(), FakeCtx())
        lj._warm_headers = always_fail
        notes = []
        b, ctx, hdrs, rb = lj._warm_with_retry(
            None, FakeBrowser(), FakeCtx(), 'SZX', 'HRB', '2026-12-10', notes)
        assert hdrs == {}, "耗尽后不应有请求头"
        assert rb == 2, "重建次数应到上限 2"
        assert any('Timeout' in n for n in notes), \
            "耗尽后未留 Timeout 字样 → 降级横幅不亮，违反 A73"
    finally:
        lj._open_ctx, lj._warm_headers = orig_open, orig_warm


def test_fetch_does_not_swallow_warmup_silently():
    """fetch 里预热失败路径必须有 note，不能整源静默 0 条。"""
    src = LJ.read_text(encoding="utf-8")
    assert "未捕获到官网请求头" in src or "预热" in src, \
        "预热失败没有任何 note → 静默降级"
    assert "；'.join(notes)" in src, "预热失败的 notes 未汇总返回"

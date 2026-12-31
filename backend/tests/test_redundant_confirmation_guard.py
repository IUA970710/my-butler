# -*- coding: utf-8 -*-
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def _s(p): return p.read_text(encoding="utf-8")

def test_no_redundant_confirmation_keeps_hard_redlines_and_partial_boundaries_honest():
    doc=_s(ROOT/"docs/A378-降噪与单无障碍合并.md")
    for token in ("停止每次设备动作前后查询/汇报方向值", "自动化永不写方向设置", "不再反复请示", "任何既有强制条款豁免只能由用户本人决定", "只需一个无障碍开关", "不依附财务txn", "7类常见模板", "任意复合菜/品牌份量识别与真机网络验收仍未解决", "仍无自动同步/专用速度字段/完整曲线", "不能把源码/测试通过写成真机验收"):
        assert token in doc, f"降噪/单服务/P0P1边界落盘缺：{token}"
    svc=_s(ROOT/"app/app/src/main/java/com/example/butler/autobook/AutoBookService.kt")
    assert "MiHealthReadBridge.handle(this, event)) return" in svc
    mf=_s(ROOT/"app/app/src/main/AndroidManifest.xml")
    assert "MiHealthReadService" not in mf and ".AutoBookService" in mf

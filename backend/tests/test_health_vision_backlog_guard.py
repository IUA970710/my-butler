# -*- coding: utf-8 -*-
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def test_user_health_vision_backlog_is_durable_and_prioritized():
    s=(ROOT/"docs/A378-健康愿景未完成与偏差待办.md").read_text(encoding="utf-8")
    for token in ("自有食物快速记录","同款精校自动复用","外卖整单自动估算","补剂多成分","宏量营养素提醒","重量组数计算有偏差","手环数据进恢复/消耗","BMR/TDEE","线上仍v274"):
        assert token in s, token
    assert "不得把未完成项说成已上线" in s

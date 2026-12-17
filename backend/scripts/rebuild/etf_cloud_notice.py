# -*- coding: utf-8 -*-
"""A58：云端 ETF 定时任务只做状态核验 + 写通知，不重算数据。

背景（2026-11-30 实跑取证）：
  境外 GitHub Actions runner 抓境内交易所/基金接口时，fetch_all 的多次
  30s urlopen 超时会累加成 150s+90s+90s 有界降级，两次 attempt 共 683s，
  最终 exit=1、写 error 通知——用户关机时收到的是"执行失败"而非正常结果。
  本机（境内网络）同一脚本 19.7s 成功，说明云端环境根本不适合重算 ETF。

职责分工（A58 关机也要弹 + A46 报告单一源）：
  - 数据：本机有网时由 automation 抓新数据并推报告到云端（publish_app.py）
  - 通知：本脚本在云端只读报告数据日期、输出成功标记，由 executor 写 info 通知，
    电脑关机也能弹；APP 报告页的时间戳告知用户数据实际日期，不谎报"已抓新数据"
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORT = ROOT / "backend" / "data" / "reports" / "etf.html"

# A121（2026-12-05）：只认报告里的「行情/份额截至 YYYY-MM-DD」字段。
# 旧写法 re.search(r"20\d{2}-\d{2}-\d{2}", text[:30000]) 抓到页头注释
# 「2026-11-28 用户复现」，把已知的数据日期 12-03 谎报成 11-28。
DATA_DATE_PATTERNS = (
    r"行情/份额截至\s*(\d{4}-\d{2}-\d{2})",
    r"净申赎截至\s*(\d{4}-\d{2}-\d{2})",
)


def extract_data_date(text: str) -> str:
    """返回报告标注的真实数据日期；解析不到返回 unknown，不猜不兜底。"""
    for pattern in DATA_DATE_PATTERNS:
        m = re.search(pattern, text)
        if m:
            return m.group(1)
    return "unknown"


def main() -> int:
    if not REPORT.exists():
        print("ETF_CLOUD_NOTICE data_date=missing")
        print("NOTICE_TITLE=ETF看板核验·数据日期缺失")
        print("NOTICE_BODY=云端状态核验完成，但报告文件缺失；请在 ETF 报告页确认数据日期。")
        print("=== 每日更新完成（无报告，保留云端现状）")
        return 0
    text = REPORT.read_text(encoding="utf-8", errors="replace")
    data_date = extract_data_date(text)
    print(f"ETF_CLOUD_NOTICE data_date={data_date}")
    # A121：通知标题不再谎报「已更新」；标题/正文由 executor 的 opt-in 标记透传，
    # 让用户一眼看到真实数据日期，避免把「状态核验」误解成「抓到新行情」。
    print(f"NOTICE_TITLE=ETF看板核验·数据截至 {data_date}")
    print(
        f"NOTICE_BODY=云端状态核验完成（非数据重算），数据截至 {data_date}；"
        "新行情由当日 08:25 重建槽抓取，完整数据请到 ETF 报告页查看。"
    )
    print("=== 每日更新完成（云端状态核验，数据在报告页查看）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从本机脱敏对照清单自动生成 PII 黑名单（A263 P1-2）。

背景：黑名单手工维护，新增真值容易忘记登记 → 泄露。根治：真值只维护一份
（_review/脱敏对照清单.md），黑名单由它自动生成，杜绝两处漂移。

用法：
    python tools/pii_register.py --dry-run   # 只预览将登记的真值，不写文件
    python tools/pii_register.py             # 重新生成 _review/pii_blocklist.txt

约定：
  - 对照清单是唯一真源（本机 _review/，gitignored，绝不入库）；
  - 从每个 Markdown 表格提取"脱敏前"值：普通两列取第 2 列；
    合并写法 `A→B` 取箭头前的 A（真值）；
  - 只提取长度≥2 的 token（数字含小数、经纬度、字符串），跳过表头/说明文字；
  - 生成的黑名单供 pii_scan.py / pii_enforce.py 读取。
本文件不含任何真值，可安全入库。
"""
import argparse
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, "_review")
SOURCE = os.path.join(REVIEW, "脱敏对照清单.md")
OUT = os.path.join(REVIEW, "pii_blocklist.txt")

HEADER = [
    "# 脱敏前的真实敏感值黑名单（A263 自动生成，勿手改）",
    "# 本文件只在本地 _review/ 下，已被 .gitignore 排除，永不入库/推云。",
    "# 由 tools/pii_register.py 从 脱敏对照清单.md 生成：改真值请改对照清单后重跑生成器。",
    "# 扫描器命中其中任一项即拒绝推送。每行一个值，# 开头为注释。",
    "",
]

# 表头/说明性词汇，不作为真值登记
SKIP_WORDS = {
    "项目", "字段", "年份", "脱敏前", "脱敏前（真实）", "真实", "脱敏后", "说明",
    "收入前→后", "纳税前→后", "退税前→后", "---", "无", "合计", "示例",
    "原值",  # 脱敏对照表里的说明词（意为"保留原数字"），不是真值，误登记会拦正常文档
}


def _extract_real_cells(text):
    """从对照清单提取所有"脱敏前"真值 token。"""
    values = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        # 跳过表头分隔行
        if all(set(c) <= set("-: ") for c in cells):
            continue
        first = cells[0]
        if first in SKIP_WORDS or first.startswith("字段") or first.startswith("项目"):
            continue
        # 第 2 列通常是真值；若它是表头词则跳过
        real = cells[1]
        if real in SKIP_WORDS or real.startswith("脱敏"):
            continue
        # 合并写法 `A→B`：取箭头前真值；可能一对多
        for part in re.split(r"[→;；]", real):
            part = part.strip()
            if not part or part in SKIP_WORDS:
                continue
            # 提取数值/坐标/字符串 token（去掉括号说明）
            token = re.split(r"[（(]", part)[0].strip()
            if len(token) >= 2 and token not in SKIP_WORDS:
                values.append(token)
    return values


def generate():
    if not os.path.isfile(SOURCE):
        raise SystemExit("找不到真值对照清单：" + SOURCE)
    text = open(SOURCE, encoding="utf-8").read()
    values = _extract_real_cells(text)
    # 只增不减：合并现有黑名单，防止对照清单缺项导致防护退化（A247 不回归铁律）。
    # 对照清单未必覆盖所有历史真值（姓名/地名/密钥可能只在旧黑名单里）。
    if os.path.isfile(OUT):
        for raw in open(OUT, encoding="utf-8"):
            s = raw.strip()
            if s and not s.startswith("#"):
                values.append(s)
    # 去重保序
    seen, uniq = set(), []
    for v in values:
        if v not in seen:
            seen.add(v)
            uniq.append(v)
    return uniq


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    values = generate()
    print("从对照清单提取 %d 个唯一真值 token" % len(values))
    if a.dry_run:
        for v in values[:30]:
            print("  " + ("<数字 len=%d>" % len(v) if re.fullmatch(r"[0-9.,\-]+", v) else "<文本 len=%d>" % len(v)))
        if len(values) > 30:
            print("  ... 共 %d 项" % len(values))
        return 0
    os.makedirs(REVIEW, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(HEADER) + "\n")
        f.write("\n".join(values) + "\n")
    print("已生成 " + OUT + "（%d 项真值）" % len(values))
    print("请核对：python tools/pii_scan.py --file <任一公开文件>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

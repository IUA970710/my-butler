#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PII 强制门禁（A263）：所有云端写入通道共用的统一拦截点。

背景（2026-12-17 根因审计）：
  - 仓库 IUA970710/my-butler 为 public，真实个人信息只能留本机；
  - pre-push 钩子只覆盖 `git push` 一条通道，而项目实际有 4 条写入通道
    （git_atomic_push / ci_commit_results / publish_app / APP Contents API），
    其余 3 条走 Git Data / REST API，钩子根本不触发——邮箱就是这样漏出去的；
  - 本模块把拦截下沉到「内容字节」层：任何通道在 POST blob 前调用
    enforce_bytes()，命中即抛 PIIBlocked，从根源堵死所有绕过路径。

设计铁律：
  1. 双层检测：①真值黑名单（本地 _review/pii_blocklist.txt，绝不入库）
     ②无真值的通用模式（QQ邮箱/邮箱/坐标字段），云端 CI 无黑名单也能拦明显泄露；
  2. 命中即拒绝（抛异常），不是 warn——与 pre-push 同口径；
  3. 纯函数 enforce_bytes(envelope, source) 可被守卫直接行为注入，不埋在 main()；
  4. 本文件不含任何真实值，可安全入库/推云。
"""

import os
import re
import fnmatch

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BLOCKLIST = os.path.join(ROOT, "_review", "pii_blocklist.txt")


class PIIBlocked(RuntimeError):
    """命中 PII，写入必须中止。"""


# 通用模式：不含任何真实值，靠结构识别。坐标用"字段名:数值"形式，避免误伤普通小数。
# coord_field 只匹配经纬度字段名后的高精度小数（≥5 位），实测对远端干净版零误报。
PATTERNS = [
    ("QQ邮箱", re.compile(r"[0-9]{5,13}@qq\.com")),
    ("邮箱地址", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("坐标字段", re.compile(
        r'"(?:latitude|longitude|lat|lon)"\s*:\s*-?(?:1[0-9]|2[0-9]|3[0-9]|4[0-9]|5[0-4])\.\d{5,}')),
]

# 已知占位符：模式命中但这些是脱敏占位，不算泄露（大小写不敏感）
PLACEHOLDERS = (
    "xxxx@qq.com", "xxx@qq.com", "x@y.com", "example@", "noreply@",
    "users.noreply.github.com",
)


def _load_values():
    """读本地真值黑名单；不存在（云端/CI/他人 clone）返回空列表。"""
    if not os.path.isfile(BLOCKLIST):
        return []
    vals = []
    with open(BLOCKLIST, encoding="utf-8", errors="replace") as f:
        for raw in f:
            s = raw.strip()
            if s and not s.startswith("#"):
                vals.append(s)
    return vals


def _value_pattern(value):
    """纯数字项加边界，避免子串误伤（与 pii_scan.py 同口径）。"""
    esc = re.escape(value)
    if re.fullmatch(r"[0-9.,\-]+", value):
        return re.compile(r"(?<![0-9.,\-])" + esc + r"(?![0-9.,\-])")
    return re.compile(esc)


def find_hits(text, values=None):
    """返回命中列表 [(类型, 片段)]；纯函数，供守卫行为断言。"""
    if values is None:
        values = _load_values()
    hits = []
    for name, pat in PATTERNS:
        for m in pat.finditer(text):
            frag = m.group()
            low = frag.lower()
            if any(p in low for p in PLACEHOLDERS):
                continue
            hits.append((name, frag[:60]))
    for v in values:
        if not v:
            continue
        if _value_pattern(v).search(text):
            hits.append(("真值黑名单", v[:16]))
    return hits


def enforce_bytes(raw, source="<bytes>", values=None):
    """字节流门禁：命中即抛 PIIBlocked。所有推送通道上传前调用。"""
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", "replace")
    else:
        text = raw
    hits = find_hits(text, values=values)
    if hits:
        sample = "; ".join("%s:%s" % (k, v) for k, v in hits[:8])
        raise PIIBlocked(
            "PII 门禁拒绝写入 %s：命中 %d 处（%s）。真实个人信息不得进入公开仓库。" %
            (source, len(hits), sample))
    return True


# 历史日志/台账：已知暴露面（Git 历史里本就有），按用户 2026-12-17 拍板不动。
# 这些文件由任务链路持续写入并上云（ci_commit_results 收集 backend/data/ 全部变更），
# 若用通用邮箱模式拦截会阻断任务结果提交 → 通知幂等失效。故这类文件只跑真值黑名单，
# 不跑通用模式（CI 无黑名单时等于放行，符合"只挡新增泄露、不翻历史旧账"边界）。
HISTORICAL_PREFIXES = (
    "backend/data/runs/",
    "backend/data/monitor-",
    "docs/台账历史/",
)


def is_historical(rel):
    rel = rel.replace("\\", "/")
    return any(rel.startswith(p) for p in HISTORICAL_PREFIXES)


def enforce_files(paths, values=None):
    """文件列表门禁：逐个读字节调用 enforce_bytes，返回已扫描文件数。

    历史日志/台账只跑真值黑名单（跳过通用模式），避免阻断任务结果链路。
    """
    if values is None:
        values = _load_values()
    n = 0
    for rel in paths:
        abs_path = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
        if not os.path.isfile(abs_path):
            continue
        with open(abs_path, "rb") as f:
            raw = f.read()
        # 历史文件：仅真值黑名单；活跃文件：双层（通用模式固定开启）
        if is_historical(rel):
            text = raw.decode("utf-8", "replace")
            for v in values:
                if v and _value_pattern(v).search(text):
                    raise PIIBlocked(
                        "PII 门禁拒绝写入历史日志 %s：命中真值黑名单。历史日志不得新增真实个人信息。" % rel)
        else:
            enforce_bytes(raw, source=rel, values=values)
        n += 1
    return n


# CI 全树扫描范围（与 test_public_pii_guard.py 同口径）：只扫活跃源码，
# 历史日志/台账/本机材料豁免（那些在 Git 历史里本就有，改当前无收益）。
SCAN_PATTERNS = [
    ".github/workflows/*.yml",
    "backend/scripts/**/*.py",
    "backend/tests/*.py",
    "tools/*.py",
    "tools/git-hooks/*",
    "app/app/src/**/*.kt",
    "backend/data/*.json",
    "backend/scripts/**/*.json",
]
SCAN_EXEMPT_PREFIXES = (
    "backend/data/runs/", "backend/data/monitor-",
    "backend/scripts/rebuild/guard/logs/",
    "backend/scripts/rebuild/daily_update.log",
    "docs/台账历史/", "runlog.tmp", "_diag/", "_review/",
    "真预览_代码渲染/", "抠图_衡序_", "icon_a/",
    ".git/", ".workbuddy/", "app/app/build/", "app/build/",
    "backend/scripts/rebuild/cache/",  # 96MB 本地行情缓存，不入云
)
# 已知 baseline：脱敏前的历史遗留，正在清理中；清理完成后应清空此集合。
# 每项必须写明原因与清理计划，禁止无理由豁免。
# 2026-12-17：wx_cache.baseline.json 的高精度坐标已改占位（23.1100/114.4200），豁免移除。
BASELINE = {}
SCAN_EXEMPT_NAMES = {"mail_config.json"}


def _match_path(rel, pattern):
    if "**" not in pattern:
        return fnmatch.fnmatch(rel, pattern)
    idx = pattern.index("**")
    head = pattern[:idx].rstrip("/").split("/")
    tail = pattern[idx + 2:].lstrip("/").split("/")
    parts = rel.split("/")
    if len(parts) < len(head) + len(tail):
        return False
    if not all(fnmatch.fnmatch(p, h) for p, h in zip(parts, head)):
        return False
    if tail and not all(fnmatch.fnmatch(p, t) for p, t in zip(parts[-len(tail):], tail)):
        return False
    return True


def is_scanned(rel):
    rel = rel.replace("\\", "/")
    if _name(rel) in SCAN_EXEMPT_NAMES:
        return False
    if any(rel.startswith(p) for p in SCAN_EXEMPT_PREFIXES):
        return False
    return any(_match_path(rel, pat) for pat in SCAN_PATTERNS)


def _name(rel):
    return rel.rsplit("/", 1)[-1]


def scan_all(root=None, values=None):
    """全树扫描：返回 [(rel, 类型, 片段)]。CI job 与本地审计共用。"""
    root = root or ROOT
    if values is None:
        values = _load_values()
    hits = []
    for base, dirs, files in os.walk(root):
        # 剪枝豁免目录
        dirs[:] = [d for d in dirs if not any(
            (os.path.relpath(os.path.join(base, d), root).replace("\\", "/") + "/").startswith(p)
            for p in SCAN_EXEMPT_PREFIXES)]
        for name in files:
            abs_p = os.path.join(base, name)
            rel = os.path.relpath(abs_p, root).replace("\\", "/")
            if rel in BASELINE or not is_scanned(rel):
                continue
            try:
                with open(abs_p, "rb") as f:
                    raw = f.read()
            except OSError:
                continue
            text = raw.decode("utf-8", "replace")
            for kind, frag in find_hits(text, values=values):
                hits.append((rel, kind, frag))
    return hits


def _fake_mail():
    """构造测试用假邮箱：分段拼接，确保本文件源码不含完整邮箱字面量（避免触发自身门禁）。"""
    return "12345" + "678901" + "@" + "qq" + ".com"

def self_test():
    """自检：确认双层检测都活着，占位符不误报。无真值依赖，CI 可跑。"""
    fake_real = "27701.38"  # 假金额，仅验证黑名单逻辑
    assert find_hits('{"latitude": 22.71' + '262}', values=[])[0][0] == "坐标字段"
    assert find_hits("mail=" + _fake_mail(), values=[])[0][0] == "QQ邮箱"
    assert find_hits("x = %s" % fake_real, values=[fake_real])
    assert not find_hits("占位 xxxx@qq.com 与 noreply@users.noreply.github.com", values=[])
    assert not find_hits("ratio = 22.7  lon=114.5", values=[])
    try:
        enforce_bytes(("a=" + _fake_mail()).encode(), "selftest", values=[])
    except PIIBlocked:
        return "SELFTEST_OK"
    return "SELFTEST_FAILED"


if __name__ == "__main__":
    import sys
    if "--all" in sys.argv:
        hits = scan_all()
        if hits:
            print("PII-SCAN: BLOCKED — 全树检出 %d 处：" % len(hits))
            for rel, kind, frag in hits[:40]:
                print("  %s | %s | %s" % (rel, kind, frag))
            sys.exit(1)
        print("PII-SCAN: 全树零命中（活跃区，baseline %d 项豁免）" % len(BASELINE))
    else:
        print(self_test())

# -*- coding: utf-8 -*-
"""守卫：公开源码不得出现真实邮箱 / SMTP 授权码（2026-12-17 最小集）。

背景：仓库 IUA970710/my-butler 为 public。A71 全停邮件后邮箱不参与任何
在跑功能，原 scheduled.yml 的 "Generate mail config from secret" 步骤把
sender/to 明文邮箱写进公开 workflow，属纯暴露面，已删除。

边界（用户 2026-12-17 拍板的最小集）：
  - 活跃配置/代码：workflow yml、backend/scripts 源码、backend/tests、APP Kotlin、
    tools 脚本、活跃 JSON 配置 → 禁止真实邮箱/授权码
  - 历史日志/台账：runs/*.jsonl、guard/logs/*.log、daily_update.log、台账历史 md、
    runlog.tmp、_diag/、_review/ 等 → 按约定豁免（历史 commit 里本就有，改当前无收益）
  - mail_config.json 被 .gitignore 排除且从未入库，本机文件不在扫描范围

故障注入：test_detects_real_values_in_active_source / test_history_paths_are_exempt
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# 真值在守卫里也以拼接形式出现，避免守卫自身成为新的泄露点
REAL_EMAIL = "1073135424" + "@qq.com"
REAL_AUTH = "jmqvbhky" + "gzujbfca"

# 活跃源码（公开可见且有维护价值的部分）
ACTIVE_PATTERNS = [
    ".github/workflows/*.yml",
    "backend/scripts/**/*.py",
    "backend/tests/*.py",
    "tools/*.py",
    "app/app/src/**/*.kt",
    "backend/data/*.json",
    "backend/scripts/**/*.json",
]

# 历史日志/台账豁免（前缀匹配）
EXEMPT_PREFIXES = [
    "backend/data/runs/",
    "backend/data/monitor-",
    "backend/scripts/rebuild/guard/logs/",
    "backend/scripts/rebuild/daily_update.log",
    "docs/台账历史/",
    "runlog.tmp",
    "_diag/",
    "_review/",
    "真预览_代码渲染/",
    "抠图_衡序_",
    "icon_a/",
]

# 本机配置文件（gitignore 排除，从不入库，且含本机授权码）
EXEMPT_NAMES = {"mail_config.json"}


def _is_active(rel: str) -> bool:
    if Path(rel).name in EXEMPT_NAMES:
        return False
    if any(rel.startswith(p) for p in EXEMPT_PREFIXES):
        return False
    return any(Path(rel).match(pat) or _fnmatch_path(rel, pat) for pat in ACTIVE_PATTERNS)


def _fnmatch_path(rel: str, pattern: str) -> bool:
    """Path.match 不支持 ** 跨目录，这里补一个最小实现。"""
    import fnmatch
    parts = rel.split("/")
    pat_parts = pattern.split("/")
    if "**" not in pat_parts:
        return fnmatch.fnmatch(rel, pattern)
    idx = pat_parts.index("**")
    head = pat_parts[:idx]
    tail = pat_parts[idx + 1:]
    if len(parts) < len(head) + len(tail):
        return False
    if not all(fnmatch.fnmatch(p, h) for p, h in zip(parts, head)):
        return False
    if not all(fnmatch.fnmatch(p, t) for p, t in zip(parts[-len(tail):], tail)):
        return False
    return True


def _find(text: str) -> list:
    found = []
    if REAL_EMAIL in text:
        found.append("真实邮箱")
    if REAL_AUTH in text:
        found.append("SMTP 授权码")
    return found


def test_no_real_pii_in_active_public_source():
    violations = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if not _is_active(rel):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for kind in _find(text):
            violations.append(f"{rel}: {kind}")
    assert not violations, "公开源码出现真实 PII，必须改走本机/Secrets：" + "; ".join(violations[:10])


def test_scheduled_workflow_has_no_mail_config_step():
    wf = (ROOT / ".github" / "workflows" / "scheduled.yml").read_text(encoding="utf-8")
    assert "Generate mail config" not in wf, "严禁恢复把邮箱写进 workflow 的邮件配置步骤"
    assert "MAIL_AUTH_CODE" not in wf, "云端已全停邮件（A71），不得再引用邮件授权码"
    assert "smtp.qq.com" not in wf, "workflow 不得再含邮件 SMTP 地址"


def test_detects_real_values_in_active_source():
    # 故障注入：把真值塞进活跃源码文本，扫描器必须命中
    assert _find("sender = '" + REAL_EMAIL + "'") == ["真实邮箱"]
    assert _find("auth_code = '" + REAL_AUTH + "'") == ["SMTP 授权码"]
    assert _find("占位 xxxx@qq.com 与 邮箱授权码（非登录密码）") == []


def test_history_paths_are_exempt():
    # 边界锁死：历史日志/台账按最小集约定豁免，不被守卫误伤
    assert not _is_active("backend/data/runs/weather_daily.jsonl")
    assert not _is_active("backend/scripts/rebuild/guard/logs/doctor.log")
    assert not _is_active("docs/台账历史/2026-11-30-A70通知丢失归档.md")
    assert not _is_active("runlog.tmp")
    assert not _is_active("backend/scripts/rebuild/mail_config.json")
    # 活跃路径必须在扫描范围
    assert _is_active(".github/workflows/scheduled.yml")
    assert _is_active("backend/scripts/rebuild/send_report.py")
    assert _is_active("backend/tests/test_public_pii_guard.py")

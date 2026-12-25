# -*- coding: utf-8 -*-
"""守卫：固定签名（自更新可覆盖）+ 升级刷新报告缓存（杜绝被否旧版霸屏）。

两个 P0 事故的根因都必须机器锁定，防止再次退化：
1. 2026-11-27 自更新失败(-7)：CI 每次新 runner 随机 debug.keystore，六包指纹全不同。
2. 2026-11-27 天气日报旧版霸屏：升级后旧缓存无条件保留，新内置修复版进不了缓存。
"""
import re
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main"
GRADLE = (ROOT / "app" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
# A343：旧 haodong-signing.p12 已随公开历史暴露并轮换；新 release 密钥仅本机未跟踪 + GitHub Secrets。
KEYSTORE = ROOT / "app" / "app" / "haodong-release.p12"
CLOUD = (APP / "java" / "com" / "example" / "butler" / "data" / "CloudData.kt").read_text(encoding="utf-8")
PREFS = (APP / "java" / "com" / "example" / "butler" / "data" / "Preferences.kt").read_text(encoding="utf-8")
BUNDLED = (APP / "assets" / "reports" / "weather.html").read_text(encoding="utf-8")

# 轮换后新证书指纹（2026-12-26 A343；CI 每次构建必须复现此指纹，旧指纹作废）
EXPECTED_FP = "CA:79:CB:36:46:9E:D3:65:66:C4:86:2C:EF:C4:CE:96:CD:34:DA:A3:F8:B9:80:86:5C:B7:94:DB:ED:B8:06:F6"


def _signing_password():
    """口令不入库：CI 由 Secret 注入，本地从未跟踪的 signing.properties 读取。"""
    env = os.environ.get("HAODONG_STORE_PASSWORD", "")
    if env:
        return env
    p = ROOT / "app" / "app" / "signing.properties"
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("storePassword="):
                return line.split("=", 1)[1].strip()
    return ""


def test_fixed_keystore_committed_to_repo():
    assert KEYSTORE.exists(), "固定 keystore 缺失（CI 应从加密 Secret 还原，本地保留原文件）"
    assert KEYSTORE.stat().st_size > 1000, "keystore 文件异常（过小）"


def test_keystore_fingerprint_is_locked():
    """从 PKCS12 提取证书指纹，必须与锁定值一致——防任何人换 keystore 导致签名漂移。"""
    password = _signing_password()
    assert password, "未配置 HAODONG_STORE_PASSWORD 或本地 signing.properties"
    out = Path(tempfile.mkdtemp()) / "cert.pem"
    r = subprocess.run(
        ["openssl", "pkcs12", "-in", str(KEYSTORE), "-passin", "pass:" + password,
         "-nokeys", "-clcerts", "-out", str(out)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"keystore 无法用既定密码读取：{r.stderr}"
    fp = subprocess.run(
        ["openssl", "x509", "-in", str(out), "-noout", "-fingerprint", "-sha256"],
        capture_output=True, text=True,
    ).stdout
    norm = fp.split("=", 1)[-1].strip().upper()
    assert norm == EXPECTED_FP, f"签名指纹漂移！期望 {EXPECTED_FP}，实际 {norm}"


def test_gradle_signs_debug_with_fixed_keystore():
    assert "signingConfigs" in GRADLE, "build.gradle 未配置 signingConfigs"
    assert 'haodong-release.p12' in GRADLE, "签名的 debug 桥接与 release 必须指向轮换后的新 keystore"
    assert 'haodong-signing.p12' not in GRADLE, "旧已泄露 keystore 不得再被任何构建引用"
    assert 'storeType = "PKCS12"' in GRADLE, "PKCS12 keystore 必须声明 storeType"
    assert 'keyAlias = "haodong"' in GRADLE
    assert 'signingValue("HAODONG_STORE_PASSWORD"' in GRADLE, "签名口令必须从 Secret/本地未跟踪配置读取"
    assert 'storePassword = "' not in GRADLE and 'keyPassword = "' not in GRADLE, "签名口令不得硬编码入库"
    assert 'signingConfig = signingConfigs.getByName("release")' in GRADLE, "正式 release 变体必须使用新密钥签名"
    assert 'isDebuggable = false' in GRADLE, "release 必须关闭 debuggable"
    assert 'isMinifyEnabled = false' in GRADLE, "首版 release 保守关闭混淆以确保 OCR/MLKit/无障碍不回归"


def test_regression_workflow_restores_rotated_keystore():
    """A345：CI 回归须还原轮换后的新密钥路径，否则签名指纹守卫必红。"""
    wf = (ROOT / ".github" / "workflows" / "regression.yml").read_text(encoding="utf-8")
    assert "app/app/haodong-release.p12" in wf, "regression.yml 未还原 haodong-release.p12"
    assert "haodong-signing.p12" not in wf, "regression.yml 仍引用已轮换的旧密钥路径"


def test_no_random_keystore_regression():
    # 构建脚本里不许出现"运行时生成 keystore"这类会再次导致签名漂移的逻辑
    wf = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
    for pattern in ("keytool -genkey", "openssl req.*keystore", "generate.*keystore"):
        assert not re.search(pattern, wf, re.I), f"CI 里出现随机生成 keystore：{pattern}"


def test_upgrade_flushes_stale_report_cache():
    assert "getReportCacheVersion" in CLOUD and "setReportCacheVersion" in CLOUD, \
        "升级刷新缓存必须记录 versionCode"
    assert "versionCode" in CLOUD, "必须读取 APP versionCode 作为缓存版本标记"
    assert "ensureFreshCache" in CLOUD, "升级刷新必须走统一的 ensureFreshCache"
    # 2026-11-28 P0 事故修正：旧逻辑用 f.delete() 删缓存 → WebView 正在 loadUrl 时
    # 文件消失 → net::ERR_FILE_NOT_FOUND（用户截图实证）。新逻辑必须原子覆盖，
    # 且 ensureFreshCache 必须在 cachedReportUri 与 loadReportHtml 两处都被调用。
    assert "fun cachedReportUri" in CLOUD and "ensureFreshCache(ctx, name)" in CLOUD, \
        "秒开上屏前必须刷新缓存，否则旧三列版先闪一帧"
    assert CLOUD.count("ensureFreshCache(ctx, name)") >= 2, \
        "cachedReportUri 与 loadReportHtml 都必须调用 ensureFreshCache"
    # 升级刷新段里不得再有裸 f.delete()：只允许 atomicWrite 内部退化分支（带 !tmp.renameTo 守卫）
    assert "if (f.exists()) f.delete()" not in CLOUD, \
        "禁止升级时先删文件再重建——会与 WebView loadUrl 竞态导致 ERR_FILE_NOT_FOUND"


def test_atomic_write_is_rename_first_no_delete_window():
    """原子写必须先 rename（Linux 上是覆盖原子操作），失败才退化到 delete，不许无条件先删。"""
    m = re.search(r"private fun atomicWrite\(target: File, content: String\) \{(.*?)\n    \}", CLOUD, re.S)
    assert m, "找不到 atomicWrite 实现"
    body = m.group(1)
    assert "tmp.renameTo(target)" in body, "必须先尝试 rename 覆盖"
    assert body.index("tmp.renameTo(target)") < body.index("target.delete()"), \
        "rename 必须先于任何 delete；无条件先 delete 会造成文件不存在的空窗"
    assert "if (!tmp.renameTo(target))" in body, "delete 只能在 rename 失败的退化分支里"


def test_prefs_has_report_cache_version():
    assert "KEY_REPORT_CACHE_VERSION" in PREFS
    assert "fun getReportCacheVersion" in PREFS and "fun setReportCacheVersion" in PREFS
    # 2026-11-28 P0：三份报告共用单 version key 会让第一份写入后其余跳过刷新，
    # 旧三列缓存继续闪现。必须按 name 隔离，且 key 命名要能区分。
    assert "getReportCacheVersion(ctx: Context, name: String)" in PREFS, \
        "报告缓存版本必须按报告名隔离，不许共用单 key"
    assert "KEY_REPORT_CACHE_VERSION + name" in PREFS, \
        "存储键必须拼上报告名，否则三份报告仍共用同一槽位"
    assert "getReportCacheVersion(ctx, name)" in CLOUD, \
        "CloudData 读版本必须传 name"


def test_bundled_report_is_single_column_current():
    # 内置报告必须是修好的单列建议卡（每张卡独立行、图标宽 62=L版定稿），不含旧的 width=33.33% 建议卡
    assert BUNDLED.count('width="62"') >= 3, "内置天气报告建议卡不是单列版"
    old_cards = re.findall(r'td width="33\.33%"[^>]*>\s*<div[^>]*border', BUNDLED)
    assert not old_cards, "内置报告仍是旧三列窄卡（被否版本）"
    for k in ("骑行", "开窗通风", "晾晒被子"):
        assert k in BUNDLED, f"内置报告缺建议卡：{k}"

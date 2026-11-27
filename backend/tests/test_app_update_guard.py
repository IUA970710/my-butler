# -*- coding: utf-8 -*-
"""守卫：APP 内置更新（方案 C）必须在代码与产物两侧都成立（2026-11-27 拍板）。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main"
DATA = APP / "java" / "com" / "example" / "butler" / "data"
MANIFEST = (ROOT / "backend" / "data" / "app_update.json").read_text(encoding="utf-8")
REPO = (DATA / "UpdateRepository.kt").read_text(encoding="utf-8")
DOWNLOAD = (DATA / "ApkDownloader.kt").read_text(encoding="utf-8")
UPDATE_UI = (APP / "java" / "com" / "example" / "butler" / "ui" / "UpdateScreen.kt").read_text(encoding="utf-8")
MAIN = (APP / "java" / "com" / "example" / "butler" / "MainActivity.kt").read_text(encoding="utf-8")
ANDROID_MANIFEST = (APP / "AndroidManifest.xml").read_text(encoding="utf-8")
FILE_PATHS = (APP / "res" / "xml" / "file_paths.xml").read_text(encoding="utf-8")
GRADLE = (ROOT / "app" / "app" / "build.gradle.kts").read_text(encoding="utf-8")


def test_manifest_declares_install_permission_and_provider():
    assert "android.permission.REQUEST_INSTALL_PACKAGES" in ANDROID_MANIFEST, \
        "缺 REQUEST_INSTALL_PACKAGES，安装会静默失败"
    assert "androidx.core.content.FileProvider" in ANDROID_MANIFEST
    assert "android.support.FILE_PROVIDER_PATHS" in ANDROID_MANIFEST
    assert '<files-path name="update" path="." />' in FILE_PATHS, \
        "file_paths.xml 必须覆盖 filesDir/update.apk"


def test_version_manifest_matches_bootstrap_build():
    info = json.loads(MANIFEST)
    assert info["versionCode"] == 2, "引导包版本清单应为 2，否则首装就误报有新版本"
    assert info["versionName"] == "0.1.1"
    assert info["asset"] and "sha256" in info and "size" in info
    assert "versionCode = 2" in GRADLE and 'versionName = "0.1.1"' in GRADLE, \
        "build.gradle 版本必须与清单一致"


def test_repository_checks_version_without_breaking_startup():
    assert 'MANIFEST_PATH = "backend/data/app_update.json"' in REPO
    assert "GitHubApi.readContentBlocking" in REPO, "版本清单必须走现有 token/仓库"
    assert "BuildConfig.VERSION_CODE" in REPO, "必须按 versionCode 比较，不许按字符串比版本"
    assert "catch (e: Exception)" in REPO, "更新检查异常必须吞掉，不能影响首帧"


def test_signed_blob_never_carries_authorization():
    """复刻 fetch_apk.py 的 401 事故：签名 blob 带 Authorization 会下载失败。"""
    assert "instanceFollowRedirects = false" in REPO, "必须手动解析 302 Location"
    assert 'assetConn.setRequestProperty("Authorization"' in REPO, "API 那一步必须带 token"
    assert 'conn.setRequestProperty("Range"' in DOWNLOAD, "下载必须分段"
    assert 'setRequestProperty("Authorization"' not in DOWNLOAD, \
        "分段请求绝不能带 Authorization（签名 blob 会 401）"
    assert "签名 blob" in REPO, "必须在代码里写明根因，防止后人补回 token"


def test_downloader_verifies_sha256_and_part_count():
    assert "private const val PARTS = 8" in DOWNLOAD, "8 段并发是 48 秒实测的前提"
    assert "MessageDigest.getInstance(\"SHA-256\")" in DOWNLOAD
    assert "info.sha256" in DOWNLOAD, "清单有 sha256 时必须校验"
    assert "RandomAccessFile" in DOWNLOAD
    assert "failed" in DOWNLOAD, "任一段失败必须整体失败，不许拼出坏包"


def test_ui_installs_via_fileprovider_and_shows_real_error():
    assert "FileProvider.getUriForFile" in UPDATE_UI
    assert "application/vnd.android.package-archive" in UPDATE_UI
    assert "FLAG_GRANT_READ_URI_PERMISSION" in UPDATE_UI
    assert "status = \"下载或 SHA256 校验失败，请重试\"" in UPDATE_UI, \
        "失败必须显示真实原因，不许只说检查网络"
    assert "安装时需要你点一次系统确认" in UPDATE_UI, \
        "必须如实告知无法静默安装"


def test_ci_publishes_release_asset():
    wf = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
    assert "contents: write" in wf, "发布 Release asset 需要 contents: write"
    assert "Publish APK to GitHub Release" in wf, "CI 必须把 APK 同步到 Release，否则 APP 无更新源"
    assert "gh release upload latest haodong.apk --clobber" in wf
    assert "gh release create latest haodong.apk" in wf


def test_main_wires_manual_and_startup_checks():
    assert "UpdateRepository.check(this@MainActivity)" in MAIN
    assert "onCheckUpdate =" in MAIN, "结果页必须有检查更新入口"
    assert "updateInfo = updateInfo" in MAIN and "onOpenUpdate = { showUpdate = true }" in MAIN
    assert "showUpdate && updateInfo != null -> UpdateScreen(" in MAIN

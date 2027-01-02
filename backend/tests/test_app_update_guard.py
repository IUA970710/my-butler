# -*- coding: utf-8 -*-
"""守卫：APP 内置更新（方案 C）必须在代码与产物两侧都成立（2026-11-27 拍板）。"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main"
DATA = APP / "java" / "com" / "example" / "butler" / "data"
MANIFEST = (ROOT / "backend" / "data" / "app_update.json").read_text(encoding="utf-8")
REPO = (DATA / "UpdateRepository.kt").read_text(encoding="utf-8")
DOWNLOAD = (DATA / "ApkDownloader.kt").read_text(encoding="utf-8")
UPDATE_UI = (APP / "java" / "com" / "example" / "butler" / "ui" / "UpdateScreen.kt").read_text(encoding="utf-8") + (APP / "java" / "com" / "example" / "butler" / "presentation" / "update" / "UpdateController.kt").read_text(encoding="utf-8")
MAIN = (APP / "java" / "com" / "example" / "butler" / "MainActivity.kt").read_text(encoding="utf-8") + (APP / "java" / "com" / "example" / "butler" / "presentation" / "app" / "AppRootController.kt").read_text(encoding="utf-8")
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


def test_version_manifest_matches_current_build():
    info = json.loads(MANIFEST)
    # 2026-11-28 v18 改为相对断言（旧版写死 v16/v17，每次发版都要改守卫，v18 首次 CI 即红）。
    # 发布前不变量：清单 = 已发布版本（哈希有效），gradle = 清单 + 1（待构建版本）。
    # 老 APP 读清单不会误弹未构建版本去下载旧包而循环安装；CI 构建成功后由 workflow
    # 同时切换 versionCode/versionName/sha256/size（见 test_update_source_guard）。
    gradle_code = int(re.search(r"versionCode\s*=\s*(\d+)", GRADLE).group(1))
    # 两种合法状态：①发布前 清单=已发布(vN)、gradle=待构建(vN+1) ②发布后 CI 已回填，
    # 清单与 gradle 同为 vN+1。绝不允许 gradle < 清单（会让清单指向不存在的包）。
    assert gradle_code in (info["versionCode"], info["versionCode"] + 1), \
        "gradle 版本须等于或高于清单 1（清单=已发布/刚回填，gradle=当前构建）；绝不能低于清单"
    assert info["asset"] and "sha256" in info and "size" in info
    assert re.fullmatch(r"[0-9a-f]{64}", info["sha256"]), \
        "清单哈希必须是 64 位 hex 且对应已发布包，否则老 APP 会 fail-open 装旧包"
    assert info["size"] > 0, "清单 size 必须有效，否则 fail-closed 判定失效"
    assert "versionName" in GRADLE, "gradle 须声明 versionName"


def test_repository_checks_version_without_breaking_startup():
    assert 'MANIFEST_PATH = "backend/data/app_update.json"' in REPO
    assert "GitHubApi.readPublicTextBlocking" in REPO, "A343：版本清单必须走公开仓库匿名 raw 只读"
    assert "Preferences.getToken" not in REPO, "A343：更新检查/下载路径不得再读取任何 token"
    assert "BuildConfig.VERSION_CODE" in REPO, "必须按 versionCode 比较，不许按字符串比版本"
    # 2026-11-28 事故闭环：哈希未回填前 fail-closed，不许弹更新让用户装到旧包。
    assert 'info.sha256.matches(Regex("[0-9a-fA-F]{64}"))' in REPO, \
        "清单 sha256 非 64 位 hex 时必须判为未就绪，不许弹更新"
    assert 'info.size > 0' in REPO, "清单 size 为 0 时同样判未就绪"
    assert "新版本包生成中，请稍后再试" in REPO, "未就绪时必须给可读提示，不许静默当已是最新"
    assert "catch (e: Exception)" in REPO, "更新检查异常必须吞掉，不能影响首帧"
    assert "CheckResult" in REPO and "error: String" in REPO, \
        "检查失败必须带真实错误，不许把网络失败误报成已是最新"
    assert "SocketTimeoutException" in REPO and "UnknownHostException" in REPO, \
        "超时/DNS 失败必须给可读原因"
    assert "CACHE_MS" in REPO, "短缓存防止反复点检查触发多次跨境请求"


def test_signed_blob_never_carries_authorization():
    """A343：匿名直链解析且任何请求都不带 Authorization（签名 blob 带凭据会 401 且零凭据是硬约束）。"""
    assert "instanceFollowRedirects = false" in REPO, "必须手动解析 302 Location"
    assert 'setRequestProperty("Authorization"' not in REPO, "更新仓库任何请求都不得带 Authorization"
    assert "Bearer " not in REPO, "更新仓库不得拼 Bearer 凭据"
    assert 'conn.setRequestProperty("Range"' in DOWNLOAD, "下载必须分段"
    assert 'setRequestProperty("Authorization"' not in DOWNLOAD, \
        "分段请求绝不能带 Authorization（签名 blob 会 401）"
    assert "不带 Authorization" in REPO, "必须写明签名 blob 不带 Authorization 的根因"


def test_gitee_priority_and_fallback():
    """A19/B10：Gitee 国内源优先，失败回退 GitHub；Gitee 附件不支持 Range。"""
    assert "resolveGitee(info)?.let { return it }" in REPO, "Gitee 必须是首选源"
    assert "resolveGitHub(ctx, info)?.let { return it }" in REPO, "Gitee 失败必须回退 GitHub"
    assert "BuildConfig.GITEE_REPO" in REPO, "Gitee 公开只读仓库名走 BuildConfig 常量"
    assert "GITEE_TOKEN" not in REPO and "access_token" not in REPO, "A343：Gitee 公开只读匿名调用，不得携带 token"
    assert "segmented = false" in REPO, "Gitee 附件不支持 Range，必须标记不分段"
    assert "segmented = true" in REPO, "GitHub 签名 blob 支持 Range，走 8 段并发"
    assert 'buildConfigField("String", "GITEE_TOKEN"' not in GRADLE, "gradle 不得再注入 Gitee token"
    assert 'buildConfigField("String", "GITHUB_TOKEN"' not in GRADLE, "gradle 不得再注入 GitHub token"
    assert "giteeToken" not in GRADLE and "githubToken" not in GRADLE, "gradle 不得读取任何 token 属性"


def test_gitee_single_connection_realtime_progress():
    """Gitee 单连接按字节实时刷新进度，GitHub 8 段仍保留。"""
    assert "downloadStream(url, total, target, onProgress)" in DOWNLOAD, "Gitee 走单连接"
    assert "downloadSegmented(url, total, target, onProgress)" in DOWNLOAD, "GitHub 走分段"
    assert "written.addAndGet" in DOWNLOAD, "分段进度按累计字节计算（不是每段完成才跳）"
    assert "lastPercent" in DOWNLOAD, "进度必须去重，避免同一百分比重复刷新"
    assert "segmented: Boolean = true" in DOWNLOAD, "分段参数必须可选，默认兼容旧调用"


def test_ci_injects_token_but_skips_domestic_gitee_upload():
    """2026-11-28 CI 优化：境外上传 Gitee 次次超时白耗 190s，已删；改境内补推。

    保留：构建注入 Gitee token（APP 下载私有仓库必需）+ 境内补推脚本可靠性断言。
    """
    wf = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
    assert "Publish APK to Gitee" not in wf, "CI 不得保留境外 Gitee 上传步骤（白耗约 190s）"
    assert "python tools/push_gitee.py" not in wf, "CI 不得执行境外补推命令（注释提及脚本名允许）"
    assert "secrets.GITEE_TOKEN" not in wf, "A343：CI 不得再把 Gitee token 注入构建"
    assert "secrets.APP_GITHUB_TOKEN" not in wf and "-PgithubToken=" not in wf and "-PgiteeToken=" not in wf, \
        "A343：CI 不得向 Gradle/APK 注入任何 token"
    assert "境内补推" in wf, "CI 必须注释说明 Gitee 源改境内补推，防未来误加回境外步骤"
    push_script = (ROOT / "tools" / "push_gitee.py").read_text(encoding="utf-8")
    assert "haodong-apk" in push_script and "attach_files" in push_script
    assert "from _common import gitee_token" in push_script and "token = gitee_token()" in push_script, \
        "A348：补推脚本必须经公共层读取 env 优先/本机凭据库回退的令牌"
    assert "os.environ.get(\"GITEE_TOKEN\"" not in push_script, "不得绕过公共凭据层直读 env"
    assert "sha256" in push_script, "脚本必须校验 APK 哈希"
    assert 'name = "haodong.apk"' in push_script, \
        "2026-11-28 事故：上传文件名必须恒为 haodong.apk，否则 APP 精确匹配 MISS 静默回退慢源"
    assert "apks.size == 1" in REPO, \
        "APP 必须兜底：唯一 apk 附件即使名字不符也要命中，防文件名漂移导致回退慢源"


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
    assert "SHA256 校验失败，请重试" in UPDATE_UI, \
        "失败必须显示真实原因，不许只说检查网络"
    assert "source.source" in UPDATE_UI, "下载失败必须显示来源（Gitee/GitHub）便于诊断"
    assert "安装时需要你点一次系统确认" in UPDATE_UI, \
        "必须如实告知无法静默安装"


def test_ci_publishes_release_asset():
    wf = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
    assert "contents: write" in wf, "发布 Release asset 需要 contents: write"
    assert "Publish APK to GitHub Release" in wf, "CI 必须把 APK 同步到 Release，否则 APP 无更新源"
    assert "gh release upload latest haodong.apk --clobber" in wf
    assert "gh release create latest haodong.apk" in wf


def test_main_wires_manual_and_startup_checks():
    assert "UpdateRepository.checkDetailed(activity)" in MAIN, \
        "必须用带真实错误的检查接口，禁止把网络失败误报为已是最新版本"
    assert "UpdateRepository.warmUp(this@MainActivity)" in MAIN, \
        "冷启动必须预热连接，否则首次点检查更新要等 10-20 秒"
    assert "checkingUpdate = true" in MAIN and "checkingUpdate = c.checkingUpdate" in MAIN, \
        "点击检查更新必须立即反馈，不许点了半天没反应"
    assert "onCheckUpdate =" in MAIN, "设置·本机大类必须有检查更新入口"
    assert "checkingUpdate = c.checkingUpdate" in MAIN and "c.updateInfo != null" in MAIN
    assert "onOpenUpdate = { c.openUpdate() }" in MAIN and "fun openUpdate() { showUpdate = true }" in MAIN
    assert "c.showUpdate && c.updateInfo != null -> UpdateScreen(" in MAIN

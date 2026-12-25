import pytest  # A46 守卫分层
pytestmark = pytest.mark.p2

# -*- coding: utf-8 -*-
"""守卫：CI 构建效率配置（2026-11-28 上网核对官方成熟做法后落地）。

背景：v8 构建 568s 中编译 282s + Gitee 境外上传 193s 占 84%。
- Gitee 境外上传已删（另见 test_app_update_guard）。
- 本文件锁定：Gradle 官方缓存、Playwright 浏览器缓存、JVM 堆、build cache。
目的：防未来有人误删缓存步骤，构建退回 9.5 分钟；同时确保缓存改动
     不破坏「守卫先过再编译」的出包门禁与 token 注入。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WF = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
REGRESSION_WF = (ROOT / ".github" / "workflows" / "regression.yml").read_text(encoding="utf-8")
GRADLE_PROPS = (ROOT / "app" / "gradle.properties").read_text(encoding="utf-8")
CI_DEPS = (ROOT / "tools" / "ci_ensure_deps.sh").read_text(encoding="utf-8")


def test_gradle_official_cache_action_present():
    """Gradle 官方 setup-gradle：缓存依赖 + distribution + build cache。

    2026-12-09 根治「缓存配了但从没生效」：旧流程临时生成 wrapper 时先创建了 ~/.gradle，
    官方 action 检测到目录已存在就跳过 restore/save（日志实锤）。现 wrapper 已入库、
    临时生成步骤删除，改用 cache-overwrite-existing 强制恢复；validate-wrappers 恢复默认校验。
    """
    assert "gradle/actions/setup-gradle@v4" in WF, \
        "缺 Gradle 官方缓存 action，依赖每次重下，编译约 282s 无法降"
    assert "cache-overwrite-existing: true" in WF, \
        "缺 cache-overwrite-existing：runner 预置 ~/.gradle 时缓存不会 restore/save（实测空转）"
    assert "cache-encryption-key: ${{ secrets.GRADLE_CACHE_KEY }}" in WF, \
        "缺缓存加密密钥：配置缓存含 -P token，官方不提供密钥则不保存/恢复配置缓存"
    assert "validate-wrappers: false" not in WF, \
        "wrapper 已入库、checksum 稳定，无需关闭官方校验（关闭是旧临时生成时代的遗留）"
    # wrapper 四件套必须真实入库，否则 CI 的 ./gradlew 找不到。
    for name in ("gradlew", "gradlew.bat", "gradle/wrapper/gradle-wrapper.jar",
                 "gradle/wrapper/gradle-wrapper.properties"):
        assert (ROOT / "app" / name).is_file(), "wrapper 文件缺失：%s" % name
    props = (ROOT / "app" / "gradle" / "wrapper" / "gradle-wrapper.properties").read_text(encoding="utf-8")
    assert "gradle-8.7-bin.zip" in props and "-rc-" not in props, \
        "wrapper 必须指向稳定版 Gradle 8.7，不许指 RC"
    assert "Generate Gradle wrapper in temp dir" not in WF, \
        "临时生成 wrapper 会污染 ~/.gradle 导致官方缓存整个失效，必须删除"


def test_build_cache_flag_enabled():
    assert "--build-cache" in WF, "assembleDebug 未启用 --build-cache，编译产物无法复用"


def test_playwright_browser_cache_present():
    """chromium 二进制约 150MB，缓存命中免重下；A299 连 with-deps 系统重装也跳过。"""
    assert "actions/cache@v4" in WF, "缺通用缓存 action"
    assert "~/.cache/ms-playwright" in WF, "未缓存 Playwright 浏览器目录"
    assert "hashFiles('backend/requirements.txt')" in WF, \
        "缓存 key 必须跟 requirements 版本绑定，升级后自动失效（避免 revision 错配）"
    # A299：install 逻辑收敛到共用脚本，workflow 只调用；脚本内缓存缺失仍完整安装。
    assert "bash tools/ci_ensure_deps.sh" in WF, "build-apk 未走共用依赖快路径"
    assert "playwright install --with-deps chromium" in CI_DEPS, \
        "共用脚本缺缓存 miss 时的完整安装兜底"
    assert "cache-hit" not in WF and "PW_VER" not in WF, \
        "禁止 workflow 内按 cache-hit 跳过 install 的旧写法（版本错配定时炸弹）"


def test_gradle_jvm_heap_right_sized():
    """runner 7GB 内存，堆从 2G 提到 3G 降 GC；不许无限加导致 OOM。"""
    assert "-Xmx3072m" in GRADLE_PROPS, "JVM 堆未设为 3G"
    assert "-Xmx4096m" not in GRADLE_PROPS and "-Xmx6144m" not in GRADLE_PROPS, \
        "堆过大可能吃满 runner 内存导致构建被杀"


def test_regression_workflow_has_playwright_cache_and_timeout():
    """回归是最频繁 workflow（178/6天），Install 曾占其 45s 中的 27.6s。

    2026-12-01 耗时分布实证：唯独 regression.yml 漏了 chromium 缓存，
    build-apk / refresh-report 都有。补上后 cache-hit 免重下 150MB。
    显式 timeout 防挂死 job 烧满 GitHub 默认 6h（同 build 30min / refresh 12min 口径）。
    """
    assert "actions/cache@v4" in REGRESSION_WF, "回归 workflow 缺缓存 action"
    assert "~/.cache/ms-playwright" in REGRESSION_WF, "回归 workflow 未缓存 chromium"
    assert "playwright-chromium-${{ hashFiles('backend/requirements.txt') }}-v1" in REGRESSION_WF, \
        "缓存 key 必须与 build-apk / refresh-report 一致，否则三份缓存不共享"
    assert "bash tools/ci_ensure_deps.sh" in REGRESSION_WF, \
        "回归 workflow 未走 A299 共用依赖快路径"
    assert "cache-hit" not in REGRESSION_WF, "禁止按 cache-hit 跳过 install（版本错配定时炸弹）"
    assert "timeout-minutes: 20" in REGRESSION_WF, "缺显式超时，挂住会烧满默认 6h"


def test_efficiency_changes_do_not_break_release_gate():
    """效率优化不得破坏既有门禁：编译前置 → 守卫 → release 打包 → 发布；A343 起零 token 注入。"""
    assert WF.index("Kotlin compile gate") < WF.index("Preflight guards") < WF.index("Build release APK"), \
        "顺序必须是 编译前置 → 守卫 → 打包：编译红要在浏览器/守卫之前早停，守卫红要在打包前拦住"
    assert "-PgiteeToken=" not in WF and "-PgithubToken=" not in WF, "A343：CI 不得再向构建注入 token"
    assert "secrets.APP_GITHUB_TOKEN" not in WF and "secrets.GITEE_TOKEN" not in WF, "A343：CI 不再引用嵌入凭据 Secret"
    assert "Publish APK to GitHub Release" in WF, "Release 发布步骤丢失"


def test_concurrency_cancels_stale_builds():
    """2026-12-09：同一分支重复触发时取消旧 run，杜绝并发抢资源/白构建。"""
    assert "concurrency:" in WF, "缺 concurrency，重复触发会并发跑多个构建"
    assert "group: build-apk-${{ github.ref }}" in WF, "并发组须按分支隔离"
    assert "cancel-in-progress: true" in WF, "须取消进行中的旧 run"


def test_setup_gradle_precedes_compile_gate():
    """缓存必须建立在编译之前，否则编译前置吃不到依赖/build cache。"""
    assert WF.index("Set up Gradle (dependency + build cache)") < WF.index("Kotlin compile gate"), \
        "setup-gradle 必须在编译前置之前，否则前置编译每次重下依赖"

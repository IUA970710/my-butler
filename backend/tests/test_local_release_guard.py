# -*- coding: utf-8 -*-
"""A174/A175/A176 出包提速守卫（2026-12-10）。

锁定三件事，任一退化即红：
  1. 云端实读并发化但必须限流退避（A176 事故：裸并发 12 + 同链路 800+ 请求打爆 403）；
  2. 本地出包门禁不减（Kotlin split / 守卫 / 编译 / 快照 / manifest / 同步 / 版本 / 云端配置 / 双源核验）；
  3. GitHub asset 上传后必须读回 sha 验证（A176：gh CLI 限流下返回 0 但 asset 未更新）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HANDOFF = (ROOT / "tools/handoff.py").read_text(encoding="utf-8")
RELEASE = (ROOT / "tools/release_local.py").read_text(encoding="utf-8")


def test_cloud_read_concurrent_but_rate_limit_safe():
    # 并发但上限 6——A176 实证 12 并发 + preflight 16 并发触发 403。
    assert "ThreadPoolExecutor(max_workers=6)" in HANDOFF, \
        "并发上限必须是 6，否则 GitHub secondary rate limit 403"
    assert "def _rate_limit_wait" in HANDOFF, "缺限流等待函数"
    # A186：重试逻辑改为「非 404 都给满 3 次；403 必须等 reset 才重试」，
    # 语义比旧的 `if "403" in str(e)` 更强——403 触发 _rate_limit_wait() 才 continue。
    assert 'if "403" not in str(e) or _rate_limit_wait():' in HANDOFF, \
        "403 必须触发 _rate_limit_wait 限流退避，不许当普通失败"
    assert "core[\"reset\"]" in HANDOFF, "必须按 GitHub 返回的 reset 时间戳等待"
    # 语义未削弱：仍逐文件真发网络 + 解码比对（守卫三件套）
    assert "urllib.request.urlopen" in HANDOFF
    assert "base64.b64decode" in HANDOFF
    assert '"ok": blocking == 0' in HANDOFF


def test_local_release_keeps_all_gates():
    """本地出包只换执行位置，不删任何门禁。"""
    for gate in ("check_kotlin_split.py", "preflight_ci.py", "artifact_manifest.py",
                 "preflight_cloud_sync", "sync_manifest", "check_cloud_tasks",
                 "compileDebugKotlin", "compileDebugUnitTestKotlin",
                 "Proborazzi.test.verify=true", "verify_release.py", "testzip()",
                 "hashlib.sha256"):
        assert gate in RELEASE, "本地出包缺门禁：%s" % gate
    # 版本号递增硬前置仍在（dry-run 才跳过）
    assert "if vc <= cloud_vc and not dry:" in RELEASE, "版本递增前置被删"


def test_github_upload_verifies_sha_not_trust_returncode():
    """A176：gh CLI 返回 0 不代表 asset 真更新，必须读回 digest 比对。"""
    assert "expect_sha" in RELEASE, "上传函数缺期望 sha 参数"
    # asset 名必须是 haodong.apk（CI 先 cp 再传）；本地直传 app-debug.apk 会让 verify
    # 永远读到旧 asset——A176 第二次踩坑，静态锁死 cp 改名这一步。
    assert "upload_src = apk.parent / APK_ASSET_NAME" in RELEASE, \
        "上传前未改名成 haodong.apk，verify 会读到旧 asset"
    assert "--jq" in RELEASE and ".assets[]" in RELEASE, "上传后未读回 asset digest"
    assert "got == expect_sha.lower()" in RELEASE, "读回 sha 未与期望逐字比对"
    # A176 补：静态字符串对不代表函数体能跑——真 import 并调用，喂假 sha 必须抛硬阻断，
    # 防"参数名写错(NameError)"这类静态守卫抓不到的低级 bug 溜到真出包才炸。
    import importlib.util
    spec = importlib.util.spec_from_file_location("rl_probe", ROOT / "tools/release_local.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import inspect
    sig = inspect.signature(mod.upload_github_release)
    assert "expect_sha" in sig.parameters, "上传函数签名缺 expect_sha"
    src_fn = inspect.getsource(mod.upload_github_release)
    assert "expect.lower()" not in src_fn, "函数体引用了未定义的 expect（A176 NameError 复发）"
    assert "拒绝交付不一致包" in RELEASE, "验证失败未硬阻断"
    # 调用处必须传 sha（不能只传 notes）
    assert "notes, sha" in RELEASE, "上传调用未传本地包 sha"


def test_async_audit_does_not_poll():
    """云端 CI 只 dispatch 不 poll——这是 358s→30s 的关键，且审计失败不阻塞交付。"""
    assert "def dispatch_cloud_audit" in RELEASE
    seg = RELEASE[RELEASE.index("def dispatch_cloud_audit"):RELEASE.index("def run_gates")]
    assert "dispatches" in seg, "审计必须真 dispatch workflow"
    assert "不等待" in seg or "不 poll" in seg, "审计不许轮询等待"
    assert "return 0" in seg, "审计 dispatch 失败不能阻塞已过全门禁的交付"


# ============ 收工提速：本地出包 daemon 复用守卫（2026-12-21，含故障注入）============

def _gradlew_cmd_segment(src: str) -> str:
    """抽出 gradlew() 命令行构造段（纯函数，供守卫与故障注入共用）。"""
    start = src.index("def gradlew(")
    end = src.index("\ndef ", start + 1)
    return src[start:end]


def _daemon_reuse_ok(src: str) -> bool:
    """本地出包 gradlew 必须开 daemon 且不得关 daemon——纯判定，可喂任意源码。"""
    seg = _gradlew_cmd_segment(src)
    return '"--daemon"' in seg and '"--no-daemon"' not in seg


def test_local_release_reuses_gradle_daemon():
    """出包连续三次 gradlew（编译/快照/assemble）必须复用 daemon，不得每次冷启 JVM。

    依据：Gradle 官方性能文档 + 项目 quick_preview.py 守卫（关 daemon 每次冷启慢 10s+）。
    实测 v140 三次调用合计 86s（编译 26.7 + 快照 26.4 + assemble 33.2），冷启是大头。
    只约束本地这条链；CI 短生命周期 agent 仍保留 --no-daemon，不在本守卫范围。
    """
    assert _daemon_reuse_ok(RELEASE), \
        "本地出包 gradlew 未开 daemon 或仍带 --no-daemon（冷启回归）"
    assert "连续跑编译/快照/assemble" in RELEASE, "daemon 复用缺设计说明，易被误改回"


def test_daemon_reuse_guard_fault_injection():
    """故障注入：把源码改回 --no-daemon，守卫必须判红；恢复后必须判绿。"""
    # 负例：旧写法（--no-daemon）必须被判失败
    old = RELEASE.replace('"--daemon"', '"--no-daemon"', 1)
    assert not _daemon_reuse_ok(old), "故障注入失效：--no-daemon 回归未被守卫拦截"
    # 正例：当前源码必须判通过（证明守卫不是恒假）
    assert _daemon_reuse_ok(RELEASE), "故障注入正例未通过：守卫疑似恒假"


def test_daemon_reuse_is_local_only_ci_keeps_no_daemon():
    """边界：daemon 复用只属本地长驻链路；CI 短生命周期 agent 必须保留 --no-daemon。

    A247 同类穷举：本地 release / quick_preview 开 daemon；CI build-apk 与
    preflight 单次门禁 local_compile_gate 保留 --no-daemon。误把 CI 也改成 daemon
    违反 Gradle 官方建议（短生命周期 agent 无 JVM 复用收益），此守卫锁死边界。
    """
    ci = (ROOT / ".github/workflows/build-apk.yml").read_text(encoding="utf-8")
    assert ci.count("--no-daemon") >= 3, "CI build-apk 的 --no-daemon 被误删（短生命周期 agent 不该开 daemon）"
    lcg = (ROOT / "tools/local_compile_gate.py").read_text(encoding="utf-8")
    assert '"--no-daemon"' in lcg, "preflight 单次编译门禁的 --no-daemon 被误删"
    qp = (ROOT / "tools/quick_preview.py").read_text(encoding="utf-8")
    assert "--no-daemon" not in qp[qp.index("cmd = ["):qp.index("cmd = [") + 200], \
        "quick_preview 不该关 daemon"


# ============ F15 / A197 Gitee token 假 token 注入根治守卫（2026-12-11 第三次复发）============

def test_a343_release_local_never_extracts_tokens_from_apk():
    """A343：旧内嵌 token 已公开暴露；release_local 禁止再从 APK dex 提取/注入任何 token。"""
    assert "token_from_apk" not in RELEASE, "release_local 仍引用 APK token 提取"
    assert "tokens_from_last_apk" not in RELEASE, "旧 APK token 提取函数不得复活"
    assert "def _gitee_env() -> dict | None:" in RELEASE


def test_a343_publish_gitee_requires_env_token_not_dex():
    """A343/A348：写入 token 只经公共层从本机 env/凭据库取；APK 提取函数禁止存在。"""
    pub = (ROOT / "tools/publish_gitee.py").read_text(encoding="utf-8")
    assert "def token_from_apk" not in pub, "publish_gitee 仍能从 APK 提取 token"
    assert "tok = gitee_token()" in pub, "必须经公共层取 GITEE_TOKEN（env 优先/本机凭据库回退）"
    assert 'raise RuntimeError("GITEE_TOKEN 为空' in pub, "缺本机凭据时必须硬失败"

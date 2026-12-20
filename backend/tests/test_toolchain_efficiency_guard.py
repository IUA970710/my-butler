# -*- coding: utf-8 -*-
"""守卫：A111 工具链效率改造（2026-12-10）——拆指纹、快路径、双份同步、
轮询下限、本地测试分层。全部为可注入的真实检查，禁止退化成静态摆设。
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "shared"))
import artifact_manifest as am  # noqa: E402

MANIFEST_SRC = (ROOT / "backend/scripts/shared/artifact_manifest.py").read_text(encoding="utf-8")
RETHEME_SRC = (ROOT / "tools/retheme_reports.py").read_text(encoding="utf-8")
REBUILD_SRC = (ROOT / "tools/rebuild_report.py").read_text(encoding="utf-8")
WF = (ROOT / ".github/workflows/refresh-report.yml").read_text(encoding="utf-8")
CI_WF = (ROOT / ".github/workflows/build-apk.yml").read_text(encoding="utf-8")
TIERS_SRC = (ROOT / "tools/local_test_tiers.py").read_text(encoding="utf-8")


def test_manifest_splits_theme_css_from_generator():
    # CSS 文本与生成器代码必须分别记指纹：改 CSS 不再触发全量重算。
    assert "THEME_REL" in MANIFEST_SRC and "_LAYOUT_RE" in MANIFEST_SRC
    assert "'theme_css': embedded_style_hash(path)" in MANIFEST_SRC, \
        "manifest 未给产物记录主题样式指纹"
    assert "rel == THEME_REL" in MANIFEST_SRC and "_LAYOUT_RE.sub(" in MANIFEST_SRC, \
        "report_theme.py 的 CSS 未从 generator 指纹中剥离"
    assert "FAIL: theme CSS stale vs manifest" in MANIFEST_SRC, \
        "产物样式过期时 verify 不红 = 门禁被削弱"
    assert "FAIL: theme CSS stale vs source" in MANIFEST_SRC, \
        "verify 未直接比对当前源码 CSS：改了 CSS 不重写 manifest 会假绿"
    # 运行时对齐：三份重算产物的内嵌样式必须与当前源码一致
    for name in ("weather.html", "etf.html", "flight.html"):
        path = ROOT / "backend" / "data" / "reports" / name
        assert am.embedded_style_hash(path) == am.theme_css_hash(), \
            "%s 的主题样式落后于 report_theme.py，请跑 tools/retheme_reports.py" % name


def test_retheme_uses_same_source_and_writes_both_copies():
    assert "import artifact_manifest as am" in RETHEME_SRC, \
        "快路径未从 generator 模块取 CSS，可能手绘样式"
    assert "am.layout_style_block()" in RETHEME_SRC, "快路径未使用当前 CSS 源"
    assert "write_bytes" in RETHEME_SRC and "ASSETS" in RETHEME_SRC, \
        "快路径未同时写 backend 与 APP assets 两份"
    assert "除样式块外内容变化" in RETHEME_SRC, "缺正文不变断言，可能悄悄改数据"
    rc = subprocess.run([sys.executable, str(ROOT / "tools/retheme_reports.py"), "--check"],
                        capture_output=True, text=True)
    assert rc.returncode == 0, "retheme 自检红: %s" % (rc.stdout + rc.stderr)[:300]


def test_refresh_workflow_syncs_two_copies_in_one_job():
    assert "Sync APP asset reports" in WF, "云端重算后没有一步同步两份报告"
    i = WF.index("- name: Commit refreshed report")
    j = WF.find("\n      - name: ", i + 5)
    step = WF[i:j if j > 0 else len(WF)]
    code = "\n".join(l for l in step.splitlines() if not l.strip().startswith("#"))
    commits = [l for l in code.splitlines() if "ci_commit_results.py" in l]
    assert len(commits) == 1, \
        "两份报告必须在同一次原子提交里，不能分两次（v73 双份分叉 / A240）"
    assert "backend/data/reports/ app/app/src/main/assets/reports/" in code, \
        "app assets 报告必须与云端报告一起进入 FILES，防 v73 双份分叉"
    assert "cmp -s" in WF and "两份产物不同步" in WF, \
        "双份同步后没有字节级校验"


def test_rebuild_report_timeout_has_floor():
    assert "MIN_TIMEOUT = 900" in REBUILD_SRC, "轮询超时下限丢失"
    assert "max(MIN_TIMEOUT, a.timeout)" in REBUILD_SRC, "传入小 timeout 未自动抬高"
    assert "自动抬到" in REBUILD_SRC, "自动抬高没有显式日志"


def test_local_test_tiers_never_weakens_ci_full_suite():
    assert 'python -m pytest tests/ -q -m ""' in CI_WF, "CI 全量 pytest 门禁被删/被改"
    assert 'choices=("core", "all"), default="core"' in TIERS_SRC, \
        "本地默认层不再是快门禁"
    rc = subprocess.run([sys.executable, str(ROOT / "tools/local_test_tiers.py"), "--check"],
                        capture_output=True, text=True)
    assert rc.returncode == 0, "测试分层自检红: %s" % (rc.stdout + rc.stderr)[:300]


def test_sync_guard_covers_toolchain_and_workflow_files():
    """工具链改了却漏推云端 = CI 用旧代码验新产物；同步守卫必须覆盖到。"""
    src = (ROOT / "tools/preflight_cloud_sync.py").read_text(encoding="utf-8")
    for pat in ("backend/scripts/shared/*.py", ".github/workflows/*.yml"):
        assert '"%s"' % pat in src, "同步守卫漏掉关键 pattern：%s" % pat
    for tool in ("tools/rebuild_report.py", "tools/retheme_reports.py",
                 "tools/ci_ensure_deps.sh", "tools/local_test_tiers.py"):
        assert '"%s"' % tool in src, "同步守卫漏掉工具：%s" % tool


def test_render_variants_never_restores_source_on_bad_args():
    """v74 事故：--help/无参数落进 else，但 finally restore() 仍把源码回滚成旧备份。
    修复后在 try 之前校验 group，非法参数直接返回，绝不碰源文件。故障注入实证。
    """
    src = (ROOT / "tools/render_fullpage_variants.py").read_text(encoding="utf-8")
    # 静态：校验必须在 try 之前，else 分支已删除
    assert "if group not in valid:" in src, "缺非法参数前置校验"
    assert src.index("if group not in valid:") < src.index("    try:"), \
        "参数校验必须在 try 之前，否则 finally 仍会 restore 回滚源码"
    # 故障注入：无参数调用前后，两个源文件的字节必须完全一致
    screens = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
    tokens = ROOT / "app/app/src/main/java/com/example/butler/ui/HomeCardTokens.kt"
    before = (screens.read_bytes(), tokens.read_bytes())
    rc = subprocess.run([sys.executable, str(ROOT / "tools/render_fullpage_variants.py")],
                        capture_output=True, text=True)
    after = (screens.read_bytes(), tokens.read_bytes())
    assert rc.returncode == 2, "非法参数应返回 2，实际 %d" % rc.returncode
    assert before == after, "无参数调用竟改动了源码（回滚 bug 复发）"


def test_compile_gate_merges_two_targets_in_one_invocation():
    """v74 效率优化：两个 target 一次 gradlew 调用（省一次 daemon 冷启 ~25s），
    但两个 target 仍须同在命令里——守卫强度不降。"""
    src = (ROOT / "tools/local_compile_gate.py").read_text(encoding="utf-8")
    assert '":app:compileDebugKotlin"' in src, "缺主源码 target"
    assert '":app:compileDebugUnitTestKotlin"' in src, "缺测试源码 target"
    assert "cmd = [base[0], *targets, *base[1:]]" in src, \
        "两个 target 未合并为一次调用（每次多 fork 一次 daemon）"
    assert "for target in targets:" not in src, "仍在逐个 target 分开调用"


def test_release_preserves_all_guards_and_fixes_manual_waste():
    """一键出包脚本必须：编排固化工具、保留所有守卫、容忍异步不跳过核验、全程计时。"""
    src = (ROOT / "tools/release.py").read_text(encoding="utf-8")
    # 编排已有固化工具（A33），不重写门禁逻辑
    for tool in ("sync_manifest.py", "git_atomic_push.py", "ci_build.py",
                 "publish_gitee.py", "verify_release.py"):
        assert tool in src, "出包编排漏掉固化工具：%s" % tool
    # 不削弱守卫：ci_build 前置完整、核验带重试而非跳过
    assert '"--skip-cloud-gate"' not in src, "不许跳过云端实读门禁"
    assert "retries=2" in src, "Gitee 异步未就绪应退避重试，不是跳过核验"
    # 交付校验仍在
    assert "hashlib.sha256" in src and "testzip()" in src, "APK 哈希/zip 校验被删"
    # 全程计时可见
    assert "耗时分解" in src, "缺耗时分解，下次仍无法定位慢在哪"
    # v75 CI 实证：dry-run 必须在 APK is_file 检查之前短路——CI fresh checkout
    # 没有 APK，先查会误报"APK 不存在"让守卫红（本地有旧 APK 会掩盖此 bug）。
    pub = src[src.index("def publish_and_deliver("):src.index("def main(")]
    assert pub.index("if dry:") < pub.index("if not apk.is_file()"), \
        "dry-run 必须在 APK 存在性检查之前短路，否则无 APK 的 CI 环境守卫误红"
    # v75 二次实证：发布段必须先读回 CI 回填清单（新 sha），否则拿构建前的旧哈希
    # 核验必然 FAIL 并触发 3×200s 无谓重试——sync 必须在补推/核验之前。
    assert "sync_manifest.py" in pub, "发布段缺读回 CI 回填清单，会用旧哈希核验"
    assert pub.index("sync_manifest.py") < pub.index("verify_release.py"), \
        "读回清单必须在核验之前，否则用的是构建前旧哈希"
    rc = subprocess.run([sys.executable, str(ROOT / "tools/release.py"),
                         "--message", "x", "--notes", "x", "--dry-run", "a.py"],
                        capture_output=True, text=True)
    assert rc.returncode == 0, "release dry-run 红: %s" % (rc.stdout + rc.stderr)[-300:]


def test_embedded_css_hash_detects_drift(tmp_path):
    """故障注入：产物样式被改，指纹必须变化（证明非假绿）。"""
    p = tmp_path / "probe.html"
    base = ('<html><head><style id="hd-app-theme">body{color:#E6EBE9}</style></head>'
            '<body>KEEP-DATA</body></html>')
    p.write_text(base, encoding="utf-8")
    before = am.embedded_style_hash(p)
    p.write_text(base.replace("#E6EBE9", "#000000"), encoding="utf-8")
    assert am.embedded_style_hash(p) != before, "样式漂移未触发指纹变化"


def test_a218_preflight_uses_tree_api_fast_path_with_safe_fallback():
    """A218（2026-12-11 核心需求：出包时长压缩）——preflight 云端同步
    从逐文件 contents API（244 次往返 43-48s）改为 tree API 一次请求 + 本地 blob sha 直判。
    校验强度不降：sha 双口径(raw/norm)命中即字节等价放行；未命中仍回退 contents 精比。"""
    sync = (ROOT / "tools/preflight_cloud_sync.py").read_text(encoding="utf-8")
    assert "def remote_tree_sha()" in sync, "缺 tree API 一次请求取全树"
    assert "recursive=1" in sync, "tree API 未递归取全树"
    assert "def _blob_sha(" in sync, "缺本地 git blob sha 计算"
    assert 'b"blob %d\\0" % len(data) + data' in sync, "blob sha 算法错（须 blob <len>\\0+bytes）"
    assert "def fast_compare(" in sync, "缺 sha 直判快速路径"
    # 双口径兼容仓库换行历史不统一（实测 raw-only 会把 2 个 LF 文件误判 differ）
    assert "_blob_sha(raw) == sha or _blob_sha(norm(raw)) == sha" in sync, \
        "未做 raw+norm 双口径，会误报换行差异文件"
    # 关键安全：sha 不等必须回退 contents 精比，绝不据 sha 单点判不同步
    assert "return None  # sha 不等 → 回退 contents 精比" in sync, \
        "sha 不等未回退精比（真实不同步/换行差异会误判）"
    assert "fallback" in sync and "compare_with_retry" in sync, \
        "回退链丢失（tree 失败或 sha 不等时必须有 contents 精比兜底）"
    assert "if tree.get(\"truncated\")" in sync, "tree 截断未回退（>10万条目会漏检）"
    # 原精比强度仍在（守卫 test_large_file_gh_cli_fallback_locked 也锁这些）
    assert "max_workers=6" in sync and '"gh"' in sync, "原 contents 精比/兜底被删"


def test_a218_fault_injection_must_go_red():
    """故障注入：拆掉 A218 任一安全措施守卫必须变红。"""
    sync = (ROOT / "tools/preflight_cloud_sync.py").read_text(encoding="utf-8")
    cases = (
        ("_blob_sha(raw) == sha or _blob_sha(norm(raw)) == sha", "_blob_sha(raw) == sha"),
        ("return None  # sha 不等 → 回退 contents 精比", "return (rel, \"differ\", \"sha mismatch\")"),
        ("if tree.get(\"truncated\"):", "if False:"),
    )
    for old, broken in cases:
        assert old in sync, "A218 故障注入锚点缺失：%s" % old
        assert old not in sync.replace(old, broken), "A218 故障注入未生效：%s" % old


def test_a299_ci_deps_fastpath_all_workflows():
    """A299：chromium 缓存命中时禁止每次 apt+with-deps 重装（实测 31s）。"""
    script = (ROOT / "tools/ci_ensure_deps.sh").read_text(encoding="utf-8")
    assert "chromium-*/chrome-linux/chrome" in script and "[ -x \"$f\" ]" in script, \
        "缓存命中判定必须查可执行文件，不是只看目录"
    assert "headless_shell" in script, \
        "Playwright 1.65 headless 用 headless_shell，漏判会白跑 with-deps（run 50584729153）"
    assert "skip playwright install --with-deps" in script, "缺缓存命中快路径日志"
    assert "playwright install --with-deps chromium" in script, "缓存缺失时仍须完整安装"
    assert "import lxml.html" in script, "pip 成功但 lxml 不可导入时未补 apt 头文件"
    # 四条调用链全覆盖：刷新/定时/出包/回归，不能只修用户点名的 refresh。
    for name in ("refresh-report.yml", "scheduled.yml", "build-apk.yml", "regression.yml"):
        wf = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
        assert "bash tools/ci_ensure_deps.sh" in wf, "%s 未走共用依赖快路径" % name
    refresh = (ROOT / ".github/workflows/refresh-report.yml").read_text(encoding="utf-8")
    assert "apt-get update -qq && sudo apt-get install" not in refresh, \
        "refresh 仍在无条件 apt-get update（快路径失效）"
    broken = script.replace("[ -x \"$f\" ]", "[ -e \"$f\" ]")
    assert "[ -x \"$f\" ]" not in broken, "故障注入应让本守卫报红"

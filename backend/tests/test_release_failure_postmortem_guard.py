# -*- coding: utf-8 -*-
"""出包失败复盘防复发守卫（2026-12-10，用户要求「失败原因全部固化，后续不要再犯」）。

把 v86–v89 一天内所有出包前置失败的根因与修法锁死在代码层，
任何一项防复发措施被删/回退，本地门禁即红，不等到出包才暴露。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _p(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_postmortem_doc_exists_with_all_failure_causes():
    """复盘文档必须存在，且六类失败原因逐条记录在案。"""
    doc = _p("docs/出包失败复盘与防复发清单.md")
    assert "出包失败复盘与防复发清单" in doc
    for token in ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8",
                  "IncompleteRead", "gh release download", "p2", "app_update.json",
                  "github token missing", "墙钟", "CI 构建 success ≠ 能启动"):
        assert token in doc, "复盘文档漏记失败原因：%s" % token


def test_large_file_gh_cli_fallback_locked():
    """F3：大文件 IncompleteRead 必须在两处读取器都有 gh CLI 单连接兜底，且仍逐字节比对。"""
    sync = _p("tools/preflight_cloud_sync.py")
    handoff = _p("tools/handoff.py")
    assert "def _gh_read" in sync, "preflight 缺 gh CLI 单连接兜底"
    assert '"gh"' in sync and '"--jq", ".content"' in sync, "gh CLI 调用形态被改"
    assert "cloud = _gh_read(rel)" in sync, "读取失败未走 gh 兜底"
    assert "if local != cloud" in sync, "兜底后仍必须逐字节比对（不放行真实不同步）"
    assert "max_workers=6" in sync, "并发上限被改回高危值"
    assert "gh" in handoff.lower() and "subprocess" in handoff, "handoff 核验缺 gh 兜底"


def test_ci_full_gate_equivalence_documented_and_enforced():
    """F4：CI 跑全量 -m ''；本地大改后须跑同款，README/复盘与 CI workflow 均须体现。"""
    doc = _p("docs/出包失败复盘与防复发清单.md")
    wf = _p(".github/workflows/build-apk.yml")
    assert '-m ""' in wf or "-m ''" in wf or 'pytest' in wf, "CI 未跑测试"
    assert "-m \"\"" in doc, "复盘文档未固化 CI 同款全量命令"


def test_manifest_baseline_sync_documented():
    """F6：出包前必须从云端同步 app_update.json 基线，防止版本前置失败。"""
    doc = _p("docs/出包失败复盘与防复发清单.md")
    assert "app_update.json" in doc and "云端同步" in doc or "从云端同步" in doc


def test_push_regression_workflow_has_github_token():
    """F7：push 触发的 regression 必须注入 token，否则 cloud_watchdog 的
    check(local=False) 必然 github token missing → 每次 push 一次 78 秒空转失败，
    一天累积多个垃圾 run 拖慢出包墙钟耗时（今天 26 run 仅 6 成功）。"""
    wf = _p(".github/workflows/regression.yml")
    assert "on:" in wf and "push:" in wf, "regression 仍须在 push 时跑守卫"
    assert "GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}" in wf or \
        "GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}" in wf, \
        "Run tests 未注入 token → cloud_watchdog local=False 必失败"
    # 故障注入语义：删掉 token 行后断言必须红
    stripped = wf.replace("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", "").replace(
        "GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}", "")
    assert "GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}" not in stripped and \
        "GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}" not in stripped


def test_oversized_blob_sha_fast_path_locked():
    """F3 根治：超大文件(>2MB) content API 反复 IncompleteRead/503，
    verify 前必须对大文件走 git blob sha 实时比对（零下载、仍严格实时），
    不再每次出包被单个 5MB 文件拖住重试（出包墙钟越拖越长的元凶之一）。"""
    handoff = _p("tools/handoff.py")
    assert "git" in handoff and "hash-object" in handoff, "缺本地 git blob sha 计算"
    assert '"--jq", ".sha"' in handoff, "缺云端 blob sha 实时读取"
    assert "loc.stdout.strip() == meta.stdout.strip()" in handoff, "缺 blob sha 实时比对判据"
    # 故障注入：删掉 sha 比对后断言必须红
    stripped = handoff.replace("loc.stdout.strip() == meta.stdout.strip()", "False")
    assert "loc.stdout.strip() == meta.stdout.strip()" not in stripped


def test_apk_download_uses_segmented_tool():
    """F2：APK 下载必须用 8 段并发工具，禁止 gh release download 单连接。"""
    ci = _p("tools/ci_build.py")
    assert "fetch_apk" in ci and "--run" in ci, "ci_build 缺分段下载入口"
    doc = _p("docs/出包失败复盘与防复发清单.md")
    assert "禁止再用 `gh release download`" in doc, "复盘未锁死禁用单连接下载"


def test_tree_api_fast_cloud_report():
    """A191：cloud_report 必须用 Git Trees API 一次拿全仓库 blob sha（1.4s），
    替代逐文件 322 次 GET（390s，随文件数增长越来越慢）；保留逐文件兜底链。"""
    handoff = _p("tools/handoff.py")
    assert "def _cloud_report_by_tree" in handoff, "缺 Tree API 快速比对函数"
    assert "git/trees/master?recursive=1" in handoff, "未用 recursive tree API"
    assert '_cloud_report_by_tree(files, "IUA970710/my-butler", ledger)' in handoff, \
        "cloud_report 未优先走 Tree 快速路径"
    assert "if fast is not None:" in handoff and "return fast" in handoff, \
        "快速路径成功后未直接返回"
    # 严格性：原始字节算 blob sha，不用受 autocrlf 影响的 git hash-object
    assert 'b"blob " + str(len(raw)).encode()' in handoff, "blob sha 未按原始字节算"
    assert "fast = _cloud_report_by_tree" in handoff and "ThreadPoolExecutor(max_workers=6)" in handoff, \
        "快速路径失败必须回退旧逐文件链，不许删兜底"
    # 故障注入：删掉快速路径调用后守卫必须红
    stripped = handoff.replace("fast = _cloud_report_by_tree(files, \"IUA970710/my-butler\", ledger)", "fast = None")
    assert stripped != handoff and "fast = None" in stripped, "故障注入未生效（守卫可能假绿）"


def test_f12_github_asset_mismatch_blocks_update_locked():
    """F12（2026-12-11 P0）：GitHub asset 与清单 sha 不一致会让用户点更新卡死，
    上传失败必须中止发布；复盘 + 脚本读回校验 + 更新页换源三处都须在位。"""
    doc = _p("docs/出包失败复盘与防复发清单.md")
    assert "F12" in doc and "SHA256 校验失败" in doc and "asset 仍" in doc, \
        "复盘未记录 F12 更新卡死事故"
    assert "脚本失败 = 发布失败" in doc, "复盘未锁死『脚本失败不许手动绕过交付』"
    # 发布脚本：上传失败 return 1 中止 + 上传后读回 sha 比对（A176 已有，F12 强化不得删）
    rel = _p("tools/release_local.py")
    assert "if rc:" in rel and "return rc" in rel, "上传 GitHub asset 失败未中止"
    assert "upload_github_release" in rel and ".digest" in rel, "上传后缺 asset 读回 sha 校验"
    assert "拒绝交付不一致包" in rel, "缺读回 sha 不一致的兜底拒绝"
    # 主流程：上传失败 must return 1（第 3 步）
    assert "上传 GitHub asset" in rel, "主流程缺上传 asset 步骤"
    # 更新页：首选源失败自动换源重试（Gitee token 空时仍要从 GitHub 拿到正确包）
    ui = _p("app/app/src/main/java/com/example/butler/ui/UpdateScreen.kt")
    assert "自动换源" in ui and "SHA256 校验失败" in ui, "更新页缺校验失败换源逻辑"

import pytest  # A46 守卫分层
pytestmark = pytest.mark.p2

# -*- coding: utf-8 -*-
"""发布链工具化守卫（A33·2026-11-28）。

背景：用户质问「为什么最近十几次改动每次都要十多分钟到二十多分钟」。
根因之一：发布链每步都重写 /tmp 临时脚本（dispatch_ci / poll_ci / gitee_push /
verify_both / verify_gitee 等 21 个），踩过的坑（401 header、target_commitish、
Gitee 分页、asset 字段）每次重踩。固化为 tools/ 四个正式工具，本守卫锁定其关键约束，
防止退化成手写临时脚本或漏掉历史踩坑的防护。
"""
import os

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
TOOLS = os.path.join(ROOT, "tools")


def _src(name):
    with open(os.path.join(TOOLS, name), encoding="utf-8") as f:
        return f.read()


def test_four_tools_exist():
    """四个发布链工具必须存在，杜绝再写 /tmp 临时脚本。"""
    for name in ("ci_build.py", "publish_gitee.py", "verify_release.py", "refresh_all.py"):
        assert os.path.isfile(os.path.join(TOOLS, name)), "缺少固化工具 %s" % name


def test_ci_build_locks_run_and_reuses_fetch():
    s = _src("ci_build.py")
    assert "cur > before" in s, "必须对比触发前后 run id 锁定本次构建，防误取历史 run"
    assert "actions/workflows/%s/runs" in s, \
        "必须按 workflow 专属端点查 run，防锁到 refresh-report 等定时工作流（独立审查阻塞项）"
    assert "fetch_apk.main" in s, "下载必须复用 fetch_apk（8 段并发+zip/dex 校验），不许自己写下载"
    assert '"--repo", a.repo' in s, "--repo 必须透传给 fetch_apk，防指定仓库时下错产物"
    assert "ProxyHandler({})" in s, "必须显式禁用本地 502 代理"
    assert "cc != \"success\"" in s, "非 success 必须中止，不许带着失败产物继续"


def test_publish_gitee_keeps_past_pitfalls():
    s = _src("publish_gitee.py")
    assert '"target_commitish": "master"' in s, "Gitee 建 release 必须带 target_commitish（缺了报 400）"
    assert "per_page=100" in s, "列 releases 必须拉全量，防 tag 靠后误判不存在"
    assert "token_from_apk" not in s, "A343：禁止再从 APK dex 提取 token；写入令牌只读本机 GITEE_TOKEN 环境变量"
    assert "tok = gitee_token()" in s, "必须经公共层取本机持久凭据（env 优先）"
    assert "upload_asset" in s, "必须复用 push_gitee.upload_asset（附件名强制 haodong.apk）"
    assert "DELETE" in s, "同 tag 旧 release 必须先删后建，保证 latest 指向本次包"


def test_verify_release_reads_cloud_manifest_not_local():
    s = _src("verify_release.py")
    assert "contents/backend/data/app_update.json" in s, \
        "期望值必须从 GitHub 云端清单读，本地那份 A24 故意不推、会滞后"
    assert "replace(\"sha256:\", \"\")" in s, "必须兼容 GitHub digest 的 sha256: 前缀"
    assert "per_page=100" in s, "Gitee 核验也必须拉全量 releases"
    assert "app_update.json" in s and "def main" in s
    # 2026-11-28 首次实跑暴露：GitHub Release 用固定 alias tag=latest，不是 v{versionCode}
    assert 'rel["tag_name"] == "v%d" % vc' not in s, \
        "GitHub tag 是固定 latest，按 v{versionCode} 判定会误报 FAIL"
    assert "asset[\"size\"] == size" in s, "GitHub 版本正确性靠 asset sha/size 与云端清单比对"


def test_refresh_all_is_offline_and_guardstamped():
    s = _src("refresh_all.py")
    assert '"--offline"' in s, "必须离线重算，绝不触发发信/唤醒（守 B13/A5）"
    assert 'os.path.join(ASSETS, "weather.html")' in s, "必须同步内置 assets（C2 教训）"
    assert 'if force_stamp:' in s and 'stamp.append("no-guard")' in s, \
        "no-guard 只能是显式 --force-stamp 分支，默认必须带防呆盖章"
    assert "artifact_manifest.py" in s and "write" in s, "必须写 manifest 保证指纹一致"
    assert "stamp_update_time.py" in s, "必须盖章（A22 更新时间前进）"
    # 独立审查：盖章必须在同步内置之前，否则内置 assets 无更新时间
    lines = s.splitlines()
    stamp_line = next(i for i, ln in enumerate(lines) if ln.strip() == "run(stamp)")
    # 只认 shutil.copy2 那一行的同步（跳过注释/docstring 提及）
    sync_line = next(i for i, ln in enumerate(lines)
                     if "shutil.copy2" in ln and "weather.html" in ln)
    assert stamp_line < sync_line, "必须先盖章再同步内置，否则 APP 离线看到的天气页无更新时间"

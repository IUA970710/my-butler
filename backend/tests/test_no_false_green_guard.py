# -*- coding: utf-8 -*-
"""A51 防假绿闭环守卫（2026-11-30 用户截图"交接一致报告是假绿"）。

事故：handoff verify 只比"本地 vs 上次推送自拍指纹"，云端被 scheduled 定时任务
改写、或推送当下没真正落地，它都报绿；更糟的是旧守卫把"verify 零 API"当成优点
锁死，等于把假绿制度化。用户看报告以为一致，实际云端早已分叉。

本守卫锁定三层闭环，缺一层就不许宣称"本地云端一致"：
  1. 云端实读必须存在且真访问 GitHub API —— handoff.py cloud_report()
  2. 实读结果必须分两类：源码不同步（阻塞）/ 产物漂移（提示），不许混为一谈
  3. 发布门禁 verify_release 必须默认强制云端实读，且不许静默吞异常
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HANDOFF = ROOT / "tools" / "handoff.py"
VERIFY = ROOT / "tools" / "verify_release.py"


def _handoff():
    return HANDOFF.read_text(encoding="utf-8")


def _verify():
    return VERIFY.read_text(encoding="utf-8")


def test_cloud_read_really_calls_github_api():
    src = _handoff()
    assert "def cloud_report" in src, "必须有可机读的云端实读函数"
    assert "api.github.com/repos" in src, "cloud 必须真访问 GitHub API，不许本地自拍"
    assert "urllib.request.urlopen" in src, "必须真发网络请求读云端内容"
    assert "base64.b64decode" in src, "必须解码云端文件内容后比对，不许只比 SHA 元数据"


def test_source_vs_artifact_split():
    """源码不同步阻塞、产物漂移只提示——否则定时任务每次跑都让门禁误红。"""
    src = _handoff()
    assert "ARTIFACT_PREFIXES" in src, "产物白名单必须显式定义"
    assert "backend/data/reports/" in src, "报告产物须归入漂移提示类"
    assert "state.json" in src, "state.json 是定时任务产物，须归入漂移提示类"
    assert "source_diff" in src and "artifact_drift" in src, \
        "必须区分源码不同步（阻塞）与产物漂移（提示）"
    assert '"ok": blocking == 0' in src, "阻塞判据只能看源码不同步 + 缺失"


def test_cloud_failure_never_pretends_ok():
    src = _handoff()
    assert "云端读取失败" in src, "网络失败必须落进 source_diff，不许吞成一致"
    assert "不许当作一致" in src, "顶层异常必须明确失败退出"
    assert "sys.exit(1)" in src, "异常必须非零退出"


def test_release_gate_enforces_cloud_by_default():
    """发布门禁默认必须跑云端实读；只有显式 --skip-cloud-gate 才允许跳过。"""
    src = _verify()
    assert "--skip-cloud-gate" in src, "须提供显式跳过开关（默认强制）"
    assert "import handoff" in src, "verify_release 必须调用 handoff 云端实读"
    assert "cloud_report()" in src, "必须真的执行云端比对，不许只定义不调用"
    assert "cloud_ok" in src and "ok = ok and cloud_ok" in src, \
        "云端不一致必须能够让整体门禁失败"


def test_verify_itself_is_labeled_as_local_only():
    """verify 保留快筛价值，但文档必须讲明它不是交付判据，防再次误用。"""
    src = _handoff()
    assert "零 API" in src, "verify 的定位须明确为本地零 API 快筛"
    assert "上次推送指纹" in src, "须讲明 verify 只比指纹、看不见云端"


def test_json_mode_for_machine_readable_gate():
    src = _handoff()
    assert "--json" in src, "cloud 须支持机读 JSON 输出供门禁消费"
    assert "as_json=args.json" in src, "CLI 须把 --json 透传给 cloud"


def test_release_gate_is_single_unskippable_entry():
    """三道门必须收口成一条命令，防止"我记得跑了"式假绿。"""
    gate = ROOT / "tools" / "release_gate.py"
    assert gate.is_file(), "缺少发布收口门禁脚本"
    src = gate.read_text(encoding="utf-8")
    assert "pytest" in src, "收口门禁必须跑全量守卫"
    assert "handoff.py" in src and "cloud" in src, "收口门禁必须跑云端实读"
    assert "verify_release.py" in src, "收口门禁必须跑双源核验"
    # 三道门任一失败必须立即中断，不许继续往后跑制造"全绿"假象
    assert "if not run(label, cmd, cwd):" in src and "return 2" in src, \
        "任一门禁失败必须立即非零退出"

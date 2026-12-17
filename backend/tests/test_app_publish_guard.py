"""APP 通知与数据发布链路守卫（2026-11-27 APP 无弹窗事故）。

事故：云端 cron 延迟 1~1.5h 超出 window=6min，任务 executed=0，
notices.json 停在 11-25、报告不入仓 → APP 无弹窗且数据旧。
修复：本地 08:25 点火器成功后调用 publish_app.py 写通知 + 重算 manifest + 推送。

本守卫锁住五条，防复发：
  1. 点火器必须在成功后调用 publish_app，且演练不调用
  2. 发布脚本必须幂等（按日期+任务去重），避免一天多次触发重复弹窗
  3. 通知时间必须带 +08:00（否则 APP NoticeRepository 严格解析失败丢弃）
  4. 发布脚本必须重算 manifest 并 git push data
  5. 云端 CI 不得再自己发信（与 single_sender 呼应）
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "tools" / "local_morning" / "run_local.py"
PUBLISHER = ROOT / "tools" / "local_morning" / "publish_app.py"


def _wrapper():
    return WRAPPER.read_text(encoding="utf-8")


def _publisher():
    return PUBLISHER.read_text(encoding="utf-8")


def test_wrapper_calls_publisher_after_success_only():
    src = _wrapper()
    assert "publish_app.py" in src, "点火器未调用 publish_app，APP 将收不到通知"
    i_call = src.index("publish_app.py")
    assert "rc == 0" in src[:i_call], "发布必须在 guard 成功后才执行"
    assert "'--dry' not in sys.argv" in src[i_call - 200:i_call], \
        "演练不得发布，否则污染通知水位与数据"


def test_publisher_is_idempotent():
    src = _publisher()
    assert "existing" in src and "if nid in existing" in src, \
        "通知写入必须按 id 去重（08:25/08:40/唤醒补跑会重复触发）"
    assert "'local-%s-%s'" in src, "通知 id 须含日期+任务实现一天一次"


def test_publisher_uses_cst_timezone():
    src = _publisher()
    assert "timezone(timedelta(hours=8))" in src, "必须用 +08:00 时区"
    assert "isoformat(timespec='seconds')" in src, "created_at 须为 APP 可解析的 ISO 秒级"


def test_publisher_recomputes_manifest_and_pushes():
    src = _publisher()
    assert "recompute_manifest" in src and "am.write()" in src, \
        "发布前必须重算 manifest，否则 freshness 守卫红"
    assert "git" in src and "push" in src and "backend/data/" in src, \
        "必须推送 backend/data 到仓库，否则 APP 读不到"


def test_publisher_skips_dry_runs():
    src = _publisher()
    assert "res.get('dry')" in src, "演练记录不得写通知"


def test_data_publish_never_triggers_ci():
    """数据发布必须带 [skip ci]，且 workflow 排除 backend/data/**。

    2026-11-27 通知风暴：API 逐文件提交数据，每 push 触发一次 Regression Tests，
    中间态 hash 未同步导致假失败，GitHub 给用户发了 50 封失败邮件。
    """
    src = _publisher()
    assert src.count("[skip ci] chore: publish morning data") >= 2, \
        "git 与 API 两条推送路径都必须加 [skip ci]，否则数据 push 仍触发 CI 失败邮件"

    wf = ROOT / ".github" / "workflows" / "regression.yml"
    yml = wf.read_text(encoding="utf-8")
    assert "'!backend/data/**'" in yml, \
        "regression workflow 必须排除 backend/data/**，防止数据 push 触发无效守卫"

# -*- coding: utf-8 -*-
"""发布链到达核验守卫（2026-11-29 P0 断更事故）。

事故：11-29 早上本地 08:27 写了 ETF/天气通知，但没推上云端；云端停在
11-28 14:00，APP 执行动态全空、无弹窗。根因不是「写通知」失败，而是
「push 返回成功 ≠ 数据到达」——旧 publish_app.py 推完就 return 0，
从不读云端确认，且原子提交只跑一次撞上并发/抖动就静默降级，
run_local.py 又把发布失败吞成「不影响邮件」，于是连断数日无人知。

本守卫锁定四条根治约束，防复发：
  1. 发布后必须读云端 notices.json 核验到达（verify_cloud_arrival）
  2. 原子提交必须带重试（>=3 次）+ 每次重取 HEAD，撞 409 能自愈
  3. 核验失败必须写状态文件 + 非零退出（不许静默吞）
  4. run_local 发布失败必须反映到计划任务退出码（不许只 print「不影响邮件」）
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLISHER = ROOT / "tools" / "local_morning" / "publish_app.py"
WRAPPER = ROOT / "tools" / "local_morning" / "run_local.py"


def _pub():
    return PUBLISHER.read_text(encoding="utf-8")


def _wrap():
    return WRAPPER.read_text(encoding="utf-8")


def test_post_push_cloud_arrival_verification():
    src = _pub()
    assert "def verify_cloud_arrival" in src, \
        "发布后必须读云端核验通知到达，push 返回成功不等于数据到了"
    assert "_cloud_notices" in src and "missing" in src, \
        "到达核验必须逐条比对 id 并报出缺失，不许只检查文件存在"
    assert "expect_ids" in src, "main 必须把本地通知 id 交给核验，覆盖全部而非抽样"
    assert "verify_cloud_arrival(expect_ids)" in src, \
        "push_data 必须真的调用到达核验，不许只定义不使用"


def test_atomic_push_retries_with_fresh_head():
    src = _pub()
    assert "for attempt in range(1, 4)" in src, \
        "原子提交必须重试 3 次，撞 CI 并发/网络抖动不能一次失败就降级"
    # 每次重试都必须重新 GET HEAD，否则基于旧 HEAD 的 commit 会一直 409
    body = src[src.index("def _push_via_git_data_api"):src.index("def push_data")]
    i_get = body.index("'/git/ref/heads/master'")
    i_patch = body.index("'/git/refs/heads/master'")
    assert i_get < i_patch, "GET HEAD 必须在建 commit 之前（每次重试重取）"
    assert "range(1, 4)" in body[:i_get + 200], "GET HEAD 必须在重试循环内部"
    assert "time.sleep" in body, "重试必须退避，避开 CI 并发写窗口"


def test_verification_failure_is_not_silent():
    src = _pub()
    assert "def write_status" in src and "cloud_verified" in src, \
        "必须落盘发布状态供巡检/人工核对"
    assert "sys.exit(1)" in src, "核验失败必须非零退出，不许静默成功"
    assert "RuntimeError('通知已本地写入但云端到达核验失败" in src, \
        "核验失败必须抛明确异常说明后果（APP 读旧数据）"


def test_wrapper_surfaces_publish_failure():
    src = _wrap()
    assert "publish_rc" in src, "点火器必须记录发布退出码"
    assert "sys.exit(rc if rc != 0 else publish_rc)" in src, \
        "邮件成功但发布失败时计划任务必须退出码非零，让巡检能感知"
    assert "【发布失败" in src, "发布失败必须打印醒目提示，不许再说『不影响邮件』混过去"


def test_publisher_has_no_git_subprocess_hard_dependency():
    """A53（2026-11-30 08:40 漏弹）：自动化环境 git 不在 PATH，
    push_data 第一句 subprocess.run(['git', ...]) 抛 WinError 2，
    Git Data API 兜底没机会跑 → 本地通知永远上不了云。"""
    src = _pub()
    body = src[src.index("def push_data"):src.index("def main(")]
    assert "subprocess.run(['git'" not in body, \
        'push_data 不得有未保护的 git 子进程硬依赖'
    assert "_push_via_git_data_api(files)" in body, \
        'Git Data API 必须是唯一主路径（不碰工作区/不依赖 git 可执行文件）'
    tok = src[src.index("def _token"):src.index("def _push_via_api")]
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "gh.exe"):
        assert key in tok, 'token 必须有多源兜底，缺 %s' % key
    assert "except Exception" in tok, '取 token 的任何来源异常都必须被吞掉并降级'


def test_publish_status_not_pushed_to_cloud():
    """状态文件是自指的：推上去会污染下一次核验，必须只留本地。"""
    src = _pub()
    body = src[src.index("def _data_files"):src.index("def _push_via_git_data_api")]
    assert "publish_status.json" not in body, \
        "publish_status.json 不能进 _data_files 推送列表（自指污染）"


def test_shared_phone_notice_has_readback_verification():
    """A57（2026-11-30 邮件正常但 APP 通知频发故障）：天气/ETF automation
    走的是 _shared/push_phone_notice.py（不是 publish_app.py），旧版 PUT 200
    就打印 PUSH_OK，从不读回确认通知真在云端。必须锁住写后读回核验，
    否则两条 automation 又回到「假绿」状态。"""
    # A58：权威副本必须进仓库，CI（Linux）也要能校验；此前写死 Windows 跨项目
    # 绝对路径，本机绿而 CI 必红，属于典型的"只在开发机成立"守卫。
    p = Path(__file__).resolve().parents[1] / "scripts" / "shared" / "push_phone_notice.py"
    assert p.exists(), f"缺少独立推送脚本: {p}"
    src = p.read_text(encoding="utf-8")
    assert "def verify_arrival" in src, \
        "独立推送脚本必须有写后读回核验，PUT 200 不等于通知真的落库"
    assert "verify_arrival(headers, notice[\"id\"])" in src, \
        "PUT 成功后必须调用读回核验，不许只定义不使用"
    assert "PUSH_FAIL 写后读回未找到" in src, \
        "读回找不到必须报 PUSH_FAIL（触发 automation 重试），不许静默成功"
    assert "(读回核验通过)" in src, \
        "PUSH_OK 输出必须带读回核验标记，供 automation 判定真成功"

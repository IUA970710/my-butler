# -*- coding: utf-8 -*-
"""锁定 2026-11-30 A62/A63/A64 三项天气报告改动。

A62 柱状图数值自适应内外：高柱白/黑字放柱内、矮柱柱同色字放柱顶，绝不遮挡压扁。
A63 UV 全天 0 兜底：best_match 单源缺失整列 None 时从缓存按时间对齐补洞。
A64 天气报告一天 2 次：08:35（scheduled weather_daily）+ 20:00（refresh-report），
    且 20:00 这次只重算报告、不发信不写通知。
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _sources(*names):
    """2026-12-01 拆模块后，源码断言须同时看主文件与全部子模块（断言本身不变）。"""
    return "\n".join((ROOT / "backend/scripts/weather" / n).read_text(encoding="utf-8")
                     for n in names)


SRC = _sources("build_report.py", "weather_report_html.py", "weather_data.py", "window_score.py")
WF = (ROOT / ".github/workflows/refresh-report.yml").read_text(encoding="utf-8")
TASKS = (ROOT / "backend/config/tasks.json").read_text(encoding="utf-8")


def test_a159_weather_hero_top_bottom_gaps_even():
    """A159：绿色头图上下间隙均匀（上 12px、下 12px），禁止顶端贴边/下方过大。"""
    for rel in ("backend/data/reports/weather.html", "app/app/src/main/assets/reports/weather.html"):
        html = (ROOT / rel).read_text(encoding="utf-8")
        assert '<tr><td style="height:12px;background:#1D2429;"></td></tr>' in html, \
            f"{rel} 头图上方缺 12px 间隙"
        assert "padding:22px 30px 18px;color:#1D2429" in html, f"{rel} 头图内边距漂移"
        # A317b 深色重着色后头图下方间隙为 14px（浅色源为 12px）；两者均属紧凑均匀，禁止回退到大间隙。
        assert ('<tr><td style="padding:12px 30px 0;">' in html
                or '<tr><td style="padding:14px 30px 0;">' in html), f"{rel} 头图下方间隙未收到 12/14px"


def test_a159_report_spacing_single_source():
    """A159（2026-12-09 用户实机反馈）三层链路锁定，防重算/同步回退：
       1) 生成源外层 table 带 data-hd-report="weather" 标记；
       2) 主题单一源 report_theme.py 的 CSS（A161 居中版）：实况条 padding 22/22、
          戳 padding-top 14、table padding-top 2（+卡内spacer12=14），限定 weather 不污染其他页；
       3) 两份定稿 HTML 的 CSS 与标记、戳 id 三处齐全且一致。
    """
    theme = (ROOT / "backend/scripts/shared/report_theme.py").read_text(encoding="utf-8")
    gen = (ROOT / "backend/scripts/weather/weather_report_html.py").read_text(encoding="utf-8")
    stamp = (ROOT / "backend/scripts/shared/stamp_update_time.py").read_text(encoding="utf-8")
    assert 'data-hd-report="weather"' in gen, "天气生成源缺报告标记，重算后专属 CSS 会失效"
    assert 'body>div#hd-live-strip{margin-top:14px!important;padding:22px 14px 22px!important;}' in theme, \
        "主题单一源缺实况条框内上下居中（padding 22/22）"
    assert 'body>div#hd-stamp{padding:6.5px 14px 6.5px!important;}' in theme, \
        "主题单一源缺更新时间戳 padding-top 14（居中）"
    assert 'body>table[data-hd-report="weather"]{padding-top:2px!important;}' in theme, \
        "主题单一源缺 weather 专属 table 间隙 2（2+spacer12=14，或污染了其他报告）"
    assert "body>table{" not in theme, "不得用全局 body>table 规则（会改 ETF/机票，用户已认可未动）"
    assert '<div id="hd-stamp"' in stamp, "戳生成源缺 id，CSS 选择器落空"
    for rel in ("backend/data/reports/weather.html", "app/app/src/main/assets/reports/weather.html"):
        html = (ROOT / rel).read_text(encoding="utf-8")
        assert 'id="hd-stamp"' in html, f"{rel} 缺戳 id"
        assert 'data-hd-report="weather"' in html, f"{rel} 缺报告标记"
        assert 'padding:22px 14px 22px!important' in html, f"{rel} 缺实况条框内居中 CSS"
        assert 'body>div#hd-stamp{padding:6.5px 14px 6.5px!important;}' in html, f"{rel} 缺戳居中 CSS"
        assert 'padding-top:2px!important' in html, f"{rel} 缺 weather table 间隙 CSS"
        assert 'body>table[data-hd-report="weather"]{padding-top:2px!important;}' in html, f"{rel} 缺 table 间隙 CSS"
    # 两份定稿的 A159 排版片段必须一致（时间戳本身可以不同，防只改一份导致预览≠实机）。
    import re
    def _layout(rel):
        s = (ROOT / rel).read_text(encoding="utf-8")
        return [re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", "<STAMP>", ln)
                for ln in s.splitlines()
                if "hd-live-strip" in ln or "hd-stamp" in ln or "data-hd-report" in ln]
    assert _layout("backend/data/reports/weather.html") == \
           _layout("app/app/src/main/assets/reports/weather.html"), \
        "两份天气报告的 A159 排版片段不一致——预览与实机将再次分离"


def test_a62_bar_chart_adaptive_value_labels():
    """A62 行为断言：直接调用真实渲染函数，不读源码文本。

    2026-11-30 绞杀榕把 bar_chart 拆到 chart_parts.py 后，
    原来的 `assert "def bar_chart" in SRC` 会误报——这正是静态断言的脆弱性。
    改成验证真实 HTML 输出：高柱数值在柱内、矮柱在柱顶、整数不带小数点。
    """
    import sys
    sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
    import chart_parts

    assert chart_parts.INSIDE_MIN == 30, "柱高阈值必须为 30px（用户拍板）"
    # A90（2026-12-01 用户拍板）：浅色柱子里浅灰数字看不清 → 改深灰 #2C3630。
    # 深底/深柱上深灰会隐形，故按柱色自适应：浅柱深灰、深柱浅灰、矮柱柱顶浅灰。
    assert chart_parts.VALUE_INK == "#2C3630", "浅柱数值色必须是深灰（A90）"
    assert chart_parts.LIGHT_INK == "#C4D0D9", "深柱数值色必须保留浅灰（A90 深底可读）"
    assert chart_parts._contrast_text("#9FE1CB") == "#2C3630", "浅柱数值应为深灰（A90）"
    assert chart_parts._contrast_text("#4f46e5") == "#C4D0D9", "深柱数值应为浅灰（A90）"

    # 高柱：浅柱内数值深灰、带 keep 哨兵，且在 height 留白之后
    tall = chart_parts.bar_chart([(8, 23.0)], 12, 24, lambda v: "#9FE1CB")
    assert "color:/*hd:keep*/#2C3630" in tall, "浅色高柱数值未用深灰（A90）"
    assert ">23</div>" in tall, "高柱数值缺失或格式不对"
    # 柱内留白 = 柱高 - 13px（数值区），按实际算出的柱高算，不硬编码具体像素
    import re
    m = re.search(r'height:(\d+)px;background:#9FE1CB.*?height:(\d+)px;font-size:1px', tall)
    assert m and int(m.group(1)) - int(m.group(2)) == 13, "柱内数值缺 13px 顶部留白"

    # 矮柱：v≈vmin → h=10px，数值必须在柱顶（A81 浅灰字、在 background div 之前）
    short = chart_parts.bar_chart([(8, 12.0)], 12, 24, lambda v: "#993C1D")
    # A86/A90：数值色前有 /*hd:keep*/ 哨兵（防 retheme 洗黑）；矮柱柱顶在深底上保持浅灰
    assert "color:/*hd:keep*/#C4D0D9;text-align:center" in short, "矮柱柱顶浅灰数值缺失（A81/A86/A90）"
    assert short.index(">12</div>") < short.index("background:#993C1D"), "矮柱数值必须在柱顶"

    # A81：一律四舍五入到个位，绝不显示小数（手机窄屏每格约 20px 放不下 18.1）
    assert ">23</div>" in chart_parts.bar_chart([(8, 23)], 12, 24, lambda v: "#9FE1CB")
    assert ">24</div>" in chart_parts.bar_chart([(8, 23.5)], 12, 24, lambda v: "#9FE1CB"), \
        "23.5 应四舍五入为 24，不许保留小数"
    assert ".5" not in chart_parts.bar_chart([(8, 23.5)], 12, 24, lambda v: "#9FE1CB")
    assert "<table" in tall, "必须用 inline table（QQ 邮箱剥 style）"

    # 主文件保留接缝与调用点（只锁结构，不锁渲染细节）
    assert "from chart_parts import bar_chart" in SRC, "主文件缺 re-export 接缝"
    assert SRC.count("bar_chart(") >= 5, "至少一个柱状图没走 bar_chart"


def test_a63_uv_fallback_from_cache():
    assert "def fill_bm_gaps_from_cache" in SRC, "缺 best_match 单源缓存补洞函数"
    assert "fill_bm_gaps_from_cache(raw, CACHE)" in SRC, "补洞函数未在 load_pair 调用"
    # 只补缺失：已有非 None 值的列必须跳过，绝不覆盖
    assert "if col and any(x is not None for x in col):" in SRC, "补洞会覆盖有值列（风险）"
    # 按时间对齐而非按下标，避免日期错位
    assert "aligned = _align_series(cached, times, v)" in SRC, "补洞未按时间对齐"
    # UV 属于 best_match 单源字段，必须在补洞范围内
    bm_vars = SRC.split("BM_VARS = [", 1)[1].split("]", 1)[0]
    assert "uv_index" in bm_vars, "UV 不在补洞的单源字段里"


def test_a64_weather_twice_daily_no_extra_push():
    # 20:00 天气整页刷新 cron（UTC 12:00）必须接入天气分支
    assert "'0 12 * * *'" in WF, "缺北京 20:00 天气刷新 cron"
    assert "'0 12 * * *') echo \"id=weather\"" in WF, "20:00 cron 未映射到 weather 任务"
    # 08:35 那次由 scheduled 的 weather_daily 负责（通知已归云端，A58）
    # A68：按 JSON 语义断言，不认文本格式——APP 同步写成紧凑格式（"cron":"35 8 * * *"）
    # 曾让本守卫误报红灯，而真正的问题（丢 watchdog/改工程字段）反而漏检。
    # 格式差异交给 tools/check_cloud_tasks.py 的语义比对，这里只查天气任务配置本身。
    _tasks = {t["id"]: t for t in json.loads(TASKS)["tasks"]}
    assert _tasks.get("weather_daily", {}).get("cron") == "35 8 * * *", "08:35 天气任务丢失或被改"
    assert json.loads(TASKS)["defaults"]["notify"] is True, "云端任务通知被关（违反 A58）"
    # 本 workflow 全程不发信不写通知：天气步骤不得带 --send
    weather_block = WF.split("Refresh weather report", 1)[1].split("Refresh ETF report", 1)[0]
    assert "--send" not in weather_block, "20:00 天气刷新带 --send 会多弹一次"
    assert "append_notice" not in WF and "push_phone_notice" not in WF, "刷新 workflow 不得写通知"


def test_a86_value_labels_survive_retheme():
    """A86（2026-12-01 二次修复）：A81 改了浅柱深字，但用户实测柱内数字仍黑。
    真根因：mailkit.retheme() 按 ROLE_MAP 把 #FFFFFF（深柱白字）换成 #1D2429
    （近黑 bg_card）——20 处深墨绿没被换、33 处白字全被洗黑。
    修法：数值色加 /*hd:keep*/ 哨兵，retheme 显式跳过。
    本测试直接跑渲染→换肤全链路，验证数值色不被洗黑（行为断言非文本断言）。"""
    import re
    import sys
    sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
    sys.path.insert(0, str(ROOT / "backend/scripts/rebuild/guard"))
    import chart_parts
    import mailkit

    raw = chart_parts.bar_chart(
        [(8, 23.0), (9, 21.0), (10, 12.0)], 12, 24,
        lambda v: "#9FE1CB" if v > 20 else "#993C1D")
    themed = mailkit.retheme(raw, 'ink')
    values = re.findall(
        r'font-weight:700;color:(#[0-9A-Fa-f]{6});text-align:center;">([^<]+)</div>',
        themed)
    assert values, "换肤后找不到柱状图数值标签"
    # A90：浅柱深灰、深柱浅灰，换肤后必须仍按柱色自适应，不许被洗成近黑。
    expected = ['#2C3630', '#2C3630', '#C4D0D9']  # 浅柱/浅柱/矮柱柱顶(深底)
    assert [c for c, _ in values] == expected, \
        "数值色未按 A90 自适应浅柱深灰/深底浅灰，或被换肤洗黑：%s" % values
    assert "#1D2429" not in themed, "柱状图 HTML 里出现近黑 #1D2429（被洗黑）"
    assert "#FFFFFF" not in themed, "柱状图仍有白色数值"
    assert chart_parts.KEEP == "/*hd:keep*/", "retheme 保留哨兵常量被改"


def test_advice_card_final_layout_single_source():
    """A171（2026-12-10 用户实机反馈）：标签移到右上角并略缩小，标题加粗放大。
       标签 14px/3x9 + top:10px；标题 16px/800；正文14/说明11；图标36/列宽62不变。
       生成源 + 两份 finalize HTML 必须一致，防止实机拿到旧排版。
    """
    gen = (ROOT / "backend/scripts/weather/weather_report_html.py").read_text(encoding="utf-8")
    # 生成源（浅色原始色）
    for tok in ('width="62"', 'padding:14px 8px 14px 14px', 'font-size:36px;line-height:1.1',
                'position:relative;padding:13px 14px 14px 0',
                'font-size:16px;font-weight:800;color:#1f2a37;padding-right:80px;',
                'position:absolute;right:14px;top:10px;',
                'padding:3px 9px;border-radius:999px',
                'font-size:14px;line-height:1.2;font-weight:700;white-space:nowrap',
                'font-size:14px;font-weight:700', 'font-size:11px;color:#7b8794'):
        assert tok in gen, f"生成源缺最终样式令牌：{tok}"
    # 只看 card() 函数体：徽章不应再占标题行右列（须绝对定位右上角）
    card_body = gen[gen.index("def card("):gen.index("def wind_chill_offset")]
    assert 'align="right"' not in card_body, "card() 徽章不应再占标题行右列（须绝对定位右上角）"
    # 两份 finalize HTML（深色换肤后）
    for rel in ("backend/data/reports/weather.html", "app/app/src/main/assets/reports/weather.html"):
        html = (ROOT / rel).read_text(encoding="utf-8")
        assert html.count('width="62"') == 3, f"{rel} 三张建议卡图标列宽应为62"
        assert html.count('font-size:36px;line-height:1.1') == 3, f"{rel} 图标应36px×3"
        assert html.count('<td align="left" style="font-size:16px;font-weight:800;color:#E6EBE9;padding-right:80px;">') == 3, \
            f"{rel} 建议卡标题应16px/800×3"
        assert html.count('font-size:14px;font-weight:700;color:#E6EBE9;margin-top:8px;') == 3, \
            f"{rel} 建议卡正文应14px×3（按margin-top模式锁定，避免误计其他14px）"
        assert html.count('font-size:11px;color:#A8B5B4;margin-top:4px;') == 3, \
            f"{rel} 建议卡说明应11px×3（按margin-top模式锁定）"
        assert html.count('position:absolute;right:14px;top:10px;') == 3, \
            f"{rel} 徽章须绝对定位右上角×3"
        assert html.count('padding:3px 9px;border-radius:999px') == 3, f"{rel} 徽章应3x9×3"
        assert html.count('font-size:14px;line-height:1.2;font-weight:700;white-space:nowrap') == 3, f"{rel} 徽章应14px×3"


def test_a169_etf_stamp_gap_c_aligned():
    """A169（2026-12-10 用户拍板「ETF 间隙 C」）：戳后跟 wrap 的页上下间隙一致。

    只加相邻兄弟选择器规则，天气页戳后是 table 天然不受影响；全局 6.5/6.5 不删。
    三份定稿 HTML 必须都含新规则（靠重算注入），否则实机拿不到修复。
    """
    theme = (ROOT / "backend/scripts/shared/report_theme.py").read_text(encoding="utf-8")
    assert 'body>div#hd-stamp+.wrap{padding-top:0!important;}' in theme, \
        "主题单一源缺 ETF/机票 wrap 顶间隙归零规则"
    assert 'body>div#hd-stamp:has(+.wrap){padding:13px 14px 4px!important;}' in theme, \
        "主题单一源缺 ETF/机票戳 padding 13/4 规则"
    # 天气页规则必须仍在（不得为修 ETF 而删全局戳规则）
    assert 'body>div#hd-stamp{padding:6.5px 14px 6.5px!important;}' in theme, \
        "全局戳规则被删，天气页会回退"
    assert 'body>table[data-hd-report="weather"]{padding-top:2px!important;}' in theme, \
        "天气专属 table 间隙被删"


# ---- A302（2026-12-21）UV 全天 0 根治 + 天气端到端提速 ----
# 对象×层级×链路×边界：
#   对象：BM_VARS 4 个 best_match 单源字段（weather_code/pop/uv_index/wind_dir）
#   层级：workflow baseline 恢复 → 补洞函数 → 对齐函数 → 渲染
#   链路：scheduled 08:35 + refresh-report 20:00/dispatch 两条天气生成链路
#   边界：旧日期基线、同小时兜底、精确命中优先、有值列不覆盖、依赖快路径单一源
SCHED = (ROOT / ".github/workflows/scheduled.yml").read_text(encoding="utf-8")


def test_a302_both_weather_workflows_restore_baseline():
    """两条天气生成链路都必须恢复 wx_cache.baseline，行为一致，禁止只修一条。"""
    for name, wf in (("scheduled.yml", SCHED), ("refresh-report.yml", WF)):
        assert "wx_cache.baseline.json" in wf, \
            f"{name} 缺 wx_cache baseline 恢复——best_match 失败时补洞读不到（UV 全 0）"
        assert "wx_cache.json" in wf, \
            f"{name} 未把 baseline 恢复到运行期 CACHE 路径"


def test_a302_no_duplicate_apt_install_in_any_workflow():
    """A299 快路径单一源：任何 workflow 不得再无条件 apt-get update + pip install。"""
    for name in ("scheduled.yml", "refresh-report.yml", "build-apk.yml", "regression.yml"):
        wf = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
        assert "bash tools/ci_ensure_deps.sh" in wf, f"{name} 未走共用依赖快路径"
        assert "apt-get update -qq && sudo apt-get install" not in wf, \
            f"{name} 仍有独立 apt 安装（A302 实测 14.7s 浪费）"
    assert "pip install -q requests aiohttp akshare" not in SCHED, \
        "scheduled 重复 pip 安装复活"


def test_a302_align_series_hour_fallback_behavior():
    """行为断言：旧日期基线 + 今日 times，精确对齐 0 命中时按小时兜底填值。"""
    import sys
    sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
    import weather_data as wd
    today = [f"2026-12-21T{h:02d}:00" for h in range(24)]
    stale = {"hourly": {
        "time": [f"2026-11-28T{h:02d}:00" for h in range(24)],
        "uv_index": [float(h % 8) for h in range(24)],
    }}
    out = wd._align_series(stale, today, "uv_index")
    assert all(v is not None for v in out), \
        "旧日期基线按小时兜底失败——UV 会全天 0（A302 事故）"
    assert out[3] == 3.0 and out[12] == 4.0, f"同小时取值错误：{out[3]}/{out[12]}"


def test_a302_exact_match_wins_over_hour_fallback():
    """精确时间命中优先，不许被同小时的旧值覆盖。"""
    import sys
    sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
    import weather_data as wd
    times = ["2026-12-21T03:00"]
    doc = {"hourly": {
        "time": ["2026-11-28T03:00", "2026-12-21T03:00"],
        "uv_index": [3.0, 7.0],
    }}
    assert wd._align_series(doc, times, "uv_index") == [7.0], \
        "精确命中必须优先于按小时兜底"


def test_a302_fault_injection_old_align_would_fail():
    """故障注入证据：旧版 align（只有精确匹配）+ 旧日期缓存 → 全 None（证明兜底有实际价值）。"""
    import sys
    sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
    import weather_data as wd
    today = [f"2026-12-21T{h:02d}:00" for h in range(24)]
    stale = {"hourly": {
        "time": [f"2026-11-28T{h:02d}:00" for h in range(24)],
        "uv_index": [float(h % 8) for h in range(24)],
    }}
    m = {t: v for t, v in zip(stale["hourly"]["time"], stale["hourly"]["uv_index"])}
    naive = [m.get(t) for t in today]
    assert all(v is None for v in naive), "旧逻辑应全 None（证明兜底必要性）"
    assert not all(v is None for v in wd._align_series(stale, today, "uv_index")), \
        "真实实现必须补上"


def test_a302_fill_gaps_all_bm_vars_and_no_overwrite():
    """补洞覆盖 4 个 best_match 单源字段，行为断言只补缺失列、绝不覆盖有值列。"""
    import sys, tempfile, json, os
    sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
    import weather_data as wd
    src = (ROOT / "backend/scripts/weather/weather_data.py").read_text(encoding="utf-8")
    bm = src.split("BM_VARS = [", 1)[1].split("]", 1)[0]
    for v in ("weather_code", "precipitation_probability", "uv_index", "wind_direction_10m"):
        assert v in bm, f"{v} 不在补洞范围"
    assert "if col and any(x is not None for x in col):" in src, "有值列必须跳过"
    today = [f"2026-12-21T{h:02d}:00" for h in range(24)]
    good = [1.0] * 24
    raw = {"bm:ride": {"hourly": {"time": today, "uv_index": good}}}
    cache = {"bm:ride": {"hourly": {
        "time": [f"2026-11-28T{h:02d}:00" for h in range(24)],
        "uv_index": [5.0] * 24,
        "precipitation_probability": [60.0] * 24,
    }}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(cache, f)
        p = f.name
    try:
        wd.fill_bm_gaps_from_cache(raw, p)
        assert raw["bm:ride"]["hourly"]["uv_index"] == good, "有值列被覆盖"
        assert raw["bm:ride"]["hourly"]["precipitation_probability"][0] == 60.0, \
            "旧日期缺失列未按小时兜底补上"
    finally:
        os.unlink(p)

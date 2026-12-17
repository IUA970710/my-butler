# -*- coding: utf-8 -*-
"""A223 守卫：ETF 六图纵轴缩放双向行程 + 最新点右缘留白实测修复锁定。

用户实测反馈（2026-12-12）：
  1) 「纵轴缩放限制过重，缩和放行程太短」——旧 MIN=1.0 让放大方向完全失效；
     MAX=1.4 且 maxSpan=1+2×0.2 让缩小方向拖 240px 就打满。
  2) 「最新折线还是紧贴右侧边缘，这个功能实测没实现」——chartjs-plugin-zoom
     v2.2.0 的 category 轴 pan/zoom 硬钳 labels.length-1（源码 z.category：
     i=Math.min(i+s,o)，o=chart.getLabels().length-1），只配 limits.x.max
     对 category 轴完全无效（实测 zoomScale max=16 被钳回 n-1=14）。A221/A222
     headless 自检只查配置值没测实际 pan，故漏检。

本守卫锁死修复的四要素：①空 label 缓冲（唯一能让 category 轴越界的手段）；
②默认留白窗口（末点不贴右）；③纵轴双向范围放开；④双击纵轴贴右语义保留。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAKE = ROOT / "backend" / "scripts" / "rebuild" / "make_html.py"


def _src(p):
    return p.read_text(encoding="utf-8")


def test_blank_tail_is_the_real_category_axis_escape():
    """只有真加 label 才能让 category 轴 pan 越过末索引；limits 声明仍保留。"""
    src = _src(MAKE)
    assert "function withBlankTail(cfg,interactive)" in src, \
        "缺空 label 缓冲——category 轴 limits.x.max 实测被插件钳回 labels.length-1"
    assert "ETF_RIGHT_BLANK_MAX).fill('')" in src, "labels 尾部须补空字符串"
    assert "ds.data=ds.data.concat(blank())" in src, "各序列数据尾部须补 null 对齐"
    assert "cfg:withBlankTail(" in src, "三张图配置须经空 label 包装"
    assert src.count("cfg:withBlankTail(") >= 3, "flow/fusion/fin 三图都要补缓冲"
    # 成因注释必须留档，防止后来者误以为 limits.x.max 就够了
    assert "getLabels().length-1" in src, "须留档插件 category 轴硬钳根因"


def test_default_window_keeps_last_point_off_right_edge():
    """默认留白 4 根；跳到最新/复位缩放也回同一留白窗口。"""
    src = _src(MAKE)
    assert "ETF_DEFAULT_RIGHT_BLANK=4" in src, "默认留白常量须为 4"
    assert "const lastReal=total-1-ETF_RIGHT_BLANK_MAX;" in src, \
        "末真实点须扣掉空 label 数，否则 tooltip/缩放都落到空位"
    assert "function etfSnapX(ch,blank)" in src and "function etfDefaultXWindow(ch)" in src
    assert "etfDefaultXWindow(mChart)" in src, "建图后须应用默认留白窗口"
    assert "bindFootButton('mReset',()=>{if(mChart){try{etfDefaultXWindow(mChart);}" in src, \
        "复位缩放须回留白窗口，不能 resetZoom 拉回全量贴边"
    assert "const to=Math.min(total-1,lastReal+ETF_DEFAULT_RIGHT_BLANK)" in src, \
        "跳到最新也须留白，不能贴右缘"


def test_y_axis_zoom_travel_is_bidirectional_and_wide():
    """放大方向不能被钳死，缩小行程须明显大于旧 1.4 倍。"""
    src = _src(MAKE)
    assert "const ETF_MIN_Y_ZOOM=0.45" in src, "MIN 必须 <1，否则放大方向完全失效"
    assert "ETF_MAX_Y_ZOOM=2.2" in src, "MAX 旧 1.4 行程太短，须放开"
    assert "const shown=span*scale;" in src, \
        "不得再用 1+2×padding(1.4×) 硬顶把缩小行程压短"
    # 缓冲仍对齐黄金，确保灵敏度不失控
    assert "ETF_MAX_PADDING_RATIO=0.20" in src


def test_double_click_y_axis_still_snaps_to_right():
    """A216 拍板语义：双击纵轴 = 还原纵轴 + 最新点贴紧右缘。"""
    src = _src(MAKE)
    i = src.index("function bindYZAxis()")
    body = src[i:src.index("\n}", i)]
    assert "etfSnapToRight(mChart)" in body, "双击纵轴须贴回右缘"
    assert "mChart.resetZoom()" not in body, \
        "不得用 resetZoom（全量含空 label，末点反而不贴右）"
    assert "function etfSnapToRight(ch){ etfSnapX(ch,0); }" in src


def test_no_data_fabrication_in_blank_tail():
    """空 label 只补 null 占位，绝不伪造真实数值。"""
    src = _src(MAKE)
    i = src.index("function withBlankTail(")
    body = src[i:src.index("\n}", i)]
    assert "fill(null)" in body, "补位只能是 null"
    assert "fill(0)" not in body and "fill(rows" not in body, "禁止填 0 或复制数据伪造点位"

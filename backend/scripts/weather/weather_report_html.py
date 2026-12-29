#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天气报告 HTML 渲染层。

从 build_report.py 拆出（2026-12-01），只移动代码、不改业务逻辑。
"""
import datetime
import math
import weather_data as wd
from weather_data import (WMO, DIRS, ROUTE_OUT, ROUTE_BACK, WIND_AXIS_COS,
                          GLOBAL_MODELS, CHART_HOURS, RAIN_CODE, WEEK,
                          ERR_TEMP, ERR_RH, ERR_UV, POP_HIGH,
                          VENT_DZ_TEMP, VENT_DZ, DZ_TEMP, HOME_DZ)
from window_score import (day_stats, build_advice, pick_windows, cma_for,
                          is_source_conflict, model_precip_mm, avg_range, fmt,
                          rain_runs, ride_thermal, vent_block_code, dry_block_code, _col_aqi)
from chart_parts import bar_chart, _contrast_text  # noqa: F401

# ---------- 图表 ----------
def _lerp(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def _hex(rgb):
    return "#%02x%02x%02x" % rgb


def temp_color(v):
    t = max(0.0, min(1.0, (v - 12) / 10.0))
    if t < 0.6:
        return _hex(_lerp((96, 165, 250), (249, 115, 22), t / 0.6))
    return _hex(_lerp((249, 115, 22), (239, 68, 68), (t - 0.6) / 0.4))


def rh_color(v):
    t = max(0.0, min(1.0, (v - 45) / 25.0))
    return _hex(_lerp((186, 230, 253), (2, 132, 199), t))


def uv_color(v):
    t = max(0.0, min(1.0, v / 8.0))
    if t < 0.4:
        return _hex(_lerp((163, 230, 53), (250, 204, 21), t / 0.4))
    if t < 0.75:
        return _hex(_lerp((250, 204, 21), (249, 115, 22), (t - 0.4) / 0.35))
    return _hex(_lerp((249, 115, 22), (168, 85, 247), (t - 0.75) / 0.25))


def wind_color(v):
    t = max(0.0, min(1.0, v / 30.0))
    return _hex(_lerp((165, 243, 252), (8, 145, 178), t))


def pop_color(v):
    t = max(0.0, min(1.0, v / 100.0))
    return _hex(_lerp((226, 232, 240), (79, 70, 229), t))


def beaufort(kmh):
    th = [1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118]
    for i, t in enumerate(th):
        if kmh < t:
            return i
    return 12


def card(state, icon, title, main_txt, sub_txt):
    """单列两栏建议卡（邮件客户端唯一可靠布局：inline style + table）。

    2026-11-26 事故根因：旧版把三张卡做成 <td width="33.33%"> 三等分并排，
    手机窄屏上图标/标题/徽章全挤在左侧 1/3、右侧大片空白。昨天所谓"修好"
    只是往 <style> 里写了 grid 两栏规则 —— 但 QQ 邮箱/微信会整段剥离 <style>，
    所以邮件里从未生效，用户今天再次反馈。治本：模板本身用内联样式直接输出
    "整行卡片 + 左图标列 + 右内容列"，不依赖任何 <style>/媒体查询，邮件必现。
    返回 <tr>，三张卡由调用方逐行拼装，各自占满宽度。
    """
    if state == "warn":
        bg, tx, badge = "#fff7e6", "#b45309", "谨慎"
    elif state:
        bg, tx, badge = "#e7f8f0", "#0b9d6d", "适宜"
    else:
        bg, tx, badge = "#fdecec", "#d94848", "不建议"
    return (
        '<tr><td style="padding:0 0 10px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="border-collapse:separate;border:1px solid #edf1f6;border-radius:12px;'
        'background:#fbfdff;">'
        '<tr>'
        # 左列：图标（L 版：36px，列宽 62，右侧留 8px 间距，杜绝图文遮挡）
        '<td width="62" valign="top" style="padding:14px 8px 14px 14px;">'
        f'<div style="font-size:36px;line-height:1.1;">{icon}</div>'
        '</td>'
        # 右列：标题加粗放大；徽章移到右上角并缩小，避免压住主文案/说明（A171）。
        '<td valign="top" style="position:relative;padding:13px 14px 14px 0;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        f'<td align="left" style="font-size:16px;font-weight:800;color:#1f2a37;padding-right:80px;">{title}</td>'
        '</tr></table>'
        f'<span style="position:absolute;right:14px;top:10px;'
        f'display:inline-block;padding:3px 9px;border-radius:999px;background:{bg};'
        f'color:{tx};font-size:14px;line-height:1.2;font-weight:700;white-space:nowrap;">{badge}</span>'
        f'<div style="font-size:14px;font-weight:700;color:#0f172a;margin-top:8px;'
        f'line-height:1.4;word-break:break-word;">{main_txt}</div>'
        f'<div style="font-size:11px;color:#7b8794;margin-top:4px;line-height:1.5;'
        f'word-break:break-word;">{sub_txt}</div>'
        '</td></tr></table></td></tr>'
    )


def wind_chill_offset(wind):
    """骑行自身产生约 15-20 km/h 相对风速，环境风越大体感越低。"""
    if wind is None:
        return 0.0
    if wind >= 28:
        return 3.5
    if wind >= 22:
        return 2.5
    if wind >= 16:
        return 1.5
    if wind >= 10:
        return 0.8
    return 0.0


def clothing(feel, night, wind=None):
    if feel is None:
        return "短裤", "白色长袖透气", "起步穿着，骑热可脱", "半指透气手套", "白色（无灯）"
    eff = feel - wind_chill_offset(wind)
    if eff < 12:
        pants, jersey, glove, coat = "加绒长裤", "白色长袖透气", "保暖手套", "全程穿着"
    elif eff < 16:
        pants, jersey, glove, coat = "加绒长裤", "白色长袖透气", "保暖手套", "全程穿着（骑热可敞开）"
    elif eff < 20:
        pants, jersey, glove, coat = "短裤", "白色长袖透气", "半指透气手套", "起步穿着，骑热可脱"
    elif eff < 24:
        pants, jersey, glove, coat = "短裤", "白色短袖", "半指透气手套", "可脱，备着防凉"
    else:
        pants, jersey, glove, coat = "短裤", "白色短袖", "半指透气手套", "可不带"
    helmet = "黑色（带夜灯）" if night else "白色（无灯）"
    return pants, jersey, coat, glove, helmet


def rng(v, err, unit="", digits=1):
    """把点估计变成区间文本。"""
    if v is None:
        return "-"
    return f"{v - err:.{digits}f}~{v + err:.{digits}f}{unit}"


def run_label(r):
    return f"{r[0]:02d}:00–{r[1]:02d}:00"


def pop_text(risk):
    """推荐窗口必须自带降水概率，不能再出现"推荐了却完全不提概率"。"""
    if not risk:
        return "降水概率 —"
    bits = []
    if risk.get("pop") is not None:
        bits.append(f"降水概率 {risk['pop']:.0f}%")
    if risk.get("nmod"):
        bits.append(f"{risk['nmod']}/{len(GLOBAL_MODELS)} 模式报雨")
    if risk["level"] == "high":
        bits.append("风险高")
    elif risk["level"] == "mid":
        bits.append("有风险")
    return " · ".join(bits) if bits else "降水概率 —"


# ---------- 风向 / 空气质量 / 降水时段 ----------
def dir_name(d):
    if d is None:
        return "-"
    return DIRS[int(((d + 22.5) % 360) // 45) % 8]


def wind_route(wind_dir, spd):
    """返回 (去程, 返程, 建议)；偏离主轴向的归为侧风。"""
    if wind_dir is None or spd is None:
        return None

    def tag(bearing):
        c = math.cos(math.radians(bearing - wind_dir))
        if c >= WIND_AXIS_COS:
            return "顶风"
        if c <= -WIND_AXIS_COS:
            return "顺风"
        return "侧风"

    o, b = tag(ROUTE_OUT), tag(ROUTE_BACK)
    if o == "顶风":
        advice = "先顶风出去、回程顺风，体力分配更合理"
    elif o == "顺风":
        advice = "去程轻松，回程顶风，注意预留体力"
    else:
        advice = "以侧风为主，沿海路段留神阵风扰动"
    return o, b, advice


def aqi_level(v):
    """US AQI 分级（阈值与国内 AQI 分级一致）。"""
    if v is None:
        return "-", "#7b8794"
    if v <= 50:
        return "优", "#0b9d6d"
    if v <= 100:
        return "良", "#2f6fb3"
    if v <= 150:
        return "轻度污染", "#b45309"
    if v <= 200:
        return "中度污染", "#c2410c"
    return "重度污染", "#991b1b"

def rain_text(pts):
    runs = rain_runs(pts)
    if not runs:
        return "全天无降水"
    names = {p[5] for p in pts if p[5] is not None and p[5] >= RAIN_CODE}
    txt = "、".join(f"{a:02d}–{b:02d} 时" for a, b in runs)
    label = WMO.get(max(names), "") if names else ""
    return f"{txt}（{label}）" if label else txt


def sun_protection_tip(uv):
    """紫外线只作防晒提醒，不影响窗口选择。缺数据不误报；按强度分级给可行动建议。"""
    if uv is None:
        return ""
    if uv >= 8:
        return "紫外线很强，涂防晒+遮阳帽，避开直晒"
    if uv >= 6:
        return "紫外线强，建议涂防晒"
    if uv >= 3:
        return "紫外线中等，可涂防晒"
    return ""


def headline(wdesc, ride_ok, best, drys, vents, conflict=False):
    """置顶一句话结论。"""
    parts = []
    if ride_ok and best:
        parts.append(f"{wdesc}，{fmt(best[1])}–{fmt(best[2])} 最适合骑行")
        if conflict:
            parts.append("但台站报雨，出发前先看雷达")
        elif best[5]["level"] != "low":
            parts.append(f"该窗口降水概率 {best[5]['pop']:.0f}%")
    else:
        parts.append("今天不宜骑行")
    if drys:
        parts.append("被子谨慎，台站报雨" if conflict else "被子可晒")
    else:
        parts.append("被子别晒")
    if vents:
        parts.append(f"{run_label(vents[0])} 可开窗")
    else:
        parts.append("不开窗")
    return "；".join(parts)


def aqi_stats(h, date):
    """返回 (白天均值, 峰值, 峰值对应小时)；无数据返回 (None, None, None)。"""
    idx = {t: i for i, t in enumerate(h["time"])}
    vals = []
    for hh in range(7, 21):
        i = idx.get(f"{date}T{hh:02d}:00")
        if i is None:
            continue
        v = h.get("us_aqi", [None] * len(h["time"]))[i]
        if v is not None:
            vals.append((hh, v))
    if not vals:
        return None, None, None
    peak = max(vals, key=lambda x: x[1])
    return sum(v for _, v in vals) / len(vals), peak[1], peak[0]


def outlook_rows(ride_h, date):
    """未来 3 天窗口一览：[(日期, 周几, 天气, 最佳窗口, 气温, 风, 是否可行), ...]"""
    out = []
    d0 = datetime.date.fromisoformat(date)
    for k in (1, 2, 3):
        d = (d0 + datetime.timedelta(days=k)).isoformat()
        pts = day_stats(ride_h, d)
        if not pts:
            continue
        adv = build_advice(pts)
        best, _second, _c = pick_windows(ride_h, d)
        near = min(pts, key=lambda p: abs(p[0] - 13))
        ok = adv["ride_ok"] and best is not None
        win = f"{fmt(best[1])}–{fmt(best[2])}" if ok else "不宜"
        # 用户 12-21 反馈：窗口后附裸百分比（如 08:30–10:00·2%）无法理解，去掉。
        temps = [p[1] for p in pts]
        winds = [p[6] for p in pts]
        out.append({
            "date": d,
            "week": WEEK[datetime.date.fromisoformat(d).weekday()],
            "desc": WMO.get(near[5], "多云"),
            "win": win,
            "temp": f"{min(temps):.0f}–{max(temps):.0f}℃",
            "wind": f"{max(winds):.0f} km/h",
            "ok": ok,
        })
    return out


def gd_display(date, ride_h, home_h):
    """整理广东气象基准的展示数据；无基准时返回 None。

    只做展示与交叉验证，不参与任何评分（评分算法是红线，保持不动）。
    返回的 aqi 优先取 GD121（实测与小程序逐字一致），逐时对照供人工观察。
    """
    gd = wd.LAST_GD
    if not gd or not (gd.get("ride") or gd.get("home")):
        return None
    ride = gd.get("ride") or {}
    home = gd.get("home") or {}
    aqi = home.get("aqi") or ride.get("aqi") or {}
    if aqi.get("us_aqi") is None:
        aqi = None
    minute_summary = (home.get("minute_summary") or ride.get("minute_summary") or "")

    # 逐时对照：当天 06-22 时，GD121 逐时 vs 本模型（Open-Meteo）同小时
    om_idx = {t: i for i, t in enumerate(ride_h["time"])}
    gd_map = {}
    for src in (ride, home):
        for x in src.get("hourly") or []:
            if x.get("time") and x["time"].startswith(date):
                hh = int(x["time"][11:13])
                # 骑行点优先用 ride，居家对照用 home 分开存
                gd_map.setdefault("ride" if src is ride else "home", {})[hh] = x
    rows = []
    for hh in CHART_HOURS:
        i = om_idx.get(f"{date}T{hh:02d}:00")
        if i is None:
            continue
        g = (gd_map.get("ride") or {}).get(hh)
        if not g or g.get("temp") is None:
            continue
        rows.append({
            "h": hh,
            "gd_t": g.get("temp"), "om_t": ride_h["temperature_2m"][i],
            "gd_rh": g.get("rh"), "om_rh": ride_h["relative_humidity_2m"][i],
            "gd_aqi": g.get("aqi"), "om_aqi": ride_h.get("us_aqi", [None] * len(ride_h["time"]))[i],
            "gd_code": g.get("code_text"),
        })
    return {
        "aqi": aqi, "minute_summary": minute_summary,
        "now_ride": ride.get("now") or {}, "now_home": home.get("now") or {},
        "rows": rows,
        "station_ride": (ride.get("now") or {}).get("station", ""),
        "station_home": (home.get("now") or {}).get("station", ""),
        "fetched_at": gd.get("fetched_at", ""),
    }


def outlook_html(rows):
    """未来 3 天窗口：手机优先，改成"每天一块"竖排，不再用 5 列表格。

    原来 5 列在 390px 手机上每列只有 ~60px，"16:30–18:00" 会被折成三行。
    现在每天两块信息：左日期+天气、右窗口（加粗），第二行小字给气温与风。
    """
    if not rows:
        return ""
    blocks = ""
    for i, r in enumerate(rows):
        d = datetime.date.fromisoformat(r["date"])
        color = "#0f172a" if r["ok"] else "#b44040"
        border = "" if i == len(rows) - 1 else "border-bottom:1px solid #eef2f7;"
        blocks += (
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:collapse;"><tr>'
            f'<td style="padding:10px 0;{border}">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td valign="top" style="font-size:13px;color:#7b8794;">'
            f'{d.month}月{d.day}日 周{r["week"]}'
            f'<span style="color:#b6c2d0;"> · </span>{r["desc"]}</td>'
            f'<td valign="top" align="right" style="font-size:14px;font-weight:700;'
            f'color:{color};white-space:nowrap;">{r["win"]}</td>'
            f'</tr></table>'
            f'<div style="font-size:12px;color:#9aa7b8;margin-top:3px;">'
            f'气温 {r["temp"]} · 风 {r["wind"]}</div>'
            f'</td></tr></table>')
    return (
        '<tr><td style="padding:20px 30px 0;">'
        '<div style="font-size:14px;font-weight:800;color:#0f172a;margin-bottom:8px;">'
        '未来 3 天窗口 <span style="font-size:12px;color:#9aa7b8;font-weight:400;">'
        '· 同样排除餐后 60 分钟缓冲</span></div>'
        '<div style="border:1px solid #edf1f6;border-radius:12px;padding:2px 14px;">'
        + blocks + '</div></td></tr>')


def build_html(date, ride_h, home_h, bias, bias_note, gd=None):
    pts = day_stats(ride_h, date)
    hpts = day_stats(home_h, date)
    if not pts or not hpts:
        raise SystemExit("no data for " + date)

    adv = build_advice(hpts)      # 居家：开窗 / 晾晒
    radv = build_advice(pts)      # 骑行点：骑行可行性
    best, second, cands = pick_windows(ride_h, date)

    temps = [p[1] for p in pts]
    rhs = [p[2] for p in pts]
    uvs = [p[3] if p[3] is not None else 0 for p in pts]
    winds = [p[6] for p in pts]
    gusts = [p[7] if p[7] is not None else 0 for p in pts]
    # 天气描述取最接近 13:00 的可用整点
    near = min(pts, key=lambda p: abs(p[0] - 13))
    wdesc = WMO.get(near[5], "多云")
    d = datetime.date.fromisoformat(date)
    title_date = f"{d.year}年{d.month}月{d.day}日 周{WEEK[d.weekday()]}"

    # 风向（取最佳窗口起始整点）与空气质量
    idx_all = {t: i for i, t in enumerate(ride_h["time"])}
    wdir = wspd = None
    if best:
        hi = idx_all.get(f"{date}T{int(best[1]):02d}:00")
        if hi is not None:
            wdir = ride_h["wind_direction_10m"][hi]
            wspd = ride_h["wind_speed_10m"][hi]
    wroute = wind_route(wdir, wspd)
    aqi_mean, aqi_peak, aqi_hour = aqi_stats(ride_h, date)
    # 空气质量以广东气象为基准（实测与小程序逐字一致）；Open-Meteo 作交叉验证
    aqi_basis = "Open-Meteo CAMS"
    if gd and gd.get("aqi") and gd["aqi"].get("us_aqi") is not None:
        aqi_peak = gd["aqi"]["us_aqi"]
        aqi_mean = aqi_peak            # 基准为实况值，无日内均值概念
        aqi_hour = None
        aqi_basis = "广东气象基准"

    # 台站交叉校验：全球模式对弱降水常漏报，台站报雨而模式全干时必须降级
    cma = cma_for(date)
    conflict = is_source_conflict(cma, pts, radv.get("nmod_max"))
    wdesc_show = f"{wdesc}（台站：{cma['day']}）" if conflict else wdesc

    # 骑行窗口
    if radv["ride_ok"] and best:
        bs, be, bavg, risk = best[1], best[2], best[3], best[5]
        b_feel = bavg["apparent_temperature"]
        b_temp = bavg["temperature_2m"]
        b_wind = bavg["wind_speed_10m"]
        thermal = ride_thermal(b_temp, b_feel, b_wind)
        if thermal and thermal["level"] == 0:
            # A317：低温一票否决——不下雨也不给绿章（中国气象局权威）
            ride_main = "不建议骑行"
            ride_sub = f"低温，骑行体感差（有效 {thermal['effective']:.0f}℃）"
            ride_ok, night = False, False
        else:
            ride_main = f"{fmt(bs)}–{fmt(be)}"
            observed_pollution = aqi_mean is not None and aqi_mean > 150
            ride_ok = "warn" if (risk["level"] != "low" or conflict or observed_pollution
                                 or (thermal and thermal["level"] == 1)) else True
            parts = [pop_text(risk)]
            # 卡上写谨慎/风险高时须说清真实原因：AQI>150时湿度51%不是风险来源。
            if observed_pollution:
                parts.append(f"空气污染（AQI {aqi_mean:.0f}），建议改室内或降低强度")
            elif risk.get("aqi") is not None and risk["aqi"] > 150:
                parts.append(f"空气污染（AQI {risk['aqi']:.0f}），建议改室内或降低强度")
            if conflict:
                parts.append(f"台站报{cma['day']}，模式偏干")
            if second:
                sec_txt = f"次选 {fmt(second[1])}–{fmt(second[2])}"
                if second[5].get("pop") is not None:
                    sec_txt += f"（{second[5]['pop']:.0f}%）"
                parts.append(sec_txt)
            # UV 只作提醒：不参与选窗口
            sun_tip = sun_protection_tip(bavg.get("uv_index"))
            if sun_tip:
                parts.append(sun_tip)
            # A317：风向/顺逆风说明并入骑行卡副文案（原现场要点卡已删）
            if thermal and thermal["level"] == 1:
                parts.append("偏冷，注意保暖")
            elif thermal and thermal["cool_tip"]:
                parts.append("偏凉，建议长袖防风")
            ride_sub = " · ".join(parts)
            night = be >= 17.7
    else:
        ride_main, ride_sub, ride_ok, night = "不建议骑行", "多雨或风况差", False, False
        b_feel = b_temp = b_wind = None

    # 开窗通风：原因取真实阻塞码；实况AQI>=150也否决，不能再落回“湿度偏高”。
    open_block = vent_block_code(hpts, aqi_mean)
    if open_block is None and adv["vents"]:
        v = adv["vents"]
        vr = avg_range(hpts, v[0][0], v[0][1], 2) or 0
        vw = avg_range(hpts, v[0][0], v[0][1], 6) or 0
        vpop = avg_range(hpts, v[0][0], v[0][1], 4) or 0
        open_main = " · ".join(run_label(r) for r in v)
        open_sub = f"空气/湿度/温度综合最优 1 小时 · 湿度 {vr:.0f}%、降水概率 {vpop:.0f}%，短时换气即可"
        open_ok = True
    else:
        open_ok = False
        if open_block in ("rain", "rain_risk"):
            open_main, open_sub = "不建议开窗", "有降水，通风意义不大"
        elif open_block == "pollution":
            open_main = "不建议开窗"
            if aqi_mean is not None and aqi_mean >= 150:
                open_sub = f"空气污染（AQI {aqi_mean:.0f}），开窗引入污染"
            else:
                hour_aqi = [a for a in (_col_aqi(h) for h in hpts if 7 <= h[0] <= 23) if a is not None]
                val = max(hour_aqi) if hour_aqi else 0
                open_sub = f"逐时空气污染（AQI 峰值 {val:.0f}），开窗引入污染"
        elif open_block == "humidity":
            open_main = "不建议开窗"
            open_sub = (f"室外湿度偏高（{adv['day_rh']:.0f}%），暂不建议开窗"
                        if adv["day_rh"] is not None else "室外湿度偏高，暂不建议开窗")
        elif open_block == "wind":
            open_main, open_sub = "不建议开窗", "室外风力过大，通风有安全风险"
        elif open_block == "data":
            open_main, open_sub = "不建议开窗", "逐时通风条件数据不足，暂不建议开窗"
        else:
            open_main, open_sub = "不建议开窗", "湿度、空气或风力等条件未同时达标，暂不建议开窗"

    # 晾晒被子：只有实际湿度>=75才可写湿度原因，实况AQI>150不得继续推荐晾晒。
    dry_block = dry_block_code(hpts, aqi_mean)
    if dry_block is None and adv["drys"]:
        r = adv["drys"][0]
        drh = avg_range(hpts, r[0], r[1], 2) or 0
        dpop = avg_range(hpts, r[0], r[1], 4) or 0
        dry_main = run_label(r)
        dry_sub = f"有日照、湿度 {drh:.0f}%、降水概率 {dpop:.0f}% · 晒完放凉再收，别马上叠"
        if conflict:      # 台站报雨时晾在外面的风险是实打实的，不能给"适宜"
            dry_ok = "warn"
            dry_sub += "，台站报雨，留意突然转雨"
        elif aqi_mean is not None and 100 < aqi_mean <= 150:
            # A304：轻度污染时污染物易附着被褥，降"谨慎"（>150 已在窗口门槛否决）
            dry_ok = "warn"
            dry_sub += "，空气轻度污染，留意浮尘附着"
        else:
            dry_ok = True
    else:
        dry_ok = False
        dry_main = "不建议晾晒"
        # A314b：UV>=2 是直射硬证据，任何「无直射/日照不足」文案都不得出现，
        # 即使天气码全 3（两源同阴时 reconcile 前提不成立）。判定层已否决
        # overcast，这里对 sunny 分支再做一次 UV 否决，双保险。
        uv_sun = adv.get("uv_max", 0) >= 2.0
        if adv["overcast"] and not uv_sun:
            dry_sub = "全天阴天，无直射日照"
        elif adv["dark_wet"] or adv["rain_hours"] > 0:
            dry_sub = "白天有降水，容易返潮"
        elif not adv["sunny"] and not uv_sun:
            dry_sub = "云量偏多，日照不足"
        elif dry_block == "pollution":
            dry_main = "不建议晾晒"
            if aqi_mean is not None and aqi_mean > 150:
                dry_sub = f"空气污染（AQI {aqi_mean:.0f}），污染物易附着被褥"
            else:
                hour_aqi = [a for a in (_col_aqi(h) for h in hpts if 10 <= h[0] <= 15) if a is not None]
                dry_sub = f"逐时空气污染（AQI 峰值 {max(hour_aqi or [0]):.0f}），污染物易附着被褥"
        elif dry_block == "humidity":
            dry_sub = (f"室外湿度偏高（{adv['day_rh']:.0f}%），不易晾干"
                       if adv["day_rh"] is not None else "室外湿度偏高，不易晾干")
        elif dry_block == "rain_risk":
            dry_sub = "降水概率偏高，暂不建议晾晒"
        elif dry_block == "rain":
            dry_sub = "白天有降水，容易返潮"
        elif dry_block == "sun":
            dry_sub = "云量条件不满足连续晾晒要求，暂不建议晾晒"
        elif dry_block == "persistence":
            dry_sub = "适宜时段不连续，未形成连续晾晒窗口"
        elif dry_block == "data":
            dry_sub = "逐时晾晒条件数据不足，暂不建议晾晒"
        else:
            dry_sub = "日照、湿度或空气条件未同时达标，暂不建议晾晒"

    # 现场要点（用户 12-21 反馈：置顶一句话结论与下方三张建议卡完全重复，已删）
    ride_rain = rain_text(pts)        # 骑行点
    home_rain = rain_text(hpts)       # 居家点
    # 两点天气码可能不同（best_match 分属不同格点），必须标明各自归属，否则
    # "降水 16–18 时" 与 "开窗 14–17 时" 摆在一起会自相矛盾
    rain_line = (ride_rain if ride_rain == home_rain
                 else f"骑行点 {ride_rain}；居家点 {home_rain}")
    if aqi_peak is not None:
        aqi_txt, aqi_color = aqi_level(aqi_peak)
        aqi_line = f"{aqi_peak:.0f} {aqi_txt}"
        if aqi_hour is not None:
            aqi_sub = f"（07–20 时均值 {aqi_mean:.0f}，峰值 {aqi_hour:02d} 时 · {aqi_basis}）"
        else:
            aqi_sub = f"（实况 · {aqi_basis}）"
        if aqi_peak >= 150:
            aqi_sub += "，污染偏重，建议缩短户外时长"
    else:
        aqi_txt, aqi_color, aqi_line, aqi_sub = "-", "#7b8794", "暂无数据", ""
    if wroute:
        o, b, adv_txt = wroute
        axis = f"全程{o}" if o == b else f"去程{o}、返程{b}"
        wind_line = f"{dir_name(wdir)}风 {wspd:.0f} km/h · {axis}"
        wind_sub = adv_txt
        # 用户 12-21：现场要点卡整块删除，风向/顺逆风信息并入骑行卡副文案（小字）。
        ride_sub += f" · {wind_line}"
        if wind_sub:
            ride_sub += f" {wind_sub}"
    else:
        wind_line, wind_sub = "风向数据缺失", ""

    # 台站口径单列，避免读者以为"阴"就等于"不下雨"
    if cma:
        cma_line = f"白天 {cma['day'] or '-'} / 夜间 {cma['night'] or '-'}，日降水 {cma['precip']:.1f} mm"
        pub = (cma.get("publish") or "")[11:16]
        cma_sub = f"（惠阳站 {pub} 发布，非模式推算）" if pub else "（惠阳站发布）"
        cma_color = "#b45309" if conflict else "#1f2a37"
    else:
        cma_line, cma_sub, cma_color = "暂无台站预报", "", "#1f2a37"

    def bullet(label, main_txt, sub_txt, color="#1f2a37"):
        sub_html = (f'<span style="font-weight:400;color:#9aa7b8;"> {sub_txt}</span>'
                    if sub_txt else "")
        return (f'<div style="font-size:12px;color:#7b8794;line-height:1.6;">'
                f'<span style="color:#9aa7b8;">{label}</span> '
                f'<span style="font-weight:700;color:{color};">{main_txt}</span>{sub_html}</div>')

    # 广东气象基准展示（实况直接作基准；9 楼开窗 / 高处 B（晾晒点）分别订正）
    gd_html = ""
    if gd:
        nr = gd.get("now_ride") or {}
        nh = gd.get("now_home") or {}

        def _fv(v, unit="", digits=1):
            return f"{v:.{digits}f}{unit}" if v is not None else "—"

        # 2026-11-28 用户口径：气温/湿度等其余数据取居家点(home)，风况取骑行点(ride)。
        # A335（2026-12-24 用户拍板）：风况优先对齐缤纷微天气小程序同款 Ra
        # windDirection + windPowerLevel；Ra 异常回退骑行点最近站点 sk_w（与小程序 JS 同链），
        # 再降级数值 sk_ss_wp → sk_wp（A278/A334 过滤链不动）。
        home_base = nh.get("temp")
        home_now = _fv(home_base, "℃")
        home_feel = _fv(nh.get("feel"), "℃")
        # A72：湿度以缤纷微天气小程序为准——weather_gd 归一化已改为 Ra nowWeather.humidity
        # （反编译小程序 H5 确认，直接读百分比字段，非露点反算）；Ra 失败时该字段回退 sk_h。
        _rh_mini = nh.get("rh_miniprogram")
        home_rh = _fv(_rh_mini if _rh_mini is not None else nh.get("rh"), "%", 0)
        # A335：保留「十分钟平均风 X.X m/s（N 级）」主显示，数值优先取小程序 Ra windSpeed，
        # 并列小程序原文 windDirection+windPowerLevel；Ra 异常回退最近站点数值 + sk_w 原文。
        ra_ms = nr.get("wind_miniprogram_ms")
        ra_txt = nr.get("wind_miniprogram")
        if ra_ms is not None:
            ten_min_txt = f"{ra_ms:.1f} m/s（{beaufort(ra_ms * 3.6)} 级）"
            if ra_txt:
                ten_min_txt += f" · {ra_txt}"
        else:
            ten_min = nr.get("wind_10m_avg_ms")
            if ten_min is None:
                ten_min = nr.get("wind_ms")
            ten_min_kmh = ten_min * 3.6 if ten_min is not None else None
            ten_min_txt = (f"{ten_min:.1f} m/s（{beaufort(ten_min_kmh)} 级）"
                           if ten_min is not None else "—")
            st_txt = (nr.get("wind_text") or "").strip()
            if st_txt and st_txt != "—" and ten_min_txt != "—":
                ten_min_txt += f" · {st_txt}"
        # 居家地面实况 -> 高处 A（开窗点） / 高处 B（晾晒点）垂直订正
        home_9f = _fv(home_base + VENT_DZ_TEMP, "℃") if home_base is not None else "—"
        home_22f = _fv(home_base + DZ_TEMP, "℃") if home_base is not None else "—"
        minute = gd.get("minute_summary") or ""

        # 逐时交叉验证：气温/湿度差值（GD121 基准 - Open-Meteo 模型），只展示不评分
        rows = gd.get("rows") or []
        dts = [r["gd_t"] - r["om_t"] for r in rows
               if r.get("gd_t") is not None and r.get("om_t") is not None]
        drh = [r["gd_rh"] - r["om_rh"] for r in rows
               if r.get("gd_rh") is not None and r.get("om_rh") is not None]
        diff_txt = ""
        if dts:
            md = sum(dts) / len(dts)
            mr = sum(drh) / len(drh) if drh else None
            diff_txt = (f"白天 {len(dts)} 个整点：气温基准 − 模型 均值 {md:+.1f}℃"
                        + (f"，湿度 {mr:+.0f}%" if mr is not None else ""))
        station = gd.get("station_ride") or "广东气象自动站"

        gd_now_line = (
            f"<b style='color:#0f766e;'>居家点</b> 气温 {home_now}（体感 {home_feel}）· 湿度 {home_rh}<br>"
            f"<b style='color:#0f766e;'>骑行点</b> 十分钟平均风 {ten_min_txt}<br>"
            f"<b style='color:#0f766e;'>居家订正</b> 地面 {home_now} → 高处 A {home_9f} / 高处 B {home_22f}"
        )
        gd_html = (
            '<tr><td style="padding:12px 30px 0;">'
            '<div style="border:1px solid #cdeee8;border-radius:12px;padding:10px 14px;background:#f2fbf9;">'
            '<div style="font-size:12px;font-weight:700;color:#0f766e;margin-bottom:5px;">'
            '广东应急气象 · 实况基准 <span style="font-weight:400;color:#7b8794;">（小程序同款）</span></div>'
            f'<div style="font-size:12px;color:#1f2a37;line-height:1.7;">{gd_now_line}</div>'
            + (f'<div style="font-size:11px;color:#7b8794;margin-top:3px;">分钟降水：{minute}</div>' if minute else "")
            + (f'<div style="font-size:11px;color:#7b8794;margin-top:3px;">交叉验证：{diff_txt}</div>' if diff_txt else "")
            + f'<div style="font-size:10px;color:#9aa7b8;margin-top:4px;">最近站 {station} · 该源无紫外线，紫外线仍取 Open-Meteo</div>'
            '</div></td></tr>')

    # 用户 12-21：现场要点卡（降水/台站/风向/空气质量）整块删除——
    # 降水已在全天趋势图、空气质量已在顶部指标条、台站已在实况基准块，风向已并入骑行卡。
    points_html = ""

    # 源分歧：必须写明"为什么模式说没雨、台站说有雨"
    conflict_html = ""
    if conflict:
        # model_mm 在 is_source_conflict() 里是局部变量，build_html 作用域不可见；
        # 用公共函数就地重算，避免 conflict=True 分支抛 NameError 让整份报告生成失败。
        model_mm = model_precip_mm(pts)
        conflict_html = (
            '<tr><td style="padding:10px 30px 0;">'
            '<div style="background:#fff7e6;border-left:4px solid #f0a020;border-radius:0 10px 10px 0;'
            'padding:10px 14px;font-size:12px;color:#8a5300;line-height:1.6;">'
            f'<b>源分歧：</b>中央气象台惠阳站报今天{cma["day"]}（日降水 {cma["precip"]:.1f} mm），'
            f'而 6 个全球模式合计只有 {model_mm:.1f} mm。全球模式对零星小雨常报不出来，'
            '所以今天的窗口只能算"模式认为大概率不雨"，出门前请再看雷达回波。</div></td></tr>')

    bar_t = bar_chart([(p[0], p[1]) for p in pts], 12, 24, temp_color)
    bar_h = bar_chart([(p[0], p[2]) for p in pts if p[2] is not None], 45, 80, rh_color)
    uv_axis = max(6.5, (max(uvs) // 1) + 1)
    bar_u = bar_chart([(p[0], p[3] if p[3] is not None else 0) for p in pts], 0, uv_axis, uv_color)
    wind_axis = max(25, int(max(winds)) + 4)
    bar_w = bar_chart([(p[0], p[6]) for p in pts], 0, wind_axis, wind_color)
    bar_p = bar_chart([(p[0], p[4] if p[4] is not None else 0) for p in pts], 0, 100, pop_color)
    wmax = max(winds)
    gmax = max(gusts)
    # 十分钟平均风取自 gd 实况；若 gd 数据源不可用，主卡片回退到预报峰值风力，
    # 保证 ten_min_txt 在任何分支都已定义（否则 UnboundLocalError 让整份报告生成失败）。
    if not gd:
        ten_min_txt = f"{beaufort(wmax)} 级（预报）"
    wind_note = f"峰值 {wmax:.0f} km/h · 约 {beaufort(wmax)} 级 · 阵风 {gmax:.0f}"

    # 装备
    if b_feel is not None:
        pants, jersey, coat, glove, helmet = clothing(b_feel, night, b_wind)
        items = [
            ("👖", "骑行裤", pants, ""),
            ("👕", "骑行服", jersey, ""),
            ("🧥", "外套", "防风保暖外套", coat),
            ("🧤", "手套", glove, ""),
            ("🪖", "头盔", helmet, ""),
        ]
        cloth_html = ""
        for icon, name, val, sub in items:
            sub_html = (f'<div style="font-size:11px;color:#9aa7b8;margin-top:3px;">{sub}</div>'
                        if sub else "")
            cloth_html += (
                '<tr><td style="padding:0 0 8px;">'
                '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                'style="background:#f7fafd;border:1px solid #eaf1f8;border-radius:10px;">'
                '<tr>'
                f'<td width="44" align="center" style="padding:9px 0;font-size:17px;">{icon}</td>'
                '<td style="padding:9px 12px 9px 0;">'
                f'<div style="font-size:11px;color:#9aa7b8;">{name}</div>'
                f'<div style="font-size:14px;font-weight:700;color:#1f2a37;">{val}</div>'
                f'{sub_html}'
                '</td></tr></table></td></tr>')
        chill = wind_chill_offset(b_wind)
        chill_txt = f"（骑行相对风再降约 {chill:.0f}℃）" if chill > 0 else ""
        feel_line = (f'<div style="font-size:12px;color:#7b8794;margin-top:2px;">'
                     f'窗口内 体感 {rng(b_feel, ERR_TEMP, "℃")} · 气温 {rng(b_temp, ERR_TEMP, "℃")} '
                     f'· 风 {b_wind:.0f} km/h{chill_txt}</div>')
    else:
        cloth_html = ('<tr><td style="padding:8px 12px;background:#f7fafd;border-radius:10px;'
                      'color:#7b8794;font-size:13px;">今日不建议骑行，无需搭配</td></tr>')
        feel_line = ""

    rain_note = ""
    if not radv["ride_ok"]:
        rain_note = ('<div style="margin:12px 0 0;padding:11px 13px;border-radius:10px;background:#fdecec;'
                     'color:#b44040;font-size:12px;line-height:1.6;">今日降水概率高、路面湿滑，'
                     '骑行风险较大，建议改日或室内活动。</div>')
    elif any(p[5] is not None and p[5] >= RAIN_CODE for p in pts):
        rain_note = ('<div style="margin:12px 0 0;padding:11px 13px;border-radius:10px;background:#fff7ed;'
                     'color:#b45309;font-size:12px;line-height:1.6;">今日部分时段有弱降水，'
                     '装备中无雨具，出发前留意路面湿滑与溅水。</div>')

    bias_txt = f"气温 {bias['temp']:+.1f}℃ / 风速 ×{bias['wind']:.2f}（{bias_note}）"
    out_html = outlook_html(outlook_rows(ride_h, date))

    html = f'''<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>骑行 · 居家天气日报</title></head>
<body style="margin:0;padding:0;background:#eef2f7;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" data-hd-report="weather" style="background:#eef2f7;padding:22px 10px;">
<tr><td align="center">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#ffffff;border-radius:18px;overflow:hidden;box-shadow:0 8px 30px rgba(15,23,42,0.08);font-family:-apple-system,'PingFang SC','Microsoft YaHei',Arial,sans-serif;">
  <tr><td style="height:12px;background:#ffffff;"></td></tr>
  <tr><td bgcolor="#0ea5e9" style="background-color:#0ea5e9;background-image:linear-gradient(135deg,#0ea5e9 0%,#10b981 100%);padding:22px 30px 18px;color:#ffffff;">
    <div style="font-size:11px;letter-spacing:3px;opacity:.85;">RIDING &amp; HOME WEATHER</div>
    <div style="font-size:23px;font-weight:800;margin-top:8px;">骑行 · 居家天气日报</div>
    <div style="font-size:13px;opacity:.95;margin-top:10px;">{title_date} &nbsp;·&nbsp; 骑行点 / 居家点 &nbsp;·&nbsp; {wdesc_show}</div>
  </td></tr>
  {conflict_html}
  <tr><td style="padding:14px 30px 0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f6f9fc;border-radius:12px;">
      <tr>
        <td align="center" style="padding:11px 1px 6px;font-size:12px;color:#7b8794;">气温<br><b style="font-size:14px;color:#1f2a37;">{min(temps):.0f}–{max(temps):.0f}℃</b></td>
        <td align="center" style="padding:11px 1px 6px;font-size:12px;color:#7b8794;">湿度<br><b style="font-size:14px;color:#1f2a37;">{min(rhs):.0f}–{max(rhs):.0f}%</b></td>
        <td align="center" style="padding:11px 1px 6px;font-size:12px;color:#7b8794;">紫外线<br><b style="font-size:14px;color:#1f2a37;">{adv['uv_max']:.1f}</b></td>
      </tr>
      <tr>
        <td align="center" style="padding:2px 1px 11px;font-size:12px;color:#7b8794;">十分钟平均风<br><b style="font-size:14px;color:#1f2a37;">{ten_min_txt}</b></td>
        <td align="center" colspan="2" style="padding:2px 1px 11px;font-size:12px;color:#7b8794;">空气<br><b style="font-size:14px;color:{aqi_color};">{aqi_line.split(" ")[0]}</b> <span style="font-size:12px;color:{aqi_color};">{aqi_line.split(" ", 1)[1] if " " in aqi_line else ""}</span></td>
      </tr>
    </table>
  </td></tr>
  <tr><td style="padding:16px 25px 0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
      {card(ride_ok, "🚴", "骑行", ride_main, ride_sub)}
      {card(open_ok, "🪟", "开窗通风", open_main, open_sub)}
      {card(dry_ok, "☀️", "晾晒被子", dry_main, dry_sub)}
    </table>
  </td></tr>
  {points_html}
  {gd_html}
  <tr><td style="padding:22px 30px 0;">
    <div style="font-size:14px;font-weight:800;color:#0f172a;margin-bottom:4px;">全天趋势（06:00–22:00）</div>
    <div style="font-size:11px;color:#9aa7b8;margin-bottom:10px;">六模型中位数 · 已按惠阳站实况校正</div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-bottom:11px;">
      <div style="font-size:12px;font-weight:700;color:#f97316;margin-bottom:2px;">气温 ℃ <span style="font-weight:400;color:#9aa7b8;">· 误差 ±{ERR_TEMP}℃</span></div>{bar_t}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-bottom:11px;">
      <div style="font-size:12px;font-weight:700;color:#0284c7;margin-bottom:2px;">相对湿度 % <span style="font-weight:400;color:#9aa7b8;">· 误差 ±{ERR_RH}%</span></div>{bar_h}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-bottom:11px;">
      <div style="font-size:12px;font-weight:700;color:#a855f7;margin-bottom:2px;">紫外线指数 <span style="font-weight:400;color:#9aa7b8;">· 误差 ±{ERR_UV:.0f}</span></div>{bar_u}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;">
      <div style="font-size:12px;font-weight:700;color:#0e7490;margin-bottom:2px;">风速 km/h <span style="font-weight:400;color:#9aa7b8;">· {wind_note} · 误差 ±25%</span></div>{bar_w}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-top:11px;">
      <div style="font-size:12px;font-weight:700;color:#4f46e5;margin-bottom:2px;">降水概率 % <span style="font-weight:400;color:#9aa7b8;">· ≥{POP_HIGH}% 视为高风险 · 台站报雨而模式全干时会提示源分歧</span></div>{bar_p}
    </div>
  </td></tr>
  <tr><td style="padding:20px 30px 0;">
    <div style="font-size:14px;font-weight:800;color:#0f172a;margin-bottom:10px;">骑行装备 <span style="font-size:11px;color:#9aa7b8;font-weight:400;">· 按最佳窗口体感搭配</span></div>
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cloth_html}</table>
    {feel_line}
    {rain_note}
  </td></tr>
  {out_html}
  <tr><td style="height:26px;"></td></tr>
</table>
</td></tr></table>
</body></html>'''
    return html

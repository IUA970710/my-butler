#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build an HTML riding + home weather report and optionally email it.

数据层说明（2026-11 二次核实）
------------------------------
1. 分模型并发取数：Open-Meteo 把多个模型塞进一个请求时，服务端要串行算全部模型，
   7 模型 × 13 变量实测 37~44s。拆成单模型请求并发后，8 个请求墙钟约 6s。
2. 只有 6 个全球模型（0.25° 网格）在两站点间返回完全相同的值（实测差 0.0），
   因此只按骑行点取一次，居家中高层按气温直减率 -0.455℃（70m）换算，不再重复请求。
   但 best_match 用更细网格，两点会落到不同格点（实测温差 1.5℃、天气码差 48），
   所以 best_match 仍按站点分别取数——这是两站点间唯一的真实空间差异来源。
3. 连续量取 6 个全球模型的中位数；天气码 / 降水概率 / 紫外线 / 风向取该站点 best_match。
4. 实况校正：抓中央气象台惠阳站（VixPE）逐时观测估系统偏差，失败退回内置常量。
5. 降水与日照判断以 weather_code 为主；降水量另取 6 个全球模式，逐时统计"几个模式报雨"，
   作为降水一致度（rain_models），比单一 pop 字段可靠。
6. 台站交叉校验：nmc 的 predict.detail 给的是中央气象台本地网格的日预报（晴雨/气温/降水量）。
   全球模式对弱降水常报不出（实测 6 模式 0~0.9mm 而台站报"小雨"），因此台站报雨而模式全干时
   标记为源分歧，推荐窗口一律降级为"谨慎"，不出现"适宜"徽章。
7. 降水概率必须显式展示在推荐窗口上，且高概率窗口不得入选"干窗口"。
"""
import os
import json
import math
import time
import ssl
import argparse
import datetime
import statistics
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait

BASE = os.path.dirname(os.path.abspath(__file__))
import sys  # noqa: E402
sys.path.insert(0, BASE)
import send_mail  # noqa: E402
import weather_gd  # noqa: E402  广东应急气象基准适配器（只读、可降级）
# 2026-11-30 绞杀榕首块：柱状图纯渲染拆到 chart_parts.py，此处 re-export 保调用方不变
from chart_parts import bar_chart, _contrast_text  # noqa: E402,F401
# 2026-12-01 绞杀榕第二块：按职责拆到三个子模块，主文件 re-export 保调用方不变。
# 外部仍有 `import build_report as br`（remind.py / window_recheck.py / 守卫测试），
# 故被抽走的全部函数与常量必须在此重新导出。
import weather_data
from weather_data import (
    RIDE, HOME, HOME_VENT_ELEV, GLOBAL_MODELS, GLOBAL_VARS, BM_VARS, AQ_VARS,
    LAPSE, HOME_DZ, DZ_TEMP, DZ_PRESS, VENT_DZ, VENT_DZ_TEMP, VENT_DZ_PRESS,
    _TMP, CACHE, PLAN_PATH, MEALS, BUFFER, CHART_HOURS, WEEK, FORECAST_DAYS,
    ROUTE_OUT, ROUTE_BACK, WIND_AXIS_COS, DIRS, AQ_URL, DEFAULT_BIAS,
    ERR_TEMP, ERR_RH, ERR_UV, WMO, SUNNY_CODES, RAIN_CODE, POP_MID, POP_HIGH,
    MODELS_WET, CMA_RAIN_WORDS, HOUR_FALLBACK_VARS, NON_HOUR_FALLBACK_VARS,
    build_url, http_json, fetch_cma, fetch_all, _median_series, _align_series,
    _reference_times, fill_bm_gaps_from_cache, build_hourly, reconcile_bm_sources,
    estimate_bias, apply_bias, nowcast, load_pair,
)
from window_score import (
    _timescale, interp, band, band_soft, score_window, meal_ok, fmt, cma_for,
    model_precip_mm, is_source_conflict, window_risk, RISK_PENALTY, pick_windows,
    day_stats, avg_range, hour_runs, _trim_run, _pick_segments,
    _vent_hour_ok, _vent_hour_score, _dry_hour_ok, _dry_hour_score,
    vent_runs, dry_runs, rain_runs, build_advice, ride_thermal,
    vent_block_code, dry_block_code,
)
from weather_report_html import (
    _lerp, _hex, temp_color, rh_color, uv_color, wind_color, pop_color,
    beaufort, card, wind_chill_offset, clothing, rng, run_label, pop_text,
    dir_name, wind_route, aqi_level, rain_text, sun_protection_tip, headline,
    aqi_stats, outlook_rows, gd_display, outlook_html, build_html,
)

def save_plan(date, ride_h, home_h, gd=None):
    """把当天三类窗口判定结果落盘为快照，供到点复核对比。

    口径与 build_html 完全一致：骑行看 ride_h，开窗/晾晒看 home_h。
    写入失败不影响日报主流程（复核脚本会据 absence 自行降级）。
    """
    try:
        pts = day_stats(ride_h, date)
        hpts = day_stats(home_h, date)
        if not pts or not hpts:
            return None
        radv = build_advice(pts)      # 骑行可行性
        adv = build_advice(hpts)      # 居家：开窗 / 晾晒
        best, second, cands = pick_windows(ride_h, date)

        # 空气质量：以广东气象为基准，与报告展示口径一致
        aqi = None
        if gd and gd.get("aqi") and gd["aqi"].get("us_aqi") is not None:
            aqi = gd["aqi"]["us_aqi"]
        else:
            _am, _ap, _ah = aqi_stats(ride_h, date)
            aqi = _ap
        # 计划/报告/提醒同一真源：实况 AQI 高或逐时门槛全失败时必须写真实原因码。
        vent_block = vent_block_code(hpts, aqi)
        dry_block = dry_block_code(hpts, aqi)

        def ride_win(w):
            if not w:
                return None
            return {"start": round(w[1], 2), "end": round(w[2], 2),
                    "risk": w[5].get("level"), "pop": w[5].get("pop"),
                    "feel": round(w[3].get("apparent_temperature") or 0, 1),
                    "temp": round(w[3].get("temperature_2m") or 0, 1),
                    "wind": round(w[3].get("wind_speed_10m") or 0, 1)}

        # A317：冷热分级与报告同口径（气温+体感+NWS风寒三取最小），低温一票否决。
        bw = ride_win(best)
        thermal = ride_thermal(bw["temp"], bw["feel"], bw["wind"]) if bw else None
        cold_bad = bool(thermal and thermal["level"] == 0)
        ride_ok_final = bool(radv["ride_ok"] and best) and not cold_bad

        # A323：未来 3 天三项可行性快照（APP 执行提醒的单一真源）。
        # 沿用同一套 day_stats/build_advice/pick_windows/ride_thermal，不重复实现评分；
        # APP 据此判断"好天气窗口是否还够"，而不是周一就按周次数催办。
        outlook = []
        d0 = datetime.date.fromisoformat(date)
        for k in (1, 2, 3):
            d = (d0 + datetime.timedelta(days=k)).isoformat()
            rpts_f = day_stats(ride_h, d)
            hpts_f = day_stats(home_h, d)
            if not rpts_f or not hpts_f:
                continue
            fadv = build_advice(hpts_f)
            fradv = build_advice(rpts_f)
            fbest, _fsecond, _fc = pick_windows(ride_h, d)
            fbw = ride_win(fbest)
            fthermal = ride_thermal(fbw["temp"], fbw["feel"], fbw["wind"]) if fbw else None
            fcold = bool(fthermal and fthermal["level"] == 0)
            outlook.append({
                "date": d,
                "ride_ok": bool(fradv["ride_ok"] and fbest) and not fcold,
                "vent_ok": bool(fadv["vents"]),
                "dry_ok": bool(fadv["drys"]),
            })

        plan = {
            "date": date,
            "created_at": datetime.datetime.now(
                datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds"),
            "aqi": aqi,
            "ride": {
                "ok": ride_ok_final,
                "best": bw,
                "second": ride_win(second),
                "thermal": thermal,
                "reason": ("低温，骑行体感差" if cold_bad else "多雨或风况差") if not ride_ok_final else "",
            },
            "vent": {
                "ok": bool(adv["vents"]) and vent_block is None,
                "windows": [{"start": round(a, 2), "end": round(b, 2)} for a, b in adv["vents"]],
                "day_rh": round(adv["day_rh"], 1) if adv["day_rh"] is not None else None,
                "reason": "" if (adv["vents"] and vent_block is None) else (vent_block or "mixed"),
            },
            "dry": {
                "ok": bool(adv["drys"]) and dry_block is None,
                "windows": [{"start": round(a, 2), "end": round(b, 2)} for a, b in adv["drys"]],
                "sunny": adv["sunny"],
                # A314：计划快照显式登记阴天判定与 UV 峰值，供产物守卫做交叉一致性校验。
                # reason 是合并文案「全天阴天或湿度高」，不可据此反推 overcast。
                # A314b：落盘前第 3 道自检——UV>=2 强制 overcast=False，防止任何
                # 判定层/文案层遗漏让冲突快照上云（写死的不变量，不依赖调用方）。
                "overcast": bool(adv["overcast"]) and (adv.get("uv_max") or 0) < 2.0,
                "uv_max": round(adv["uv_max"], 1) if adv["uv_max"] is not None else None,
                "reason": "" if (adv["drys"] and dry_block is None) else (dry_block or "mixed"),
            },
            "outlook": outlook,
        }
        path = PLAN_PATH.format(date=date)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=1)
        print("plan saved:", path)
        # 同步一份到仓库供 APP 读取，用于设置"窗口临近核准"本地闹钟。
        try:
            reports = os.environ.get("REPORTS_DIR")
            if reports:
                os.makedirs(reports, exist_ok=True)
                with open(os.path.join(reports, "weather_plan.json"), "w", encoding="utf-8") as f:
                    json.dump(plan, f, ensure_ascii=False, indent=1)
                print("APP plan written:", os.path.join(reports, "weather_plan.json"))
        except Exception as e:
            print("APP plan skip:", str(e)[:120])
        return plan
    except Exception as e:
        print("plan save skipped:", e)
        return None

def _hhmm(v):
    """小时浮点（如 16.5）→ HH:MM。"""
    h = int(v)
    return f"{h:02d}:{int(round((v - h) * 60)):02d}"


def morning_notice(plan):
    """A332：天气早报业务正文，走 A121 NOTICE_TITLE/NOTICE_BODY 标记契约。

    A316 隐藏「执行成功（耗时 Ns）」执行回执后，weather_daily / custom-mxy6j68l
    是唯一仍用 executor 默认回执正文的业务任务，导致连续两天早报被静默丢弃。
    改为输出真实窗口摘要：既是有用的早报，又天然不被回执规则命中。
    """
    if not plan:
        return "天气早报", "今日天气报告已生成，点通知看天气报告。"
    date = str(plan.get("date", ""))
    md = date[5:] if len(date) >= 10 else date
    title = f"天气早报 · {md}" if md else "天气早报"
    ride = plan.get("ride") or {}
    best = ride.get("best") or {}
    parts = []
    if ride.get("ok") and best:
        s, e = best.get("start"), best.get("end")
        window = f"{_hhmm(s)}-{_hhmm(e)}" if s is not None and e is not None else ""
        desc = f"最佳骑行窗口 {window}" if window else "有适宜骑行窗口"
        temp, feel = best.get("temp"), best.get("feel")
        if temp is not None:
            desc += f"（{round(temp)}℃"
            if feel is not None:
                desc += f"，体感 {round(feel)}℃"
            desc += "）"
        parts.append("今日骑行适宜，" + desc)
    else:
        parts.append("今日不宜骑行，详见天气报告窗口建议")
    for key, label in (("vent", "通风"), ("dry", "晾晒")):
        block = plan.get(key) or {}
        wins = block.get("windows") or []
        if block.get("ok") and wins:
            w = wins[0]
            parts.append(f"{label} {_hhmm(w['start'])}-{_hhmm(w['end'])}")
    aqi = plan.get("aqi")
    if aqi is not None:
        parts.append(f"AQI {aqi}")
    return title, "；".join(parts) + "。点通知看天气报告。"


def register_wake(date):
    """【2026-11-28 停用】原为窗口复核注册一次性唤醒；用户已明确取消复核，
    保留空函数仅为兼容旧调用点，不再注册任何唤醒。08:25 早报唤醒走独立链路，不受影响。"""
    return

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--out", default=os.path.join(_TMP, "report_preview.html"))
    args = ap.parse_args()
    CST = datetime.timezone(datetime.timedelta(hours=8))
    date = args.date or datetime.datetime.now(CST).date().isoformat()
    t0 = time.time()
    ride_h, home_h, bias, note = load_pair(args.offline)
    gd = gd_display(date, ride_h, home_h)   # 广东气象基准（失败不影响主流程）
    print(f"data ready in {time.time() - t0:.2f}s  bias={bias} ({note})  gd_base={'ON' if gd else 'OFF'}")
    html = build_html(date, ride_h, home_h, bias, note, gd=gd)
    # 方案2终版：APP 落地 + 邮件正文同源，首帧即深墨青绿（治本白闪/白边/隐形字）。
    # 复用 shared/report_theme.finalize：inline 换色（首帧生效）+ 手机排版 CSS 固化。
    sys.path.insert(0, os.path.join(os.path.dirname(BASE), "shared"))
    try:
        import report_theme
        final_html = report_theme.finalize(html)
    except Exception as e:
        print("finalize skip (fallback raw):", str(e)[:120])
        final_html = html
    # --out 预览必须与真正发信的正文同源，否则审核看到的是换肤前的浅色版。
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(final_html)
    print("HTML written:", args.out, len(final_html), "bytes")
    # 同步一份到 APP 报告目录，供昊动 WebView 查看（失败不影响主流程）。
    try:
        reports = os.environ.get("REPORTS_DIR")
        if reports:
            os.makedirs(reports, exist_ok=True)
            with open(os.path.join(reports, "weather.html"), "w", encoding="utf-8") as f:
                f.write(final_html)
            print("APP report written:", os.path.join(reports, "weather.html"))
    except Exception as e:
        print("APP report skip:", str(e)[:120])
    plan = save_plan(date, ride_h, home_h, gd=gd)   # 窗口计划快照（到点复核用）
    if plan and not args.offline:
        register_wake(date)                          # 真实取数时才注册一次性唤醒
    if args.send:
        # A71（2026-12-01 用户拍板全停邮件）：APP「天气日报」预设的 command
        # 写死带 --send（A58 禁止 APP 改工程字段），新增任务在云端就会重新发信，
        # 违反全停邮件铁律。云端 scheduled.yml 统一注入 WEATHER_NO_MAIL=1 兜底；
        # 本地手工预览不带该开关时 --send 仍可用（脚本能力保留，不等于启用）。
        if os.environ.get('WEATHER_NO_MAIL'):
            print('WEATHER_NO_MAIL=1，跳过发信（A71）')
            # A116（2026-12-04）：APP「天气日报」预设 command 写死 --send、
            # expect=['SENT']（A58 禁止改 APP 工程字段）。全停邮件后若不打印
            # SENT 子串，executor 判 expect_ok=False → 任务 fail → APP 收到红色
            # 「执行失败」通知。补一个明确标注"未发信"的 SENT 兼容标记：
            # 既是成功判据，又不谎报已发邮件。此行只在云端开关下出现。
            print('SENT-SKIPPED: 报告已落盘，按 A71 全停邮件未发信')
        else:
            rcpt = send_mail.send(f"骑行+居家天气 {date}", final_html, subtype="html")
            print("SENT to", ", ".join(rcpt))
    # A332：始终打印在 stdout 末尾，保证 executor 的 stdout_tail 能提取到标记。
    notice_title, notice_body = morning_notice(plan)
    print("NOTICE_TITLE=" + notice_title)
    print("NOTICE_BODY=" + notice_body)


if __name__ == "__main__":
    main()

# 动态全局哨兵：load_pair() 在 weather_data 内更新 LAST_OBS/LAST_CMA/LAST_GD，
# 旧调用方读 br.LAST_* 时必须拿到最新值，不能用 re-export 的快照。
def __getattr__(name):
    if name in ("LAST_OBS", "LAST_CMA", "LAST_GD"):
        return getattr(weather_data, name)
    raise AttributeError(name)

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""出发前约 1 小时的极简提醒。

为什么是 12:00 / 19:00 两个点：
  午餐 11:00-12:00 → 餐毕 12:00，按 60 分钟缓冲，最早 13:00 出发；
  晚餐 18:00-19:00 → 餐毕 19:00，按 60 分钟缓冲，最早 20:00 出发。
  两个提醒时刻正好等于"最早出发前 1 小时"，与用餐节奏天然对齐。

每次都用最新预报重算窗口，不依赖早上那份日报，避免预报更新后信息过期。
无临近窗口且当日可骑时静默退出；当日整体不宜时明确告知一次。
"""
import os
import sys
import datetime
import json
import argparse

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import build_report as br  # noqa: E402
import send_mail  # noqa: E402

FLAG = os.path.join(os.environ.get("WB_TMP_DIR") or "C:/tmp", "remind_{date}_{slot}.flag")
HORIZON = 2.6   # 只看起点在 2.6 小时内的窗口
LEAD = 0.4      # 起点刚过 0.4 小时内仍可提醒


def slot_of(hour_float):
    """时段去重：上午 / 午后 / 晚间各最多提醒一次。"""
    if hour_float < 10:
        return "am"
    if hour_float < 16:
        return "pm"
    return "ev"


def body_for_window(pick, now_f, date, resid=0.0, obs_txt=None, wind_txt=None,
                    conflict=False, cma=None):
    sc, s, e, avg, rain = pick[0], pick[1], pick[2], pick[3], (pick[4] if len(pick) > 4 else False)
    risk = pick[5] if len(pick) > 5 else None
    # 叠加最近 1~2 小时的实测残差，把"现在"锚在实况上
    feel = avg["apparent_temperature"] + resid
    temp = avg["temperature_2m"] + resid
    wind = avg["wind_speed_10m"]
    lead = s - now_f
    night = e >= 17.7
    pants, jersey, coat, glove, helmet = br.clothing(feel, night, wind)
    d = datetime.date.fromisoformat(date)

    if risk:
        rain_txt = " · " + br.pop_text(risk)
    else:
        rain_txt = " · 无雨" if not rain else " · 有弱降水"
    chill = br.wind_chill_offset(wind)
    lines = [
        f"【出发提醒】{d.month}月{d.day}日",
        "",
        f"最佳出发 {br.fmt(s)}–{br.fmt(e)}（约 {lead:.1f} 小时后）",
        f"体感 {br.rng(feel, br.ERR_TEMP, '℃')} · 气温 {br.rng(temp, br.ERR_TEMP, '℃')} · 风 {wind:.0f} km/h"
        + rain_txt,
    ]
    # A317：NWS 风寒公式量化骑行相对风（比旧粗分档更准），权威口径见 window_score.ride_thermal
    thermal = br.ride_thermal(temp, feel, wind)
    if thermal and thermal.get("wind_chill") is not None:
        nws_drop = feel - thermal["wind_chill"]
        if nws_drop > 0:
            lines.append(f"骑起来风更大（NWS 风寒体感约 {thermal['wind_chill']:.0f}℃，"
                         f"再低约 {nws_drop:.0f}℃），起步会偏凉，外套先穿着。")
    elif chill > 0:
        lines.append(f"骑起来风更大（等效体感再低约 {chill:.0f}℃），起步会偏凉，外套先穿着。")
    if obs_txt:
        lines.append(f"现况：{obs_txt}（同城站点，仅作锚定参考）")
    if wind_txt:
        lines.append(wind_txt)
    lines += [
        "",
        f"穿：{pants} / {jersey} / 防风外套—{coat} / {glove} / {helmet}",
    ]
    if rain:
        lines += ["", "⚠ 窗口内有弱降水，装备里没有雨具，留意路面湿滑与溅水。"]
    elif conflict and cma:
        lines += ["", f"⚠ 中央气象台报今天{cma['day']}，而模式只给出个位数降水概率。"
                      "雨具塞包里，出发前看一眼雷达。"]
    elif risk and risk["level"] != "low":
        lines += ["", f"⚠ 该窗口{br.pop_text(risk)}，出门前看一眼雷达，雨具塞包里更稳。"]
    if night:
        lines += ["", "返程会天黑，头盔已选带夜灯款，白色衣物提高可见度。"]
    # 餐毕缓冲说明只对餐后窗口有意义
    if s >= 20.0:
        lines += ["", "（晚餐 19:00 餐毕 + 60 分钟缓冲后排的出发时间）"]
    elif s >= 13.0:
        lines += ["", "（午餐 12:00 餐毕 + 60 分钟缓冲后排的出发时间）"]
    return "\n".join(lines)


def body_for_no_ride(adv, date):
    d = datetime.date.fromisoformat(date)
    why = []
    if (adv.get("day_pop") or 0) >= 60:
        why.append("全天降水概率高")
    if adv.get("rain_hours", 0) >= 4:
        why.append("连续多时段有雨")
    if (adv.get("nmod_max") or 0) >= 3:
        why.append("半数以上模式报雨")
    if not why:
        why.append("风况或体感条件不佳")
    # A317：低温一票否决的理由要与报告同口径，避免"今日不宜"却不说冷
    if adv.get("thermal_bad_reason"):
        why.insert(0, adv["thermal_bad_reason"])
    return "\n".join([
        f"【骑行提醒】{d.month}月{d.day}日",
        "",
        "今天不适合骑行：" + "、".join(why) + "。",
        "建议改日，或改为室内活动。",
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--at", default=None, help="调试用：假定现在时刻，如 12:00")
    ap.add_argument("--dry", action="store_true", help="只打印不发送")
    ap.add_argument("--offline", action="store_true", help="调试用：读本地缓存")
    ap.add_argument("--date", default=None, help="调试用：指定日期")
    args = ap.parse_args()

    CST = datetime.timezone(datetime.timedelta(hours=8))
    now = datetime.datetime.now(CST)
    date = args.date or now.date().isoformat()
    now_f = now.hour + now.minute / 60.0
    if args.at:
        hh, mm = map(int, args.at.split(":"))
        now_f = hh + mm / 60.0
    flag = FLAG.format(date=date, slot=slot_of(now_f))
    if os.path.exists(flag) and not args.at:
        print("SKIP already reminded", flag)
        return

    ride_h, _, _, _ = br.load_pair(args.offline, need_home=False)
    if not any(t.startswith(date) for t in ride_h["time"]):
        print("SKIP stale data, no", date)
        return

    hpts = br.day_stats(ride_h, date)
    adv = br.build_advice(hpts)
    best, _, cands = br.pick_windows(ride_h, date)
    # A317：低温与报告同口径一票否决（气温+体感+NWS风寒三取最小）
    if best:
        ba = best[3]
        th = br.ride_thermal(ba["temperature_2m"], ba["apparent_temperature"],
                             ba["wind_speed_10m"])
        if th and th["level"] == 0:
            adv["thermal_bad_reason"] = f"低温（骑行体感 {th['effective']:.0f}℃）"
    # 与日报同一套台站校验：模式报干但台站报雨时，提醒也要把雨具讲清楚
    cma = br.cma_for(date)
    conflict = br.is_source_conflict(cma, hpts, adv.get("nmod_max"))

    pick = None
    if cands:
        for c in cands:
            if now_f + LEAD <= c[1] <= now_f + HORIZON:
                pick = c
                break

    if pick and not adv.get("thermal_bad_reason"):
        sc, s, e = pick[0], pick[1], pick[2]
        subject = f"出发提醒 {date} {br.fmt(s)}"
        resid, obs_txt = br.nowcast(ride_h, br.LAST_OBS, date, now_f)
        # 风向：取窗口起点整点
        idx = {t: i for i, t in enumerate(ride_h["time"])}
        wind_txt = None
        hi = idx.get(f"{date}T{int(s):02d}:00")
        if hi is not None:
            wr = br.wind_route(ride_h["wind_direction_10m"][hi], ride_h["wind_speed_10m"][hi])
            if wr:
                o, b, tip = wr
                axis = f"全程{o}" if o == b else f"去程{o}、返程{b}"
                wind_txt = (f"风向 {br.dir_name(ride_h['wind_direction_10m'][hi])}风 "
                            f"{ride_h['wind_speed_10m'][hi]:.0f} km/h · {axis}（{tip}）")
        body = body_for_window(pick, now_f, date, resid, obs_txt, wind_txt,
                               conflict=conflict, cma=cma)
        if args.dry:
            print("[DRY]", subject)
            print(body)
            return
        send_mail.send(subject, body)
        open(flag, "w", encoding="utf-8").write(body)
        print("SENT", subject)
        print(body)
        return

    if not adv["ride_ok"] or adv.get("thermal_bad_reason"):
        subject = f"骑行提醒 {date} 今日不宜"
        body = body_for_no_ride(adv, date)
        if args.dry:
            print("[DRY]", subject)
            print(body)
            return
        send_mail.send(subject, body)
        open(flag, "w", encoding="utf-8").write(body)
        print("SENT", subject)
        print(body)
        return

    print(f"SKIP no upcoming window near {now.hour:02d}:00 (best={br.fmt(best[1]) if best else '-'})")


if __name__ == "__main__":
    main()

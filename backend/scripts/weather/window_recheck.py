#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""窗口到点复核：早晨给出窗口计划，到窗口临近时用最新数据复核并发邮件。

需求：早晨日报给出骑行 / 开窗 / 晾晒三类最佳窗口（如有），
     到对应窗口时间再做一次实时查询，说明「仍建议」还是「计划有变」。

工作方式（尊重评分红线，不改动 build_report 的算法）：
1. 读早晨 build_report.save_plan() 落盘的快照 window_plan_{date}.json；
   快照缺失/损坏时用离线缓存重算一份作为基线，绝不因缺快照而中断。
2. 用 load_pair(online) 取最新数据，复用 build_report 的 day_stats/build_advice/
   pick_windows 重算三类窗口——与早晨完全同一套口径。
3. 逐类对比「计划 vs 最新」，判定：
   - 仍建议    ：计划有该窗口，最新仍成立且时段基本一致
   - 计划有变  ：时段明显移动 / 风险升级 / AQI 恶化等
   - 建议取消  ：计划有窗口，最新判定不再适合
   - 新出现    ：计划无窗口，最新判定适合（机会出现）
4. 三类都发邮件（每次都发），每类一封，主题带结论。
5. 去重：每类每日期一个 flag，避免同一窗口多次触发重复发信。

调度由外部计划任务在若干候选时点调用本脚本；脚本内部判断"是否某窗口临近"，
不临近则静默退出。这样窗口时间每天不同也能准确命中。

调试命令：
  python window_recheck.py --dry --offline --at 12:30       # 看指定时刻输出，不发明信
  python window_recheck.py --dry --offline                  # 看当前真实时刻
  python window_recheck.py --dry --offline --force          # 忽略时点/去重，强制复核全部三类
"""
import os
import sys
import json
import datetime
import argparse

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import build_report as br     # noqa: E402
import send_mail              # noqa: E402

CST = datetime.timezone(datetime.timedelta(hours=8))
_TMP = os.environ.get("WB_TMP_DIR") or "C:/tmp"
PLAN = os.path.join(_TMP, "window_plan_{date}.json")
FLAG = os.path.join(_TMP, "recheck_{date}_{kind}.flag")
LEAD_HOURS = 0.75             # 窗口起点前 45 分钟内算"临近，可复核"
KINDS = ("ride", "vent", "dry")
KIND_NAME = {"ride": "骑行", "vent": "开窗通风", "dry": "晾晒被褥"}
# APP 通知落地文件（云端由 workflow 指向 backend/data/notifications/notices.json）
NOTICES = os.environ.get("NOTICES_FILE") or os.path.normpath(
    os.path.join(os.path.dirname(BASE), "..", "data", "notifications", "notices.json"))


def append_app_notice(kind, subject, body, date):
    """把复核结论写成 APP 可轮询的通知，格式与 butler.models.Notice 一致。"""
    try:
        os.makedirs(os.path.dirname(NOTICES), exist_ok=True)
        try:
            with open(NOTICES, encoding="utf-8") as f:
                arr = json.load(f)
        except Exception:
            arr = []
        now = datetime.datetime.now(CST)
        did = now.strftime("%Y%m%d%H%M%S") + "-recheck" + kind[:2]
        arr.append({
            "id": "recheck-%s-%s-%s" % (date, kind, now.strftime("%H%M%S")),
            "decision_id": did,
            "task_id": "weather_recheck",
            "title": subject,
            "body": body.replace("\n", " ")[:400],
            "level": "warn" if ("有变" in subject or "取消" in subject) else "info",
            "created_at": now.isoformat(timespec="seconds"),
            "consumed": False,
        })
        with open(NOTICES, "w", encoding="utf-8") as f:
            json.dump(arr[-500:], f, ensure_ascii=False, indent=2)
        print("APP notice written:", NOTICES)
        return True
    except Exception as e:
        print("APP notice skip:", str(e)[:160])
        return False


def now_float():
    n = datetime.datetime.now(CST)
    return n.hour + n.minute / 60.0, n


def fmt(h):
    return br.fmt(h) if h is not None else "-"


def load_plan(date):
    """读早晨快照：优先仓库 reports 目录（云端复核用），回退本地临时文件。"""
    reports = os.environ.get("REPORTS_DIR")
    candidates = []
    if reports:
        candidates.append(os.path.join(reports, "weather_plan.json"))
    candidates.append(PLAN.format(date=date))
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                p = json.load(f)
            if p.get("date") == date:
                return p
        except Exception:
            continue
    return None


def recompute(date, offline=False):
    """用最新（或离线缓存）数据重算三类窗口，口径与 build_report 一致。"""
    ride_h, home_h, bias, note = br.load_pair(offline, need_home=True)
    if not any(t.startswith(date) for t in ride_h["time"]):
        raise RuntimeError("数据不含目标日期 %s" % date)
    gd = br.gd_display(date, ride_h, home_h)
    pts = br.day_stats(ride_h, date)
    hpts = br.day_stats(home_h, date)
    if not pts or not hpts:
        raise RuntimeError("当日无逐时数据")

    radv = br.build_advice(pts)
    adv = br.build_advice(hpts)
    best, second, cands = br.pick_windows(ride_h, date)

    aqi = None
    if gd and gd.get("aqi") and gd["aqi"].get("us_aqi") is not None:
        aqi = gd["aqi"]["us_aqi"]
    else:
        _am, _ap, _ah = br.aqi_stats(ride_h, date)
        aqi = _ap
    vent_block = br.vent_block_code(hpts, aqi)
    dry_block = br.dry_block_code(hpts, aqi)

    def rw(w):
        if not w:
            return None
        return {"start": round(w[1], 2), "end": round(w[2], 2),
                "risk": w[5].get("level"), "pop": w[5].get("pop"),
                "feel": round(w[3].get("apparent_temperature") or 0, 1),
                "temp": round(w[3].get("temperature_2m") or 0, 1),
                "wind": round(w[3].get("wind_speed_10m") or 0, 1)}

    return {
        "date": date, "aqi": aqi, "gd": gd,
        "ride": {"ok": bool(radv["ride_ok"] and best), "best": rw(best),
                 "second": rw(second), "nmod_max": radv.get("nmod_max"),
                 "day_pop": radv.get("day_pop")},
        "vent": {"ok": bool(adv["vents"]) and vent_block is None,
                 "windows": [{"start": round(a, 2), "end": round(b, 2)} for a, b in adv["vents"]],
                 "day_rh": round(adv["day_rh"], 1) if adv["day_rh"] is not None else None},
        "dry": {"ok": bool(adv["drys"]) and dry_block is None,
                "windows": [{"start": round(a, 2), "end": round(b, 2)} for a, b in adv["drys"]],
                "sunny": adv["sunny"]},
    }


def due_for(kind, plan, now_f):
    """判断某类窗口此刻是否临近可复核。返回 (due, 目标起点)。"""
    sec = plan.get(kind) or {}
    wins = []
    if kind == "ride":
        if sec.get("best"):
            wins = [sec["best"]]
    else:
        wins = sec.get("windows") or []
    if not wins:
        # 早晨无窗口：上午 10:00–10:40 探测一次，看是否"新出现"合适窗口。
        # 这是用户最关心的机会型变化；不在此时段则跳过，靠 flag 去重避免重复发信。
        return (10.0 <= now_f < 10.7), 10.0
    start = min(w["start"] for w in wins)
    # now 在 [start-LEAD, start+0.5) 内视为临近（含窗口刚开始一点）
    return (start - LEAD_HOURS <= now_f < start + 0.5), start


def _shift(old_sec, new_sec, kind):
    """返回 (状态, 说明, 关键差异dict)。"""
    diff = {}
    old_ok, new_ok = bool(old_sec.get("ok")), bool(new_sec.get("ok"))

    if not old_ok and new_ok:
        return "新出现", "早晨判定不适合，最新数据显示出现合适窗口", diff
    if old_ok and not new_ok:
        return "建议取消", "早晨计划有窗口，最新数据显示不再适合", diff

    if not old_ok and not new_ok:
        return "仍不建议", "早晨与最新均判定不适合，维持原计划", diff

    # 都有窗口：比时段、风险、AQI
    if kind == "ride":
        ob, nb = old_sec["best"], new_sec["best"]
        ds = abs(ob["start"] - nb["start"])
        if ds >= 0.75:
            diff["时段"] = "%s–%s → %s–%s" % (
                fmt(ob["start"]), fmt(ob["end"]), fmt(nb["start"]), fmt(nb["end"]))
        ob_risk, nb_risk = ob.get("risk"), nb.get("risk")
        if ob_risk != nb_risk:
            diff["风险"] = "%s → %s" % (ob_risk, nb_risk)
        if abs((ob.get("pop") or 0) - (nb.get("pop") or 0)) >= 20:
            diff["降水概率"] = "%.0f%% → %.0f%%" % (ob.get("pop") or 0, nb.get("pop") or 0)
        if abs((ob.get("feel") or 0) - (nb.get("feel") or 0)) >= 2.5:
            diff["体感"] = "%.1f℃ → %.1f℃" % (ob.get("feel") or 0, nb.get("feel") or 0)
    else:
        ow = (old_sec.get("windows") or [{}])[0]
        nw = (new_sec.get("windows") or [{}])[0]
        ds = abs((ow.get("start") or 0) - (nw.get("start") or 0))
        if ds >= 0.75:
            diff["时段"] = "%s–%s → %s–%s" % (
                fmt(ow.get("start")), fmt(ow.get("end")), fmt(nw.get("start")), fmt(nw.get("end")))
        if kind == "dry" and bool(old_sec.get("sunny")) != bool(new_sec.get("sunny")):
            diff["日照"] = "有日照 → 无日照" if old_sec.get("sunny") else "无日照 → 有日照"

    changed = bool(diff)
    status = "计划有变" if changed else "仍建议"
    if changed:
        note = "与早晨计划相比有变化，详见差异"
    else:
        note = "最新数据与早晨计划一致，维持原建议"
    return status, note, diff


def window_desc(sec, kind):
    if not sec.get("ok"):
        return "不建议"
    if kind == "ride" and sec.get("best"):
        w = sec["best"]
        return "%s–%s（体感 %.1f℃、风 %.0f km/h、降水概率 %.0f%%）" % (
            fmt(w["start"]), fmt(w["end"]), w.get("feel") or 0,
            w.get("wind") or 0, w.get("pop") or 0)
    wins = sec.get("windows") or []
    if wins:
        return "、".join("%s–%s" % (fmt(w["start"]), fmt(w["end"])) for w in wins)
    return "有合适窗口"


def build_body(kind, date, status, note, diff, plan, fresh, now_dt):
    name = KIND_NAME[kind]
    old_sec = (plan or {}).get(kind) or {}
    new_sec = fresh.get(kind) or {}
    lines = [
        "【窗口复核 · %s】%s" % (name, date),
        "",
        "结论：%s" % status,
        note,
        "",
        "早晨计划：%s" % window_desc(old_sec, kind),
        "最新复核：%s" % window_desc(new_sec, kind),
    ]
    if diff:
        lines += ["", "变化明细："]
        for k, v in diff.items():
            lines.append("  · %s：%s" % (k, v))
    aqi = fresh.get("aqi")
    if aqi is not None:
        lines.append("")
        lines.append("空气质量：AQI %.0f（广东气象基准）" % aqi)
    gd = fresh.get("gd")
    if gd and gd.get("minute_summary"):
        lines.append("分钟降水：%s" % gd["minute_summary"])
    lines += [
        "",
        "数据来源：广东应急气象（gd121.cn）为基准，Open-Meteo 六模式交叉验证。",
        "复核时刻：%s" % now_dt.strftime("%Y-%m-%d %H:%M"),
        "（窗口到点自动复核，结果同步到衡序 APP）",
    ]
    return "\n".join(lines)


def main():
    # 【2026-11-28 用户明确指令】取消骑行/通风/晾晒的提前一小时复核：
    # 不再发复核邮件、不再写 APP 通知、不再注册复核唤醒。
    # 计划任务已 Disable；这里是第二道闸——即使任务被误恢复，也绝不再发信打扰用户。
    # 仅保留 --dry/--offline 调试出口供内部排查，不再产生任何外部副作用。
    if "--dry" not in sys.argv:
        print("DISABLED: 窗口到点复核已于 2026-11-28 按用户指令取消，不再发送邮件/APP通知。")
        print("           （如确需内部排查，请用 --dry --offline；08:25 早报不受影响。）")
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--at", default=None, help="调试：假定现在时刻，如 12:30")
    ap.add_argument("--date", default=None, help="调试：指定日期")
    ap.add_argument("--offline", action="store_true", help="读本地缓存，不取实时")
    ap.add_argument("--dry", action="store_true", help="只打印不发送")
    ap.add_argument("--force", action="store_true", help="忽略时点与去重，强制复核全部三类")
    ap.add_argument("--app-notice", action="store_true", help="结论写 APP 通知而非发邮件（云端复核用）")
    ap.add_argument("--kind", default=None, help="只复核指定类别：ride/vent/dry")
    args = ap.parse_args()

    real_now_f, real_now = now_float()
    date = args.date or real_now.date().isoformat()
    if args.at:
        hh, mm = map(int, args.at.split(":"))
        now_f = hh + mm / 60.0
        now_dt = datetime.datetime.fromisoformat(date).replace(tzinfo=CST).replace(hour=hh, minute=mm)
    else:
        now_f, now_dt = real_now_f, real_now

    # 快照缺失：用离线缓存重算一份作为基线（保证仍能对比，不中断）
    plan = load_plan(date)
    if plan is None:
        print("NOTE 快照缺失，用离线缓存重建计划基线")
        try:
            base = recompute(date, offline=True)
            plan = {"date": date, "aqi": base.get("aqi"),
                    "ride": base["ride"], "vent": base["vent"], "dry": base["dry"]}
        except Exception as e:
            print("ERROR 无法建立计划基线：%s" % e)
            return 2

    # 判定哪些类此刻需要复核
    targets = []
    for k in KINDS:
        if args.kind and k != args.kind:
            continue
        if args.force:
            targets.append((k, None))
            continue
        flag = FLAG.format(date=date, kind=k)
        if os.path.exists(flag):
            print("SKIP %s 今日已复核" % KIND_NAME[k])
            continue
        due, start = due_for(k, plan, now_f)
        if due:
            targets.append((k, start))

    if not targets:
        print("SKIP 当前时刻无临近窗口（now=%s）" % fmt(now_f))
        return 0

    # 取最新数据（每次调用只取一次，三类共用）
    try:
        fresh = recompute(date, offline=args.offline)
    except Exception as e:
        print("ERROR 最新数据获取失败：%s" % e)
        return 3

    sent = 0
    for k, start in targets:
        old_sec = (plan.get(k) or {})
        new_sec = (fresh.get(k) or {})
        status, note, diff = _shift(old_sec, new_sec, k)
        body = build_body(k, date, status, note, diff, plan, fresh, now_dt)
        subject = "【窗口复核·%s】%s %s" % (KIND_NAME[k], date, status)
        if args.dry:
            print("\n===== [DRY] %s =====" % subject)
            print(body)
        elif args.app_notice:
            append_app_notice(k, subject, body, date)
            print("APP NOTICE", subject)
        else:
            send_mail.send(subject, body)
            flag = FLAG.format(date=date, kind=k)
            try:
                with open(flag, "w", encoding="utf-8") as f:
                    f.write(subject + "\n" + body)
            except Exception:
                pass
            print("SENT", subject)
        sent += 1

    if not args.dry:
        print("DONE %d 条复核结论" % sent)
    return 0


if __name__ == "__main__":
    sys.exit(main())

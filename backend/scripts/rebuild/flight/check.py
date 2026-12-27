# -*- coding: utf-8 -*-
"""机票低价监控 —— 多渠道取价 + 分级判定 + 命中发信。

设计边界（重要）：
  * 这里只做"取价、判级、提醒"，**不代下单、不代支付**；价格是渠道缓存价，
    邮件里同时给官网/OTA 直达链接，下单前请点开复核。
  * 渠道可插拔（sources/），任一渠道可用即可工作；全部不可用时**不误报**，
    只记 degraded 状态（体检会把这条亮出来）。
  * 2026-12-04 每档必弹：邮件时代的 12h 去重与「再跌 3%」阈值已废除；同档重复由调度器槽幂等防重。
  * 触发线不是固定值：见 pricing.py（随市场底部和剩余天数浮动）。

用法：
    python check.py               # 正常跑（命中阈值才发邮件）
    python check.py --dry         # 不发信，只打印判定
    python check.py --force       # 兼容保留（A113 每档必弹后无需去重开关）
    python check.py --explain     # 打印当前触发线/阶梯基准/渠道状态
    python check.py --preview     # 用真实报价生成 HTML 预览，不发信不写状态
    python check.py --all         # 演练：无视价格，把本轮全部报价发一封（不发提醒指纹）
    python check.py --source travelpayouts
    python check.py --route return --task-id <任务ID>   # A77 返程票，日期从任务回读

退出码：0 正常（含"无数据源"和"未命中"）；1 配置不可读；
        2 应发的提醒邮件发送失败（guard 据此判失败、重试并发告警）；
        3 有渠道但全部取不到价格。
"""
import os
import sys
import json
import time
import datetime
import traceback
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                 # rebuild/
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'guard'))
sys.path.insert(0, os.path.dirname(ROOT))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import sources                                  # noqa: E402
import notify                                   # noqa: E402  (guard/notify.py)

# 北京时间：CI runner 为 UTC，写 APP 通知的 created_at 必须带 +08:00，
# 否则 APP NoticeRepository 用 XXX 格式解析失败→返回 0→通知被丢弃。
CST = datetime.timezone(datetime.timedelta(hours=8))
import pricing                                  # noqa: E402
import scoring                                  # noqa: E402  (2026-11-28 机会评分)
import airlines                                 # noqa: E402

CFG_PATH = os.environ.get('FLIGHT_CFG') or os.path.join(HERE, 'config.json')
STATE_PATH = os.environ.get('FLIGHT_STATE') or os.path.join(HERE, 'state.json')
# APP 报告落地目录：云端由 workflow 设为 backend/data/reports，本地默认仓库内同名目录。
REPORTS_DIR = os.environ.get('REPORTS_DIR') or os.path.normpath(
    os.path.join(HERE, '..', '..', '..', 'data', 'reports'))
WEEK = '一二三四五六日'

# A77（2026-12-01 用户拍板）：哈尔滨→深圳返程票。设计要点——**不新增配置文件**：
# 云端每次运行都会从 config.template.json 重新生成 config.json（去程），所以返程在
# 内存里反转 cfg 即可，零配置漂移风险。四套隔离：
#   ① 配置：route.from/to 反转、window 由 tasks.json 的窗口字段回读、lunar_eve=回深日
#   ② 快照：state_return.json（绝不与去程共用锚点/去重指纹，否则互相压制）
#   ③ 报告：flight_return.html（APP 第 4 页）
#   ④ 通知：task_id/id/标题前缀带 return（APP 标题路由到返程页）
IS_RETURN = False
TASKS_PATH = os.environ.get('FLIGHT_TASKS') or os.path.normpath(
    os.path.join(HERE, '..', '..', '..', 'config', 'tasks.json'))


def _arg(argv, flag, default=None):
    """读取 --flag value；缺失返回 default。"""
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            return argv[i + 1]
    return default


def slot_tag(task_id):
    """2026-12-04 每档必弹：从任务 id / tasks.json cron 取档位标识，避免各档通知雷同。

    A242（2026-12-15）：用户 APP 删掉 14:00/01:00、新增 16:00/06:30 两个
    custom-* 任务，其 id 里不含时间码。旧函数只认写死的三个 code → custom
    任务 tag 恒空 → 所有新档通知标题都一样，用户分不出是哪一档。
    改为：先按旧 id 码识别（兼容历史任务），认不出就从 tasks.json 按 id 回读
    cron 的 HH:mm；两者都没有才返回空（真无档位）。
    """
    t = task_id or ''
    if 'return' in t:
        return '返程'
    for code, label in (('2330', '23:30'), ('0100', '01:00'), ('1400', '14:00'),
                        ('1600', '16:00'), ('0630', '06:30')):
        if code in t:
            return label
    if t:
        try:
            with open(TASKS_PATH, encoding='utf-8') as f:
                doc = json.load(f)
            task = next((x for x in doc.get('tasks', []) if x.get('id') == t), None)
            cron = (task or {}).get('cron', '')
            parts = cron.split()
            if len(parts) >= 2 and parts[2] == '*' and parts[3] == '*' and parts[4] == '*':
                hh, mm = int(parts[1]), int(parts[0])
                if 0 <= hh <= 23 and 0 <= mm <= 59:
                    return '%02d:%02d' % (hh, mm)
        except Exception:
            pass
    return ''


def append_app_notice(notices_path, ident_prefix, task_id, title, body, level,
                      score=None, decision_suffix='-flighthit', ident_suffix=''):
    """追加一条 APP 通知，created_at 严格递增（C2）；写入失败抛异常由调用方兜底。

    A274：写入前过手机行宽守卫——标题超宽逐级降级、正文按语义折行，恒保价格/航班/判据。
    """
    import json as _json
    from shared.notice_width import guard_notice
    title, body = guard_notice(title, body)
    os.makedirs(os.path.dirname(notices_path), exist_ok=True)
    try:
        with open(notices_path, encoding='utf-8') as f:
            arr = _json.load(f)
    except Exception:
        arr = []
    # 去掉微秒：created_at 按秒截断，若拿带微秒的 now 去比，同秒第二条会误判
    # 为「已晚于上一条」而写出相同时间戳，APP fetchNew 水位会跳过导致漏弹（C2）。
    n = datetime.datetime.now(CST).replace(microsecond=0)
    try:
        if arr:
            last_dt = datetime.datetime.fromisoformat(arr[-1].get('created_at', ''))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=CST)
            if n <= last_dt:
                n = last_dt + datetime.timedelta(seconds=1)
    except Exception:
        pass
    stamp = n.strftime('%Y%m%d%H%M%S')
    item = {
        'id': ident_prefix + stamp + ident_suffix,
        'decision_id': stamp + decision_suffix,
        'task_id': task_id, 'title': title[:60], 'body': body[:400],
        'level': level, 'created_at': n.isoformat(timespec='seconds'),
        'consumed': False,
    }
    if score is not None:
        item['opportunity_score'] = round(score, 1)
        item['opportunity_level'] = level
    arr.append(item)
    with open(notices_path, 'w', encoding='utf-8') as f:
        _json.dump(arr[-500:], f, ensure_ascii=False, indent=2)
    return item['created_at']


def apply_return_route(cfg, argv):
    """A77：把去程配置在内存里转成返程；返回 (cfg, 是否返程)。

    日期窗口优先从 tasks.json 里 --task-id 指定任务的 window_start/window_end 读
    （用户在 APP 里改的日期就存这里），读不到才退回 cfg 原窗口。command 属 A58
    工程字段、APP 不能改，所以日期绝不能塞进 command 参数。
    """
    global IS_RETURN, STATE_PATH
    if _arg(argv, '--route') != 'return':
        return cfg, False
    IS_RETURN = True
    report_html.IS_RETURN = True                # 同步给报告渲染模块（机会榜标题用）
    cfg = json.loads(json.dumps(cfg))          # 深拷贝，绝不污染同进程其他调用
    r = cfg.get('route') or {}
    cfg['route'] = {
        'from': r.get('to', 'HRB'), 'to': r.get('from', 'SZX'),
        'from_city': r.get('to_city', '哈尔滨'), 'to_city': r.get('from_city', '深圳'),
    }
    cfg.setdefault('notify', {})['subject_prefix'] = '【返程机票】'
    # 日期：从 tasks.json 回读用户自选窗口（APP 保存的任务字段）
    tid = _arg(argv, '--task-id')
    if tid:
        try:
            with open(TASKS_PATH, encoding='utf-8') as f:
                doc = json.load(f)
            task = next((t for t in doc.get('tasks', []) if t.get('id') == tid), None)
            if task:
                ws, we = task.get('window_start'), task.get('window_end')
                if ws and we:
                    cfg['window'] = {'start': ws, 'end': we}
                    log('A77 返程窗口从任务 %s 回读：%s ~ %s' % (tid, ws, we))
        except Exception as e:
            log('A77 返程窗口回读失败（沿用配置窗口）：%s' % str(e)[:100])
    # 评分锚点 = 回深日（沿用 scoring.eve_of 从 window.end 取），评分机制本身不改。
    cfg.setdefault('opportunity_score', {})['lunar_eve'] = cfg['window']['end']
    STATE_PATH = os.environ.get('FLIGHT_STATE_RETURN') or os.path.join(HERE, 'state_return.json')
    log('A77 返程线路启用：%s→%s，独立 state=%s'
        % (cfg['route']['from'], cfg['route']['to'], os.path.basename(STATE_PATH)))
    return cfg, True


def log(msg):
    print('[%s] %s' % (datetime.datetime.now().strftime('%m-%d %H:%M:%S'), msg), flush=True)


def export_app_report(cfg, rows, status, gap_note, dyn_note, note='', quote_counts=None, offers=None):
    """把本轮全部报价渲染成自包含 HTML，供 APP WebView 直接查看。

    quote_counts（A123）：本轮报价计数 {'total','target','other'}，只用于报告自解释
    「抓到多少 / 展示多少 / 其余被择优折叠」，不影响判定与通知。

    与邮件解耦：无论是否命中阈值、发信成功与否，都落盘，APP 始终看得到最新数据。
    """
    try:
        os.makedirs(REPORTS_DIR, exist_ok=True)
        # A43：评分退化拦截。state.json 缺失会让价格分/突破分归零 → 机会榜全 40 分。
        # 检测到全同分时不写坏报告（保留上一版好报告），并在 stdout 打标记供 CI 判失败，
        # 绝不让"编译通过但数据坏掉"的报告覆盖云端（用户实测事故的治本门禁）。
        if rows and opportunity_scores_are_degenerate(rows):
            log('A43 机会榜分数退化（前5名全同分，疑 state.json 缺失）——拒绝写坏报告，保留上一版')
            print('FLIGHT_SCORE_DEGENERATE')
            return
        # A42：必须用 CST(+08:00)。GitHub Actions 服务器时区是 UTC，裸 now()
        # 会把云端报告盖成 06:36（比北京时间少 8 小时），用户误以为"更新时间倒退"。
        # 本地跑（本机 GMT+8）与云端必须统一同一时区口径。
        stamp = datetime.datetime.now(CST).strftime('%Y-%m-%d %H:%M')
        if rows:
            watch_hit = watch_alert_from_offers(cfg, offers=offers, rows=rows)
            content = body_html(cfg, rows, status, gap_note or note, dyn_note, quote_counts, watch_hit)
        else:
            content = channel_health_html(cfg, status) + (
                '<div style="font:14px/1.7 -apple-system,sans-serif;color:#555;padding:16px">'
                '本轮窗口内没有目标航司报价。%s</div>' % (note or gap_note))
        html = ('<!doctype html><html><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>机票监控</title></head><body style="margin:0;background:#fafafa">'
                '<div style="max-width:760px;margin:0 auto;padding:12px 4px 40px">'
                '<div id="report-top"></div>'
                '<div style="font-size:13px;color:#888;margin:4px 8px 12px">更新时间：%s · %s → %s</div>'
                '%s</div></body></html>' % (
                    stamp, cfg['route']['from_city'], cfg['route']['to_city'], content))
        # A77 报告隔离：返程写 flight_return.html，绝不覆盖去程 flight.html。
        out = os.path.join(REPORTS_DIR, 'flight_return.html' if IS_RETURN else 'flight.html')
        # 方案2终版：APP 落地首帧即深墨青绿（治本白闪/白边/右侧留白/按钮配色）。
        try:
            sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', 'shared')))
            import report_theme
            final_html = report_theme.finalize(html)
        except Exception:
            final_html = html
        with open(out, 'w', encoding='utf-8') as f:
            f.write(final_html)
        log('APP 机票报告已写入 %s（%d KB）' % (out, len(final_html.encode('utf-8')) // 1024))
    except Exception as e:
        log('APP 机票报告写入失败（不影响主流程）：%s' % str(e)[-160:])


def opportunity_scores_are_degenerate(rows):
    """A43：机会榜前 5 名分数全部相同 → 判定评分退化，拒绝覆盖好报告。

    事故（2026-11-29）：云端 runner 全新 checkout 没有 state.json（被 gitignore），
    price_score/breakthrough_score 全归零，只剩时间分 → 前 5 张票距除夕都在 7 天内
    全是 40 → 机会榜 5 行清一色 40.0 分，用户一眼看出坏掉。
    正常有快照时分数必可区分（实测 66.2/64.0/62.9/61.2/56.8）。
    """
    top = [r for r in rows if r.get('opportunity')]
    if len(top) < 2:
        return False
    scored = sorted(top, key=lambda r: -r['opportunity']['score'])[:5]
    vals = [round(float(r['opportunity']['score']), 3) for r in scored]
    return len(set(vals)) == 1 and len(scored) >= 3


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save(path, data):
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception as e:
        log('状态写入失败：%s' % e)


def mark_run(st, dry=False):
    """写入运行时间；演练(--dry)对心跳完全只读，绝不推进或清空 last_run。

    A345：旧实现在 dry 时 pop('last_run') 并写 last_run_dry=True，
    APP 下拉重算会把真实心跳抹掉，导致 watchdog 误判 UNKNOWN、下一次真实运行漏判补跑。
    """
    if dry:
        return
    st.pop('last_run_dry', None)
    st['last_run'] = datetime.datetime.now().isoformat(timespec='seconds')


def _naive_utc(dt):
    """统一为 naive UTC，兼容 mark_run 的裸 now() 历史格式与带时区时间戳。"""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def catchup_gap_note(prev_run, now=None, dry=False):
    """仅真实定时运行（非 --dry 手动重算）且间隔 > 26h 时输出补跑提示。

    A336：APP 下拉/强制重抓走 refresh-report.yml 的 check.py --dry --force，
    是用户主动重算，不是定时漏跑补跑；云端 cron 与设备关机/休眠无关，禁止臆测归因。
    """
    if dry or not prev_run:
        return ''
    try:
        cur = _naive_utc(now or datetime.datetime.now())
        last = _naive_utc(datetime.datetime.fromisoformat(prev_run))
        gap_h = (cur - last).total_seconds() / 3600
        if gap_h > 26:
            return ('⚠ 距上次定时运行已 %d 小时，中间调度中断，'
                    '本次为补跑，已覆盖整个窗口。' % gap_h)
    except Exception:
        pass
    return ''


def dates_in_window(cfg):
    start = datetime.date.fromisoformat(cfg['window']['start'])
    end = datetime.date.fromisoformat(cfg['window']['end'])
    # A111：GitHub Actions runner 是 UTC，凌晨档（01:00 CST = 前一日 17:00 UTC）
    # 用 date.today() 会算出比北京时间早一天的"今天"，窗口起点落到过去日期。
    # 龙江官网严格校验出发日期，过去日期直接 HTTP 400「出发日期不能为过去」
    # （会话重建 2 次也救不了）→ 整源漏抓；春秋/南航接口容忍故不受影响。
    # 统一用 CST 今天，三家口径一致，凌晨档不再漏龙江。
    today = datetime.datetime.now(CST).date()
    out, d = [], max(start, today)
    while d <= end:
        out.append(d.isoformat())
        d += datetime.timedelta(days=1)
    return out


def grade(cfg, date, price, st=None, anchor=None):
    """按"距出行天数"判级。给了 st/anchor 就走动态线，否则按固定阶梯。

    返回 (等级, info)。info 里 line 是**本轮实际使用的触发线**，
    watch/ideal 是阶梯基准值，两回事，看日志时别混。
    """
    st = st or {}
    if anchor is None:
        anchor = pricing.anchor_of(st)
    return pricing.judge(cfg, st, date, price, anchor)


def collect(cfg, dates, only=None):
    """遍历所有可用渠道取价，返回 (offers, status, 实际生效的渠道名)。

    A73（2026-12-01 南航 405 事故）：官网渠道掉线后，用 travelpayouts 的
    **单航司兜底抓取**补位——它绕开正常 fetch「每日只给白名单最低一条」的
    屏蔽，把掉线航司的报价单独抓回来。两条铁律：
      1. 兜底只加进 offers，绝不修改 status[官网渠道名] → 降级横幅照常显示；
      2. 兜底结果写独立 status 键 travelpayouts_fallback_<code>，可追溯。
    """
    offers, status, active = [], {}, []
    all_mods = sources.load_all()
    jobs = []
    for mod in all_mods:
        name = getattr(mod, 'NAME', mod.__name__)
        if only and name != only:
            continue
        ok, why = mod.ready(cfg)
        if not ok:
            status[name] = why
            continue
        # A299：ready() 对 Playwright 源会真启动一次 chromium 探测可用性。
        # 同一轮 collect 里 fetch() 原本再启动一次，纯浪费。把已验证结果绑到模块上，
        # fetch() 优先复用；直接单测 fetch() 时没有该属性，仍走原 ready() 路径。
        setattr(mod, '_check_ready_precheck', (ok, why))
        active.append(name)
        jobs.append((name, mod))

    def _run(job):
        """单渠道失败只影响自己；各渠道 fetch 内自建 playwright 实例（官方线程规则）。"""
        name, mod = job
        t0 = time.time()
        try:
            got, note = mod.fetch(cfg, dates)
        except Exception:
            got, note = [], '异常 %s' % traceback.format_exc()[-120:]
        return name, got, note, time.time() - t0

    # A356：精查只依赖能产出 HU 日历价的上游（hainan / travelpayouts）。先完成这两个，
    # 其余官网在另一个受控并发额度里继续跑；精查与它们重叠。全轮总并发仍 ≤4：
    # 重叠时渠道池只开 2 个 worker，精查内部最多 2 个（同 host 上限不变）。
    # 任一查询器没有声明全部上游 → upstream_names() 返回 None → 自动走旧的“全完再查”，
    # 宁可慢也不能漏掉未来新航司候选的精查（正确性优先）。
    fl_refine, fl_setup_error = None, None
    early_names = set()
    try:
        try:
            from .sources import flightlist           # 包内 import（测试/守卫）
        except ImportError:
            import sources.flightlist as flightlist  # 脚本直跑（CI/云端）
        ok, why = flightlist.ready(cfg)
        if ok and flightlist.supported():
            thr_cfg = cfg.get('budget') or {}
            try:
                cap = int(thr_cfg.get('total_max', 1000)) - pricing.fee_of(cfg)
            except (TypeError, ValueError):
                cap = 810
            early_names = set(flightlist.upstream_names() or ())

            def fl_refine(batch):
                # 早批与兜底补位共用同一阈值/函数；返回 (refined_offers, note)。
                return flightlist.verify_offers(cfg, batch, threshold=cap)
    except Exception:
        fl_setup_error = traceback.format_exc()[-120:]

    early_names_active = (early_names & {name for name, _ in jobs}) if len(jobs) > 1 else set()
    outcomes = {}
    early_batch = []
    early_refined, fl_note, fl_error = None, None, None
    refine_pool = refine_future = None
    if len(jobs) > 1:
        workers = min(2, len(jobs)) if (fl_refine and early_names_active) else min(4, len(jobs))
        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            # 提交顺序优先两个早完成上游，让精查尽快开工；输出仍按原 jobs 顺序装配。
            scheduled = ([j for j in jobs if j[0] in early_names_active]
                         + [j for j in jobs if j[0] not in early_names_active])
            future_by_name = {name: pool.submit(_run, (name, mod)) for name, mod in scheduled}
            for name, _ in jobs:
                if name in early_names_active:
                    outcomes[name] = future_by_name[name].result()
            for name, got, note, elapsed in outcomes.values():
                for o in got:
                    o['source'] = name
                    early_batch.append(o)
            if fl_refine and early_names_active:
                refine_pool = ThreadPoolExecutor(max_workers=1)
                refine_future = refine_pool.submit(fl_refine, early_batch)
            for name, _ in jobs:
                if name not in outcomes:
                    outcomes[name] = future_by_name[name].result()
        finally:
            pool.shutdown(wait=True)
    else:
        for job in jobs:
            outcomes[job[0]] = _run(job)

    if refine_future is not None:
        try:
            early_refined, fl_note = refine_future.result()
        except Exception:
            fl_error = traceback.format_exc()[-120:]
        finally:
            refine_pool.shutdown(wait=True)

    # 原 jobs 顺序回填。早批只取精查函数的输出（含替换/剔除以及未命中的原对象），
    # 绝不把同一 offer 再追加一次；其它航司原样保留，顺序与旧版一致。
    for name, got, note, elapsed in (outcomes[n] for n, _ in jobs):
        status[name] = '%s（%d 条，%.1fs）' % (note, len(got), elapsed)
        if name in early_names_active:
            for o in (early_refined if early_refined is not None else got):
                src = str(o.get('source') or '')
                if src == name or src.startswith(name + '+flightlist'):
                    offers.append(o)
        else:
            for o in got:
                o['source'] = name
                offers.append(o)

    # A73：官网航司渠道掉线 → 聚合源单航司兜底。config 里 sources.<name> 可配
    # fallback_airline 指定兜底航司；未配置则不启用（保持旧行为，零副作用）。
    fallback_raw = []
    tp_mod = next((m for m in all_mods
                   if getattr(m, 'NAME', '') == 'travelpayouts'), None)
    if tp_mod is not None and tp_mod.ready(cfg)[0]:
        for name, s in (cfg.get('sources') or {}).items():
            code = str((s or {}).get('fallback_airline') or '').strip().upper()
            if not code or not channel_offline(status.get(name, '')):
                continue
            t0 = time.time()
            try:
                got, note = tp_mod.fetch_airline(cfg, dates, code)
            except Exception:
                got, note = [], '异常 %s' % traceback.format_exc()[-120:]
            # 只补位、不改 status[name]——横幅判定看的是官网源自身成败。
            for o in got:
                o['source'] = 'travelpayouts_fallback'
                fallback_raw.append(o)
            status['travelpayouts_fallback_%s' % code.lower()] = (
                '%s 官网失败兜底：%s（%d 条，%.1fs）'
                % (name, note, len(got), time.time() - t0))

    # A356：精查接入点。① 正常路径早批已在后台精查，只把“兜底新增”的报价补查；
    # ② 上游映射不完整/只有单渠道时 deferred_full=True，等兜底齐后走旧版整批精查。
    # ③ 任一步异常只标记 status，原报价保留；不拿性能改动破坏 HU 兜底的真实直飞票面。
    if fl_refine is not None:
        if (not early_names_active):
            offers.extend(fallback_raw)
            try:
                offers, fl_note = fl_refine(offers)
            except Exception:
                fl_error = traceback.format_exc()[-120:]
        elif fallback_raw and not fl_error:
            try:
                fb_refined, fb_note = fl_refine(fallback_raw)
                offers.extend(fb_refined)
                fl_note = ((fl_note + '；兜底新增 ' + fb_note) if fl_note else fb_note)
            except Exception:
                fl_error = traceback.format_exc()[-120:]
                offers.extend(fallback_raw)
        else:
            offers.extend(fallback_raw)
        if fl_error:
            status['flightlist'] = '精查异常 %s' % fl_error
        elif fl_note is not None:
            status['flightlist'] = fl_note
            log('官网航班列表精查：%s' % fl_note)
    else:
        offers.extend(fallback_raw)
        if fl_setup_error:
            status['flightlist'] = '精查异常 %s' % fl_setup_error

    # 2026-12-16 用户要求「只看直飞/经停，不要中转」。抓取层（travelpayouts）
    # 已在源头剔除；这里再统一过滤一次作防御——新渠道/异常路径若带回中转票
    # 也不会进 best_by_date/判定/通知。单一判定点仍是 sources.drop_connections。
    offers, dropped = sources.drop_connections(offers)
    if dropped:
        log('已剔除中转票 %d 条（只看直飞/经停）' % dropped)
    return offers, status, active

def best_by_date(offers, only=None):
    """每个出行日取一条报价：先比价格，同价再比白名单优先级（龙江 > 春秋 > 南航）。"""
    best = {}
    for o in offers:
        if not o.get('date') or not o.get('price'):
            continue
        cur = best.get(o['date'])
        if cur is None or o['price'] < cur['price']:
            best[o['date']] = o
        elif only and o['price'] == cur['price'] and \
                airlines.rank(only, o.get('airline')) < airlines.rank(only, cur.get('airline')):
            best[o['date']] = o
    return best


# ---------------------------------------------------------------------------
# re-export：以下实现已抽到 report_html.py，保留同名符号供外部/守卫调用。
# ---------------------------------------------------------------------------
import report_html                                  # noqa: E402
from report_html import (                           # noqa: E402
    OFFLINE_MARKERS, channel_offline, channel_health, channel_health_html,
    _opportunity_html, body_html, budget_alert_html, leg_of, light_rows,
    esc_air, scope_line, maybe_budget_alert,
    WATCH_DATE, WATCH_AIRLINE, WATCH_PRICE_BELOW,
    watch_alert_from_offers, watch_alert_html,
)


def main(argv):
    dry = '--dry' in argv
    force = '--force' in argv
    send_all = '--all' in argv        # 演练：无视价格阈值，把今天抓到的报价全量发一封
    explain = '--explain' in argv
    only = None
    for i, a in enumerate(argv):
        if a == '--source' and i + 1 < len(argv):
            only = argv[i + 1]

    cfg = load(CFG_PATH, None)
    if not cfg:
        log('配置不可读：%s' % CFG_PATH)
        return 1
    cfg, is_return = apply_return_route(cfg, argv)   # A77：返程内存反转 + 四套隔离
    dates = dates_in_window(cfg)

    if explain:
        if not dates:
            log('出行窗口已结束（%s ~ %s）'
                % (cfg['window']['start'], cfg['window']['end']))
            return 0
        _st = load(STATE_PATH, {})
        _anchor = pricing.anchor_of(_st)
        log('窗口 %s ~ %s，共 %d 天' % (dates[0], dates[-1], len(dates)))
        log('航司范围：%s' % scope_line(cfg))
        log('动态定价：%s' % pricing.describe(cfg, _st, _anchor))
        picks = list(dict.fromkeys(dates[:: max(1, len(dates) // 6)] + dates[-1:]))
        for d in picks:
            days = (datetime.date.fromisoformat(d) - datetime.date.today()).days
            ld = pricing.days_to_eve(cfg, d)
            ln = pricing.lines(cfg, _st, days, _anchor, ladder_days=ld)
            log('  %s 周%s 距今 %2d 天 / 距除夕 %2d 天 → 触发线 ¥%d（买入 ≤¥%d）；阶梯基准 ¥%d/%d'
                % (d, WEEK[datetime.date.fromisoformat(d).weekday()], days, ld, ln.get('line', ln['watch']), ln['buy'], ln['ideal'], ln['watch']))
        for mod in sources.load_all():
            ok, why = mod.ready(cfg)
            log('  渠道 %-14s %s' % (getattr(mod, 'NAME', '?'), '可用' if ok else why))
        return 0

    if not dates:
        log('出行窗口已过期（%s ~ %s），无日期可查' % (cfg['window']['start'], cfg['window']['end']))
        print('FLIGHT_OK 窗口已结束')
        return 0

    log('=== 机票监控开始 %s→%s，窗口 %s~%s（%d 天）==='
        % (cfg['route']['from'], cfg['route']['to'], dates[0], dates[-1], len(dates)))
    budget = pricing.budget(cfg)
    log('航司范围：%s；预算含税 ≤¥%d（票价 ≤¥%d）'
        % (scope_line(cfg), budget['total_max'], budget['fare_cap']))
    offers_raw, status, active = collect(cfg, dates, only)
    for k, v in status.items():
        log('渠道 %s：%s' % (k, v))

    # 白名单外的报价只留作诊断（判断"是没票，还是只有别家"），不参与判定
    offers = [o for o in offers_raw if o.get('whitelisted', True)]
    off_offers = [o for o in offers_raw if not o.get('whitelisted', True)]
    quote_counts = {'total': len(offers_raw), 'target': len(offers), 'other': len(off_offers)}
    if offers_raw:
        log('本轮共 %d 条报价：目标航司 %d 条，其他航司 %d 条'
            % (len(offers_raw), len(offers), len(off_offers)))

    st = load(STATE_PATH, {})
    st.setdefault('alerts', {})
    gap_note = catchup_gap_note(st.get('last_run'), dry=dry)

    off_best = best_by_date(off_offers)
    only = [str(c).strip().upper()
            for c in ((cfg.get('airlines') or {}).get('only') or []) if str(c).strip()]
    best = best_by_date(offers, only)
    if not best:
        if not active:
            log('没有任何可用渠道（未配置 token/key），本次不判定、不发信。'
                '配置好 config.json 的 sources 后自动生效。')
            export_app_report(cfg, [], status, gap_note, '', '本轮没有可用的报价渠道。', quote_counts)
            mark_run(st, dry)
            st.update({'degraded': True, 'source_status': status,
                       'no_source_at': datetime.datetime.now().isoformat(timespec='seconds')})
            save(STATE_PATH, st)
            print('FLIGHT_NO_SOURCE')
            return 0
        if off_best:
            # 有价，但没一条属于白名单航司 —— 这是"目标航司没放票"，不是渠道故障，
            # 上层不该当失败处理（否则每晚都误报）。仍保留兜底预警能力。
            log('窗口内只有其他航司有价（%d 天），目标航司暂无报价；本次不判定、不发信。'
                % len(off_best))
            off_rows = light_rows(cfg, off_best)
            export_app_report(cfg, off_rows, status, gap_note, '',
                              '目标航司暂无报价，以下为其他航司参考价（不作为提醒依据）。', quote_counts)
            if maybe_budget_alert(cfg, st, [], off_rows, status, dry) == 'FAIL':
                print('FLIGHT_MAIL_FAILED')
                return 2
            mark_run(st, dry)
            st.update({'degraded': False, 'source_status': status,
                       'wl_empty_at': datetime.datetime.now().isoformat(timespec='seconds'),
                       'off_best_min': min(r['total'] for r in off_rows)})
            save(STATE_PATH, st)
            print('FLIGHT_OK WL_EMPTY')
            return 0
        log('已配置的渠道都没有取到价格（%s），本次不判定；按失败上报。'
            % '、'.join(active))
        mark_run(st, dry)
        st.update({'degraded': True, 'source_status': status,
                   'no_data_at': datetime.datetime.now().isoformat(timespec='seconds')})
        save(STATE_PATH, st)
        print('FLIGHT_NO_DATA')
        return 3

    cur_min = min(o['price'] for o in best.values())
    st.setdefault('learn', {}).setdefault('started', datetime.date.today().isoformat())
    anchor = pricing.anchor_of(st, cur_min)
    dyn_note = pricing.describe(cfg, st, anchor)
    log('动态定价：%s' % dyn_note)

    rows = []
    for d, o in best.items():
        fare = int(round(o['price']))
        level, info = pricing.judge(cfg, st, d, fare, anchor,
                                    transfers=int(o.get('transfers') or 0))
        rows.append({
            'date': d, 'fare': fare, 'price': fare,
            'total': info['total'], 'fee': info['total'] - fare,
            'days': info['days'], 'days_to_eve': info.get('days_to_eve'),
            'source': o.get('source', ''), 'level': level,
            'over_budget': bool(info.get('over_budget')),
            'line': info.get('line', info['watch']), 'buy_line': info['buy'],
            'fare_cap': info.get('fare_cap', 0),
            'step': info['step'], 'ratio': info.get('ratio', 0),
            'last_chance': bool(info.get('last_chance')),
            'refund_window': (info['days'] <= int(
                (cfg.get('seasonality') or {}).get('refund_window_days', 14))),
            'leg': leg_of(o.get('transfers')),
            'airline': o.get('airline') or '',
            'flight_no': o.get('flight_no') or '',
            'dep_time': o.get('dep_time') or '',
            'dur_min': o.get('duration_min') or 0,
        })
    # 先按含税总价，再按白名单优先级（同价时龙江优先于春秋，春秋优先于南航）
    rows.sort(key=lambda r: (r['total'], airlines.rank(only, r['airline']), r['date']))
    label = {'buy': '【立即购入】', 'watch': '【关注】', 'none': '—'}
    for r in rows:
        if r['last_chance']:
            r['level_label'] = '【最后机会】'
        elif r.get('over_budget'):
            r['level_label'] = '超预算 ¥%d' % (r['total'] - budget['total_max'])
        else:
            r['level_label'] = label[r['level']]
        log('  %s 周%s 距今%2d天 含税¥%-5d（票¥%-4d）%-8s 触发线¥%-4d %-10s %s'
            % (r['date'], WEEK[datetime.date.fromisoformat(r['date']).weekday()],
               r['days'], r['total'], r['fare'], r['leg'], r['line'], r['level_label'],
               (r['flight_no'] if r['flight_no'].startswith(r['airline'])
                else r['airline'] + r['flight_no']).strip()))
    if rows and all(r['level'] == 'none' for r in rows):
        log('本轮 %d 天报价全部未达标（预算 ¥%d）；最低含税 ¥%d，差 ¥%d'
            % (len(rows), budget['total_max'], rows[0]['total'],
               rows[0]['total'] - budget['total_max']))

    # 2026-11-28：给全部达标票打分（机会榜/文案用），但【保持价格升序】——
    # 卡片列表必须低价在前方便查看（用户 15:56 反馈：v16 用 rank 重排成机会分降序是回归）。
    # 机会分排序只用于机会榜(_opportunity_html)与挑最高分提醒(fresh)，绝不重排卡片 rows。
    try:
        rows = scoring.annotate(cfg, st, rows, key='fare')
    except Exception as e:
        log('报告机会评分失败（不影响主流程）：%s' % str(e)[-120:])

    # 先落盘 APP 报告，再走发信流程；发信失败也不影响 APP 查看。
    export_app_report(cfg, rows, status, gap_note, dyn_note, quote_counts=quote_counts, offers=offers)

    st['learn'].update({'anchor': anchor, 'week': pricing.week_index(st),
                        'ratio': round(pricing.ratio_of(cfg, pricing.week_index(st), 999), 3),
                        'at': datetime.datetime.now().isoformat(timespec='seconds')})

    if '--preview' in argv:
        # 只出 HTML 预览（真实报价 + 真实判定），不发信、不写状态，用于核对排版与口径
        i = argv.index('--preview')
        out = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith('--') else \
            os.path.join(HERE, '..', '..', 'output', '机票低价提醒_预览.html')
        out = os.path.abspath(out)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        note = ('真实报价预览（%s 抓取）：%d 个出行日有目标航司报价，'
                '预算内含税 ≤¥%d 的达标 %d 条。此页不会发信，仅用于核对排版与判定口径。'
                % (datetime.datetime.now().strftime('%m-%d %H:%M'), len(rows),
                   budget['total_max'], sum(1 for r in rows if r['level'] != 'none')))
        # 预览正文必须先过 mailkit.retheme，与 notify.send 的实际发信路径同源，
        # 否则审核看到的是换肤前的浅色版，误以为方案 2 没生效。
        try:
            import mailkit
            mail_body = mailkit.retheme(body_html(cfg, rows, status, gap_note, dyn_note))
        except Exception:
            mail_body = body_html(cfg, rows, status, gap_note, dyn_note)
        html = ('<!doctype html><meta charset="utf-8"><title>机票低价提醒 预览</title>'
                '<div style="max-width:760px;margin:24px auto;padding:0 16px">'
                '<div style="font-size:12px;color:#b9770e;background:#fff8e1;'
                'border-radius:6px;padding:8px 12px;margin-bottom:14px">%s</div>%s</div>'
                % (note, mail_body))
        with open(out, 'w', encoding='utf-8') as f:
            f.write(html)
        log('预览已写入 %s（%d KB）' % (out, len(html.encode('utf-8')) // 1024))
        print('FLIGHT_PREVIEW')
        return 0

    min_level = cfg['notify'].get('min_level', 'watch')
    want = {'buy': 1, 'watch': 2, 'none': 3}[min_level]
    hits = list(rows) if send_all else \
        [r for r in rows if {'buy': 1, 'watch': 2, 'none': 3}[r['level']] <= want]
    if send_all:
        log('演练模式（--all）：无视价格阈值，本轮 %d 条报价全部纳入邮件' % len(hits))
        # 演练时"判定"列全"—"看着像坏了，改成"离触发线还差多少 / 超预算多少"，更有信息量
        for r in rows:
            ln = r.get('line') or 0
            r['gap'] = int(r['fare'] - ln) if ln else None
            if r.get('over_budget'):
                r['level_label'] = '超预算 ¥%d' % (r['total'] - budget['total_max'])
            elif ln and r['fare'] <= ln:
                r['level_label'] = '已低于线 ¥%d' % (ln - r['fare'])
            elif ln:
                r['level_label'] = '距线 +¥%d' % (r['fare'] - ln)
            else:
                r['level_label'] = '—'

    # 2026-12-04 用户拍板：每个任务档位独立出通知。邮件时代的 12h 水位与
    # 「再跌 3% 才算新消息」阈值一并废除——同档重复执行由调度器 _slot_done
    # 槽幂等防重，不同档位之间禁止互相压制（覆盖 A9/A47-2 未命中静默条款）。
    now = datetime.datetime.now()
    fresh = [('%s|%s' % (r['date'], r['level']), r) for r in hits]
    tag = slot_tag(_arg(argv, '--task-id'))
    log('达标 %d 条，本档提醒 %d 条（跨档去重与再跌阈值已废除）'
        % (len(hits), len(fresh)))

    # 2026-11-28 机会评分：给命中票按「时间×价格×突破」打分并排序，
    # 只改提醒强度与排序，不改命中判定（A113 后每档必弹，未命中另有复核通知）。
    try:
        if fresh:
            fresh = scoring.rank(cfg, st, [r for _, r in fresh], key='fare')
            fresh = [('%s|%s' % (r['date'], r['level']), r) for r in fresh]
            best_opp = fresh[0][1].get('opportunity') or {}
            log('机会评分：最高分 %s（%s），%s'
                % (best_opp.get('score'), best_opp.get('level'),
                   scoring.describe(fresh[0][1])))
        else:
            log('机会评分：本档无达标票，跳过评分（复核通知照常写入）')
    except Exception as e:
        log('机会评分失败（不影响提醒）：%s' % str(e)[-120:])

    sent = False
    if fresh and not dry:
        top = fresh[0][1]
        prefix = cfg['notify'].get('subject_prefix', '')
        if tag:
            prefix = '【%s档】%s' % (tag, prefix)
        if send_all:
            prefix += '【演练·全量】'
        elif any(r['last_chance'] for _, r in fresh):
            prefix += '【最后机会】'
        lo_r = min((r for _, r in fresh), key=lambda x: x['total'])
        # 机会分最高的一张 = 建议优先出手的票（可能与最低价票不同）
        top_r = fresh[0][1]
        top_opp = top_r.get('opportunity') or {}
        lo_name, lo_site, _ = airlines.info(lo_r.get('airline'))
        if send_all:
            subject = '%s %d 天有价 最低含税 ¥%d（%s %s）' % (
                prefix, len(fresh), lo_r['total'], lo_r['date'][5:], lo_name)
        else:
            # 机会分优先展示：标题就能看出这张票的优先级（A: 越近除夕+越便宜=越高）
            score_tag = ('【机会分 %d】' % round(top_opp['score'])) if top_opp else ''
            subject = '%s%s %s 含税 ¥%d（%s）%s' % (
                prefix, score_tag, top_r['date'][5:], top_r['total'],
                airlines.info(top_r.get('airline'))[0],
                (' 共 %d 天达标' % len(fresh)) if len(fresh) > 1 else '')
        banner = ('<b>这是一封演练邮件</b>：无视价格阈值，把本轮抓到的全部报价列出来，'
                  '供你确认排版与口径。真实运行时只有命中【触发线】才会发信。'
                  if send_all else gap_note)
        # 独立审查 B3：机会分只决定"首选哪张"和标题，卡片列表仍按含税总价升序
        # （与 APP 报告/机会榜口径一致，不许被 rank 重排）。
        mail_rows = sorted([r for _, r in fresh[:cfg['notify']['max_rows']]],
                           key=lambda r: r['total'])
        html = body_html(cfg, mail_rows, status, banner, dyn_note)
        lines = []
        for _, r in fresh:
            nm, site, _l = airlines.info(r.get('airline'))
            lines.append('%s 周%s 距 %d 天  含税 ¥%d（票价 ¥%d）  %s %s · %s%s' % (
                r['date'], WEEK[datetime.date.fromisoformat(r['date']).weekday()],
                r['days'], r['total'], r['fare'], nm,
                (r.get('flight_no') or '').strip() or '-', r['leg'],
                ('  [' + r['level_label'] + ']') if r.get('level_label') not in (None, '—', '') else ''))
        text = ('【演练邮件】无视价格阈值，列出本轮全部报价\n'
                if send_all else '') + '\n'.join(lines)
        # A9 只要求"命中发弹窗"，机票从未要求发邮件；A5 禁止未经确认发信。
        # FLIGHT_NO_MAIL=1 时跳过邮件、只写 APP 通知（本地点火器默认开启）。
        if os.environ.get('FLIGHT_NO_MAIL') == '1':
            log('FLIGHT_NO_MAIL=1：跳过提醒邮件，只写 APP 弹窗（遵守 A5）')
            sent = True
        else:
            ok, msg = notify.send(subject, html=html, text=text or '（见 html）')
            log('提醒邮件%s：%s' % ('已发送' if ok else '发送失败', msg))
            if not ok:
                print('FLIGHT_MAIL_FAILED')
                return 2
            sent = True
        # 命中时写一条 APP 通知。
        # 2026-11-30 A65：通知生产归云端（关机也弹，A58），本机点火器只更新报告/state。
        # 本机与云端各自独立跑 check.py，若两边都写通知 → 同一槽命中会弹两条完全相同
        # （见 14:00:29 / 14:00:44 双弹）。本机点火器注入 FLIGHT_NO_NOTICE=1 跳过写入，
        # 云端 scheduled.yml 不注入 → 只有云端写。state/alerts/fare_lows 仍照常推进，
        # 去重水位不回退，本机停写不影响下次云端判断。
        try:
            if os.environ.get('FLIGHT_NO_NOTICE') == '1':
                log('FLIGHT_NO_NOTICE=1：本机跳过 APP 通知写入（A65 云端专属，水位照常推进）')
            else:
                notices = os.environ.get('NOTICES_FILE') or os.path.normpath(
                    os.path.join(HERE, '..', '..', '..', 'data', 'notifications', 'notices.json'))
                opp_txt = ''
                if top_opp:
                    opp_txt = '【机会分 %d · %s】%s；' % (
                        round(top_opp.get('score') or 0),
                        '强提醒' if top_opp.get('level') == 'strong' else '常规',
                        scoring.describe(top_r))
                txt = '%s%s首选 %s 含税 ¥%d（%s），距%s %d 天；最低含税 ¥%d（%s %s）。已达出手基准，建议查看。' % (
                    (tag + '档比价：') if tag else '', opp_txt, top_r['date'][5:], top_r['total'],
                    airlines.info(top_r.get('airline'))[0],
                    '回深日' if IS_RETURN else '除夕', top_opp.get('days_to_eve', 0),
                    lo_r['total'], airlines.info(lo_r.get('airline'))[0], lo_r['date'][5:])
                notice_level = 'strong' if top_opp.get('level') == 'strong' else (
                    'warn' if any(r['level'] == 'buy' for _, r in fresh) else 'info')
                append_app_notice(
                    notices, 'flight-hit-%s' % ('return-' if IS_RETURN else ''),
                    'flight_hit_return' if IS_RETURN else 'flight_hit',
                    subject, txt, notice_level, top_opp.get('score') if top_opp else None,
                    '-flighthit-return' if IS_RETURN else '-flighthit')
                log('APP 命中通知已写入')
        except Exception as e:
            log('APP 命中通知写入失败（不影响主流程）：%s' % str(e)[-160:])
        if not send_all:
            st.setdefault('alert_px', {})
            for key, r in fresh:
                st['alerts'][key] = now.isoformat(timespec='seconds')
                st['alert_px'][r['date']] = r['total']
    elif dry and fresh:
        log('演练模式，本应发送提醒：%s' % '，'.join('%s含税¥%d' % (r['date'], r['total'])
                                                for _, r in fresh[:5]))
    elif not dry and not send_all:
        # 2026-12-04 每档必弹：本档没有达标票也写一条带档位标识的复核通知。
        # 与命中通知、其他档位内容不同，不雷同；覆盖 A9/A47-2「未命中静默」。
        try:
            if os.environ.get('FLIGHT_NO_NOTICE') == '1':
                log('FLIGHT_NO_NOTICE=1：本机跳过 APP 复核通知写入')
            else:
                notices = os.environ.get('NOTICES_FILE') or os.path.normpath(
                    os.path.join(HERE, '..', '..', '..', 'data', 'notifications', 'notices.json'))
                lo = rows[0] if rows else None
                if lo:
                    title = ('【%s档·复核】机票比价 无新低 最低 ¥%d' % (tag, lo['total'])
                             if tag else '【机票复核】比价完成 无新低 最低 ¥%d' % lo['total'])
                    body = ('%s档比价完成：本档无新增达标票；当前最低含税 ¥%d（%s %s · %s）。详情见机票报告。'
                            % (tag or '本', lo['total'], airlines.info(lo.get('airline'))[0],
                               lo['date'][5:], lo.get('leg') or ''))
                else:
                    title = ('【%s档·复核】机票比价 未取到报价' % tag
                             if tag else '【机票复核】比价完成 未取到报价')
                    body = '%s档比价完成：本档未取到有效报价，详情见机票报告。' % (tag or '本')
                append_app_notice(notices, 'flight-review-', 'flight_hit',
                                  title, body, 'info', decision_suffix='-flightreview')
                log('APP 复核通知已写入（本档无达标票）')
                sent = True
        except Exception as e:
            log('APP 复核通知写入失败（不影响主流程）：%s' % str(e)[-160:])

    # 预算内无票的兜底预警（只在没有达标票时才有意义，避免和正常提醒重复）
    if not sent and not send_all:
        off_rows = light_rows(cfg, off_best) if off_best else []
        ba = maybe_budget_alert(cfg, st, rows, off_rows, status, dry)
        if ba == 'FAIL':
            print('FLIGHT_MAIL_FAILED')
            return 2
        if ba:
            sent = True

    snaps = st.get('snapshots') or []
    snaps.append({'ts': now.isoformat(timespec='seconds'),
                  'best': {r['date']: r['price'] for r in rows[:40]}})
    for k in ('no_data_at', 'no_source_at'):     # 本次取到价了，清掉历史故障标记
        st.pop(k, None)
    mark_run(st, dry)
    st.update({'degraded': False,
               'source_status': status,
               'snapshots': snaps[-int(cfg.get('state_keep_snapshots', 240)):],
               'last_best': rows[0] if rows else None})
    # 只保留近 30 天的提醒指纹
    cut = (now - datetime.timedelta(days=30)).isoformat(timespec='seconds')
    st['alerts'] = {k: v for k, v in st['alerts'].items() if v >= cut}
    # A52-A：每轮比价后写入「每个出发日的最低票价纪录」，供下次比价判定破纪录加分。
    # 必须在本轮 annotate/rank 打分之后、save 之前——本轮不与本轮比。
    try:
        scoring.update_low_records(cfg, st, rows)
    except Exception as e:
        log('最低价纪录写入失败（不影响主流程）：%s' % str(e)[-120:])
    save(STATE_PATH, st)

    log('=== 机票监控结束，最低含税 ¥%d（票价 ¥%d · %s）%s ==='
        % (rows[0]['total'], rows[0]['fare'], rows[0]['date'],
           '，已发提醒' if sent else ''))
    print('FLIGHT_OK ALERT_SENT' if sent else 'FLIGHT_OK')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        log('未捕获异常：\n%s' % traceback.format_exc()[-800:])
        sys.exit(1)

# -*- coding: utf-8 -*-
"""每日自动更新入口：先抓增量，检测到新数据才重建交付物。

设计目标：
  1. 幂等：数据源没更新时只抓少量增量接口，不重算、不重写 Excel/HTML。
  2. 快速：日常约 1-2 分钟（增量行情 8 次请求 + 份额 1-2 次 + 融资 1-2 次）。
  3. 稳健：单源失败不影响其他源，日志记录在 daily_update.log。
  4. 静默：周末/节假日没有新交易日数据时不发任何邮件（含异动提醒）。
     额外的 state.json 记录"已推送的最新交易日"，即使缓存文件被重写触发重建，
     只要交易日没变也不会重复发信。

用法（自动化每天 08:30 调用）：
    python rebuild/daily_update.py            # 有新数据才重建+发信
    python rebuild/daily_update.py --force    # 强制重建并按当前数据补发一次
"""
import os, sys, json, time, datetime, hashlib, subprocess, traceback

# 任务计划（以及任何无控制台的入口）下，Python 的 stdout 默认是 GBK/代码页 936。
# 一旦 print 遇到 GBK 无法表示的字符（子进程输出的解码残片、生僻字等）就会抛
# UnicodeEncodeError，把整轮更新打挂。这里强制 UTF-8 且允许替换字符兜底。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# 子进程统一走 UTF-8，避免"父进程按 UTF-8 解码、子进程按 GBK 输出"的错配。
ENV = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, 'cache')
OUT = os.path.dirname(ROOT) + '/output'
PY = sys.executable
# 从 Store 别名(WindowsApps)启动时 sys.executable 是转发器，直接给子进程用容易出岔子，
# 优先换成真实安装路径。
if not os.path.exists(PY) or 'WindowsApps' in PY:
    _cand = os.path.join(sys.base_prefix, 'python.exe')
    if os.path.exists(_cand):
        PY = _cand
LOG = os.path.join(ROOT, 'daily_update.log')
STATE = os.environ.get('ETF_STATE') or os.path.join(ROOT, 'state.json')
# 单实例锁：Windows 计划任务与 WorkBuddy 客户端自动化可能在同一分钟各自触发，
# 并发跑会互相覆盖 cache/state，用锁文件保证同一时刻只有一个实例真正执行。
LOCK = os.path.join(ROOT, 'daily_update.lock')
LOCK_TTL = 45 * 60
KEYS = ('hs300', 'sse50', 'chinext')
DATA_PATH = os.path.join(OUT, 'dashboard_data.json')


def export_app_report():
    """把已生成的 ETF 看板复制到 APP 报告目录，供 WebView 查看。失败不影响主流程。"""
    try:
        reports = os.environ.get('REPORTS_DIR') or os.path.normpath(
            os.path.join(os.path.dirname(os.path.dirname(ROOT)), 'data', 'reports'))
        src = os.path.join(OUT, 'ETF合计看板.html')
        if not os.path.exists(src):
            return
        os.makedirs(reports, exist_ok=True)
        # 方案2终版：APP 落地首帧即深墨青绿（治本白闪/横滑/提示字重叠）。
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(ROOT), 'shared'))
            import report_theme
            with open(src, encoding='utf-8') as f:
                final_html = report_theme.finalize(f.read())
            with open(os.path.join(reports, 'etf.html'), 'w', encoding='utf-8') as f:
                f.write(final_html)
        except Exception:
            import shutil
            shutil.copyfile(src, os.path.join(reports, 'etf.html'))
        log('APP ETF 报告已写入 %s' % reports)
    except Exception as e:
        log('APP ETF 报告写入失败（不影响主流程）: %s' % str(e)[-160:])


def log(msg):
    line = '[%s] %s' % (datetime.datetime.now().strftime('%m-%d %H:%M:%S'), msg)
    try:
        print(line, flush=True)
    except Exception:
        pass   # 控制台编码问题不能让日志或主流程中断
    try:
        with open(LOG, 'a', encoding='utf-8', errors='replace') as f:
            f.write(line + '\n')
    except Exception:
        pass


def run(script, *args, timeout_sec=None):
    """执行子脚本并转发输出。

    A58（2026-11-30）：境外 GitHub Actions runner 抓境内交易所接口时，
    fetch_all 的多次 30s urlopen 超时会累加到 480s，导致整个任务被 executor
    杀掉、写 error 通知——用户关机时收到的是"执行失败"而不是正常结果。
    抓取阶段改为有界超时：到点杀子进程、保留旧数据继续走静默判断；
    重建阶段仍严格（不加 timeout），数据没真更新不许假装成功。
    """
    p = subprocess.Popen([PY, os.path.join(ROOT, script)] + list(args), cwd=ROOT, env=ENV,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding='utf-8', errors='replace', bufsize=1)
    timed_out = False
    if timeout_sec:
        try:
            out, _ = p.communicate(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            p.kill()
            out, _ = p.communicate()
            timed_out = True
    else:
        out, _ = p.communicate()
    for line in (out or '').splitlines():
        line = line.rstrip().replace('\ufffd', '?')
        if line:
            log('  ' + line)
    if timed_out:
        # A102c：此前超时直接 return，子进程已产出的 stage 日志全被丢掉，
        # 只能看到"超时"却不知道卡在哪个 stage。先打完再返回。
        log('%s 超时(%ss)，已终止，保留旧数据继续（A58 云端降级）' % (script, timeout_sec))
        return -2
    if p.returncode != 0:
        raise RuntimeError('%s 失败(exit %d)' % (script, p.returncode))
    return p.returncode


def fingerprint():
    """用缓存文件集合的 mtime+size 生成指纹，判断是否真的抓到了新数据。

    扫描整个 cache 目录（而非固定几个文件）：成分股调样、单只 ETF 行情更新
    都可能只改动其中一个文件，漏检会导致当天静默跳过。
    """
    h = hashlib.md5()
    try:
        names = sorted(n for n in os.listdir(CACHE) if n.endswith('.json'))
    except Exception:
        names = []
    for n in names:
        p = os.path.join(CACHE, n)
        try:
            s = os.stat(p)
            h.update(('%s:%d:%d|' % (n, s.st_mtime_ns, s.st_size)).encode())
        except Exception:
            continue
    return h.hexdigest()


def load_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(d):
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def _keep_awake(on):
    """运行期间阻止系统按"无人参与睡眠超时"回睡。

    定时唤醒属于"无人参与"场景，Windows 默认 2 分钟后自动睡回去。日常一轮
    只要十几秒，但成分股缓存到期或网络重试时可能拖到 1 分钟以上，一旦半途
    睡回去会打断抓取和写盘。这里用电源请求把这段时间钉住，结束时释放。
    """
    if os.name != 'nt':
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED if on else ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def acquire_lock():
    """抢单实例锁；抢不到返回 False。超过 TTL 的残留锁视为脏数据清掉。"""
    try:
        if os.path.exists(LOCK):
            if time.time() - os.path.getmtime(LOCK) < LOCK_TTL:
                return False
            os.remove(LOCK)
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False
    except Exception:
        return True   # 锁机制本身出错时不阻塞主流程


def release_lock():
    try:
        os.remove(LOCK)
    except Exception:
        pass


def shares_coverage():
    """返回 (行情最新日, 沪市份额最新日, 深市份额最新日)。

    用于 F14/A195 数据完整性门禁：净申赎 = 份额差分 × 均价，若份额落后行情，
    报告就会出现"行情新 / 净申赎旧"的残缺日期（2026-12-11 用户截图事故）。
    """
    def _last(path, key='qfq'):
        try:
            with open(os.path.join(CACHE, path), encoding='utf-8') as f:
                d = json.load(f)
            if key:
                rows = d.get(key) or d.get('day') or []
                return rows[-1][0] if rows else ''
            # shares_sse.json 是 {date: {...}} 字典
            return max(d.keys()) if d else ''
        except Exception:
            return ''

    market = _last('tx_510300.json')
    sse = _last('shares_sse.json', key=None)
    szse = ''
    try:
        with open(os.path.join(CACHE, 'shares_szse.json'), encoding='utf-8') as f:
            sz = json.load(f)
        dates = set()
        for _seg, rec in (sz or {}).items():
            dates.update(rec.keys())
        # 深市 key 形如 20261210（无横线）或 2026-12-10，统一成带横线比较
        norm = []
        for d in dates:
            if len(d) == 8 and d.isdigit():
                norm.append('%s-%s-%s' % (d[:4], d[4:6], d[6:]))
            else:
                norm.append(d)
        szse = max(norm) if norm else ''
    except Exception:
        pass
    return market, sse, szse


def shares_coverage_ok(market, sse, szse, max_gap_days=3):
    """份额是否已覆盖到行情最新交易日附近；缺口 > max_gap_days 视为残缺。"""
    if not market:
        return True  # 行情都读不到，不构成"行情新份额旧"，交给后续流程处理
    if not sse or not szse:
        return False
    try:
        md = datetime.date.fromisoformat(market[:10])
        for sh in (sse, szse):
            gap = (md - datetime.date.fromisoformat(sh[:10])).days
            if gap > max_gap_days:
                return False
    except Exception:
        return False
    return True


def source_date():
    """数据源（行情缓存）的最新交易日，用来判断"是否出现新交易日"。"""
    try:
        with open(os.path.join(CACHE, 'tx_510300.json'), encoding='utf-8') as f:
            d = json.load(f)
        rows = d.get('qfq') or d.get('day') or []
        return rows[-1][0] if rows else ''
    except Exception:
        return ''


def latest_date():
    """三组"共同覆盖"的最新交易日（各组末条的最小值）；读不到返回空串。

    上证50 只含 510050（纯沪市），而沪深300/创业板要等深市份额，所以经常
    只有上证50 先拿到新一天。若取最大值，会把"仅一组有数据"的日子记成已推送，
    等其余组补齐后反而被判为已推送而漏发当天日报。
    """
    try:
        with open(DATA_PATH, encoding='utf-8') as f:
            d = json.load(f)
        ds = [d[k]['flow'][-1]['date'] for k in KEYS if d.get(k, {}).get('flow')]
        return min(ds) if ds else ''
    except Exception:
        return ''


def main():
    argv = sys.argv[1:]
    unknown = [a for a in argv if a != '--force']
    if unknown:
        print('用法: python daily_update.py [--force]  （--force: 忽略变化检测，强制重建并补发一封）')
        return 0
    # A115（2026-12-04）：APP「ETF 看板」预设 command 写死 daily_update.py（A58
    # 工程字段 APP 不可改），但云端 runner 抓境内接口会超时累加成 683s，480s timeout
    # 下 APP 收到的是"执行失败"而非正常结果（A58 取证）。云端一律委托现行轻量脚本
    # etf_cloud_notice.py：只读报告日期 + 写成功标记，数据由本机/refresh 负责。
    # 本地运行（无 GITHUB_ACTIONS）保持原完整重算能力，脚本本身不废。
    #
    # A122（2026-12-05）：上面这句"数据由 refresh 负责"在 A115 后其实断了——
    # refresh-report.yml 的 ETF 重建槽也在云端跑同一个 daily_update.py，同样被委托
    # 成 0.03s 核验，ETF 数据永远停在旧交易日。给 refresh 专用开关
    # ETF_CLOUD_FORCE_REBUILD=1：只有它注入时走完整重算；APP 预设任务不带此开关，
    # 仍走轻量核验（A115 不回退），本地运行也不受影响。
    if (os.environ.get('GITHUB_ACTIONS') == 'true'
            and not os.environ.get('ETF_CLOUD_FORCE_REBUILD')):
        import etf_cloud_notice
        return etf_cloud_notice.main()
    force = '--force' in argv
    if not acquire_lock():
        log('另一个实例正在运行（锁文件 %s 未释放），本次直接跳过。' % os.path.basename(LOCK))
        return 0
    _keep_awake(True)
    try:
        return _run(force)
    finally:
        _keep_awake(False)
        release_lock()


def _run(force):
    log('=== 每日更新开始%s ===' % ('（强制）' if force else ''))
    before = fingerprint()

    try:
        # 1. 增量抓取（行情/份额/成分股；融资单独走稳健脚本）
        # A58：抓取阶段必须有界超时，境外 runner 上不能让多次 30s 网络超时
        # 累加成整任务 480s 超时（那样 APP 收到的是失败弹窗）。
        # A58b（2026-12-02 10:20 事故）：云端 150s 会把 fetch_all 杀在半路，
        # 旧逻辑 return -2 后继续重建 → make_html IndexError（残缺数据）。
        # 放宽到 300s，且超时必须终止，绝不拿残缺数据覆盖好报告。
        code = run('fetch_all.py', 'quotes', 'shares', 'cons', timeout_sec=300)
        if code == -2:
            log('行情抓取超时，终止本次重建（避免残缺数据覆盖报告）')
            return 1
        # 2. 融资增量：两所各只抓新增交易日
        try:
            run('fetch_margin.py', 'szse', timeout_sec=180)
        except Exception as e:
            log('深交所融资抓取失败（保留旧数据）: %s' % e)
        try:
            run('fetch_margin.py', 'sse', timeout_sec=180)
        except Exception as e:
            log('上交所融资抓取失败（保留旧数据）: %s' % e)
    except Exception as e:
        log('抓取阶段异常: %s\n%s' % (e, traceback.format_exc()[-500:]))
        return 1

    # A195/F14 数据完整性门禁（2026-12-11 净申赎残缺事故根治）：
    # 「行情新 / 份额旧」的残缺报告根源是上游份额接口瞬时抖动被静默吞掉。
    # 第一道防线：份额没覆盖到行情最新日时，再跑一轮 shares（内置串行重试轮自愈），
    # 绝大多数瞬时故障在此恢复。第二道防线：仍不覆盖则拒绝重建，保留云端上一份
    # 完整报告，绝不把残缺版 commit 上云覆盖好数据（用户宁可看到上一天完整数据，
    # 也不要看到"行情 12-10 / 净申赎 12-01"的错乱报告）。
    market, sse, szse = shares_coverage()
    if not shares_coverage_ok(market, sse, szse):
        log('F14 份额覆盖不足（行情 %s / 沪 %s / 深 %s），补抓一轮 shares...' % (market, sse, szse))
        try:
            run('fetch_all.py', 'shares', timeout_sec=180)
        except Exception as e:
            log('F14 补抓 shares 异常（保留旧数据）: %s' % e)
        market, sse, szse = shares_coverage()
        if not shares_coverage_ok(market, sse, szse):
            log('F14 份额仍未覆盖行情最新日（行情 %s / 沪 %s / 深 %s）——拒绝重建，'
                '保留云端上一份完整报告，不产出残缺报告。' % (market, sse, szse))
            return 2  # 非零退出：云端 workflow 的 commit 步骤会因空 diff 或显式判断保留旧报告

    after = fingerprint()
    changed = force or (before != after)
    src = source_date()
    state = load_state()
    sent = state.get('last_sent_date') or ''

    # 静默条件：缓存没变化，且数据源没有出现"尚未推送过"的新交易日
    if not changed and (not src or src == sent):
        log('无新数据（最新交易日 %s，已推送过），静默结束，不重建、不发邮件。' % (src or '-'))
        export_app_report()  # 无新数据时也保证 APP 能看到已有看板
        return 0

    why = '强制' if force else ('缓存有更新' if changed else '新交易日 %s 未推送' % src)
    log('开始重建（触发：%s）...' % why)
    try:
        run('build_dashboard.py')
        run('excel_from_dashboard.py')
        run('make_html.py')
        export_app_report()
    except Exception as e:
        log('重建阶段失败: %s\n%s' % (e, traceback.format_exc()[-500:]))
        return 1

    cur = latest_date()
    if not force and cur and sent and cur <= sent:
        log('最新交易日仍为 %s（已推送过），本次仅重建、不发信。' % cur)
        log('=== 每日更新完成（无邮件） ===')
        return 0

    if _send_mail():
        state.update({'last_sent_date': cur,
                      'last_sent_at': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
        save_state(state)
        log('已记录推送交易日：%s' % cur)
    log('=== 每日更新完成 ===')
    return 0


def _send_mail():
    """发送日报与异动提醒；未配置或失败都不影响主流程。返回是否发送成功。

    设置环境变量 ETF_NO_MAIL=1 可走完整流程但跳过实际发信（演练用）。
    """
    if os.environ.get('ETF_NO_MAIL'):
        log('ETF_NO_MAIL=1，演练模式：跳过发信。')
        return False
    cfg_path = os.path.join(ROOT, 'mail_config.json')
    if not os.path.exists(cfg_path):
        log('未配置 mail_config.json，跳过邮件。')
        return False
    try:
        with open(cfg_path, encoding='utf-8') as f:
            code = (json.load(f).get('auth_code') or '').strip()
        if not code or '授权码' in code:
            log('mail_config.json 未填入 auth_code，跳过邮件。')
            return False
    except Exception:
        pass
    try:
        run('send_report.py')
        return True
    except Exception as e:
        log('邮件发送失败（不影响数据更新）: %s' % str(e)[-200:])
        return False


if __name__ == '__main__':
    sys.exit(main())

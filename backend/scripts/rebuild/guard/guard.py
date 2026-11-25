# -*- coding: utf-8 -*-
"""定时任务保障程序 —— 通用执行器。

设计目标：把「自动唤醒 → 抓数据 → 发邮件 → 允许睡回去」这条链路里所有
容易出错的环节，一次性固定成框架。以后新增任何定时任务，**只改 jobs.json**，
不再复制粘贴脚本。

框架负责的事（业务脚本一概不用管）：
  1. 幂等     —— 当天成功过就不再跑；重入（事件触发器/多次定时）不会重复发信
  2. 窗口     —— 只在指定时间窗内执行，避免"一唤醒就发信"
  3. 保活     —— 全程持有电源请求，任务没做完系统睡不回去；做完再多撑 settle 秒
  4. 上限     —— 最长保活 max_session_sec，任务持续失败也不会整夜不睡
  5. 网络等待 —— S3 唤醒后 WiFi 重连需要时间，先等网络就绪再跑
  6. 重试     —— 单步失败自动重试，网络抖动不致命
  7. 断言     —— 业务脚本必须输出指定成功标记，rc=0 但没干活也算失败
  8. 告警     —— 重试后仍失败，发一封告警邮件（每个任务每天最多一封）
  9. 审计     —— 每次运行写 logs/<job>.log + state.json，供体检与追责
 10. 锁       —— 同一任务不允许并发（脏锁自动回收）

用法：
    python guard.py --due                 # 计划任务入口：跑当前"该跑且未完成"的任务
    python guard.py --due --force         # 忽略窗口与完成标记，全量补跑
    python guard.py --job etf             # 只跑指定任务
    python guard.py --due --dry           # 演练：一切照跑，但不发信
    python guard.py --list                # 看注册表
    python guard.py --status              # 看最近运行结果
    python guard.py --add <id> <script> <HH:MM>   # 新任务脚手架
"""
import os
import re
import sys
import json
import time
import socket
import ctypes
import datetime
import threading
import subprocess
import traceback

GUARD = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(GUARD)                 # rebuild/
PROJECT = os.path.dirname(ROOT)               # 项目根
OUT = os.path.join(ROOT, 'output')
LOGS = os.path.join(GUARD, 'logs')
LOCKDIR = os.environ.get('GUARD_LOCKDIR') or GUARD   # 测试时可隔离锁目录
CFG_PATH = os.environ.get('GUARD_CFG') or os.path.join(GUARD, 'jobs.json')
STATE_PATH = os.environ.get('GUARD_STATE') or os.path.join(GUARD, 'state.json')
WEATHER = os.environ.get('WB_WEATHER') or 'C:/Users/Wzh97/WorkBuddy/automation-2026-11-24-18-32-38'

PY = sys.executable
# 从 Store 别名(WindowsApps)启动时 sys.executable 是转发器，交给子进程容易出岔子
if not os.path.exists(PY) or 'WindowsApps' in PY:
    _cand = os.path.join(sys.base_prefix, 'python.exe')
    if os.path.exists(_cand):
        PY = _cand

# 任务计划是无控制台环境，stdout 默认 GBK，中文/替换字符会直接打挂
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
ENV = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

for _d in (LOGS,):
    os.makedirs(_d, exist_ok=True)


# ----------------------------------------------------------------- 基础设施
def _write(path, line):
    try:
        with open(path, 'a', encoding='utf-8', errors='replace') as f:
            f.write(line + '\n')
    except Exception:
        pass


def rotate_logs(limit=2 * 1024 * 1024):
    """日志超过 2MB 就滚成 .1，避免长期运行撑爆磁盘。"""
    try:
        for n in os.listdir(LOGS):
            if not n.endswith('.log'):
                continue
            p = os.path.join(LOGS, n)
            if os.path.getsize(p) > limit:
                os.replace(p, p + '.1')
    except Exception:
        pass


def _stamp():
    return datetime.datetime.now().strftime('%m-%d %H:%M:%S')


def log(msg, job=None):
    line = '[%s] %s' % (_stamp(), msg)
    try:
        print(line, flush=True)
    except Exception:
        pass
    _write(os.path.join(LOGS, 'guard.log'), line)
    if job:
        _write(os.path.join(LOGS, '%s.log' % job), line)


def uptime_sec():
    """系统已开机秒数：用来判断本次是不是"刚从睡眠被唤醒"。"""
    if os.name != 'nt':
        return -1
    try:
        return ctypes.windll.kernel32.GetTickCount64() // 1000
    except Exception:
        return -1


def started_by_wake(limit=1800):
    up = uptime_sec()
    return 0 <= up <= limit


def load_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, (dict, list)) else default
    except Exception:
        return default


def save_json(path, data):
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception as e:
        log('状态写入失败（不影响主流程）: %s' % e)


def load_cfg():
    cfg = load_json(CFG_PATH, None)
    if not cfg:
        raise SystemExit('注册表不可读或为空：%s' % CFG_PATH)
    d = cfg.setdefault('defaults', {})
    d.setdefault('window', ['06:00', '11:00'])
    d.setdefault('grace_min', 150)
    d.setdefault('max_session_sec', 2700)
    d.setdefault('settle_sec', 120)
    d.setdefault('retry', 1)
    d.setdefault('retry_delay', 20)
    d.setdefault('keep_alive_tick', 20)
    d.setdefault('net_wait_sec', 180)
    d.setdefault('wait_due_max_min', 15)
    d.setdefault('alert_on_fail', True)
    d.setdefault('history_days', 30)
    return cfg


def hhmm(s):
    h, m = str(s).split(':')[:2]
    return int(h) * 60 + int(m)


def resolve(tpl):
    """展开路径变量，统一成 Windows 绝对路径。"""
    if not isinstance(tpl, str):
        return tpl
    return (tpl.replace('{PY}', PY)
               .replace('{GUARD}', GUARD)
               .replace('{ROOT}', ROOT)
               .replace('{PROJECT}', PROJECT)
               .replace('{OUT}', OUT)
               .replace('{WEATHER}', WEATHER)
               .replace('/', os.sep))


class AwakeKeeper:
    """后台线程持续申请"别睡"电源请求，带总时长上限。

    SetThreadExecutionState 按线程生效，系统只要有一个线程持有
    ES_SYSTEM_REQUIRED 就不会睡眠。每 keep_alive_tick 秒续期，防止请求过期；
    到上限主动放弃，避免任务长期失败时整夜不睡。
    本类**只申请"别睡"，从不主动睡眠/关机**，所以不会出现"本来开着却被关掉"。
    """

    def __init__(self, max_sec=2700, tick=20):
        self.max_sec, self.tick = max_sec, tick
        self.t0 = time.time()
        self._stop = threading.Event()
        self._th = None
        self.ok = False
        self.expired = False

    def _call(self, flags):
        try:
            return ctypes.windll.kernel32.SetThreadExecutionState(flags) != 0
        except Exception:
            return False

    def _loop(self):
        while not self._stop.is_set():
            self.ok = self._call(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) or self.ok
            if time.time() - self.t0 > self.max_sec:
                self.expired = True
                log('保活已达上限 %d 分钟，停止续期（避免任务长期失败导致整夜不睡）'
                    % (self.max_sec // 60))
                break
            self._stop.wait(self.tick)
        self._call(ES_CONTINUOUS)

    def start(self):
        if os.name != 'nt':
            return self
        self._th = threading.Thread(target=self._loop, daemon=True)
        self._th.start()
        return self

    def release(self):
        self._stop.set()
        if self._th:
            self._th.join(timeout=3)

    def left(self):
        return max(0, int(self.max_sec - (time.time() - self.t0)))


def pid_alive(pid):
    """判断锁里的 PID 是否还活着（Windows 用 OpenProcess+WaitForSingleObject，安全无害）。"""
    try:
        pid = int(pid)
        if pid <= 0:
            return False
        if os.name != 'nt':
            return True
        h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)   # SYNCHRONIZE
        if not h:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        return True


class Lock:
    """O_EXCL 单实例锁，超过 ttl 的残留锁视为脏锁自动回收。"""

    def __init__(self, name, ttl=45 * 60):
        self.path = os.path.join(LOCKDIR, '%s.lock' % name)
        self.ttl = ttl
        self.held = False

    def acquire(self):
        try:
            if os.path.exists(self.path):
                if time.time() - os.path.getmtime(self.path) < self.ttl:
                    try:
                        owner = open(self.path, encoding='utf-8').read().strip()
                    except Exception:
                        owner = ''
                    if pid_alive(owner):        # 持有者还活着才算真占用
                        return False
                    log('回收死进程残留锁 %s（pid=%s）' % (os.path.basename(self.path), owner))
                os.remove(self.path)
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            self.held = True
            return True
        except FileExistsError:
            return False
        except Exception:
            self.held = True     # 锁机制自身出错时不阻塞主流程
            return True

    def release(self):
        if not self.held:
            return
        try:
            os.remove(self.path)
        except Exception:
            pass


def net_wait(hosts, limit):
    """等网络就绪（唤醒后 WiFi 需重连）。任一目标可连即视为就绪。"""
    if not hosts:
        return True, 0.0
    t0 = time.time()
    last = ''
    while time.time() - t0 < limit:
        for h in hosts:
            host, _, port = str(h).partition(':')
            try:
                with socket.create_connection((host, int(port or 443)), timeout=3):
                    return True, round(time.time() - t0, 1)
            except Exception as e:
                last = str(e)
        time.sleep(3)
    log('网络等待超时（%ss，最后错误 %s）' % (limit, last[:80]))
    return False, round(time.time() - t0, 1)


def run_step(job_id, step, dry):
    """跑一个步骤，逐行转发到 job 日志。返回 (成功?, 输出尾部)。"""
    use_dry_cmd = bool(dry and step.get('cmd_dry'))
    cmd = step.get('cmd_dry') if use_dry_cmd else step.get('cmd')
    cmd = [resolve(c) for c in (cmd or [])]
    cwd = resolve(step.get('cwd') or ROOT)
    timeout = int(step.get('timeout') or 420)
    # 演练用的是"不发信"的替代命令，成功标记（如 SENT）自然不存在，此时不做断言
    expects = [] if use_dry_cmd else (step.get('expect') or [])
    name = step.get('name') or os.path.basename(str(cmd[0]) if cmd else 'step')
    log('--- %s 开始 ---' % name, job_id)

    if not cmd:
        log('%s 未配置命令' % name, job_id)
        return False, ''
    script = cmd[1] if len(cmd) > 1 else cmd[0]
    if script.lower().endswith('.py') and not os.path.exists(script):
        log('%s 脚本不存在：%s' % (name, script), job_id)
        return False, ''

    t0 = time.time()
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', errors='replace', bufsize=1, env=ENV)
    except Exception as e:
        log('%s 启动失败：%s' % (name, e), job_id)
        return False, ''
    lines = []
    try:
        for line in p.stdout:
            line = (line or '').replace('\ufffd', '').rstrip()
            if line:
                lines.append(line)
                log('  ' + line, job_id)
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        log('%s 超时（%d 秒），已终止' % (name, timeout), job_id)
        try:
            p.kill()
        except Exception:
            pass
        return False, '\n'.join(lines[-25:])
    except Exception:
        log('%s 读取输出异常：%s' % (name, traceback.format_exc()[-200:]), job_id)

    out = '\n'.join(lines)
    rc = p.returncode
    hit = (not expects) or any(m in out for m in expects)
    ok = (rc == 0) and hit
    tail = '' if ok else out[-1200:]
    log('--- %s 结束 rc=%s 用时 %.1fs → %s%s ---' % (
        name, rc, time.time() - t0, '成功' if ok else '失败',
        '' if ok or not expects else '（未出现成功标记 %s）' % '/'.join(expects)), job_id)
    return ok, tail


# ----------------------------------------------------------------- 状态
def today():
    return datetime.date.today().isoformat()


def load_state():
    st = load_json(STATE_PATH, {})
    st.setdefault('version', 1)
    st.setdefault('history', {})
    st.setdefault('alerts', {})
    return st


def prune(st, days):
    keep = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    for d in [d for d in st.get('history', {}) if d < keep]:
        st['history'].pop(d, None)


def record(st, job_id, ok, sec, attempts, reason='', dry=False):
    rec = {'ok': bool(ok), 'at': datetime.datetime.now().strftime('%H:%M:%S'),
           'sec': round(sec, 1), 'attempts': attempts}
    if reason:
        rec['reason'] = reason[:500]
    if dry:
        rec['dry'] = True      # 演练不算"今天已完成"，避免把真实任务挤掉
    st.setdefault('history', {}).setdefault(today(), {})[job_id] = rec
    st['last_run_at'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    save_json(STATE_PATH, st)
    return rec


def done_today(st, job_id):
    rec = (st.get('history', {}).get(today(), {}).get(job_id) or {})
    return bool(rec.get('ok')) and not rec.get('dry')


# ----------------------------------------------------------------- 告警
def send_alert(subject, rows, foot=''):
    try:
        sys.path.insert(0, GUARD)
        import notify
        html = notify.alert_html(subject, rows, foot)
        txt = '\n'.join('%s: %s' % (k, v) for k, v in rows)
        ok, msg = notify.send(subject, html=html, text=txt)
        log('告警邮件%s：%s' % ('已发出' if ok else '未发出', msg))
        return ok
    except Exception as e:
        log('告警邮件异常：%s' % str(e)[-200:])
        return False


ALERT_TIP = ('保障程序已尝试重试仍失败。可在电脑上执行下面两条命令定位：<br>'
             'python rebuild\\guard\\doctor.py --net<br>'
             'python rebuild\\guard\\guard.py --job &lt;id&gt; --force')


# ----------------------------------------------------------------- 主流程
def job_select(cfg, args):
    jobs = [j for j in cfg.get('jobs', []) if j.get('enabled', True)]
    jobs.sort(key=lambda j: (j.get('order', 999), j.get('id', '')))
    ids = [a for a in args if not a.startswith('-')]
    if ids:
        want = set(ids)
        miss = want - {j['id'] for j in jobs}
        if miss:
            log('注册表里没有任务：%s' % ','.join(sorted(miss)))
        jobs = [j for j in jobs if j['id'] in want]
    return jobs


def run_job(cfg, job, keeper, dry, force):
    """执行一个任务（含重试）。返回 (成功?, 原因)。"""
    d = cfg['defaults']
    jid = job['id']
    name = job.get('name') or jid
    st = load_state()

    if not force and done_today(st, jid):
        log('%s 今天已完成，跳过（幂等）' % name, jid)
        return True, '已跳过'

    at = hhmm(job.get('at', '00:00'))
    now = datetime.datetime.now()
    cur = now.hour * 60 + now.minute
    if not force:
        ws, we = job.get('window') or d['window']   # 任务可覆盖全局窗口（如机票 14:00/23:30/01:00）
        if not (hhmm(ws) <= cur <= hhmm(we)):
            log('%s 当前 %s 不在执行窗口 %s–%s，跳过（不抓取、不发信）'
                % (name, now.strftime('%H:%M'), ws, we), jid)
            return True, '窗口外'
        if cur < at:
            wait = at - cur
            cap = int(d.get('wait_due_max_min', 15))
            if 0 < wait <= cap:
                # 机器已经被闹钟叫醒了，只是定时触发器没生效——就地等几分钟，
                # 把"触发器漏跑"这个最常见的失败模式就地补上
                log('%s 未到时点 %s，机器已醒，等待 %d 分钟后执行（兜住触发器漏跑）'
                    % (name, job.get('at'), wait), jid)
                deadline = time.time() + wait * 60
                while time.time() < deadline and not keeper.expired:
                    time.sleep(min(20, max(1, deadline - time.time())))
                if done_today(load_state(), jid):
                    log('%s 等待期间已被其他实例完成，跳过' % name, jid)
                    return True, '已跳过'
            else:
                log('%s 未到执行时点 %s，跳过' % (name, job.get('at')), jid)
                return True, '未到时点'
        if cur > at + int(d['grace_min']):
            log('%s 已超补跑宽限 %d 分钟，仍执行（完成优先）'
                % (name, d['grace_min']), jid)

    lock = Lock('job-' + jid)
    if not lock.acquire():
        log('%s 另一实例正在运行，本次跳过（避免并发写缓存）' % name, jid)
        return True, '并发跳过'

    t0 = time.time()
    try:
        hosts = job.get('net') or []
        if hosts:
            ok_net, sec = net_wait([str(h) for h in hosts], int(d['net_wait_sec']))
            log('网络(%s) %s，等待 %ss' % (','.join(str(h) for h in hosts),
                                       '就绪' if ok_net else '不可达', sec), jid)
            if not ok_net:
                reason = '网络不可达（等待 %ss 超时），任务未执行' % sec
                record(st, jid, False, time.time() - t0, 0, reason, dry=dry)
                return False, reason

        attempts = 0
        max_try = 1 + int(d['retry'])
        reason = ''
        while attempts < max_try:
            attempts += 1
            all_ok, fail_txt = True, ''
            for step in job.get('steps', []):
                ok, tail = run_step(jid, step, dry)
                if not ok:
                    all_ok, fail_txt = False, tail
                    break
            if all_ok:
                sec = time.time() - t0
                record(st, jid, True, sec, attempts, dry=dry)
                log('%s 完成，用时 %.1fs（第 %d 次尝试）' % (name, sec, attempts), jid)
                return True, ''
            reason = '步骤失败（第 %d 次）' % attempts
            if attempts >= max_try:
                break
            if keeper.expired or keeper.left() < int(d['retry_delay']) + 60:
                log('%s 首次失败但剩余保活时间不足，不再重试' % name, jid)
                break
            log('%s 失败，%d 秒后重试（第 %d/%d 次）'
                % (name, d['retry_delay'], attempts + 1, max_try), jid)
            time.sleep(int(d['retry_delay']))

        record(st, jid, False, time.time() - t0, attempts,
                       reason + ('\n' + fail_txt if fail_txt else ''), dry=dry)
        return False, reason
    finally:
        lock.release()


def last_chance_min(cfg, jid):
    """该任务在其所属计划任务里的最后一个时点（分钟）。用于"还有补射就先不告警"。"""
    best = 0
    for role, spec in (cfg.get('tasks') or {}).items():
        if jid in (spec.get('jobs') or []):
            slots = spec.get('slots') or ([spec['time']] if spec.get('time') else [])
            if slots:
                best = max(best, max(hhmm(x) for x in slots))
    if not best:
        slots = (cfg.get('tasks', {}).get('main', {}) or {}).get('slots') or []
        best = max((hhmm(x) for x in slots), default=0)
    return best


def cmd_due(cfg, argv):
    force = '--force' in argv
    dry = '--dry' in argv
    no_alert = '--no-alert' in argv
    jobs = job_select(cfg, argv)
    d = cfg['defaults']

    if dry:
        # 演练模式：把业务脚本自己的"不发信"开关打开，避免演练变成真发信
        os.environ['ETF_NO_MAIL'] = '1'
        ENV['ETF_NO_MAIL'] = '1'

    rotate_logs()
    log('=== 保障程序启动%s%s | 开机 %ds（%s）| 待处理 %d 个任务 ===' % (
        '（演练，不发信）' if dry else '', '（强制）' if force else '',
        uptime_sec(), '唤醒后首次' if started_by_wake() else '常规', len(jobs)))
    if not jobs:
        return 0

    lock = Lock('guard')
    if not lock.acquire():
        log('另一个保障实例正在运行，本次退出')
        return 0

    t_start = time.time()
    keeper = AwakeKeeper(int(d['max_session_sec']), int(d['keep_alive_tick'])).start()
    log('已申请电源请求：任务完成前系统不会睡眠（上限 %d 分钟）' % (d['max_session_sec'] // 60))
    st = load_state()
    results, failed, ran = {}, [], 0
    try:
        for job in jobs:
            ok, reason = run_job(cfg, job, keeper, dry, force)
            if reason not in ('已跳过', '窗口外', '未到时点', '并发跳过'):
                ran += 1
            results[job['id']] = (ok, reason)
            if not ok:
                failed.append((job, reason))
    except Exception:
        log('未捕获异常：\n%s' % traceback.format_exc()[-800:])
    finally:
        dur = round(time.time() - t_start, 1)
        summary = ' | '.join('%s=%s' % (k, 'OK' if v[0] else 'FAIL') for k, v in results.items())
        log('=== 保障程序结束 用时 %ss | %s ===' % (dur, summary or '无任务'))

        if failed and not dry and not no_alert and d.get('alert_on_fail', True):
            st = load_state()
            nowm = datetime.datetime.now()
            cur_min = nowm.hour * 60 + nowm.minute
            defer = [(j, r) for j, r in failed if cur_min < last_chance_min(cfg, j['id'])]
            failed = [(j, r) for j, r in failed if not any(j is d[0] for d in defer)]
            if defer:
                log('%s 今天还有后续时点，本次失败先不告警，留给下一路重试'
                    % '、'.join(j['id'] for j, _ in defer))
            if not failed:
                log('失败均已顺延到后续时点，本次不告警')
            else:
                todo = [(j, r) for j, r in failed if st.get('alerts', {}).get(j['id']) != today()]
                if todo:
                    rows = [('失败任务', '、'.join(j.get('name') or j['id'] for j, _ in todo)),
                            ('触发时间', nowm.strftime('%Y-%m-%d %H:%M')),
                            ('失败原因', '；'.join(r for _, r in todo)),
                            ('已尝试', '%d 次（含重试）' % (1 + int(d['retry']))),
                            ('影响', '今天的对应日报可能没发到邮箱，请按下方命令排查后手工补跑')]
                    if send_alert('定时任务执行失败', rows, ALERT_TIP):
                        for j, _ in todo:
                            st.setdefault('alerts', {})[j['id']] = today()
                        save_json(STATE_PATH, st)
                else:
                    log('失败任务今日已告警过，本次不重复发信')

        all_ok = all(v[0] for v in results.values()) if results else True
        st = load_state()
        st['last_summary'] = {k: ('OK' if v[0] else 'FAIL') for k, v in results.items()}
        st['last_duration_sec'] = dur
        prune(st, int(d['history_days']))
        save_json(STATE_PATH, st)

        lock.release()      # 先放锁：收尾期间允许下一次触发进来（幂等保证不会重复干活）
        if all_ok and ran and not dry and int(d['settle_sec']) > 0:
            # 秒级任务不需要硬撑两分钟；跑得久的多留一会儿给写盘/发信收尾
            wait = int(d['settle_sec']) if dur >= 10 else min(int(d['settle_sec']), 20)
            log('任务全部完成，继续持有电源请求 %d 秒作收尾缓冲…' % wait)
            time.sleep(wait)
        release = '（曾触及保活上限）' if keeper.expired else ''
        keeper.release()
        log('已释放电源请求%s，之后由系统自身睡眠策略接管（本程序从不主动关机/睡眠）' % release)
    return 0 if not failed else 1


def cmd_list(cfg):
    d = cfg['defaults']
    print('注册表：%s' % CFG_PATH)
    print('执行窗口 %s–%s | 补跑宽限 %d 分钟 | 保活上限 %d 分钟 | 重试 %d 次 | 收尾 %d 秒\n'
          % (d['window'][0], d['window'][1], d['grace_min'], d['max_session_sec'] // 60,
             d['retry'], d['settle_sec']))
    st = load_state()
    print('%-12s %-16s %-6s %-4s %-8s %-13s %s'
          % ('ID', '名称', '时点', '顺序', '今日', '窗口', '步骤'))
    for j in sorted(cfg.get('jobs', []), key=lambda x: (x.get('order', 999), x.get('id'))):
        rec = st.get('history', {}).get(today(), {}).get(j['id']) or {}
        state = '已完成' if rec.get('ok') else ('失败' if rec else '未跑')
        if rec.get('ok') and rec.get('dry'):
            state = '演练过'
        if not j.get('enabled', True):
            state = '停用'
        steps = ' → '.join(s.get('name', '?') for s in j.get('steps', []))
        w = j.get('window') or cfg['defaults']['window']
        print('%-12s %-16s %-6s %-4s %-8s %-13s %s'
              % (j['id'], j.get('name', ''), j.get('at', '-'), j.get('order', '-'),
                 state, '%s-%s' % (w[0], w[1]), steps))
    t = cfg.get('tasks', {})
    print('\n计划任务：')
    for k, v in t.items():
        print('  %-6s %-22s %s%s' % (k, v.get('name', ''),
                                     v.get('slots') or v.get('time'),
                                     '  唤醒=是' if v.get('wake') else '  唤醒=否'))
    return 0


def cmd_status(cfg, days=7):
    st = load_state()
    hist = st.get('history', {})
    ids = [j['id'] for j in sorted(cfg.get('jobs', []),
                                   key=lambda x: (x.get('order', 999), x.get('id')))]
    ds = sorted(hist)[-days:]
    print('最近 %d 天运行结果（○ 成功 / × 失败 / · 未跑）\n' % days)
    print('%-12s %s' % ('日期', ' '.join('%-9s' % i for i in ids)))
    for d in ds:
        cells = []
        for i in ids:
            r = hist[d].get(i)
            cells.append('%-9s' % ('○ %s' % r['at'][:5] if r.get('ok')
                                   else ('×' if r else '·')))
        print('%-12s %s' % (d, ' '.join(cells)))
    ok = sum(1 for d in ds for i in ids if (hist[d].get(i) or {}).get('ok'))
    tot = sum(1 for d in ds for i in ids if hist[d].get(i))
    print('\n有记录 %d 次，成功 %d 次（%.0f%%）' % (tot, ok, (ok / tot * 100) if tot else 0))
    print('最近一次：%s %s' % (st.get('last_run_at', '-'), st.get('last_summary', {})))
    return 0


def cmd_seed_legacy(cfg):
    """把旧链路（run_morning.py 写的 morning_state.json）里"今天已完成"的事实
    补录进保障程序的历史，避免切换当天被误判为"任务没跑"。"""
    legacy = load_json(os.path.join(ROOT, 'morning_state.json'), {})
    d = legacy.get('finished_date')
    if not d:
        print('旧链路没有 finished_date，无需补录')
        return 0
    st = load_state()
    res = legacy.get('last_result') or {}
    day = st.setdefault('history', {}).setdefault(d, {})
    n = 0
    for jid in [j['id'] for j in cfg.get('jobs', [])]:
        if res.get(jid) and not done_today_for(st, d, jid):
            day[jid] = {'ok': True, 'at': legacy.get('finished_at', '--:--'),
                        'sec': 0, 'attempts': 0, 'source': 'legacy'}
            n += 1
    save_json(STATE_PATH, st)
    print('已从旧链路补录 %s 的 %d 条完成记录' % (d, n))
    return 0


def done_today_for(st, day, job_id):
    rec = (st.get('history', {}).get(day, {}).get(job_id) or {})
    return bool(rec.get('ok')) and not rec.get('dry')


def cmd_add(cfg, argv):
    """新任务脚手架：guard.py --add <id> <脚本路径> <HH:MM>"""
    vals = [a for a in argv if not a.startswith('-')]
    if len(vals) != 2:
        print('用法：python guard.py --add <id> <脚本路径> <HH:MM> [--name 显示名]')
        return 2
    jid, script = vals[0], vals[1]
    at = '08:30'
    for a in argv:
        if re.match(r'^\d{1,2}:\d{2}$', a):
            at = a
    if any(j['id'] == jid for j in cfg['jobs']):
        print('任务 id 已存在：%s' % jid)
        return 2
    if not os.path.exists(resolve(script)):
        print('脚本不存在：%s' % resolve(script))
        return 2
    job = {
        'id': jid, 'name': jid, 'enabled': True,
        'order': (max([j.get('order', 0) for j in cfg['jobs']] or [0]) + 10),
        'at': at, 'net': [],
        'steps': [{'name': jid, 'cmd': ['{PY}', resolve(script)], 'cwd': os.path.dirname(resolve(script)),
                   'timeout': 420}]
    }
    cfg['jobs'].append(job)
    save_json(CFG_PATH, cfg)
    print('已添加任务 %s（时点 %s）。请再手工补两处：' % (jid, at))
    print('  1) steps[].expect：业务脚本成功时必须输出的标记（rc=0 但没干活也算失败）')
    print('  2) net：任务依赖的域名:端口，唤醒后先等网络就绪')
    print('  3) 若时点超出执行窗口，改 defaults.window 或改用 --force 触发')
    return 0


def main(argv):
    if '--list' in argv:
        return cmd_list(load_cfg())
    if '--status' in argv:
        return cmd_status(load_cfg())
    cfg = load_cfg()
    if '--seed-legacy' in argv:
        return cmd_seed_legacy(cfg)
    if '--add' in argv:
        return cmd_add(cfg, [a for a in argv if a != '--add'])
    if '--doctor' in argv:
        sys.path.insert(0, GUARD)
        import doctor
        return doctor.main([a for a in argv if a != '--doctor'])
    return cmd_due(cfg, argv)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

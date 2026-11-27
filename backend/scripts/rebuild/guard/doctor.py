# -*- coding: utf-8 -*-
"""定时任务保障体检 —— 全链路自检。

覆盖四层，缺一层就可能在"没人看着"的凌晨静默失败：
  A 注册表  jobs.json 结构、脚本是否存在、时点是否落在执行窗口
  B 计划任务 任务定义（唤醒开关/触发器/动作/超时/电池策略）是否与注册表一致
  C 电源     待机是否可用、休眠、当前方案、有无唤醒定时器受限
  D 运行态   今天该跑的跑没跑、近期成功率、日志是否收尾、有无脏锁
  E 环境     磁盘、时区、python 路径、邮件配置、数据交付物自检（调 selftest）

用法：
    python doctor.py              # 体检（只读）
    python doctor.py --net        # 加测网络可达性
    python doctor.py --alert      # 有 FAIL 时发告警邮件
    python doctor.py --fix        # 清理脏锁/过期状态，并打印需要人工执行的修复命令
    python doctor.py --json       # 机器可读输出

退出码：0 全通过（可能有 WARN）；1 有 FAIL。
"""
import os
import re
import sys
import json
import glob
import time
import shutil
import datetime
import subprocess
import xml.etree.ElementTree as ET

GUARD = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(GUARD)
PROJECT = os.path.dirname(ROOT)
TASKS_DIR = 'C:/Windows/System32/Tasks'
LOGS = os.path.join(GUARD, 'logs')
sys.path.insert(0, GUARD)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

RESULTS = []
FIXES = []


def ok(n, d=''):
    RESULTS.append(('PASS', n, d))


def warn(n, d=''):
    RESULTS.append(('WARN', n, d))


def fail(n, d=''):
    RESULTS.append(('FAIL', n, d))


def run(name, fn):
    try:
        r = fn()
        if r is None:
            ok(name)
        elif isinstance(r, tuple):
            lvl, detail = r
            (warn if lvl == 'WARN' else ok)(name, detail)
        else:
            ok(name, r)
    except AssertionError as e:
        fail(name, str(e)[:260])
    except Exception as e:
        fail(name, '%s: %s' % (type(e).__name__, str(e)[:220]))


def hhmm(s):
    h, m = str(s).split(':')[:2]
    return int(h) * 60 + int(m)


def now_min():
    n = datetime.datetime.now()
    return n.hour * 60 + n.minute


def cfg():
    import guard
    return guard.load_cfg()


# --------------------------------------------------------------- 计划任务定义
def read_task_xml(name):
    p = os.path.join(TASKS_DIR, name)
    if not os.path.exists(p):
        raise AssertionError('计划任务不存在：%s' % name)
    raw = open(p, 'rb').read()
    txt = raw.decode('utf-16', errors='replace')
    # 保留 XML 声明会与 UTF-16→UTF-8 的实际编码冲突，先剥掉
    txt = re.sub(r'^\s*<\?xml[^>]*\?>\s*', '', txt)
    return ET.fromstring(txt)


NS = '{http://schemas.microsoft.com/windows/2004/02/mit/task}'


def task_facts(name):
    """把任务 XML 解析成便于断言的事实字典。"""
    t = read_task_xml(name)
    f = {'name': name}

    def g(path, default=None):
        el = t.find('/'.join(NS + p for p in path.split('/')))
        return el.text if el is not None else default

    f['wake'] = (g('Settings/WakeToRun', 'false') or '').lower() == 'true'
    f['start_when_available'] = (g('Settings/StartWhenAvailable', 'false') or '').lower() == 'true'
    f['disallow_battery'] = (g('Settings/DisallowStartIfOnBatteries', 'true') or '').lower() == 'true'
    f['stop_on_battery'] = (g('Settings/StopIfGoingOnBatteries', 'true') or '').lower() == 'true'
    f['multi'] = g('Settings/MultipleInstancesPolicy', '')
    f['enabled'] = (g('Settings/Enabled', 'true') or '').lower() == 'true'
    f['time_limit'] = g('Settings/ExecutionTimeLimit', '')

    dailies, event = [], None
    for tr in t.findall(NS + 'Triggers/' + NS + 'CalendarTrigger'):
        sb = tr.find(NS + 'StartBoundary')
        en = tr.find(NS + 'Enabled')
        if sb is None:
            continue
        s = sb.text.strip()
        try:
            dt = datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))
            if dt.tzinfo:
                dt = dt.astimezone()
        except Exception:
            continue
        dailies.append({'hhmm': '%02d:%02d' % (dt.hour, dt.minute),
                        'enabled': (en is None or (en.text or '').lower() == 'true')})
    for tr in t.findall(NS + 'Triggers/' + NS + 'EventTrigger'):
        sub = tr.find(NS + 'Subscription')
        event = sub.text if sub is not None else ''
    f['dailies'] = sorted(dailies, key=lambda x: x['hhmm'])
    f['event'] = event or ''

    ex = t.find(NS + 'Actions/' + NS + 'Exec')
    if ex is not None:
        f['exec'] = (ex.findtext(NS + 'Command') or '').strip()
        f['args'] = (ex.findtext(NS + 'Arguments') or '').strip()
        f['cwd'] = (ex.findtext(NS + 'WorkingDirectory') or '').strip()
    else:
        f['exec'] = f['args'] = f['cwd'] = ''
    return f


def iso_minutes(s):
    m = re.match(r'^PT(?:(\d+)H)?(?:(\d+)M)?', s or '')
    if not m:
        return -1
    if not s:
        return -1
    h, mi = m.group(1), m.group(2)
    if h is None and mi is None:
        return 0 if (s or '').upper() in ('PT0S',) else -1
    return int(h or 0) * 60 + int(mi or 0)


# --------------------------------------------------------------- A 注册表
def a_structure():
    c = cfg()
    assert c.get('jobs'), 'jobs 为空'
    ids, orders = set(), []
    for j in c['jobs']:
        jid = j.get('id')
        assert jid and re.match(r'^[a-z0-9_]+$', jid), '任务 id 非法：%r（只允许小写字母/数字/下划线）' % jid
        assert jid not in ids, '任务 id 重复：%s' % jid
        ids.add(jid)
        assert j.get('steps'), '%s 未配置 steps' % jid
        assert re.match(r'^\d{1,2}:\d{2}$', j.get('at', '')), '%s 的 at 格式非法：%r' % (jid, j.get('at'))
        for s in j['steps']:
            assert s.get('cmd'), '%s/%s 未配置 cmd' % (jid, s.get('name'))
            assert s['cmd'][0] == '{PY}', '%s/%s 第一条命令应为 {PY}（保证用同一解释器）' % (jid, s.get('name'))
        orders.append(j.get('order', 999))
    ws, we = c['defaults']['window']
    for j in c['jobs']:
        at = hhmm(j['at'])
        jws, jwe = (j.get('window') or [ws, we])[:2]      # 任务可覆盖全局窗口
        assert hhmm(jws) <= at <= hhmm(jwe), \
            '%s 的时点 %s 落在自己的执行窗口 %s–%s 之外，永远跑不到' % (j['id'], j['at'], jws, jwe)
    return '%d 个任务（%s），时点均在各自执行窗口内%s' % (
        len(c['jobs']), ','.join(sorted(ids)), '')


def a_scripts():
    import guard
    miss = []
    for j in cfg()['jobs']:
        for s in j['steps']:
            for c in s['cmd']:
                p = guard.resolve(c)
                if p.lower().endswith('.py') and not os.path.exists(p):
                    miss.append('%s→%s' % (j['id'], p))
            cwd = guard.resolve(s.get('cwd') or '')
            if cwd and not os.path.isdir(cwd):
                miss.append('%s cwd 不存在 %s' % (j['id'], cwd))
    assert not miss, '脚本/目录缺失：%s' % '；'.join(miss)
    return '%d 个步骤的脚本与工作目录均存在' % sum(len(j['steps']) for j in cfg()['jobs'])


# --------------------------------------------------------------- B 计划任务
WRAPPERS = ('run_local.py',)   # 经源码校验后才算"已接入保障程序"


def reaches_guard(args):
    """判断计划任务动作是否最终调用 guard.py --due。

    直接动作含 guard.py --due 即算接入；若是 wrapper（如本地点火器 run_local.py），
    必须读取该脚本源码，确认其中真实调用了 guard.py 且带 --due，否则视为未接入。
    这样既兼容 wrapper 架构，又防止把任意脚本改个名就骗过体检。
    """
    a = (args or '').replace('"', '')
    if 'guard.py' in a and '--due' in a:
        return True
    for w in WRAPPERS:
        if w not in a:
            continue
        m = re.search(r'([A-Za-z]:\\[^\s]+?|/[\w/\.\-]+?|[\w/\.\-]+?)\\?' + re.escape(w), a)
        if not m:
            continue
        p = m.group(0).replace('\\\\', '\\').replace('"', '')
        if not os.path.exists(p):
            continue
        try:
            src = open(p, encoding='utf-8', errors='replace').read()
        except Exception:
            continue
        if 'guard.py' in src and '--due' in src:
            return True
    return False


def b_main_exists():
    f = task_facts(cfg()['tasks']['main']['name'])
    assert f['enabled'], '主任务被禁用'
    return '存在且启用：%s' % f['name']


def b_wake():
    f = task_facts(cfg()['tasks']['main']['name'])
    assert f['wake'], '主任务 WakeToRun=false —— 到点不会唤醒电脑（这是最致命的配置）'
    return 'WakeToRun=true'


def b_triggers():
    t = cfg()['tasks']['main']
    f = task_facts(t['name'])
    got = [d['hhmm'] for d in f['dailies'] if d['enabled']]
    miss = [s for s in t['slots'] if s not in got]
    assert not miss, '缺少时点 %s（现有 %s）' % (miss, got)
    assert len(got) >= 2, '只有 %d 个定时触发器，冗余不足（建议 ≥2）' % len(got)
    return '每日触发器 %s，共 %d 路' % (','.join(got), len(got))


def b_event():
    f = task_facts(cfg()['tasks']['main']['name'])
    assert 'Power-Troubleshooter' in f['event'] and 'EventID=1' in f['event'].replace(' ', ''), \
        '缺少"从睡眠恢复"事件触发器，唤醒迟到时无人兜底'
    return '唤醒事件触发器存在（Power-Troubleshooter EventID=1）'


def b_action():
    c = cfg()
    name = c['tasks']['main']['name']
    f = task_facts(name)
    args = f['args'].replace('"', '')
    assert reaches_guard(args), '主任务动作未接入保障程序 %r（应为 guard.py --due，或经源码校验的 wrapper）' % f['args']
    assert os.path.exists(f['exec']), '解释器不存在：%s' % f['exec']
    wd = f['cwd']
    assert os.path.isdir(wd), '工作目录不存在：%s' % wd
    assert os.path.exists(os.path.join(wd, 'guard', 'guard.py')) or os.path.exists(
        os.path.join(GUARD, 'guard.py')), '动作指向的 guard.py 找不到'
    return '%s %s' % (os.path.basename(f['exec']), f['args'])


def b_settings():
    c = cfg()
    f = task_facts(c['tasks']['main']['name'])
    need = int(c['defaults']['max_session_sec'] // 60) + 10
    lim = iso_minutes(f['time_limit'])
    assert f['start_when_available'], 'StartWhenAvailable=false：错过时点不会补跑'
    assert not f['disallow_battery'], 'DisallowStartIfOnBatteries=true：用电池时不启动'
    assert not f['stop_on_battery'], 'StopIfGoingOnBatteries=true：拔电源会中断任务'
    assert lim == 0 or lim >= need, 'ExecutionTimeLimit=%s（%d 分钟）小于保活上限+缓冲（需 ≥%d 分钟）' % (
        f['time_limit'], lim, need)
    assert f['multi'] in ('IgnoreNew', 'Queue'), 'MultipleInstancesPolicy=%s' % f['multi']
    return '补跑=开 / 电池不拦 / 多重实例=%s / 时限 %d 分钟' % (f['multi'], lim)


def b_alarm():
    t = cfg()['tasks']['alarm']
    f = task_facts(t['name'])
    assert f['wake'], '闹钟任务未启用唤醒（WakeToRun=false），失去独立唤醒源'
    times = [d['hhmm'] for d in f['dailies'] if d['enabled']]
    assert times, '闹钟任务没有启用的每日触发器'
    first_slot = min(hhmm(x) for x in cfg()['tasks']['main']['slots'])
    assert hhmm(times[0]) <= first_slot, '闹钟 %s 晚于早报时点，起不到提前唤醒作用' % times[0]
    return '闹钟 %s，早于早报时点 %d 分钟' % (times[0], first_slot - hhmm(times[0]))


def b_tasks_all():
    """注册表里除 main/alarm 之外的每个任务角色，都要真的注册好且动作/唤醒一致。"""
    c = cfg()
    ready, missing = [], []
    for role, spec in c['tasks'].items():
        if role in ('main', 'alarm'):
            continue
        name = spec['name']
        if not os.path.exists(os.path.join(TASKS_DIR, name)):
            FIXES.append('安装计划任务「%s」：install_task.ps1 -Role %s（PowerShell，需先放开执行策略）'
                         % (name, role))
            missing.append(name)
            continue
        f = task_facts(name)
        kind = spec.get('action', 'guard')
        if kind == 'guard':
            assert reaches_guard(f['args']), \
                '「%s」动作未接保障程序：%r' % (name, f['args'])
        elif kind == 'doctor':
            assert 'doctor.py' in f['args'], '「%s」动作未指向 doctor.py：%r' % (name, f['args'])
        got = [d['hhmm'] for d in f['dailies'] if d['enabled']]
        need = spec.get('slots') or ([spec['time']] if spec.get('time') else [])
        miss = [x for x in need if x not in got]
        assert not miss, '「%s」缺少时点 %s（现有 %s）' % (name, miss, got)
        assert bool(f['wake']) == bool(spec.get('wake')), \
            '「%s」唤醒设置与注册表不一致（任务=%s 注册表=%s）' % (name, f['wake'], spec.get('wake'))
        ready.append('%s(%s)' % (name, ','.join(got)))
    if missing:
        return ('WARN', '未安装：%s；已就绪：%s' % (','.join(missing), ','.join(ready) or '无'))
    return '；'.join(ready)


def _norm_task_path(p):
    """统一计划任务里的路径大小写与斜杠，供工作区归属比较。

    必须先 normcase（Windows 会转成反斜杠），再统一成正斜杠；
    反序会被 normcase 转回去，导致 '/workbuddy/' 判断永远为假。
    """
    return os.path.normcase(p or '').replace('\\', '/').rstrip('/').lower()


def b_no_stale_workspace():
    """所有昊动计划任务的动作/工作目录都必须指向当前工作区。

    2026-11-27 三次事故（邮件双轨、机票查价、开窗复核 3 小时）病根相同：
    计划任务仍指向旧工作区，跑的是旧代码；旧体检只查"是否接 guard"不查"哪份代码"。
    """
    workspace = os.path.dirname(os.path.dirname(PROJECT))  # .../personal-butler
    cur = _norm_task_path(workspace)
    bad = []
    for role, spec in cfg()['tasks'].items():
        name = spec.get('name')
        if not name or not os.path.exists(os.path.join(TASKS_DIR, name)):
            continue
        f = task_facts(name)
        blob = '%s %s' % (f['exec'], f['args'])
        for raw in re.findall(r'[A-Za-z]:[\\/][^\s"\']+?\.py', blob):
            norm = _norm_task_path(raw)
            if '/workbuddy/' in norm and not norm.startswith(cur):
                bad.append('%s → %s' % (name, raw))
        wd = _norm_task_path(f['cwd'])
        if wd and '/workbuddy/' in wd and not wd.startswith(cur):
            bad.append('%s 工作目录 → %s' % (name, f['cwd']))
    assert not bad, '计划任务指向旧工作区（当前=%s）：%s' % (workspace, '; '.join(bad))
    return '全部注册任务动作/工作目录均指向当前工作区'


def e_mail_mobile():
    """邮件在手机端的排版：模板规则自检 + 实产物 + 发送门禁日志。

    这是 2026-11-25 定下的项目规范：所有邮件初版就按手机端做好。
    规则见 guard/mailkit.py，三封邮件的 send() 里都挂了门禁。
    """
    import mailkit

    # 1) 规则自身是否可靠（防止改规则改出漏判/误判）
    p = subprocess.run([sys.executable, os.path.join(GUARD, 'mailkit.py'), '--selftest'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=120)
    if p.returncode != 0:
        raise AssertionError('排版规则自检失败：%s'
                             % (p.stdout or '').strip().splitlines()[-1:])

    # 2) 真实产物（有就查，没有不算错）
    arts = [('机票', os.path.join(ROOT, '..', 'output', '机票低价提醒_预览.html')),
            ('ETF', os.path.join(ROOT, '..', 'output', 'mail_preview', 'daily.html')),
            ('天气', 'C:/tmp/weather_preview.html')]
    bad, checked = [], []
    for name, path in arts:
        if not os.path.exists(path):
            continue
        E, W = mailkit.lint_file(path, preview=True)
        checked.append(name)
        if E:
            bad.append('%s：%s' % (name, '；'.join(E)))

    # 3) 今天发送门禁的失败记录
    log = os.path.join(LOGS, 'maillint.log')
    fails = 0
    if os.path.exists(log):
        today = datetime.date.today().strftime('%m-%d')
        for line in open(log, encoding='utf-8', errors='replace').read().splitlines():
            if line.startswith('[%s' % today) and 'FAIL' in line:
                fails += 1
                bad.append(line.strip()[:160])

    assert not bad, '；'.join(bad[:3])
    if not checked:
        return ('WARN', '规则自检通过；暂无邮件产物可查（发过一封后会自动纳入）')
    return ('规则自检通过，已核 %s，今日发送 0 次排版告警' % '/'.join(checked))


def e_flight():
    """机票监控的数据源是否已授权（没 token 时只在邮件里给链接，不会自动报警）。"""
    cf = os.path.join(ROOT, 'flight', 'config.json')
    if not os.path.exists(cf):
        return ('WARN', '未配置机票监控')
    try:
        c = json.load(open(cf, encoding='utf-8'))
    except Exception as e:
        raise AssertionError('机票配置不可读：%s' % e)
    src = c.get('sources') or {}
    ready = [k for k, v in src.items()
             if v.get('enabled') and (v.get('token') or v.get('client_id'))]
    st = {}
    sp = os.path.join(ROOT, 'flight', 'state.json')
    if os.path.exists(sp):
        try:
            st = json.load(open(sp, encoding='utf-8'))
        except Exception:
            st = {}
    if not ready:
        FIXES.append('机票渠道未授权：在 %s 填 travelpayouts.token（免费注册即可）' % cf)
        return ('WARN', '尚无可用渠道（%s），监控只发查询链接、不会自动报警' % '/'.join(src))
    if st.get('degraded') and (st.get('no_data_at') or st.get('no_source_at')):
        return ('WARN', '上次运行未取到价格（%s），检查 token 是否过期/限流'
                % (st.get('no_data_at') or st.get('no_source_at')))
    lr = st.get('learn') or {}
    bud = c.get('budget') or {}
    only = [str(x).upper() for x in ((c.get('airlines') or {}).get('only') or [])]
    try:
        total_max = int(bud.get('total_max') or 0)
        fee = int((c.get('fees') or {}).get('direct') or 190)
    except (TypeError, ValueError):
        total_max, fee = 0, 190
    if total_max <= 0:
        FIXES.append('机票预算未设上限：config.json 的 budget.total_max 建议填 1000')
    scope = ('预算含税 ≤¥%d（票价 ≤¥%d）、只看 %s'
             % (total_max, max(0, total_max - fee), '/'.join(only))) if total_max else '未设预算'
    if len(only) < 2:
        FIXES.append('机票航司白名单只有 %d 家：config.json 的 airlines.only 检查是否漏写' % len(only))
    extra = ''
    if lr.get('anchor'):
        extra = '；市场底部 ¥%s，已盯 %s 周，系数 %.2f' % (
            lr['anchor'], lr.get('week', 0), lr.get('ratio', 0))
    if st.get('wl_empty_at'):
        return ('WARN', '最近一次（%s）目标航司无报价，只有其他航司有价：%s%s'
                % (st['wl_empty_at'][5:16], scope, extra))
    return '渠道 %s 已授权，%s；最近一次运行 %s%s' % (
        ','.join(ready), scope, st.get('last_run', '-'), extra)


# --------------------------------------------------------------- C 电源
def _powercfg(*args):
    p = subprocess.run(['powercfg'] + list(args), capture_output=True, timeout=60)
    return p.returncode, (p.stdout or b'').decode('gbk', errors='replace')


def c_sleep_states():
    rc, out = _powercfg('/a')
    assert rc == 0, 'powercfg /a 执行失败'
    assert re.search(r'待机\s*\(S3\)', out), '系统不支持 S3 待机 —— 按月亮键休眠后无法靠 RTC 定时唤醒'
    hib = '尚未启用休眠' not in out and re.search(r'^\s*休眠\s*$', out, re.M)
    if not hib:
        return ('WARN', 'S3 可用；休眠未启用（不影响定时唤醒，仅断电时不保留会话）')
    return 'S3 待机可用，可供定时唤醒'


def c_unattended():
    rc, out = _powercfg('/q', 'SCHEME_CURRENT', 'SUB_SLEEP',
                        '7bc4a2f9-d8fc-4469-b07b-33eb785aaca0')
    m = re.search(r'当前交流电源设置索引:\s*0x([0-9a-fA-F]+)', out or '')
    if rc == 0 and m:
        sec = int(m.group(1), 16)
        if 0 < sec <= 120:
            FIXES.append('提高"无人参与睡眠超时"（需管理员）：powercfg /setacvalueindex '
                         'SCHEME_CURRENT SUB_SLEEP 7bc4a2f9-d8fc-4469-b07b-33eb785aaca0 900')
            return ('WARN', '无人参与睡眠超时仅 %d 秒（保活机制已覆盖，但建议调到 900 秒）' % sec)
        return '无人参与睡眠超时 %d 秒' % sec
    return ('WARN', '无人参与睡眠超时未显式设置（系统默认约 2 分钟，由保活机制兜底）')


def c_waketimers():
    rc, out = _powercfg('/waketimers')
    if rc != 0:
        return ('WARN', '唤醒定时器列表需管理员权限读取，跳过（以任务 WakeToRun 为准）')
    n = len(re.findall(r'(每日早报|早报闹钟|早报巡检)', out))
    if n:
        return '已登记 %d 个唤醒定时器' % n
    return ('WARN', '未读到已登记的唤醒定时器（可能尚未进入排程）')


# --------------------------------------------------------------- D 运行态
def d_today():
    import guard
    c = cfg()
    st = guard.load_state()
    rec = st.get('history', {}).get(guard.today(), {})
    missing, failed = [], []
    today = guard.today()
    for j in c['jobs']:
        if not j.get('enabled', True):
            continue
        if j.get('start_date') and today < j['start_date']:
            continue          # 今天才接入、还没到首个正式运行时点
        r = rec.get(j['id'])
        if r is None:
            if now_min() > hhmm(j['at']):
                missing.append(j['id'])
        elif not r.get('ok'):
            failed.append('%s(%s)' % (j['id'], r.get('reason', '失败')[:40]))
    assert not failed, '今天执行失败：%s' % '；'.join(failed)
    assert not missing, '今天已过时点但没有任何运行记录：%s（说明任务根本没被拉起）' % ','.join(missing)
    return '今天 %d 个任务均已成功' % len(rec)


def d_rate():
    import guard
    st = guard.load_state()
    hist = st.get('history', {})
    ds = sorted(hist)[-14:]
    tot = hits = 0
    for d in ds:
        for jid, r in hist[d].items():
            tot += 1
            hits += 1 if r.get('ok') else 0
    assert tot, '还没有运行记录'
    rate = hits / tot * 100
    if rate < 100:
        bad = ['%s/%s' % (d, j) for d in ds for j, r in hist[d].items() if not r.get('ok')]
        return ('WARN', '近 %d 天成功率 %.0f%%（失败：%s）' % (len(ds), rate, ','.join(bad[-6:])))
    return '近 %d 天 %d 次运行全部成功' % (len(ds), tot)


def d_logs():
    bad, fresh = [], []
    for j in cfg()['jobs']:
        p = os.path.join(LOGS, '%s.log' % j['id'])
        if not os.path.exists(p):
            fresh.append(j['id'])
            continue
        tail = open(p, encoding='utf-8', errors='replace').read()[-4000:]
        if '未捕获异常' in tail or 'Traceback' in tail:
            bad.append('%s 日志尾部有异常' % j['id'])
        if tail and '结束' not in tail and '静默' not in tail:
            return ('WARN', '%s 日志尾部未见收尾标记（若刚跑完可忽略）' % j['id'])
    assert not bad, '；'.join(bad)
    if fresh:
        return ('WARN', '%s 尚无运行日志（首次运行后生成）' % ','.join(fresh))
    return '%d 个任务日志正常' % len(cfg()['jobs'])


def d_locks():
    import guard
    stale, alive = [], []
    for p in glob.glob(os.path.join(GUARD, '*.lock')) + glob.glob(os.path.join(ROOT, '*.lock')):
        age = time.time() - os.path.getmtime(p)
        try:
            owner = open(p, encoding='utf-8').read().strip()
        except Exception:
            owner = ''
        dead = (age >= 45 * 60) or (owner and not guard.pid_alive(owner))
        (stale if dead else alive).append('%s(%d分)' % (os.path.basename(p), age // 60))
    if stale:
        FIXES.append('清理脏锁：python "%s\\doctor.py" --fix' % GUARD)
        return ('WARN', '存在脏锁 %s（下次运行会自动回收）' % ','.join(stale))
    if alive:
        return '存在运行中的锁：%s' % ','.join(alive)
    return '无残留锁'


def d_subsystem_state():
    """业务侧状态机自洽：已推送日不得晚于数据最新日。"""
    import guard
    etf_state = os.path.join(ROOT, 'state.json')
    data = os.path.join(PROJECT, 'output', 'dashboard_data.json')
    if not (os.path.exists(etf_state) and os.path.exists(data)):
        return ('WARN', '缺少 state.json 或看板数据，跳过')
    st = json.load(open(etf_state, encoding='utf-8'))
    d = json.load(open(data, encoding='utf-8'))
    sent = st.get('last_sent_date') or ''
    newest = max((d[k]['flow'][-1]['date'] for k in ('hs300', 'sse50', 'chinext')
                  if d.get(k, {}).get('flow')), default='')
    assert sent <= newest, '已推送日 %s 晚于数据最新日 %s（会导致漏发）' % (sent, newest)
    return 'ETF 已推送 %s / 数据最新 %s' % (sent or '-', newest or '-')


# --------------------------------------------------------------- E 环境
def e_disk():
    total, used, free = shutil.disk_usage(PROJECT)
    gb = free / 2 ** 30
    assert gb > 1, '磁盘剩余仅 %.2f GB，缓存/产物写入可能失败' % gb
    if gb < 5:
        return ('WARN', '磁盘剩余 %.1f GB（偏紧）' % gb)
    return '磁盘剩余 %.1f GB' % gb


def e_time():
    off = -time.timezone / 3600
    assert abs(off - 8) < 0.01, '时区不是 UTC+8（当前 UTC%+g），触发时间会算错' % off
    n = datetime.datetime.now()
    return 'UTC+8，当前 %s' % n.strftime('%Y-%m-%d %H:%M:%S')


def e_python():
    import guard
    assert os.path.exists(guard.PY), '解释器不存在：%s' % guard.PY
    assert 'WindowsApps' not in guard.PY, '解释器是 Store 转发器，子进程易失败：%s' % guard.PY
    v = subprocess.run([guard.PY, '-V'], capture_output=True, text=True).stdout.strip()
    return '%s（%s）' % (os.path.basename(guard.PY), v)


def e_mail():
    import notify
    ok_cfg, why = notify.configured()
    assert ok_cfg, '邮件未配置：%s（失败告警发不出去）' % why
    c = notify.load_cfg()
    return '%s → %s' % (c['sender'], ','.join(c['to']))


def e_net():
    import guard
    hosts = set()
    for j in cfg()['jobs']:
        for h in j.get('net') or []:
            hosts.add(str(h))
    bad = []
    for h in sorted(hosts):
        host, _, port = h.partition(':')
        t0 = time.time()
        try:
            import socket
            socket.create_connection((host, int(port or 443)), timeout=6).close()
        except Exception as e:
            bad.append('%s(%s)' % (h, str(e)[:40]))
    assert not bad, '网络不可达：%s' % '；'.join(bad)
    return '%d 个数据源可达' % len(hosts)


def e_guard_regression():
    """框架自身的回归测试：保护机制退化比业务出错更隐蔽。"""
    if '--no-regress' in sys.argv:
        return ('WARN', '已跳过（--no-regress）')
    p = subprocess.run([sys.executable, os.path.join(GUARD, 'selftest_guard.py'), '--fast'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       cwd=ROOT, timeout=180)
    tail = (p.stdout or '').strip().splitlines()
    summary = tail[-1] if tail else ''
    if p.returncode != 0:
        fails = [l for l in tail if l.startswith('[FAIL]')]
        raise AssertionError('框架回归失败：%s | %s' % (summary, '；'.join(fails[:3])))
    return summary or '框架回归通过'


def e_flight_regression():
    """机票判定链回归：分档/去重/静默，用假渠道跑，不联网不发信。"""
    if '--no-regress' in sys.argv:
        return ('WARN', '已跳过（--no-regress）')
    script = os.path.join(ROOT, 'flight', 'selftest_flight.py')
    if not os.path.exists(script):
        return ('WARN', '未找到 flight/selftest_flight.py')
    p = subprocess.run([sys.executable, script], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', cwd=ROOT, timeout=180)
    tail = (p.stdout or '').strip().splitlines()
    summary = tail[-1] if tail else ''
    if p.returncode != 0:
        fails = [l for l in tail if l.startswith('[FAIL]')]
        raise AssertionError('机票回归失败：%s | %s' % (summary, '；'.join(fails[:3])))
    return summary or '机票回归通过'


def e_selftest():
    if '--no-selftest' in sys.argv:
        return ('WARN', '已跳过（--no-selftest）')
    p = subprocess.run([sys.executable, os.path.join(ROOT, 'selftest.py'), '--fast'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       cwd=ROOT, timeout=300)
    tail = (p.stdout or '').strip().splitlines()
    summary = tail[-1] if tail else ''
    if p.returncode != 0:
        fails = [l for l in tail if l.startswith('[FAIL]')]
        raise AssertionError('业务自检失败：%s | %s' % (summary, '；'.join(fails[:3])))
    return summary or '业务自检通过'


CHECKS = [
    ('注册表-结构与时点', a_structure),
    ('注册表-脚本完整', a_scripts),
    ('计划任务-主任务存在', b_main_exists),
    ('计划任务-唤醒开关', b_wake),
    ('计划任务-定时冗余', b_triggers),
    ('计划任务-唤醒事件兜底', b_event),
    ('计划任务-动作接保障程序', b_action),
    ('计划任务-健壮性设置', b_settings),
    ('计划任务-独立闹钟', b_alarm),
    ('计划任务-附属任务', b_tasks_all),
    ('计划任务-工作区归属', b_no_stale_workspace),
    ('电源-待机与休眠', c_sleep_states),
    ('电源-无人参与睡眠', c_unattended),
    ('电源-唤醒定时器', c_waketimers),
    ('运行态-今日执行', d_today),
    ('运行态-近两周成功率', d_rate),
    ('运行态-日志收尾', d_logs),
    ('运行态-锁清理', d_locks),
    ('运行态-推送状态机', d_subsystem_state),
    ('环境-磁盘空间', e_disk),
    ('环境-时区', e_time),
    ('环境-解释器', e_python),
    ('环境-邮件通道', e_mail),
    ('业务-机票数据源', e_flight),
    ('运营-邮件手机端', e_mail_mobile),
    ('业务-机票回归', e_flight_regression),
    ('框架-回归自检', e_guard_regression),
    ('业务-交付物自检', e_selftest),
]


def do_fix():
    removed = []
    import guard
    for p in glob.glob(os.path.join(GUARD, '*.lock')) + glob.glob(os.path.join(ROOT, '*.lock')):
        if time.time() - os.path.getmtime(p) > 45 * 60:
            try:
                os.remove(p)
                removed.append(os.path.basename(p))
            except Exception:
                pass
    st = guard.load_state()
    guard.prune(st, int(cfg()['defaults']['history_days']))
    guard.save_json(guard.STATE_PATH, st)
    return removed


def main(argv):
    t0 = datetime.datetime.now()
    with_net = '--net' in argv
    checks = list(CHECKS)
    if with_net:
        checks.insert(-1, ('网络-数据源可达', e_net))

    import guard
    os.makedirs(LOGS, exist_ok=True)
    print('定时任务保障体检 · %s\n' % t0.strftime('%Y-%m-%d %H:%M:%S'))
    for name, fn in checks:
        run(name, fn)

    if '--fix' in argv:
        removed = do_fix()
        print('已清理：%s\n' % (','.join(removed) if removed else '无脏锁'))

    for lvl, name, detail in RESULTS:
        print('[%s] %-24s %s' % (lvl, name, detail))

    p = sum(1 for r in RESULTS if r[0] == 'PASS')
    w = sum(1 for r in RESULTS if r[0] == 'WARN')
    f = sum(1 for r in RESULTS if r[0] == 'FAIL')
    dt = (datetime.datetime.now() - t0).total_seconds()
    print('\n%d 通过 / %d 警告 / %d 失败，用时 %.1fs' % (p, w, f, dt))

    if FIXES and (f or w):
        print('\n建议修复：')
        for x in dict.fromkeys(FIXES):
            print('  - %s' % x)

    lines = ['[%s] %s %s' % r for r in RESULTS]
    guard._write(os.path.join(LOGS, 'doctor.log'),
                 '=== %s | P%d W%d F%d ===\n%s\n' % (
                     t0.strftime('%Y-%m-%d %H:%M'), p, w, f, '\n'.join(lines)))

    if f:
        print('\n存在 FAIL，按上面提示修复；紧急情况先手工补跑：'
              'python rebuild\\guard\\guard.py --job <id> --force')
        if '--alert' in argv:
            import notify
            rows = [('失败项', '<br>'.join('%s：%s' % (n, d) for l, n, d in RESULTS if l == 'FAIL')),
                    ('体检时间', t0.strftime('%Y-%m-%d %H:%M')),
                    ('警告项', str(w))]
            notify.send('保障体检发现 %d 项异常' % f, html=notify.alert_html(
                '定时任务保障体检异常', rows,
                '修复命令：python rebuild\\guard\\doctor.py --fix / --net'))
    return 1 if f else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

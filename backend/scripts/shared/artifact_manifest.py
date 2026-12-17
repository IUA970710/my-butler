# -*- coding: utf-8 -*-
"""产物清单：给每份 APP 报告记录 sha256 + data_date + 生成器指纹。

用途（防复发核心机制）：
  历史事故：改了天气算法源码，但 backend/data/reports/weather.html 和
  weather_plan.json 没用新算法重算就上云，用户手机上永远是旧窗口（13:30）。
  现有守卫只扫"源码有没有字符串"，无法发现"产物是旧的"。

  manifest 把"源码 → 产物"的因果关系固化：CI 重跑生成器后比对 hash，
  不一致就 fail；改了 backend/scripts/** 但没更新产物 diff 的 PR 也 fail。

用法：
  python artifact_manifest.py write   # 扫描 reports 目录，写 .manifest.json
  python artifact_manifest.py verify  # 校验 manifest 与磁盘产物一致（CI 用）
"""
import os
import re
import sys
import json
import hashlib
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(SCRIPTS))  # backend/scripts/shared -> 项目根
REPORTS = os.path.join(REPO, 'backend', 'data', 'reports')
MANIFEST = os.path.join(REPORTS, '.manifest.json')
DATE_RE = re.compile(r'20\d{2}-\d{2}-\d{2}')
CN_DATE_RE = re.compile(r'(\d{1,2})月(\d{1,2})日')

# 每份产物 -> 生成它的源码文件（相对项目根）。用于"改源码必须重算产物"门禁。
GENERATORS = {
    'weather.html': ['backend/scripts/weather/build_report.py', 'backend/scripts/weather/weather_gd.py',
                     'backend/scripts/weather/weather_data.py', 'backend/scripts/weather/window_score.py',
                     'backend/scripts/weather/weather_report_html.py',
                     'backend/scripts/shared/report_theme.py'],
    'weather_plan.json': ['backend/scripts/weather/build_report.py', 'backend/scripts/weather/weather_gd.py',
                          'backend/scripts/weather/weather_data.py', 'backend/scripts/weather/window_score.py',
                          'backend/scripts/weather/weather_report_html.py'],
    'etf.html': ['backend/scripts/rebuild/make_html.py', 'backend/scripts/shared/report_theme.py',
                 'backend/scripts/rebuild/daily_update.py'],
    'flight.html': ['backend/scripts/rebuild/flight/check.py',
                    'backend/scripts/rebuild/flight/report_html.py',
                    'backend/scripts/shared/report_theme.py'],
    # A77 返程票：同一生成器的 --route return 分支，产物独立，生成器指纹一致。
    'flight_return.html': ['backend/scripts/rebuild/flight/check.py',
                           'backend/scripts/rebuild/flight/report_html.py',
                           'backend/scripts/shared/report_theme.py'],
}

# A111 效率改造（2026-12-10）：report_theme.py 里 _LAYOUT_CSS 只是注入到产物的静态样式，
# 改它不需要重抓行情/天气/机票数据。把「CSS 文本」与「生成器代码」指纹拆开：
#   - generator 指纹 = 去掉 _LAYOUT_CSS 后的源码 hash（改 finalize 逻辑仍必须全量重算）
#   - theme_css 指纹 = 产物内嵌 <style id="hd-app-theme"> 块 hash（改样式走秒级 re-theme）
# 两个指纹都参与 verify，门禁不削弱：产物样式与当前 CSS 不一致照样 fail。
THEME_REL = 'backend/scripts/shared/report_theme.py'
# 只有这三份由 refresh-report 重算链 + retheme 快路径管理，源码 CSS 必须与产物一致。
# flight_return 是历史产物（不由当前重算任务生成），仍受 sha + generator 指纹保护，
# 但不强制跟随当前 CSS，避免为了几行 padding 去动两份数据已经分叉的旧产物。
THEME_TRACKED = ('weather.html', 'etf.html', 'flight.html')
_LAYOUT_RE = re.compile(r'_LAYOUT_CSS\s*=\s*"""(.*?)"""', re.S)
_STYLE_RE = re.compile(r'<style id="hd-app-theme">.*?</style>', re.S)


def _text_hash(text):
    return hashlib.sha256(text.replace('\r\n', '\n').encode('utf-8')).hexdigest()


def _theme_source():
    with open(os.path.join(REPO, THEME_REL.replace('/', os.sep)), encoding='utf-8') as f:
        return f.read()


def layout_style_block():
    """当前 report_theme.py 里 _LAYOUT_CSS 的完整 <style> 块（供快路径替换）。

    注意 _LAYOUT_CSS 三引号内容本身已包含 <style>/</style> 标签，
    只需 strip 掉首尾空白，不能再包一层标签（否则产物块会多一对标签）。
    """
    m = _LAYOUT_RE.search(_theme_source())
    if not m:
        raise RuntimeError('report_theme.py 找不到 _LAYOUT_CSS 三引号块')
    return m.group(1).strip()


def theme_css_hash():
    return _text_hash(layout_style_block())


def embedded_style_hash(path):
    """产物里实际内嵌的主题样式块 hash；没有该块返回 None。"""
    with open(path, encoding='utf-8') as f:
        m = _STYLE_RE.search(f.read())
    return _text_hash(m.group(0)) if m else None


def sha256(path):
    """内容 hash，统一把 CRLF 规范成 LF——跨平台（Windows 本地 / Linux CI）一致。

    Windows core.autocrlf=true 会把 LF 转 CRLF，git 提交时又转回 LF；若直接对原始
    字节算 hash，本地与 CI checkout 结果不同，新鲜度守卫会误报 fail。
    """
    with open(path, 'rb') as f:
        data = f.read()
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def data_date(name, text):
    """从产物正文提取数据日期（取出现最多的日期，通常是报告日）。

    天气报告经 mailkit 换肤后正文只有"11月26日"（无年份），需兼容中文格式并补年份。
    """
    from collections import Counter
    found = DATE_RE.findall(text[:20000])
    if found:
        return Counter(found).most_common(1)[0][0]
    cn = CN_DATE_RE.findall(text[:20000])
    if cn:
        m, d = Counter(cn).most_common(1)[0][0]
        year = datetime.datetime.now().year
        return '%04d-%02d-%02d' % (year, int(m), int(d))
    return ''


def generator_fingerprints():
    out = {}
    for rel in {p for paths in GENERATORS.values() for p in paths}:
        full = os.path.join(REPO, rel.replace('/', os.sep))
        if not os.path.exists(full):
            out[rel] = 'MISSING'
        elif rel == THEME_REL:
            # 只剔除 CSS 文本；finalize/色板/标记等逻辑改动仍会改变此指纹。
            src = open(full, encoding='utf-8').read()
            stripped = _LAYOUT_RE.sub(lambda m: '_LAYOUT_CSS = ' + '"""' + '"""', src)
            out[rel] = _text_hash(stripped)
        else:
            out[rel] = sha256(full)
    return out


def build_manifest():
    entries = {}
    for name in GENERATORS:
        path = os.path.join(REPORTS, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as f:
            text = f.read()
        entries[name] = {
            'sha256': sha256(path),
            'bytes': len(text.encode('utf-8')),
            'data_date': data_date(name, text),
            'generators': {g: generator_fingerprints().get(g) for g in GENERATORS[name]},
            'theme_css': embedded_style_hash(path),
            'theme_tracked': name in THEME_TRACKED,
        }
    # A47（2026-11-29 P0）：manifest 的 generated_at 必须是 CST(+08:00)。
    # 旧代码用裸 now()，云端 Actions 是 UTC → 15:48Z，与 APP 报告 HTML 里的 CST 戳
    # （23:09）差 8 小时。任何以 manifest 为准判断"报告新旧"的逻辑都会误判。
    return {
        'generated_at': datetime.datetime.now(
            datetime.timezone(datetime.timedelta(hours=8))
        ).isoformat(timespec='seconds'),
        'files': entries,
    }


def write():
    m = build_manifest()
    with open(MANIFEST, 'w', encoding='utf-8') as f:
        json.dump(m, f, ensure_ascii=False, indent=2)
    print('manifest written:', MANIFEST)
    for name, e in m['files'].items():
        print('  %-18s %s  %s' % (name, e['sha256'][:16], e['data_date']))


def verify():
    if not os.path.exists(MANIFEST):
        print('FAIL: manifest missing:', MANIFEST)
        return 2
    with open(MANIFEST, encoding='utf-8') as f:
        m = json.load(f)
    bad = 0
    for name, e in m['files'].items():
        path = os.path.join(REPORTS, name)
        if not os.path.exists(path):
            print('FAIL: artifact missing:', name)
            bad += 1
            continue
        actual = sha256(path)
        if actual != e['sha256']:
            print('FAIL: hash mismatch:', name, e['sha256'][:16], '->', actual[:16])
            bad += 1
        # 生成器指纹变化 = 源码改了但产物没重算（事故的直接信号）
        for gen, fingerprint in (e.get('generators') or {}).items():
            full = os.path.join(REPO, gen.replace('/', os.sep))
            if gen == THEME_REL and os.path.exists(full):
                src = open(full, encoding='utf-8').read()
                stripped = _LAYOUT_RE.sub(lambda m: '_LAYOUT_CSS = ' + '"""' + '"""', src)
                now = _text_hash(stripped)
            else:
                now = sha256(full) if os.path.exists(full) else 'MISSING'
            if now != fingerprint:
                print('FAIL: generator changed but artifact not rebuilt: %s <- %s' % (name, gen))
                bad += 1
        # 主题样式变化 = 产物内嵌 CSS 过期；走 tools/retheme_reports.py 秒级更新，
        # 不必重抓数据；但门禁同样会红，杜绝「代码改了产物没跟上」。
        recorded_css = e.get('theme_css')
        if recorded_css is not None:
            now_css = embedded_style_hash(path)
            if now_css != recorded_css:
                print('FAIL: theme CSS stale vs manifest: %s (run tools/retheme_reports.py)' % name)
                bad += 1
            # 必须直接比对「当前源码 CSS」——只比 manifest 会在改了源码但没重写
            # manifest 时假绿（故障注入实测过）。这条才是 A111 不削弱门禁的关键。
            if e.get('theme_tracked') and now_css != theme_css_hash():
                print('FAIL: theme CSS stale vs source: %s (run tools/retheme_reports.py)' % name)
                bad += 1
    if bad:
        print('VERIFY FAIL: %d issue(s)' % bad)
        return 1
    print('VERIFY OK: %d artifacts fresh' % len(m['files']))
    return 0


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'write'
    sys.exit(write() or 0) if cmd == 'write' else sys.exit(verify())

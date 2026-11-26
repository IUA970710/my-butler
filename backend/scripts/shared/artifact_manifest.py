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
    'weather.html': ['backend/scripts/weather/build_report.py', 'backend/scripts/shared/report_theme.py'],
    'weather_plan.json': ['backend/scripts/weather/build_report.py'],
    'etf.html': ['backend/scripts/rebuild/make_html.py', 'backend/scripts/shared/report_theme.py',
                 'backend/scripts/rebuild/daily_update.py'],
    'flight.html': ['backend/scripts/rebuild/flight/check.py', 'backend/scripts/shared/report_theme.py'],
}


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
        out[rel] = sha256(full) if os.path.exists(full) else 'MISSING'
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
        }
    return {
        'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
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
            now = sha256(full) if os.path.exists(full) else 'MISSING'
            if now != fingerprint:
                print('FAIL: generator changed but artifact not rebuilt: %s <- %s' % (name, gen))
                bad += 1
    if bad:
        print('VERIFY FAIL: %d issue(s)' % bad)
        return 1
    print('VERIFY OK: %d artifacts fresh' % len(m['files']))
    return 0


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'write'
    sys.exit(write() or 0) if cmd == 'write' else sys.exit(verify())

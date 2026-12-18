# -*- coding: utf-8 -*-
"""给 APP 报告 HTML 注入统一「更新时间」，让用户一眼看出下拉刷新是否生效。

背景（2026-11-28 用户反馈）：
  机票详情页顶部「更新时间：YYYY-MM-DD HH:MM」非常好用——下拉刷新后时间前进，
  就知道刷新真正落地了。天气 / ETF 两页缺这个反馈，用户刷新后无法判断是否生效。

设计：
  - 三页统一格式「更新时间：YYYY-MM-DD HH:MM」，与机票现有口径一致；
  - 时间取注入时刻（北京时间），由 refresh-report.yml 在云端重算完成后调用，
    因此"时间前进"= 这次重算真的写入并 commit 了；
  - 幂等：重复执行只替换时间部分，不叠加多行；缺则插入到 body 顶部；
  - 不改三套生成器源码，避免 manifest 生成器指纹连锁失效。

【防呆 2026-11-28】用户明确要求"数据没刷新更新时间也不许变"。
  盖章前先取 git HEAD 中已提交的旧报告，把两边的时间戳都抹成占位符后比全文：
    - 内容真的变了（重算产出新数据）→ 盖当前时间，时间前进；
    - 内容没变（如 ETF 同一交易日重复抓、天气实况恰好无变化）→ 保持旧时间戳，
      不前进，避免骗用户"刷新成功了"。
  拿不到 git 基准（本地首次 / 临时目录）时退回无条件盖章，绝不阻塞链路。
  workflow 默认启用防呆；本地发布可用 no-guard 强制盖当前时间。

用法：
  python stamp_update_time.py all                          # 三份全盖（云端/发布，带防呆）
  python stamp_update_time.py weather                      # 只盖一份（云端重算后）
  python stamp_update_time.py all no-guard                 # 强制盖当前时间（本地发布）
  python stamp_update_time.py weather "2026-11-28 13:40"   # 指定时间（可复现测试）
"""
import os
import re
import subprocess
import sys
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
REPORTS = os.path.join(REPO, 'backend', 'data', 'reports')

# A272：返程报告由 flight_both 重算分支写入，盖章必须与去程同链（否则 APP 显示旧戳）。
REPORT_NAMES = ('weather', 'etf', 'flight', 'flight_return')
# 匹配已有的「更新时间：2026-11-28 01:00」，保留后面的「 · 深圳 → 哈尔滨」等后缀。
STAMP_RE = re.compile(r'(更新时间：)(\d{4}-\d{2}-\d{2} \d{2}:\d{2})')
BODY_RE = re.compile(r'(<body[^>]*>)')
# 插入样式与机票现有横条一致（font-size:13px;color:#888），APP 换肤层同样处理。
INSERT_TPL = ('<div id="hd-stamp" style="max-width:640px;margin:0 auto;padding:6px 12px 2px;'
              'font-size:13px;color:#888;">更新时间：{stamp}</div>')


def beijing_now():
    tz = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(tz).strftime('%Y-%m-%d %H:%M')


def normalize(html):
    """抹掉时间戳数值——两份报告除更新时间外完全一致则 normalize 后相同。"""
    return STAMP_RE.sub(r'\1<TIME>', html)


def extract_stamp(html):
    m = STAMP_RE.search(html or '')
    return m.group(2) if m else None


def committed_html(name, path):
    """读 git HEAD 中已提交的旧报告；拿不到返回 None（本地首次/临时目录不阻塞）。"""
    rel = os.path.relpath(path, REPO).replace('\\', '/')
    try:
        r = subprocess.run(['git', 'show', 'HEAD:' + rel], cwd=REPO,
                           capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout:
            return r.stdout
    except Exception:  # noqa - 本地无 git / 首次提交：不阻塞
        pass
    return None


def stamp_one(name, ts, guard=True):
    """给单份报告盖章。guard=True 时：数据未变则保持旧时间戳（防呆）。"""
    path = os.path.join(REPORTS, name + '.html')
    if not os.path.exists(path):
        raise SystemExit('报告不存在: %s' % path)
    with open(path, encoding='utf-8') as f:
        html = f.read()

    final_ts = ts
    held = False
    if guard:
        old = committed_html(name, path)
        old_ts = extract_stamp(old) if old else None
        if old and old_ts and normalize(old) == normalize(html):
            # 核心内容未变：拒绝前进时间戳（防呆）。
            final_ts = old_ts
            held = True

    if STAMP_RE.search(html):
        new_html, n = STAMP_RE.subn(lambda m: m.group(1) + final_ts, html)
        if n != 1:
            raise SystemExit('%s 出现 %d 处更新时间，拒绝批量替换' % (name, n))
    else:
        m = BODY_RE.search(html)
        if not m:
            raise SystemExit('%s 找不到 <body> 标签' % name)
        new_html = html[:m.end()] + INSERT_TPL.format(stamp=final_ts) + html[m.end():]

    if new_html != html:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(new_html)
    if held:
        print('stamped %-7s -> %s (数据未变,防呆保持)' % (name, final_ts))
    else:
        print('stamped %-7s -> %s' % (name, final_ts))
    return path


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    target = args[0]
    ts = args[1] if len(args) > 1 and re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', args[1]) else beijing_now()
    guard = 'no-guard' not in args
    names = REPORT_NAMES if target == 'all' else (target,)
    for name in names:
        if name not in REPORT_NAMES:
            raise SystemExit('未知报告: %s' % name)
        stamp_one(name, ts, guard=guard)


if __name__ == '__main__':
    main()

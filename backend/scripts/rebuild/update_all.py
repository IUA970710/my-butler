# -*- coding: utf-8 -*-
"""一键更新 ETF 合计看板（全部数据源公开，不依赖 wangwang-etf.com）。

用法：
    python update_all.py            # 全量：抓取 + 计算 + 生成 Excel/HTML
    python update_all.py refresh    # 仅用已缓存数据重新计算 + 生成（秒级，无需联网）
    python update_all.py check      # 交付物自检（只读，不发信）
    python update_all.py quotes shares cons   # 只抓指定阶段

注意：本脚本不发邮件。每日 08:30 的自动推送走 daily_update.py（含静默与去重逻辑）。

数据源：
    腾讯财经 fqkline  -> ETF 前复权/不复权日线（成交额、成交均价、价格复权因子）
    搜狐 hisHq        -> 指数收盘点位与成交额
    上交所 commonQuery -> 沪市 ETF 每日份额、融资融券明细
    深交所基金规模日报 -> 深市 ETF 每日份额、融资融券明细
    中证指数官网 / 深证指数 -> 指数成分股名单

所有抓取结果缓存在 cache/，重复运行只抓增量。
"""
import os, sys, subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(script, *args):
    cmd = [PY, os.path.join(ROOT, script)] + list(args)
    print('\n>>>', ' '.join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit('FAILED: %s %s' % (script, ' '.join(args)))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'full'
    if mode == 'check':
        # 交付物自检（只读，不改文件、不发信）
        run('selftest.py', *sys.argv[2:])
        return
    if mode == 'refresh':
        # 只重建，不联网（使用 cache 中已有数据）
        run('build_dashboard.py')
        run('excel_from_dashboard.py')
        run('make_html.py')
        print('\n[OK] 已用缓存数据重建 Excel + HTML')
        return
    if mode == 'margin':
        # 融资走独立稳健脚本（两所分开、断点续传），与 full 模式一致。
        # 原实现会先跑 fetch_all.py margin 再抓一遍，属于重复抓取。
        run('fetch_margin.py', 'szse')
        run('fetch_margin.py', 'sse')
        return
    if mode in ('quotes', 'shares', 'cons'):
        run('fetch_all.py', mode)
        return
    # full
    run('fetch_all.py', 'quotes', 'shares', 'cons')
    run('fetch_margin.py', 'szse')
    run('fetch_margin.py', 'sse')
    run('build_dashboard.py')
    run('excel_from_dashboard.py')
    run('make_html.py')
    print('\n[OK] 全量更新完成')


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
"""P1 财务统计：把两份手记 Excel 规范化为聚合 JSON（不上云原始明细）。

硬约束（A6）：原始 Excel 与账户逐日明细只留本地；只把报告需要的聚合曲线/汇总
写进 finance_data.json，再由 build_report.py 生成 finance.html 上云。

用户 2026-12-08 拍板的三条口径（不是疑点，是真实情况，只加说明不改数）：
  1) 2026 退税 AQ33=736.42 正确：2025 只上两个月班，收入不足缴税线，缴税全退。
  2) 工资与投资收益合并统计，统一标注「工资&投资收益」；2025-02 离职后无工资。
  3) 2025 零钱通/理财通两行恒定：钱已取出，收益不再累积。

用法：
  python import_data.py --source-dir <含两份 xlsx 的目录> [--out <json 路径>]
默认从桌面读（Windows），输出到 backend/data/finance_data.json。
"""
import argparse
import datetime
import json
import os
import sys

try:
    import openpyxl
except ImportError:
    print("需要 openpyxl: pip install openpyxl", file=sys.stderr)
    raise

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DEFAULT_OUT = os.path.join(REPO, 'backend', 'data', 'finance_data.json')
EXCEL_EPOCH = datetime.datetime(1899, 12, 30)


def _num(v):
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    return None


def _date_2025(v):
    if isinstance(v, (int, float)) and 20_000_000 <= v < 30_000_000:
        s = str(int(v))
        try:
            return datetime.datetime.strptime(s, '%Y%m%d').strftime('%Y-%m-%d')
        except ValueError:
            return None
    return None


def _date_2026(v):
    if isinstance(v, (int, float)) and 40_000 < v < 60_000:
        return (EXCEL_EPOCH + datetime.timedelta(days=int(v))).strftime('%Y-%m-%d')
    return None


def _two_decimals(v):
    f = float(v)
    return round(f, 2)


def read_2025(path):
    ws = openpyxl.load_workbook(path, data_only=True).active
    # r2: 日期列从 E 开始；r3-r7 分账户累计收益；r8 合计；col80-82 汇总。
    dates, total = [], []
    for c in range(5, ws.max_column + 1):
        d = _date_2025(ws.cell(2, c).value)
        if not d:
            continue
        dates.append(d)
        total.append(_num(ws.cell(8, c).value) or 0.0)
    account_names = [ws.cell(r, 4).value for r in range(3, 8)]
    accounts = {}
    for r, name in zip(range(3, 8), account_names):
        if not name:
            continue
        accounts[str(name)] = [_num(ws.cell(r, c).value) for c in range(5, 5 + len(dates))]
    # 年度收支 r31-r39：D=收入(工资&投资收益), E=缴税, F=退税。
    annual = []
    for r in range(32, 39):
        year = ws.cell(r, 3).value
        if not isinstance(year, int):
            continue
        annual.append({
            'year': year,
            'income_wage_and_invest': _num(ws.cell(r, 4).value),
            'tax_paid': _num(ws.cell(r, 5).value),
            'tax_refund': _num(ws.cell(r, 6).value),
        })
    totals = {
        'income_lifetime': _num(ws.cell(39, 4).value),          # 786420.35
        'tax_paid_total': _num(ws.cell(39, 5).value),
        'tax_refund_total': _num(ws.cell(39, 6).value),          # 1469.70（表内原值）
        'tax_refund_corrected': _two_decimals((_num(ws.cell(39, 6).value) or 0) + 736.42),  # 2148.65
        'net_worth_balance': _num(ws.cell(40, 4).value),         # 356820.47
        'investable_capital': _num(ws.cell(40, 6).value),        # 304574.54
        'expense_total': _num(ws.cell(41, 4).value),
        'expense_avg_year': _num(ws.cell(44, 4).value),
        'cover_rate_by_avg_expense': _num(ws.cell(47, 4).value),
        'cover_rate_by_2026_expense': _num(ws.cell(49, 4).value),
        'invest_share_of_net_worth': _num(ws.cell(52, 4).value),
        'expense_share_of_income': _num(ws.cell(54, 4).value),
    }
    # col79=2025年合计 58234.17 / col80=2025全年收益 61284.35 / col81=投资以来总收益 72341.28
    profit_2025_year = _num(ws.cell(8, 80).value)
    inv_total_2025 = _num(ws.cell(8, 81).value)
    return {
        'dates': dates,
        'series_total_profit': total,
        'accounts': accounts,
        'annual_income': annual,
        'totals': totals,
        'profit_2025_year': profit_2025_year,
        'investment_profit_lifetime': inv_total_2025,
    }


def read_2026(path):
    ws = openpyxl.load_workbook(path, data_only=True).active
    dates, total = [], []
    for c in range(5, ws.max_column + 1):
        d = _date_2026(ws.cell(2, c).value)
        if not d:
            continue
        dates.append(d)
        total.append(_num(ws.cell(6, c).value) or 0.0)
    accounts = {}
    for r, name in ((3, '支付宝基金'), (4, '东方财富'), (5, '外盘')):
        accounts[name] = [_num(ws.cell(r, c).value) for c in range(5, 5 + len(dates))]
    initial = _num(ws.cell(6, 3).value) or 0.0
    return {
        'dates': dates,
        'series_asset_balance': total,
        # 2026 表记的是资产余额，不是收益；用「余额 - 初始资金」推导今年累计收益，
        # 再在 main() 里叠加 2025 末锚点，拼成连续的投资以来总收益曲线。
        'series_profit_this_year': [round(v - initial, 2) for v in total],
        'accounts': accounts,
        'profit_this_year': _num(ws.cell(8, 5).value),      # -13720.84
        'profit_lifetime': _num(ws.cell(6, 1).value),       # 48215.63
        'initial_capital': initial,                          # 287654.31
        'expense_2026_plan': _num(ws.cell(17, 5).value),    # 70500
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source-dir', default=os.path.join(os.path.expanduser('~'), 'Desktop'))
    ap.add_argument('--out', default=DEFAULT_OUT)
    args = ap.parse_args()
    p25 = os.path.join(args.source_dir, '2025净值.xlsx')
    p26 = os.path.join(args.source_dir, '2026净值.xlsx')
    for p in (p25, p26):
        if not os.path.exists(p):
            print('缺少源文件:', p, file=sys.stderr)
            return 2
    d25, d26 = read_2025(p25), read_2026(p26)
    lifetime = d26['profit_lifetime'] or d25['investment_profit_lifetime'] or 0.0
    this_year = d26['profit_this_year'] or 0.0
    # 2025 末累计收益作为锚点；2026 收益序列以「余额-初始资金」推导，叠加锚点拼连续曲线。
    anchor_2025 = d25['series_total_profit'][-1] if d25['series_total_profit'] else 0.0
    profit_2026_curve = [round(anchor_2025 + v, 2) for v in d26['series_profit_this_year']]
    out = {
        'generated_at': datetime.datetime.now(
            datetime.timezone(datetime.timedelta(hours=8))
        ).strftime('%Y-%m-%d %H:%M'),
        'data_note': '投资净值来自两份手记 Excel；资产快照来自样例 12/5 手动更新，只存本机不上云。',
        'kpi': {
            'profit_lifetime': lifetime,
            'profit_this_year': this_year,
            'profit_2025': d25['profit_2025_year'] or anchor_2025,
            'return_rate_2026': _two_decimals(this_year / (d26['initial_capital'] or 1) * 100),
            'investable_capital': d26['initial_capital'],
            'asset_balance_latest': d26['series_asset_balance'][-1] if d26['series_asset_balance'] else None,
            'net_worth_balance': d25['totals']['net_worth_balance'],
        },
        'profit_curve': {
            'dates': d25['dates'] + d26['dates'],
            'values': d25['series_total_profit'] + profit_2026_curve,
            'anchor': {'date': d25['dates'][-1] if d25['dates'] else '', 'value': anchor_2025},
        },
        'asset_curve': {'dates': d26['dates'], 'values': d26['series_asset_balance']},
        'annual_income': d25['annual_income'] + [
            {'year': 2026, 'income_wage_and_invest': this_year, 'tax_paid': None, 'tax_refund': None}
        ],
        'expense': {
            '2025_known': 64200, '2026_plan': 70500,
            'cover_rate_by_avg_expense': d25['totals']['cover_rate_by_avg_expense'],
            'cover_rate_by_2026_expense': d25['totals']['cover_rate_by_2026_expense'],
        },
        'notes': [
            '2026 退税 736.42 正确：2025 年只上两个月班，收入不足缴税线，缴税全额退回，退税合计 2,148.65。',
            '工资与投资收益合并统计（工资&投资收益）；2025 年 2 月离职后无工资收入。',
            '2025 零钱通 16.61／理财通 3,926.18 两行恒定：后续已取出资金，收益不再累积。',
        ],
        'source_files': ['2025净值.xlsx', '2026净值.xlsx'],
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print('written:', args.out)
    print('kpi:', json.dumps(out['kpi'], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

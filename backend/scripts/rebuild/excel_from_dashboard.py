# -*- coding: utf-8 -*-
"""从独立重构的 dashboard_data.json 生成 Excel 汇总。"""
import json, os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'output')
os.makedirs(OUT, exist_ok=True)

def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)

with open(os.path.join(OUT, 'dashboard_data.json'), encoding='utf-8') as f:
    result = json.load(f)

# ---------------- Excel ----------------
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

wb = Workbook()
thin = Side(style='thin', color='D8DEE8')
border = Border(left=thin, right=thin, top=thin, bottom=thin)
head_fill = PatternFill('solid', fgColor='1F3B63')
head_font = Font(color='FFFFFF', bold=True, size=11)
alt_fill = PatternFill('solid', fgColor='F3F6FA')

def write_sheet(title, headers, rows, widths, num_formats=None):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = head_fill; cell.font = head_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = border
    for i, row in enumerate(rows, start=2):
        ws.append(row)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=i, column=c)
            cell.border = border
            if i % 2 == 0:
                cell.fill = alt_fill
            if num_formats and c in num_formats and isinstance(cell.value, (int, float)):
                cell.number_format = num_formats[c]
    for c, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = f'A1:{get_column_letter(len(headers))}{len(rows)+1}'
    return ws

# Sheet 1: 净申赎与历史分位
rows = []
for k, v in result.items():
    for r in v['flow']:
        rows.append([v['name'], r['date'], r['flow'], r['flow_pct'], r['delta_pct'],
                     r['turnover'], r['turnover_pct'], r['idx_turnover'], r['flow_to_idx']])
write_sheet('净申赎与历史分位',
    ['分组', '日期', '净申赎净额(亿元)', '净申赎历史分位(%)', '份额变化历史分位(%)',
     'ETF成交额(亿元)', '成交额历史分位(%)', '指数成交额(亿元)', '净申赎/指数成交额(%)'],
    rows, [16, 13, 18, 20, 20, 18, 18, 18, 22],
    {3:'#,##0.00',4:'0.0',5:'0.0',6:'#,##0.00',7:'0.0',8:'#,##0.00',9:'0.000'})

# Sheet 2: 融合图数据
rows = []
for k, v in result.items():
    for r in v['fusion']:
        rows.append([v['name'], r['date'], r['index'], r['shares']])
write_sheet('融合图数据', ['分组', '日期', '指数点位', 'ETF合计份额(亿份)'],
    rows, [16, 13, 14, 20], {3:'#,##0.00',4:'#,##0.00'})

# Sheet 3: 融资余额
rows = []
for k, v in result.items():
    for r in v['fin']:
        rows.append([v['name'], r['date'], r['index_fin'], r['etf_fin'], r['etf_margin'], r['index_net'], r['etf_net']])
write_sheet('融资余额', ['分组', '日期', '成分股融资余额(亿元)', 'ETF合计融资余额(亿元)',
    'ETF合计两融余额(亿元)', '成分股融资净买入(亿元)', 'ETF合计融资净买入(亿元)'],
    rows, [16, 13, 22, 22, 22, 22, 22],
    {3:'#,##0.00',4:'#,##0.00',5:'#,##0.00',6:'#,##0.00',7:'#,##0.00'})

# Sheet 4: 说明
def latest_date(key, field='fusion'):
    rows = result.get(key, {}).get(field, []) or []
    return rows[-1]['date'] if rows else '-'


def latest_all(field):
    ds = [latest_date(k, field) for k in result]
    ds = [d for d in ds if d and d != '-']
    return max(ds) if ds else '-'


notes = [
    ['数据来源', '公开数据源独立重构：腾讯财经(ETF行情)、搜狐(指数行情)、上交所/深交所(ETF份额与融资明细)、中证指数(成分股)'],
    ['数据覆盖', '融合图/融资余额图 2020-01-02 起；净申赎明细为最近 15 个交易日'],
    ['数据截至', '行情/份额 %s；净申赎 %s；融资余额 %s' % (
        latest_all('fusion'), latest_all('flow'), latest_all('fin'))],
    ['净申赎口径', '份额变化 × ETF 前复权成交均价估算，非官方披露数据'],
    ['历史分位口径', '该日净申赎金额（或成交额、份额变化）在 2024-01-01 以来序列中的百分位，独立计算'],
    ['融资净买入口径', '当日融资余额 - 前一交易日融资余额；仅融资买入，不含融券'],
    ['融合图口径', '指数点位来自搜狐行情；ETF 合计份额为组内全部 ETF 当日均有数据时求和，已处理份额折算(510310 2024-09-20)'],
    ['融资余额口径', '成分股融资余额为指数成分股合计（按当前成分股名单回算）；ETF 合计融资余额为组内 ETF 融资余额合计，不含融券'],
    ['覆盖 ETF', '沪深300：510330/159919/510310/510300；上证50：510050；创业板：159915/159952/159977'],
]
write_sheet('数据说明', ['项目', '说明'], notes, [18, 110])

del wb['Sheet']
xlsx_path = os.path.join(OUT, 'ETF合计数据汇总.xlsx')
wb.save(xlsx_path)
print('saved', xlsx_path)


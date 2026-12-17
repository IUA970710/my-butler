# 布局决策记录（Layout Decisions）

> 用户认可的排列方案在此定稿，后续所有同类卡片复用。未定稿项标注"待拍板"。

## 已定稿

| 编号 | 组件 | 方案 | 拍板日期 |
|---|---|---|---|
| L-01 | ETF 报告页 | 方案2深墨青绿 + 单列居中 + 内嵌图禁横滑 + 点击放大 modal | 2026-11-26 |
| L-00 | 键值卡片 | 标签左数值右两列（已被 L-05 取代，勿再用） | 2026-11-26 |
| L-02 | 建议卡 | 单列 block + 左右两栏（图标列 70px + 徽章右对齐），邮件端 inline table | 2026-11-26 |
| L-03 | 键值卡片字号 | ~~标签 15px / 数值 17px 加粗 / 标题 17px~~ **已被 L-06 取代，勿再用** | 2026-11-26 |
| L-04 | 邮件异动 | 合并进日报一封，不单独发 | 2026-11-26 |

## 待拍板

（无）

## 已定稿（续）

| 编号 | 组件 | 方案 | 拍板日期 |
|---|---|---|---|
| L-05 | 键值卡片（最新交易日/最近3日） | ~~方案 C：2×2 指标网格~~ **已被 L-06 取代，勿再用**。 | 2026-11-26 |
| L-06 | 邮件/APP 净申赎速览 | **3 日期 × 3 指数矩阵一屏**：日期行 + 3 等宽指标格；每格标签 14px / 数值 20px、500 字重 / 分位 12px（三个日期都有）；删 ETF成交额与指数成交额；APP 6 张长图默认折叠、展开后懒加载。 | 2026-11-26 |

居中实现要点（两端一致）：模板全局 CSS 有 `th,td{text-align:right}`，浏览器预览会左右
分叉、邮件端 `<style>` 被剥离后全贴左。必须把 `text-align:center` 内联进 td 与内部
两层 div，预览与邮件才一致。

实现位置：邮件 `send_report.py:_compact_matrix()`（单行 3 格，满足 mailkit H1）；
APP `make_html.py:prerender_summary()`（日期独占一行 colspan=3）。守卫：
`test_mail_readable_font_guard.py`、`test_etf_density_guard.py`、`test_render_guard.py`。

用户追加意见闭环：①不是只标最新日分位，三个日期都要标；②22px/700 字体「太锐利」，
降为 20px/500 并放宽行高、加 opacity 降饱和感；③APP 分布要均匀，日期不占窄列。
用户短暂选 B 后更正为 C、最后又定稿 L-06——此类"笔误更正/追加意见"以用户最后一条为准。

## 各决策代码落点（联合评审补，避免"文档说一套代码做另一套"）

| 决策 | 代码落点 | 守卫 |
|---|---|---|
| L-01 ETF 页方案2/禁横滑/modal | `make_html.py` + `report_theme.py` + `WebViewPool.kt` | `test_tab_switch_crash_guard` / `test_modal_guard` |
| L-02 建议卡左右两栏 | `make_html.py` 建议区；邮件 `_suggest_card` | `test_mail_layout_guard` |
| L-04 异动合封 | `send_report.py`（`alertbox` 并入日报） | `test_etf_mail_merge_guard` |
| L-06 3×3 速览矩阵 | `send_report.py:_compact_matrix()` / `make_html.py:prerender_summary()` | `test_mail_readable_font_guard` / `test_etf_density_guard` / `test_render_guard` |

> L-00 / L-03 / L-05 已废弃，仅作历史留痕，新页面一律复用 L-06。
> 修改任一落点后必须按 `WORKFLOW.md` 第 5 步重算产物指纹并跑守卫。

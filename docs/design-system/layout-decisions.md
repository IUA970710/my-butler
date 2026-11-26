# 布局决策记录（Layout Decisions）

> 用户认可的排列方案在此定稿，后续所有同类卡片复用。未定稿项标注"待拍板"。

## 已定稿

| 编号 | 组件 | 方案 | 拍板日期 |
|---|---|---|---|
| L-01 | ETF 报告页 | 方案2深墨青绿 + 单列居中 + 内嵌图禁横滑 + 点击放大 modal | 2026-11-26 |
| L-00 | 键值卡片 | 标签左数值右两列（已被 L-05 取代，勿再用） | 2026-11-26 |
| L-02 | 建议卡 | 单列 block + 左右两栏（图标列 70px + 徽章右对齐），邮件端 inline table | 2026-11-26 |
| L-03 | 键值卡片字号 | 标签 15px / 数值 17px 加粗 / 标题 17px | 2026-11-26 |
| L-04 | 邮件异动 | 合并进日报一封，不单独发 | 2026-11-26 |

## 待拍板

（无）

## 已定稿（续）

| 编号 | 组件 | 方案 | 拍板日期 |
|---|---|---|---|
| L-05 | 键值卡片（最新交易日/最近3日） | **方案 C：2×2 指标网格**（标签在上 16px、数值在下 22px 加粗、标题 18px；每格 inline `text-align:center`；table cellspacing=8，格底色 bg_soft）。先误报选 B，随即更正为 C；后追加居中+放大字号。 | 2026-11-26 |

居中实现要点（两端一致）：模板全局 CSS 有 `th,td{text-align:right}`，浏览器预览会左右
分叉、邮件端 `<style>` 被剥离后全贴左。必须把 `text-align:center` 内联进 td 与内部
两层 div，预览与邮件才一致。守卫 `test_card_cells_inline_centered_both_ends_consistent`。

实现位置：`send_report.py:_mobile_card()`；守卫 `test_mail_readable_font_guard.py`
（20px 数值、50% 格宽、cellspacing=8、禁用 align=right/CSS grid）。
用户短暂选 B 后更正为 C，以 C 为准——此类"笔误更正"须以用户最后一条为准。

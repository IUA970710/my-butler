# 昊动 · 设计令牌（Design Tokens）

> 单一真源。所有 UI（APP WebView 报告、邮件、Compose 原生）的颜色 / 字号 / 间距 / 圆角
> 都必须从这里取值，禁止在业务代码里硬编码新色值。
> 来源：用户最初《产品核心思路与工程架构规范》第五章「设计体系」——
> "Tokenized 设计令牌：将字体、颜色、间距、阴影、材质等全部抽象为统一设计 token，
> 全局组件统一加载，修改规范即可全局生效。"
> 建立日期：2026-11-26。状态：v0.1（已固化项目启动以来用户认可的方案）。

## 1. 使用原则

1. **禁止原创交互模式**：布局参考行业成熟产品（Material 3 / iOS HIG / 参考站
   `https://wangwang-etf.com/`），仅在视觉风格上做差异化。
2. **平台先行**：任何 UI 改动前，先确认查看平台（手机移动端 / 桌面 Web / 邮件客户端 /
   APP WebView），按平台规范学习成熟案例后再出预览。
3. **先预览后实现**：预览经用户拍板后才落地，一次实现、一次验收。
4. **认可即入库**：用户认可的新方案必须回填本文件，后续复用。

## 2. 颜色令牌

### 2.1 方案2「深墨青绿」ink（报告 / 邮件默认，用户拍板）

| token | 值 | 用途 |
|---|---|---|
| `color.bg.page` | `#14191D` | 页面背景 |
| `color.bg.card` | `#1D2429` | 卡片背景 |
| `color.bg.soft` | `#242C32` | 次级块 / 表头 / 徽章底 |
| `color.line` | `#2B363C` | 分隔线 / 边框 |
| `color.text.primary` | `#E6EBE9` | 主文字 |
| `color.text.sub` | `#A8B5B4` | 次要文字 / 标签 |
| `color.text.mute` | `#98A5A6` | 辅助说明 / 脚注 |
| `color.up` | `#FF6B6B` | 涨（中国习惯，红涨） |
| `color.down` | `#3ED1A8` | 跌（中国习惯，绿跌） |
| `color.warn` | `#E8A13A` | 警示 / 异动 |
| `color.accent` | `#2FB89A` | 强调 / 链接 / 主按钮 |
| `color.accent.text` | `#08221B` | 强调底上的文字 |

### 2.2 APP 原生主题（跟随系统）

| 主题 | 背景 | 卡片 | 主文字 |
|---|---|---|---|
| 浅色「豆绿柔光」 | `#F7FAF5` | `#F7FAF5` | `#2C3630` |
| 深色「夜读深灰」 | `#1B2024` | `#252B30` | `#E2DDD2` |

- 禁止紫色（用户明确要求）。
- 报告 WebView 首帧即为方案2色，由 `report_theme.finalize()` 落地即换肤，杜绝白闪。

### 2.3 语义色规则

- 金融数据固定 **红涨绿跌**（中国习惯），不受主题主色影响。
- ETF 语义色受 `/*hd:keep*/` 哨兵保护，换肤时不被强调色覆盖。
- 亮色主题色板见 `mailkit.py THEMES`（paper / bean / ink 三套），此处不重复。

## 3. 字号令牌（移动端基准）

| token | 值 | 用途 |
|---|---|---|
| `font.title` | `20px` | 页标题 |
| `font.section` | `18px` | 卡片标题（方案C 键值卡） |
| `font.metric` | `22px` | 指标格大数（方案C） |
| `font.label` | `16px` | 指标格标签 / 正文（移动端 ≥16px） |
| `font.body` | `13px` | 表格正文 / 辅助（仅 PC 邮件窄表） |
| `font.caption` | `12px` | 说明 / 副标题 |
| `font.foot` | `11.5px` | 脚注 |

- 依据：WCAG / Material 正文建议 ≥16px；用户 2026-11-26 反馈手机字体偏小，
  已将邮件卡片标签 15px / 数值 17px 加粗、标题 17px。移动端正文不得低于 15px。

## 4. 间距 / 圆角 / 材质令牌

| token | 值 | 用途 |
|---|---|---|
| `space.card.pad` | `14px 16px` | 卡片内边距 |
| `space.card.gap` | `10px` | 卡片间距 |
| `space.row.pad` | `9px 0` | 键值行内边距 |
| `space.section.gap` | `22px` | 分区标题上边距 |
| `radius.card` | `10px` | 卡片圆角 |
| `radius.badge` | `9px` | 徽章圆角 |
| `radius.page` | `12px` | 页面容器圆角 |

## 5. 组件令牌（已认可的排列规则）

### 5.1 键值卡片（最新交易日 / 最近3日）— 方案 C
- 单列卡片，卡片内 **2×2 指标网格**：标签在上、大数在下（消"中间空"）。
- 每格 50% 宽、底色 `color.bg.soft`，格间距用 table `cellspacing=8`。
- 标签 16px 次要色；数值 22px 加粗；卡片标题 18px 加粗、下边距 10px；格内边距 12px。
- **每格内容 inline `text-align:center`**：模板全局 CSS 的 `td{text-align:right}` 会让浏览器预览
  左右分叉、邮件端 `<style>` 剥离后全贴左，内联居中才能保证两端一致。
- 邮件端用 inline style + table，禁用 CSS grid / align=right（会剥离或被拉宽）。
- 定稿记录见 `layout-decisions.md` L-05。

### 5.2 异动提示卡
- 背景 `color.up` 的 soft（`#3A2426`），警示文字 `color.up`。

### 5.3 建议卡（APP 报告）
- 单列 block + 内部左右两栏：左 70px 图标列，右侧标题/说明/徽章。
- 图标 22px，徽章右对齐，禁止三等分 td 竖排（邮件端用 inline style + table）。

## 6. 平台适配矩阵

| 平台 | 交付载体 | 主题来源 | 排版手段 | 禁止项 |
|---|---|---|---|---|
| APP WebView 报告 | 本地 HTML | 落地即方案2 | inline style + 注入 `<style>` | 首帧白闪、横向滚动 |
| 邮件客户端 | cid 内嵌图 + table HTML | mailkit.retheme(ink) | **全 inline style + table** | `<style>`/媒体查询/CSS grid（会被剥离） |
| Compose 原生页 | Kotlin 主题 | 跟随系统双主题 | Material3 组件 | 硬编码紫色 |

## 7. 变更记录

| 日期 | 变更 | 依据 |
|---|---|---|
| 2026-11-26 | 建立 v0.1，固化方案2色板、移动端字号、键值卡片规则 | 用户认可的配色/字号/排版 |

# 衡序 · 设计令牌（Design Tokens）

> 单一真源。所有 UI（APP WebView 报告、邮件、Compose 原生）的颜色 / 字号 / 间距 / 圆角
> 都必须从这里取值，禁止在业务代码里硬编码新色值。
> 来源：用户最初《产品核心思路与工程架构规范》第五章「设计体系」——
> "Tokenized 设计令牌：将字体、颜色、间距、阴影、材质等全部抽象为统一设计 token，
> 全局组件统一加载，修改规范即可全局生效。"
> 建立日期：2026-11-26。状态：v0.2（联合评审后补齐令牌→代码落点映射与覆盖表）。
>
> **改一处全局生效的正确姿势**：先改本文件的令牌值，再按第 8 节映射表同步到对应代码落点，
> 重生成产物（`artifact_manifest.py write`）并跑守卫。跨语言无法共享变量，所以「全局生效」
> 靠的是映射表约束、而非单一变量——映射表就是这次评审补的核心缺口。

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
- 浅色卡片实测为 `#FFFFFF`（`MainActivity.kt`），上表 `#F7FAF5` 是 APP **页面背景**色；
  两者刻意区分，与报告 WebView 首帧无关。
- 报告 WebView 首帧即为方案2色，由 `report_theme.finalize()` 落地即换肤，杜绝白闪。

### 2.3 语义色规则

- 金融数据固定 **红涨绿跌**（中国习惯），不受主题主色影响。
- ETF 语义色受 `/*hd:keep*/` 哨兵保护，换肤时不被强调色覆盖。
- 邮件换肤色板见 `mailkit.py` 的 `THEMES`，实际为 **warm / sage / night / ink 四套**（旧文档写"paper/bean/ink 三套"已过时）；
  `DEFAULT_THEME='ink'`（方案2深墨青绿）。老色→语义色的迁移映射在 `mailkit.py ROLE_MAP`，
  换肤时靠它把历史模板色归位到当前主题，勿在业务代码里另建映射。

## 3. 字号令牌（移动端基准）

| token | 值 | 用途 |
|---|---|---|
| `font.title` | `20px` | 页标题 |
| `font.section` | `16px` | 分区标题 / 日期行 |
| `font.metric` | `20px` | 3×3 矩阵数值（**字重 500**，不用 700） |
| `font.label` | `14px` | 矩阵格标签 / 正文 |
| `font.body` | `13px` | APP 报告辅助文字 |
| `font.caption` | `12px` | 历史分位 / 说明（邮件端下限） |
| `font.foot` | `11.5px` | 脚注 |

- 依据：WCAG / Material 正文建议 ≥16px；用户 2026-11-26 反馈方案 C 的 22px/700
  「字体太锐利」，定稿 L-06 把矩阵数值降为 **20px/500**、标签 14px、分位 12px。
  移动端正文不得低于 12px（邮件端 mailkit H4 硬规则）。

覆盖现状（联合评审补，避免"文档只写 7 档、代码却有十余种"的失真）：

| 实际使用的字号 | 出现位置 | 归属 |
|---|---|---|
| `11px / 11.5px` | 脚注 / 分位说明 | `font.foot` / `font.caption` |
| `12px / 12.5px` | 分位、辅助说明（邮件下限） | `font.caption` |
| `13px` | APP 矩阵标签（`make_html.py`）、表格正文 | `font.body`（APP 矩阵标签为历史值，视觉已验收，暂不强行统一） |
| `14px` | 邮件矩阵标签（`send_report.py`）、分区标题 | `font.label` / `font.section` |
| `15.5px / 16px` | 分区标题 | `font.section` |
| `19px / 20px` | 矩阵数值 | `font.metric` |
| `22px / 23px / 26px` | 旧版大标题 / 页标题（已被 20px 矩阵取代，勿新增） | 规划中，逐步收敛到 `font.title` |

> 注：`space.*` / `radius.*` 令牌目前由各模板 inline style 直接落地，尚无跨语言共享变量；
> 保留为**规划中**令牌，新增组件时优先取用，不强制回改已验收页面。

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

### 5.1 净申赎速览矩阵（**L-06，取代 L-05 方案 C**）
- 一屏看完：每个交易日一行日期（邮件端 `colspan=3`，APP 端独占一行），
  下面一行 3 个等宽指标格（日期 × 3 指数），右下角不留空。
- 每格：标的标签 14px → 数值 20px/500（红涨绿跌）→ 历史分位 12px。
  **三个日期都要标分位**，不能只标最新日。
- 删除用户不关心的 ETF成交额 / 指数成交额；长趋势交给下方柱状图，完整明细在 Excel。
- **每格 inline `text-align:center`**：模板全局 CSS 的 `td{text-align:right}` 会让浏览器预览
  左右分叉、邮件端 `<style>` 剥离后全贴左，内联居中才能保证两端一致。
- 邮件端用 inline style + table（单行最多 3 格，满足 mailkit H1），禁用 CSS grid / align=right。
- APP 端 6 张长序列图（融合 3 + 融资 3）默认 `<details>` 折叠，展开后两帧再建图，
  避免 0×0 空白（与弹窗空白同类根因）。
- 定稿记录见 `layout-decisions.md` L-06；旧方案 C 不再使用。

### 5.2 异动提示卡
- 背景 `color.up` 的 soft（`#3A2426`），警示文字 `color.up`。

### 5.3 建议卡（APP 报告）
- 单列 block + 内部左右两栏：左 70px 图标列，右侧标题/说明/徽章。
- 图标 22px，徽章右对齐，禁止三等分 td 竖排（邮件端用 inline style + table）。

### 5.4 饮食资料库（健康 P1-B · A375，用户按推荐版批准）
- 形态：健康入口只点亮「食物 · 补剂 · 达标线」；二级「饮食资料库」一屏三页签（食物库/补剂库/达标线）。卡片沿用既有半透明描边，新增/保存与选中态用健康青绿，红色只做删除/错误，不用紫色。
- 单一代码落点：`ui/HealthNutritionTokens.kt` 的 `HealthNutritionPalette`（深/浅两套）；颜色不散落在表单里。
- 数值令牌：深色 accent `#2FB89A`、onAccent `#06221B`、accentSoft `#2FB89A` 16% 透明、accentText `#9BE5D6`；浅色 accent `#0B7F6D`、onAccent `#FFFFFF`、accentSoft `#E2F3EE`、accentText `#0B6D5E`。
- 宏量识别只做小色点：深色碳水 `#E5A93B` / 蛋白质 `#2FB89A` / 脂肪 `#AFB7BD` / 热量 `#E07A6A`；浅色分别 `#985E00` / `#0B7F6D` / `#596970` / `#B1493B`。不能只靠颜色传递信息，旁边始终有文字标签和单位。
- 危险动作：深色底 `#2F1B21` / 字 `#CE6B79` / 边 `#6F3641`；浅色底 `#FCE9EA` / 字 `#A43D3D` / 边 `#E0A9AB`，复用 `HomeCardTokens.Del*` 深色值。
- 版式：页边距 16dp、卡片圆角 12–14dp、主按钮圆角 12dp / 最小高 50dp（48dp 以上热区）、弹层顶部圆角 20dp；输入用数字键盘，弹层纵向可滚 + IME 底部避让。
- 审稿留档：`docs/design/P1健康底座_UI预览.html`、`screenshots/P1健康底座_审核总览.png`、`P1健康底座_审稿稿.md`。真实代码落点 `ui/HealthNutritionScreen.kt`，规则 `health/HealthDraftRules.kt`。

组件清单（已落地，供复用时对照）：

| 组件 | 落地位置 | 关键规则 |
|---|---|---|
| 净申赎速览矩阵 | `send_report.py:_compact_matrix()` / `make_html.py:prerender_summary()` | 见 5.1 |
| 异动提示卡 | `send_report.py` `alertbox` | 见 5.2 |
| 建议卡 | `make_html.py` 建议区 / 邮件 `_suggest_card` | 见 5.3 |
| 按钮 / 主操作 | `send_report.py` 报告链接按钮 | `color.accent` 底 + `color.accent.text` 字 |
| 徽章 / chip | `make_html.py` `_chip_cls` | 高低分位用语义色，右对齐 |
| 键值行（旧，勿新增） | `mailkit.py` 键值 13px | L-00/L-03 已废弃，新页面改用矩阵 |

## 6. 平台适配矩阵

| 平台 | 交付载体 | 主题来源 | 排版手段 | 禁止项 |
|---|---|---|---|---|
| APP WebView 报告 | 本地 HTML | 落地即方案2 | inline style + 注入 `<style>` | 首帧白闪、横向滚动 |
| 邮件客户端 | cid 内嵌图 + table HTML | mailkit.retheme(ink) | **全 inline style + table** | `<style>`/媒体查询/CSS grid（会被剥离） |
| Compose 原生页 | Kotlin 主题 | 跟随系统双主题 | Material3 组件 | 硬编码紫色 |

Compose 主题角色映射（`MainActivity.kt` 的 `ColorScheme` → 本库 token）：

| ColorScheme 角色 | 对应 token | 浅色值 | 深色值 |
|---|---|---|---|
| `background` | `color.bg.page` | `#F7FAF5` | `#1B2024` |
| `surface` | `color.bg.card` | `#FFFFFF` | `#252B30` |
| `onBackground` / `onSurface` | `color.text.primary` | `#2C3630` | `#E2DDD2` |
| `primary` | `color.accent` | 主题强调色（非紫） | `#2FB89A` |

> 注：`test_app_theme_guard.py::test_app_and_report_palette_aligned` 故意断言 Kotlin 与 JS
> 两侧都保留色值字面量做交叉校验，**不要为了"抽取常量"删掉任一侧的字面量**（会破坏守卫）。

## 8. 令牌 → 代码落点映射（联合评审补齐，改值必查）

| token | 代码落点（改一处要同步全部） |
|---|---|
| `color.bg.page/card/soft/line`、`text.*`、`up/down/accent` | ① `report_theme.py:finalize()` 注入 CSS；② `make_html.py` 的 `:root` CSS 变量；③ `mailkit.py THEMES/ROLE_MAP`；④ `MainActivity.kt ColorScheme`；⑤ `ReportTheme.kt` 字符串常量 |
| `color.up/down`（红涨绿跌） | `make_html.py`（`/*hd:keep*/` 哨兵保护）、`send_report.py`（`pos`/`neg` class）、`mailkit.py ROLE_MAP` |
| `font.metric/label/caption`（矩阵） | `make_html.py:prerender_summary()` + 矩阵 CSS；`send_report.py:_compact_matrix()` |
| `font.section/foot` | `send_report.py` 分区标题；页脚说明 |
| `radius.card/badge/page` | 各报告模板 inline `border-radius`（无共享变量） |

CSS 变量对照（`make_html.py :root` ↔ `ReportTheme.kt`，JS 注入脚本必须用字面量）：

| CSS 变量 | 含义 | 对应 token |
|---|---|---|
| `--bg` / `--card` | 页面 / 卡片底 | `color.bg.page` / `color.bg.card` |
| `--ink` / `--sub` / `--line` | 主文字 / 次文字 / 分隔线 | `color.text.primary` / `color.text.sub` / `color.line` |
| `--red` / `--green` | 涨 / 跌 | `color.up` / `color.down` |
| `--blue` / `--amber` | 多序列区分色 / 警示 | 哨兵色 / `color.warn` |

## 9. 变更记录

| 日期 | 变更 | 依据 |
|---|---|---|
| 2026-11-26 | 建立 v0.1，固化方案2色板、移动端字号、键值卡片规则 | 用户认可的配色/字号/排版 |
| 2026-11-26 | v0.2：补令牌→代码映射表、字号覆盖表、CSS 变量对照、组件清单、Compose 角色映射；修正主题套数（4 套）与浅色卡片值；标注 L-00/L-03/L-05 废弃 | 联合评审（代码质量 + 设计系统两路） |

## 6. 动效令牌（UI 重构第一批 · 2027-01-02 · 待真机验收）

> 吸收日盈 Gain v1.7.1 Motion.kt 体系。用户拍板：A238 卡片布局 / A125 文字返回钮 /
> A205-A208 纯色边线 / A235 范围红线四项约束解除；**铁律保留**——冷银精密主题、
> 半透明卡片透虚影、ThemeDecor 虚影本身三者不动。

| token | 值 | 用途 |
|---|---|---|
| `motion.easing.emphasized` | CubicBezier(0.2,0,0,1) | 一切屏幕移动（快启动软着陆） |
| `motion.easing.decelerate` | CubicBezier(0.05,0.7,0.1,1) | 入场 |
| `motion.easing.accelerate` | CubicBezier(0.3,0,0.8,0.15) | 离场 |
| `motion.duration.short/medium/long` | 150/240/340ms | 三档时长 |
| `motion.spring.soft` | NoBouncy + StiffnessMediumLow | 状态切换/settle |
| `motion.spring.bouncy` | 0.78 + StiffnessMedium | 仅手势释放 |
| `motion.spring.snappy` | 0.92 + StiffnessMedium | 小控件/按压释放 |

代码落点：`ui/Motion.kt`（单一源）；原语 `pressScale/appear/rememberAnimatedCount/SwapText`；
粉尘消散 `ui/Dust.kt`；撤销条 `ui/UndoBar.kt`（等价替换删除确认弹窗，controller 链路零改动）。
玻璃 rim：`HomeCardTokens.GlassRimDark/Light`（定向渐变描边，左上最亮/右下捕光），
半透明填充与虚影体系未动。守卫：`backend/tests/test_motion_refactor_batch1_guard.py`。
# A378 天气执行概览位置回归与 ETF 时效根因（v278/0.5.57）

## 一、天气页「执行概览」跑到标题上方
### 现象
2027-01-01 10:36 截图：执行概览在「更新时间：2027-01-01 08:36」与绿色「骑行·居家天气日报」标题之间；原定位置是三张建议卡下方。

### 根因（不是报告模板或 v277 健康代码改动）
1. `HabitInject.kt` 的锚点是三张卡的共同 `<table>`，`refreshSummary()` 把 `wrap` 插在其后；模板结构在 12-31 20:01 与 01-01 08:36 完全一致（123 行，只有数据/穿衣卡变化），HTML 锚点仍在三卡之后。
2. 竞态在 `WebViewPool.configureDark()`：A361 给实况条加了 `pageReady` 栅栏，但 `configureDark` 只检查 `loadedUri.containsKey(key)`，在 `onPageFinished` 之前就可能对新报告执行 `ReportTheme.inject` + `HabitInject.inject`。`ScreensResults.kt:104 LaunchedEffect(dark)` 与页面加载并发时触发。
3. 在残缺 DOM 上 `findCardsContainer()` 返回 null，旧 fallback `document.body.appendChild(wrap)` 把概览直接挂到 body；随后浏览器解析出 `<table data-hd-report="weather">` 排在它后面，视觉上概览就跑到标题前。
4. 后续 `onPageFinished` 正常注入时，`refreshSummary()` 只按 id 刷新 `innerHTML`、不重新锚定，错误位置被保留（幂等性只管内容、不管位置）。

### 修复
- `WebViewPool.configureDark` 同时要求 `pageReady.contains(key)`，未就绪不抢跑，加载完成由 `onPageFinished` 按当前 dark 注入。
- `HabitInject.refreshSummary` 新增 `anchorSummaryWrap`：每次刷新都把 wrap 锚定到三卡共同表格之后；删掉向 body 盲追加的 fallback。
- 新增 `test_summary_position_cannot_regress_on_premature_dark_injection` 守卫；全量 APP 516 项通过。

## 二、ETF 看板时效不对（数据截至 2026-12-30，今天 2027-01-01）
### 根因（外部行情源故障 + 保护性门禁按设计拒绝残缺重建，非本轮代码回归）
- 云端 `etf.html` 最后一次成功推送是 **2026-12-30 14:50 CST**（commit d0c17f63）；12-31 与 01-01 的 08:25 CST 重建槽（GitHub Actions `Refresh Report`，00:25 UTC）均失败：
  - 2026-12-31 00:25 UTC（run 52870185923）：`F14 份额覆盖不足（行情 2026-12-30 / 沪 2026-12-30 / 深 2026-12-01）` → 拒绝重建，保留上一份完整报告，exit 2。
  - 2027-01-01 00:25 UTC（run 53061918242）：搜狐指数 503（腾讯兜底补到 2026-12-31）、沪市份额补到 2026-12-31，但深交所份额 `szse 2026..._20261231` 连接重置/返回空，缓存仍停在 **2026-12-01** → 补抓一轮仍空 → `F14 份额仍未覆盖行情最新日（行情 2026-12-31 / 沪 2026-12-31 / 深 2026-12-01）——拒绝重建，保留云端上一份完整报告` → exit 2。
- 这不是定时任务没触发，也不是新版本业务改动：F14 覆盖门禁主动拒绝用残缺份额产出报告，避免把不完整数据写进看板；云端 08:30 `etf_daily` 只做状态核验并如实播报真实数据日期。
- 「连续多天无异常」到 12-30 为止，12-31 起深交所份额接口在境外 runner 上持续返回重置/空，是数据源侧的新故障。

### 未做的事与边界
- 未放宽 F14 份额覆盖门禁、未用旧份额伪造最新报告；本轮不改动 ETF 抓取/门禁逻辑。
- 真机天气概览位置修复需 v278 安装后核对；ETF 需深交所份额源恢复后由下一次重建槽重建，或单独重放 08:25 槽验证。

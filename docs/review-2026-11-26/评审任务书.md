# 昊动 APP · 回归问题独立评审包（2026-11-26）

> 用途：请**另一位独立 AI 助手 / 资深移动端工程师**对本项目的「老问题反复复发」做**只读评审**。
> **你是评审者：不要修改任何代码、不要生成补丁、不要写回文件。只输出评审意见。**
> 项目根目录：`C:/Users/MyUser/WorkBuddy/2026-11-25-17-37-14/personal-butler`

---

## 0. 为什么请你评审（背景，请严肃对待）

用户第一次用 AI 工具开发 APP。历经约 25 次提交、多次 APK 交付后，用户爆发了严重的信任危机。原话：

> "卡顿迟滞加载慢这些在很多版之前就出现过，我也提出来了，为什么更新了这么多版后这个问题又发生了？你输出的APK应该是越来越好的，之前出现过的问题要全部规避这是硬性要求，不要只针对新问题修改就把一个垃圾丢给我测试。这样效率太低了。"

同一天用户还因两件事强烈不满：
1. **点开 APP 直接闪退**（P0），导致所有测试无法进行。
2. **邮件排版"右侧空白"问题昨天提过、今天原样复发**；原话"你这样搞我的心很累"。

这不是单纯的代码 bug 问题，是**交付机制失效**：修了 A 带崩 B、改了源码但产物没上云、拿了中间产物自证却没在用户真实载体验证。请你从机制层面给出根因判断和防复发方案，而不是逐条打补丁。

---

## 1. 项目定位与硬约束

- 把用户电脑上的 6 个定时任务迁到手机：`GitHub Actions` 云端定时执行 → 写私有仓库 JSON/HTML → Android APP 轮询通知 + WebView 展示报告。**0 费用**（无服务器、无付费推送）。
- 技术栈：Kotlin + Jetpack Compose + Material3 + WebView + WorkManager + AlarmManager + 前台服务；Python 后端生成报告；Gradle Kotlin DSL；**本机无 Android SDK/模拟器，APK 由 GitHub Actions 云端构建**。
- 数据通道：私有仓库 `IUA970710/my-butler`，APP 内置 token 直读 GitHub Contents API，读 `notices.json` 与 `backend/data/reports/{weather,etf,flight}.html` + `weather_plan.json`。
- 用户硬约束：0 费用、可安装 APK、首次免填 token、不要紫色、浅色豆绿柔光/深色夜读深灰跟随系统、无指令输入框、任务可增删改、**只改配色排版不删任何内容**。

---

## 2. 用户今天（2026-11-26）反馈的四个当前问题 + 我查到的根因证据

### 问题 A：ETF 看板不居中、可左右小幅移动
- 证据：Playwright 390×844 加载 `backend/data/reports/etf.html`，`document.documentElement.scrollWidth=397`，`innerWidth=390`（多 7px）。溢出元素为 3 个 `.card.zoomable`，`right=397`。
- 相关 CSS（make_html.py 第 106-107 行）：`.grid3{grid-template-columns:repeat(3,minmax(0,1fr))}` + `@media(max-width:1100px){.grid3{grid-template-columns:1fr}}`。
- 相关注入 CSS（report_theme.py `_LAYOUT_CSS`）：`canvas{max-width:100%!important}`、`table{max-width:100%!important}`，但**没有对 `.card`/`.grid3` 本身做宽度约束**。
- 注意：`.summary` 也是三列（实测 `gridTemplateColumns=110px 110px 110px`），而 `_LAYOUT_CSS` 里的单列规则只针对 `td[width="33.33%"]`（天气建议卡），对 ETF 的 `.summary/.grid3` 无效。

### 问题 B：点开 ETF 先看到纯文字版，过 0.x 秒才变成带卡片图表的完整版
- 用户截图：首帧只有 "ETF 合计看板数据报告 / 1 净申赎净额与历史分位 / 2 指数走势 / 3 融资余额" 纯文字；0.x 秒后才出现蓝色汇总卡片和图表。
- 根因：ETF HTML 的汇总卡片与图表容器是**空 div**（`<div class="summary" id="summary"></div>`、`<div class="grid3" id="flowGrid"></div>` 等），内容由页面底部 JS `document.getElementById('summary').innerHTML = KEYS.map(...)` 动态生成（make_html.py 274-324 行）。JS 执行前的首帧必然只有静态标题/说明文字。
- 这不是主题注入问题，是**内容本身靠 JS 渲染造成的内容闪烁（FOUC）**。

### 问题 C：点「数据报告」选项卡有明显迟滞
- 根因：`Screens.kt` 的 `ReportView` 是单 WebView，切标签时 `update` 块检测 `web.url != reportUri` 就重新 `loadUrl`。ETF HTML 482KB 且内嵌整份 Chart.js + Hammer.js + Zoom.js + 数据，每次切入都重新解析、重新执行 JS、重绘 9 张图。
- 历史关联：这正是 commit `72ccf89`「根治报告页卡顿」曾修过的问题——当时把 630KB data URI 改 file://、把三个 WebView 常驻组合。后来 commit `6f883ff` 因"多 WebView 争抢滑动手势"改成单 WebView + 按需 loadUrl，**等于把加载迟滞又引回来了**。

### 问题 D：骑行建议窗口仍显示 13:00–14:30（用户质问"你没改吗？！！！！"）
- 证据：`backend/data/reports/weather.html` 内容是 2026-11-25 的旧报告，含 3 处 `13:00–14:30`。`weather_plan.json` 也是 11-25 的（`start: 13.0`）。
- 但我用当前代码离线重算 11-26（命令：`python weather/build_report.py --offline --date 2026-11-26 --out ...`）得到 **`15:00–16:30 最适合骑行`**，说明算法代码确实改了。
- 根因：**改了算法源码，却没有用新代码重新生成报告产物并推上云**。用户 APP 从云端仓库读到的仍是旧产物。这与问题 B/C 同属"源码与产物脱节"。

---

## 3. 历史回归清单（曾修复 / 曾验收通过，但后来复发或被带回的问题）

| # | 问题 | 首次修复 commit | 当前状态 | 证据 |
|---|------|----------------|----------|------|
| 1 | 报告页卡顿/加载慢（data URI 630KB） | `0145e52` → `72ccf89` | **部分复发**：切 tab 重新 loadUrl 482KB | 见问题 C |
| 2 | 三个 WebView 争抢滑动手势 | `6f883ff`（改单 WebView） | 已修，但代价是重新 loadUrl 迟滞 | Screens.kt:583-628 |
| 3 | 报告白底 | `966a729`（ReportTheme 注入） | 已修 | ReportTheme.kt |
| 4 | 报告首帧白闪 0.x 秒 | `965897a`（report_theme.finalize 落地即深色） | 已修（颜色层面），但**内容闪烁**复发 | 见问题 B |
| 5 | 关键数值"隐形"（深底深字） | `965897a` | 已修 | mailkit ROLE_MAP |
| 6 | ETF 不居中/可横滑 | `965897a`（声称修） | **复发**：scrollWidth 397>390 | 见问题 A |
| 7 | 建议卡右侧空白/文字堆左侧 | `037ec1d`（inline 两栏） | 邮件端已修；APP 端 CSS 仍靠 `<style>` | report_theme.py |
| 8 | 骑行窗口算法不合理 | `965897a`（band_soft + 同分取中段） | **产物没上云**，用户仍看 13:30 | 见问题 D |
| 9 | APP 点开闪退（Android 14 前台服务类型） | `2bb4380` | 已修，但**未做真机启动验证** | test_app_startup_guard.py |
| 10 | 云端任务首页显示 0 且卡住 | `965897a`（启动即加载 + 缓存） | 已修 | MainActivity.kt |
| 11 | 早晨无通知/被 ROM 杀后台 | `965897a`（前台服务+高优先级+白名单引导+Doze 闹钟） | 已实现，未真机验证 | ForegroundPollService.kt |

---

## 4. 现有守卫测试（我加的，但显然不够）

- `backend/tests/test_app_theme_guard.py`：WebView 创建点必须调 ReportTheme.inject；主题色一致。
- `backend/tests/test_app_startup_guard.py`：前台服务类型+权限、startForeground try+类型化、冷启动协程兜底。
- `backend/tests/test_report_final_theme.py`：finalize 首帧深色、幂等、三份报告必须终版、ink 主题默认。
- `backend/tests/test_mail_layout_guard.py`：禁三等分 td、必须图标列+徽章右对齐、建议卡逐行、禁 `<style>`/grid。
- `backend/tests/test_ride_window.py`：连续打分、同分取中段、UV 降级、通风 1 小时、晾晒 10–15 点。
- 当前 `pytest -q`：40/40 通过。**但用户真机上四个问题依然存在**——这正是我最想请你评审的矛盾点：测试全绿，用户却不满意，守卫到底守了个寂寞？

---

## 5. 关键代码快照（已内联在 `code/` 目录）

- `code/Screens.kt`：ReportPanel / ReportView（切标签 loadUrl 逻辑，583-628 行）、卡片滑动。
- `code/CloudData.kt`：报告 file:// 缓存与 URI 版本（124-166 行）。
- `code/ReportTheme.kt`：APP 端 WebView 主题注入。
- `code/MainActivity.kt`：启动编排、冷启动弹窗、数据加载。
- `code/report_theme_backend.py`：后端 finalize + `_LAYOUT_CSS`（排版注入）。
- `code/make_html.py`：ETF HTML 模板与 JS 动态渲染（首屏空 div 根因）。
- `code/weather_build_report.py`：天气报告与窗口算法、plan 落盘。
- `code/test_*_guard.py`：现有守卫。

---

## 6. 请你重点评审的问题（请逐条回答，不要泛泛而谈）

### A. 机制层（最重要）
1. **为什么"测试 40/40 全绿"却"用户真机四个问题全在"？** 现有守卫测试的根本缺陷是什么？该如何设计"以用户真实载体为准"的验收守卫，才能真正拦住这类问题？
2. 如何建立**回归红线**：任何新改动不得让历史问题复发？请给出可落地的机制（测试、CI 门禁、产物校验、真机验收清单等），不要只说"加强测试"。
3. 我犯了两次同类错误："改了源码但产物没上云"（骑行窗口、报告 CSS）。这种**源码-产物脱节**在架构上应如何根治？（例如 CI 强制重新生成并校验产物 hash、产物纳入版本控制并做 diff 门禁等）
4. 用户明确说"更新太频繁我扛不住"，但我每次都因为没一次修全而重复出包。请设计一个**"一次收口"的工作流**：从用户反馈 → 根因归类 → 方案审稿 → 一次性实现 → 一次验收，哪一步最容易漏？

### B. 技术层（四个当前问题）
5. 问题 A（ETF 横滑 7px + 不居中）：最小且治本的修法是什么？是改 `_LAYOUT_CSS` 加 `.summary/.grid3` 单列 + `.card{max-width:100%}`，还是改 `make_html.py` 源码 CSS？两者对邮件端/APP 端分别有什么影响？
6. 问题 B（首帧纯文字 → 0.x 秒后完整）：治本应是**服务端预渲染**（Python 直接生成 summary 卡片和表格 HTML，JS 只画图表），还是别的方案？请评估改造成本与风险，以及如何保证"内容一个字不删"。
7. 问题 C（切 tab 迟滞）：历史上"三 WebView 常驻"因手势争抢被否，"单 WebView 按需 loadUrl"又带回加载迟滞。请给出一个**同时解决手势与加载**的方案（例如 WebView 复用池 + 非活动页 fromView 隐藏且不 consumePointerInput、预加载第一屏、Chart.js 按需初始化、懒加载图表等），并指出你推荐哪一个及理由。
8. 问题 D（骑行窗口）：除了"重新生成产物上云"，如何防止以后再出现"算法改了用户看不到"？是否需要 CI 在每次 push 后校验报告产物与源码 hash 一致？

### C. 挑刺
9. 你认为我当前的整体方案（后端 finalize + APP 单 WebView + 一堆守卫测试）是不是**方向性错误**？如果是，更好的架构是什么？
10. 有没有我完全没看到的坑？（例如 WebView 内存泄漏、file:// 缓存版本号用 lastModified 的边界问题、Compose 重组导致 WebView 重建、Chart.js 在 WebView 里的渲染瓶颈等）

---

## 7. 输出要求

请按以下格式输出，**先给结论，再给证据**：

```
## 总体判断
（当前方案是否方向正确？最致命的 3 个问题是什么？）

## 机制层评审
（逐条回答第 6 节 A 组 1-4 题）

## 技术层评审
（逐条回答第 6 节 B 组 5-8 题，给出你推荐的具体方案）

## 我漏掉的坑
（第 6 节 C 组 9-10 题）

## 一次性收口方案（你推荐的最终路线）
（按"先修什么、后修什么、如何验收、如何防复发"给出可执行的步骤清单）
```

请务必**真实挑刺**，不要客套。用户已经被反复的坏体验伤透了，我需要的是能真正解决问题的方案。

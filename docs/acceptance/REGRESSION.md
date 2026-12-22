# 衡序回归台账 · 历史问题逐条绑定守卫

> 用途：杜绝"修 A 带崩 B"。每条历史问题绑定一个自动守卫 + 产物路径 + 最后验证版本。
> 规则：任何改动后必须全量 pytest 全绿；改了生成器源码必须重算产物并更新 manifest；
>       出包前 build-apk.yml 的 preflight 守卫必须过。

最后更新：2026-11-26（本轮 P0+P1 一次性收口）

## 历史问题 → 守卫映射

| # | 历史问题（用户提过） | 自动守卫 | 产物/载体 | 验证方式 |
|---|---------------------|---------|-----------|---------|
| 1 | APP 点开闪退（Android 14 前台服务缺 type） | `test_app_startup_guard.py` | `AndroidManifest.xml` / `ForegroundPollService.kt` | 真机 P0 + 静态守卫 |
| 2 | 报告 WebView 白底（只换外壳没换内容） | `test_app_theme_guard.py` | `ReportTheme.kt` / `report_theme.py` | Playwright 首帧背景断言 |
| 3 | 报告首帧白闪 0.x 秒 | `test_report_final_theme.py` + `test_render_guard.py::test_first_frame_dark_background` | `backend/data/reports/*.html` | Playwright domcontentloaded 即时取色 |
| 4 | 关键数据"隐形"（`<b>` 未换色） | `test_report_final_theme.py` | `report_theme.py` 语义色保护 | 静态 + 截图 |
| 5 | ETF 不居中 / 横滑 7px | `test_render_guard.py::test_no_horizontal_overflow` | `etf.html` | Playwright scrollWidth <= innerWidth |
| 6 | ETF 首帧纯文字 → JS 0.x 秒后填充 | `test_render_guard.py::test_etf_first_frame_has_core_values` | `make_html.py` 服务端预渲染 | Playwright domcontentloaded 取 innerText |
| 7 | 切 tab 迟滞 / 每切一次泄漏 WebView | `test_webview_pool_guard.py` | `WebViewPool.kt` / `Screens.kt` | 静态守卫 + 真机切 10 次 |
| 8 | 卡片滑动失灵（多 WebView 争抢手势） | `test_webview_pool_guard.py::test_report_host_update_has_no_loadurl` | `Screens.kt` | 单 AndroidView + 非活动不 attach |
| 9 | 邮件建议卡右侧空 / 文字堆左侧 | `test_mail_layout_guard.py` | `build_report.py` 的 `card()` | inline table 两栏 + 截图 |
| 10 | 骑行窗口改了但手机还是 13:30 | `test_render_guard.py::test_weather_headline_matches_plan_window` + `test_artifact_freshness.py` | `weather.html` / `weather_plan.json` / `.manifest.json` | plan 与 headline 一致 + hash 门禁 |
| 11 | 云端任务显示 0 后卡住 | `test_startup_dialog_guard.py::test_load_failure_keeps_cache` | `MainActivity.kt` loadCloudData | 异常兜底保留缓存 |
| 12 | 首启多个弹窗叠加（权限/闹钟/引导/通知） | `test_startup_dialog_guard.py` | `MainActivity.kt` | `startupFlowDone` 串行守卫 |
| 13 | 潜伏 P0：天气 conflict 分支 NameError | `test_weather_conflict_guard.py` | `build_report.py` model_precip_mm | 强制 conflict=True 跑完整 build_html |
| 14 | 邮件预览与发信正文不同源（审核看到假的） | `test_mail_layout_guard.py` + 脚本同源改造 | 三个发送脚本的 preview 路径 | 预览即换肤后正文 |

## 门禁机制（三层，缺一不可）

1. **L1 源码守卫**：扫 Kotlin/Python 源码结构（启动、WebView、主题、邮件排版）。
2. **L2 产物渲染守卫**：Playwright 真实浏览器加载 `backend/data/reports/` 产物，验证横滑/首帧/主题/窗口一致。
3. **L3 新鲜度门禁**：`.manifest.json` 的 sha256 + 生成器指纹，改源码不重算产物即 fail。

## 出包前三绿

- `cd backend && python -m pytest -q` 全绿（当前 64 项）；
- `artifact_manifest.py verify` = VERIFY OK；
- 真机验收清单全绿（你上手部分）。

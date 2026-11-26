# 联合评审纪要与处置（2026-11-26）

> 用户要求："像上次一样搞个联合评审，让另外两个提意见你来修改。"
> 本次并行启动两路**只读**评审：①代码质量；②UI/设计系统。以下为结论与逐条处置。
> 总原则：**行为等价、不碰已真机验收的 APK、不引入产物回归**。

## 一、已修复（本轮落地并验证）

| 项 | 来源 | 处置 | 验证 |
|---|---|---|---|
| 机票命中通知时区 bug | 代码质量-1【必须改】 | `flight/check.py` 的 `created_at` 改用带 +08:00 的 CST；CI runner 为 UTC，原 naive 时间写出的串无偏移，APP `NoticeRepository` 用 `XXX` 解析失败→返回 0→通知被丢弃 | 重算 manifest 指纹；全量 112 passed；manifest/磁盘/APK 三方报告 hash 一致 |
| 主题套数写错 | 设计系统-4 | `tokens.md` 修正为 warm/sage/night/ink 四套，DEFAULT_THEME=ink | 文档核对 |
| 浅色卡片值不一致 | 设计系统-5 | `tokens.md` 注明 `#F7FAF5` 是页面底、卡片实测 `#FFFFFF`，两者刻意区分 | 文档核对 |
| 过时的"默认 C 夜读深灰"注释 | 设计系统-7 | `notify.py`/`send_report.py`/`send_mail.py` 三处注释改为 ink 方案2 | 全量守卫通过 |
| 测试 docstring 字号过时 | 设计系统-8 | `test_mail_readable_font_guard.py` 改为 20/14/12 | 全量守卫通过 |
| 令牌真源分裂 / 覆盖不全 / 映射缺失 | 设计系统-1/2/3 | `tokens.md` v0.2 补第 8 节令牌→代码落点映射、字号覆盖表、CSS 变量对照、Compose 角色映射 | 文档核对 |
| 决策落点缺失 / L-03 未标废弃 | 设计系统-12 | `layout-decisions.md` 补各决策落点+守卫表，L-03 标废弃 | 文档核对 |
| WORKFLOW 第5步缺同步与守卫 | 设计系统-3/15 | `WORKFLOW.md` 第5步补"同步代码落点+跑守卫"，加"仅文档归位"例外条款与代码级反模式 | 文档核对 |

## 二、技术债（本轮不硬改，附触发条件）

> 这些项要么需要**重新出 APK + 真机复验**（用户刚验收满意，不宜立即折腾），
> 要么涉及**本机/CI 双副本路径切换**（中风险，需单独排期），如实记录不掩盖。

| 项 | 来源 | 为什么本轮不改 | 触发条件 / 后续做法 |
|---|---|---|---|
| Kotlin 侧 GitHub 头常量 / repo 路径解析 / Base64 解码各重复 4 处 | 代码质量-3 | 改 Kotlin 必须重新出包；当前 APK 已真机验收，改了要重验 | 下次因其它原因出包时，抽 `GitHubApi.repoParts/decode` + public 常量一并改 |
| 报告标签/跳转映射散落 6 处 | 代码质量-8 | 涉及 `MainActivity.kt`（守卫密集），当前 3 份报告无新增需求 | 真要加第四份报告时，建 `ReportTargets` 统一，保留中文字符串字面量原样 |
| 通知写入逻辑三处复制 | 代码质量-2 | 抽取要改多文件；本机 `.env` 指向仓库外旧副本、CI 指向仓库内，跨层抽取收益不确定 | 双副本统一后，抽 `shared/notices.py`；`butler/storage.py` 保持不动（core 层有测试） |
| CST / ISO 格式化 6 处重复 | 代码质量-4 | `build_report.py` 是生成器，改它要重算产物；本轮已因时区 bug 改过一次生成器，避免叠加 | 下次重算天气产物时统一收口到 `shared/timeutil.py` |
| retheme+gate 门禁片段 3 处重复 | 代码质量-5 | 三处分属不同脚本层且本机/CI 副本不同；守卫针对 `retheme` 本身，不依赖调用点 | 双副本统一后抽 `mailkit.prepare(body, tag)` |
| `send_mail.py` GUARD_DIR 默认指向仓库外旧目录 | 代码质量-9 | 本机 `.env` 未设 WB_GUARD_DIR，确实走旧 mailkit；但 CI 已正确指向仓库内，本机发信侥幸未出问题 | 单独一次提交切换默认值为仓库内 guard，先 `diff` 外部副本确认无本地专属修复 |
| 仓库内 `shared/` 与外部 `_shared/` 双副本漂移 | 代码质量-10 | **中风险**：切换会改变本机实际执行的代码来源 | 排所有改动最后、单独提交；先逐份 `diff`（wb_common 一致，heartbeat/auto_sleep/task_watchdog/mailkit 不一致），合回必要差异再切 `.env`，并跑各脚本 `--dry`/`--selftest` |
| send_mail 注释"默认 C" | 已并入本轮 | — | — |

## 三、明确"不必改"（评审判定风险大于收益，记录以防未来误动）

- `MainActivity.kt` 与 `ReportTheme.kt` 调色板重复：`test_app_theme_guard` 故意断言两侧都保留色值字面量做交叉校验，抽走会让守卫失败。
- `build_report.py:http_json` 与 `wb_common.http_get`：前者绑定天气专属 SSL/重试口径，替换会改变取数时序。
- 跨 Kotlin/Python 的 tmp+replace 原子写同构：统一需引入跨语言共享库，得不偿失。
- `CloudData.reportFileUri` 用 `lastModified()` 做缓存版本：边界极窄，改动可能影响 WebView 复用判定。
- `docs/review-2026-11-26/` 是历史评审快照、非真源，不要拿它做重构基线。

## 四、本轮结论

- 真实 bug 1 个（机票通知时区）已治本修复，未重新出包（产物内容未变、APK 内置报告一致）。
- 设计库从 v0.1 升到 v0.2，补齐了"改一处全局生效"所缺的映射表与覆盖表——这正是用户最初产品经理
  "Tokenized 设计令牌"思路落地的关键缺口。
- 其余需出包/切路径的项全部登记技术债与触发条件，不掩盖、不硬改。

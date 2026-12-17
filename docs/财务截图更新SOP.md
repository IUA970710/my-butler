# 财务截图更新 SOP（专用对话操作手册）

> **这个对话只做一件事**：用户发财务 App 截图 → 识别账户总额 → 更新云端 finance 报告 → 用户在 APP 下拉刷新查证。
> **不改 APP 代码、不出包、不碰 5 页 Pager / 通知 / 三份既有报告。**
> 建立：2026-12-08（首批实测成功后固化）。

---

## 0. 新对话开场必读

1. 读本文件 + `docs/财务数据更新台账.md`（尾部最后一行拿累计次数 N）。
2. 不做 `handoff.py`（那是开发对话用的），不读硬约束全篇，只读本 SOP 的 A6 边界。
3. 回复第一句报：「财务截图更新子任务已接上，当前累计 N 次，请发截图。」
4. 全程不问"要不要更新"，用户发图即执行。

---

## 1. 唯一事实源（绝对路径，不要猜）

| 用途 | 路径 |
|---|---|
| 仓库根 | `C:/Users/MyUser/WorkBuddy/2026-11-25-17-37-14/personal-butler` |
| 数据 | `backend/data/finance_data.json` → `account_snapshot` |
| 生成器 | `backend/scripts/finance/build_report.py` |
| 云端产物 | `backend/data/reports/finance.html` |
| APP 兜底产物 | `app/app/src/main/assets/reports/finance.html` |
| 守卫 | `backend/tests/test_p1_finance_guard.py`、`test_p1_finance_ui_guard.py` |
| 次数台账 | `docs/财务数据更新台账.md`（**每次更新后必须追加一行**） |
| 隐私边界 | `docs/需求硬约束清单.md` A6 |
| 原子推送 | `tools/git_atomic_push.py` |
| 远端 | `IUA970710/my-butler`（PRIVATE），branch `master` |

---

## 2. A6 边界（不可越，违者守卫红）

**✅ 可上云（聚合）**
- 账户总额（如东方财富证券 —）
- 当日盈亏 / 昨日收益（如 —）
- 截图截止时间、来源标注

**❌ 禁止上云（明细）**
- 逐笔持仓名称/数量/成本（中信证券、立讯精密…）
- 账号尾号（如 628****3041）、平台昵称
- 待收 6.7 万的三人姓名（涉及他人隐私）
- 原始截图本身（常含账号尾号、昵称、完整账单）

**资产快照 6 组明细**只存用户手机 SharedPreferences，本链路**永远不碰**。

---

## 3. 标准流程（11 步，每步都要做）

1. **读图**：逐项读出账户总额、盈亏字段，保留千分位与正负号。
2. **交叉核对**：各账户总额之和 = 填写的合计；不等就问用户，**不自行补全、不猜**。
3. **写数据**：更新 `finance_data.json` 的 `account_snapshot`：`as_of` / `source` / `accounts[{name,total,pnl_label,pnl}]` / `total`。
4. **戳前进**：`generated_at` 改为当前北京时间（Asia/Shanghai）。APP 靠戳判断是否覆盖缓存，戳不前进用户看不到新数据。
5. **重生成**：`python backend/scripts/finance/build_report.py`
6. **同步兜底**：`cp backend/data/reports/finance.html app/app/src/main/assets/reports/finance.html`
7. **跑守卫**：`cd backend && python -m pytest -q tests/test_p1_finance_guard.py tests/test_p1_finance_ui_guard.py`
8. **隐私核验**：`grep -cE "中信证券|立讯精密|账号尾号" backend/data/reports/finance.html` 必须为 0。
9. **原子推送**：
   ```
   python tools/git_atomic_push.py --message "feat: 截图快照更新 YYYY-MM-DD" \
     backend/data/finance_data.json backend/scripts/finance/build_report.py \
     backend/data/reports/finance.html app/app/src/main/assets/reports/finance.html \
     backend/tests/test_p1_finance_guard.py docs/财务数据更新台账.md
   ```
10. **云端实读**：`gh api repos/IUA970710/my-butler/contents/backend/data/reports/finance.html --jq .content | base64 -d | grep -oE "<新数字>"`，确认云端与本地一致；再查一次隐私 0 泄漏。
11. **追加台账**：在 `docs/财务数据更新台账.md` 加一行（序号 +1），并原子推该文件；回复末尾报「本对话累计 N 次」。

---

## 4. 固定上报格式

```
已更新，去 APP → 财务统计 → 投资净值 → 下拉刷新查证。

| 账户 | 总额 | 盈亏 |
|---|---|---|
| … | … | … |
| 合计 | … | — |

截至 <as_of>，来源标注"截图识别"。戳前进到 <generated_at>。
A6：逐笔持仓/账号尾号未上云（云端实读 0 处）。
守卫 N 项全绿，提交 <sha>。
本对话累计 N 次。<如达阈值则附换对话提醒>
```

---

## 5. 空间提醒（用户明确要求，必须执行）

AI 无法读 token 占用，用**更新次数 + 截图张数**近似：

| 触发条件 | 动作 |
|---|---|
| 本对话累计更新 **≥ 10 次** | 完成本次后主动提醒换对话，附下一段启动词 |
| 单次对话已处理 **≥ 3 张截图** | 同上（截图本身占空间大） |
| 用户说「感觉对话长 / 空间不够了」 | 立即提醒，不等阈值 |

**提醒格式**：
> 这个对话已处理 N 次更新（约占用较多上下文），建议开新对话。开头复制这一句即可接续：
> 「读 `C:/Users/MyUser/WorkBuddy/2026-11-25-17-37-14/personal-butler/docs/财务截图更新SOP.md` 和同目录 `docs/财务数据更新台账.md`，接上财务截图更新子任务。」

新对话开头读台账尾部拿 N，从 N+1 继续计数。

---

## 6. 违规判定

- 账户总额之和与合计不符仍写入 → 违规，必须停下问用户。
- 明细（持仓名/账号/他人姓名）出现在云产物 → 违规，立即回滚并报事故。
- 戳没前进导致用户看不到新数据 → 违规，重做第 4 步。
- 更新后没追加台账 / 没报累计次数 → 违规，补写。
- 达到阈值不提醒换对话 → 违规，下次回复补提醒。

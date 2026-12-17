# cron-job.org 准点触发 · 一次性配置步骤（A100 + A101）

> **只需配一次，以后永远不用再打开这个网页。**
> 你在 APP 里新增任务、改时段、启停、删除，云端都会自动帮你把这里的定时任务增删好。
> 全文约 10 分钟，照着做即可。

---

## 先回答你的问题：以后新增任务怎么办？

**不用你再开网页。** 我做了自动同步器（`tools/sync_cronjobs.py` + `.github/workflows/sync-cronjobs.yml`）：

- `backend/config/tasks.json`（APP 里那个云端任务列表）是**唯一真源**；
- 你在 APP 里保存任务 → tasks.json 变化 → GitHub 自动运行同步 workflow → cron-job.org 上的定时任务自动跟着增删改；
- 五个现有任务也在里面：首次配置时不用手填，同步器会自动建好 5 条；
- 就算你之前手动建过，同步器会「收编」它们（同槽改成标准配置，不会重复建、不会双弹）。

所以下面第 3 步的 Secret 配好后，**第 4 步点一下手动运行，5 条任务全自动建好**，你一条都不用自己填。

---

## 第 1 步：生成 GitHub PAT（细粒度 token）

> 用途：让 cron-job.org 能触发你仓库里的 `scheduled.yml`。
> 推荐用细粒度 token，权限锁死在 `my-butler` 一个仓库的 Actions 读写，泄露影响可控。

### 最省事：直达链接（自动填好名字/账号/有效期）

打开下面这个链接（已替你预填，登录 GitHub 后可直接用）：

```
https://github.com/settings/personal-access-tokens/new?name=butler-cron&target_name=IUA970710&expires_in=90&actions=write
```

然后只做两件事：
1. **Repository access** 选 **Only select repositories** → 下拉勾选 `IUA970710/my-butler`；
2. 拉到最下面点 **Generate token**。

### 手写版：一步步点

1. 打开 <https://github.com/settings/personal-access-tokens/fine-grained-tokens>
   - 找不到入口时走通用路径：右上角头像 → **Settings** → 左侧最下方 **Developer settings** → **Personal access tokens** → **Fine-grained tokens**。
2. 点 **Generate new token**。
3. 若提示「请先验证邮箱」，去邮箱点验证链接再回来（GitHub 官方要求，不验证不给建）。
4. 填写：
   - **Token name**：`butler-cron`
   - **Expiration**：`90 days`（想更省心可拉到右上角选 `Custom` 填 365 天）
   - **Description**（可选）：`cron-job.org 准点触发 my-butler`
5. **Resource owner**：选 `IUA970710`（你自己的账号）。
6. **Repository access**：选 **Only select repositories** → 下拉只勾 `my-butler` **这一个仓库**。
7. **Permissions** → 找到 **Repository permissions** 区块里的 **Actions** → 下拉选 **Read and write**。
   - 注意：选了具体仓库后才会出现这个区块；
   - **其它权限一律不要动**（尤其不要给 Workflows、Contents 写权限）。
8. 点 **Generate token** → 立刻复制那串 `github_pat_...`。

> ⚠️ 这串 token **只显示一次**，关掉页面就再也看不到了。没复制就重新生成一条，不要猜。
> 老式 `ghp_...` 也能用，但权限太大，不推荐。

---

## 第 2 步：生成 cron-job.org API key

> 用途：让同步器能自动在 cron-job.org 上建/改/删定时任务。免费账号就有，每天 100 次调用，我们一天只用几次。

1. 打开 <https://console.cron-job.org/> 登录。
   - 没有账号就点注册（Sign up），免费版即可，不需要信用卡。
2. 进控制台后，点右上角 **Settings**（设置）。
3. 在设置页里找 **API** / **API keys** 区块（官方描述：API keys can be retrieved/generated in the Console at "Settings"）。
4. 点 **Create new API key**（或 Generate API key），名字填 `butler-sync`。
5. 复制生成的 key（形如 `zaX78aqK...`）。

> 可选的安全项 **IP 限制先不要开**：GitHub Actions 的出口 IP 不固定，开了会返回 HTTP 403。我们靠 Secret 保存即可。
> API key 和 PAT 一样是密码，不要发到聊天/截图里。

---

## 第 3 步：把两个密钥填进 GitHub Secrets

1. 打开 <https://github.com/IUA970710/my-butler/settings/secrets/actions>
2. 点 **New repository secret**，建两条（名字必须一字不差，全大写+下划线）：

   | Name | Secret |
   |---|---|
   | `DISPATCH_PAT` | 第 1 步的 `github_pat_...` |
   | `CRONJOB_API_KEY` | 第 2 步的 `zaX78aqK...` |

3. 点 **Add secret** 保存。保存后 Secret 内容不可见，只能改，这是正常的。

---

## 第 4 步：手动跑一次同步（建好 5 条任务）

1. 打开 <https://github.com/IUA970710/my-butler/actions/workflows/sync-cronjobs.yml>
2. 右上角点 **Run workflow** → 分支选 `master` → 再点 **Run workflow**。
3. 等几十秒，点进这次运行，展开 `Sync jobs from tasks.json` 步骤，日志应显示：

   ```
   [cron-sync] mode=apply desired=5 create=5 update=0 delete=0
     + 新建 butler-0100 @ 01:00 CST
     + 新建 butler-0830 @ 08:30 CST
     + 新建 butler-0835 @ 08:35 CST
     + 新建 butler-1400 @ 14:00 CST
     + 新建 butler-2330 @ 23:30 CST
   ```

4. 回到 cron-job.org 控制台，能看到 5 条 `butler-xxxx` 任务，时区 `Asia/Shanghai`，这就是你要的全部。

---

## 第 5 步：验证准点触发生效

到下一个任务时刻（比如 08:30）后：

- APP 应在设定时间附近收到通知（±20 分钟内）；
- GitHub Actions 里 `Butler Scheduled Tasks` 那次运行的触发来源应是 `workflow_dispatch`。

如果某次没收到，先看硬约束 A77 的兜底链路（原生 schedule + watchdog 会补跑），不要急着重配。

---

## 以后要改任务时

**直接在 APP 里操作就行**：

- 新增任务、改时段、停启用、删除 —— 保存后 tasks.json 自动上云，同步 workflow 自动跑；
- 你不用再打开 cron-job.org，也不用再点任何网页按钮；
- 同步是按「时间槽」去重的：新增的任务如果落在已有时刻，不会重复建定时任务，也就不会双弹。

## 安全与维护

- PAT 90 天过期后，**只要更新 Secret `DISPATCH_PAT` 即可**：同步器每次运行都会 PATCH 任务 headers，自动把新 token 写进去，不用去网页改；
- 同步器输出里 PAT 全部脱敏（`Bearer ***`），不会泄漏到日志；
- 同步器只动 `butler-` 开头或指向本仓库 dispatch URL 的任务，你在同账号放的其它定时任务一律不碰。

## 故障排查

| 现象 | 处理 |
|---|---|
| 找不到 Fine-grained tokens 菜单 | 直接用第 1 步的预填链接 |
| 生成 PAT 时没有 Actions 权限项 | 先选「Only select repositories」并勾上 `my-butler`，权限区块才会出现 |
| Run workflow 报 `缺 DISPATCH_PAT` | Secret 没建好或名字拼错（大小写/下划线） |
| 报 `HTTP 401`（cron-job.org） | API key 错，重做第 2 步 |
| 报 `HTTP 403`（cron-job.org） | 给 API key 开了 IP 限制，关掉或放行 GitHub Actions |
| 日志 `create=5` 但控制台看不到 | cron-job.org 控制台刷新或缓存延迟 |
| APP 改了任务但定时任务没变 | 查 `sync-cronjobs.yml` 最近一次运行：APP 保存是否真的 push 了 tasks.json（APP 用你的 token 走 Contents API 写入，正常会 push） |

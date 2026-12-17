# Personal Butler 部署指南

## 架构概览

```
GitHub Actions (定时触发)
    -> backend (调度器 + 执行器)
        -> 现有 Python 脚本 (抓数/计算/发邮件)
        -> data/ (结果 JSON + 通知 JSON，提交回私有仓库)
            -> Android APP (WorkManager 轮询 -> 本地通知 + WebView 展示)
```

全程 0 费用：GitHub Actions 免费额度（每月 2000 分钟，本项目每天约 6 次触发、每次 <2 分钟）、GitHub 私有仓库免费、APP 本地通知无第三方推送费用。

## 一、本地验证（现在就能做）

```bash
cd personal-butler/backend
pip install -r requirements.txt
cp .env.example .env          # 按需修改路径
python -m pytest tests/ -q    # 跑测试
python -m butler.cli list     # 查看任务列表和下次执行时间
python -m butler.cli run --task weather_daily --dry   # 冒烟测试，不真跑脚本
```

## 二、云端部署（需要你协助的部分）

### 1. 创建 GitHub 私有仓库
- 新建 **private** 仓库，例如 `my-butler`
- 把 `personal-butler/` 整个目录推上去

### 2. 迁移现有脚本到仓库
`backend/scripts/` 下需要放置你现有的三个脚本目录：

```
backend/scripts/
├── shared/       <- C:/Users/MyUser/WorkBuddy/_shared/ 的内容
├── rebuild/      <- 2026-11-24-17-42-03/rebuild/ 的内容
└── weather/      <- automation-2026-11-24-18-32-38/ 的内容
```

**注意**：
- 这些脚本原本依赖 Windows 绝对路径和本地数据缓存。上云前需要确认脚本里的路径改成相对路径或 `${ENV}`。
- `mail_config.json` 里的 QQ 邮箱授权码属于敏感信息，**不要提交到公开仓库**。私有仓库可以，但更稳妥是用 GitHub Secrets 注入。

### 3. 配置 Secrets（私有仓库设置 -> Secrets and variables -> Actions）
| Secret | 值 | 说明 |
|---|---|---|
| `GITHUB_TOKEN` | 系统自动生成 | workflow 提交结果用，通常无需手动配置 |

### 4. 启用 workflow
推送后 GitHub Actions 自动启用。可以在 Actions 页面手动 `Run workflow` 测试。

### 5. 验证调度
- 手动触发 `workflow_dispatch`，指定 `task_id=weather_daily`
- 检查 Actions 日志和 `backend/data/runs/weather_daily.jsonl`
- 确认 `backend/data/notifications/notices.json` 生成了通知

## 三、APP 接入（后续）

APP 轮询的 API 地址：
- 本地调试：`http://<你的电脑IP>:8000/api/updates?since=<上次时间>`
- 云端：可部署 FastAPI 到免费平台（如 Render 免费层），或直接读 GitHub 私有仓库的 `notices.json`（需 token）

## 四、新增任务（扩展窗口）

编辑 `backend/config/tasks.json`，在 `tasks` 数组加一项：

```json
{
  "id": "new_task",
  "name": "新任务",
  "enabled": true,
  "cron": "0 9 * * *",
  "kind": "script",
  "command": ["${PYTHON}", "${REBUILD_DIR}/new_script.py"],
  "expect": ["DONE"],
  "notify_title": "新任务完成"
}
```

调度器自动接管，无需改任何 Python 代码。cron 用**北京时间**，GitHub Actions 的 UTC 触发点需相应换算（CST = UTC+8）。

## 五、已知限制与后续处理

1. **数据源可达性**：同程/携程/交易所接口在 GitHub Actions 境外节点可能受限。首次部署需实测，若失败改用 Oracle Cloud 永久免费 ARM 服务器。
2. **航班任务有效期**：2027-01-23 到期后，把 `tasks.json` 里三个 flight 任务的 `enabled` 改为 `false`。
3. **通知延迟**：APP 轮询间隔 15 分钟，通知最多延迟 15 分钟到达。
4. **APP 构建**：当前环境无 Java/Gradle，Android 项目需在 Android Studio 中构建。

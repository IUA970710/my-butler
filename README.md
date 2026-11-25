# Personal Butler

把电脑上的定时任务迁到手机提醒的 0 费用个人管家系统。

## 目录

```
personal-butler/
├── backend/             云端调度后端（Python）
│   ├── config/tasks.json    任务注册表（新增任务只改这里）
│   ├── src/butler/          调度器/执行器/存储/API
│   ├── tests/               单元测试（10 项，全部通过）
│   ├── .github/workflows/   GitHub Actions 定时调度 + 回归测试
│   └── .env.example         环境变量模板
├── app/                 Android APP 骨架（Kotlin + Compose）
└── docs/DEPLOYMENT.md   部署指南
```

## 核心原则

- **注册表驱动**：新增任务只加 JSON 配置，不改代码
- **Smart Scheduler, Dumb Executor**：所有判断（cron/漏跑/重试）在调度层，执行器只跑命令
- **决策 ID 全链路**：每次执行生成唯一 ID，日志可追踪
- **薄客户端**：APP 只做轮询通知 + 结果展示，业务全在云端

## 快速验证

```bash
cd backend
pip install -r requirements.txt
python -m pytest tests/ -q      # 10 passed
python -m butler.cli list       # 查看任务
python -m butler.cli run --task weather_daily --dry   # 冒烟
```

## 当前状态

- ✅ 后端核心引擎（调度/执行/存储/通知/API）
- ✅ 单元测试 + 冒烟验证
- ✅ GitHub Actions 配置（仓库 https://github.com/IUA970710/my-butler，私有）
- ✅ 云端回归测试验证通过（2 次 run 均 success）
- ✅ Android APP 骨架（需在 Android Studio 构建）
- ⏳ 脚本迁移到 backend/scripts/（需把现有脚本搬入并改绝对路径）
- ⏳ 数据源连通性验证（机票/ETF/天气脚本上云实测）
- ⏳ 运动/饮食/身体数据模块（后续升级，已预留扩展点）

详见 `docs/DEPLOYMENT.md`。

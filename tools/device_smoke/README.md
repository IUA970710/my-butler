# 衡序 APP · L1 真机冒烟巡检（一条命令）

> 目标：把「点开不闪退、首帧、遍历入口、无崩溃」这几项**机械劳动自动化**。
> 你只需要插线 + 跑一条命令 + 看一份 HTML 报告。不装 Java、不装 Android SDK、不装 Python 第三方包。

---

## 你只需做三件事

### 1. 装 adb（一次，约 10MB）
下载 Google 官方 **platform-tools**，解压到任意目录（例如 `D:\platform-tools\`），里面会有 `adb.exe`。
- 官方地址：搜索 "Android SDK Platform-Tools" → developer.android.com 的 "下载" 链接（免费）。

### 2. 手机准备（一次）
- 开发者选项 → 打开 **USB 调试**。
- 数据线插电脑，手机弹窗点 **允许**。
- 部分国产 ROM 还需在开发选项里允许「通过 USB 安装应用」。

### 3. 跑一条命令
在本目录打开终端，执行：

```bat
python run_smoke.py --adb "D:\platform-tools\adb.exe"
```

跑完看 `out\smoke_report.html`（会自动打开或用浏览器打开）。多设备时加 `--serial 设备号`。

---

## 它自动做了什么

| 步骤 | 动作 | 判定 |
|---|---|---|
| 设备连接 | `adb devices` | passed / not_run（没插线会写清楚） |
| 安装 APK | `adb install -r` | passed / failed |
| 冷启动 | `monkey` 拉起首页 | passed / failed |
| 进程存活 | `pidof com.example.butler` | passed / failed（**这是闪退检测**） |
| 首帧截图 | `screencap` | passed / failed + 截图 |
| 入口遍历 | `uiautomator dump` 取可点控件，逐个点 + 截图 + BACK 回退 | 每项 passed / failed（最多 12 个） |
| 崩溃巡检 | `logcat -d` 扫 FATAL EXCEPTION / ANR / 进程死亡 | passed / failed + 日志原文 |

**零期望巡检**：不写死控件 ID、不预设"这里应该出现什么"，只盯有没有崩溃/ANR。以后你改 UI，脚本不用改。
**安全**：自动跳过含「删除/清空/发送/确认/支付」的危险入口，不会误清数据或发信。

## 报告怎么看

- `passed` 绿、`failed` 红、`not_run` 灰。
- **`not_run` 不是通过**，是"没跑到"，报告里写明原因（如未插线）。
- 失败项会附截图文件名和日志原文，按图索骥即可。

## 它**不能**替你做的（仍需你真机看）

- 手感：滑动跟不跟手、切 tab 是否丝滑。
- 国产 ROM 保活：白名单弹窗、自启动权限、放一晚上的通知到达。
- 视觉：锁屏通知样式、深色跟随、字体可读性。
- 邮件在 QQ/微信客户端的真实排版。

这部分仍按 `docs/本次APK手机端测试清单_2026-11-26.md` 的人工清单看，但你现在只需看约 5 项，其余机械项机器跑完。

---

## 自检（没插线也能验证脚本逻辑）

```bat
python run_smoke.py --self-test
```

会用合成样本验证：UI 解析、危险入口过滤、logcat 分类、报告诚实标记。全绿说明脚本本身没坏。

## 常见问题

- **找不到 adb**：用 `--adb "完整路径\adb.exe"`，或把 platform-tools 目录加入 PATH。
- **`unauthorized` / `offline`**：手机弹窗没点允许，或数据线只能充电不能传数据，换线重插。
- **`uiautomator dump` 失败**：脚本会标 not_run 并跳过入口遍历，不影响安装/启动/崩溃巡检。
- **多设备**：`adb devices` 看序列号，`--serial xxx` 指定。

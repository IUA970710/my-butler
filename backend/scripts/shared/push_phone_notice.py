#!/usr/bin/env python3
"""把本地 WorkBuddy 定时任务的结果推送到「衡序」APP 的通知通道。

用法示例：
    python "C:/Users/MyUser/WorkBuddy/_shared/push_phone_notice.py" \
        --task weather_daily --title "天气日报已生成" \
        --body "今日 18-26℃，适合骑行；邮件已发送" --level info

原理：向私有仓库 IUA970710/my-butler 的 backend/data/notifications/notices.json
追加一条通知；APP 每 15 分钟轮询一次，拉到后弹系统通知。成功输出 PUSH_OK。
token 从环境变量 GH_TOKEN / GITHUB_TOKEN 或 gh CLI 登录态读取，脚本内不保存任何凭据。
"""
from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import subprocess
import sys
import time
import uuid

import requests

REPO = "IUA970710/my-butler"
BRANCH = "master"
NOTICE_PATH = "backend/data/notifications/notices.json"
API = f"https://api.github.com/repos/{REPO}/contents/{NOTICE_PATH}"
MAX_NOTICES = 500
CST = datetime.timezone(datetime.timedelta(hours=8))


def get_token() -> str:
    """优先环境变量，其次本机 gh CLI 登录态；不落盘、不打印。"""
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    gh = os.environ.get("GH_CLI_PATH", r"C:/Program Files/GitHub CLI/gh.exe")
    if os.path.exists(gh):
        try:
            proc = subprocess.run(
                [gh, "auth", "token"], capture_output=True, text=True, timeout=15
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip().splitlines()[0].strip()
        except Exception:
            pass
    raise RuntimeError("未找到 GitHub token：请设置 GH_TOKEN，或先在本机执行 gh auth login")


def read_remote(headers: dict[str, str]) -> tuple[list[dict], str]:
    """读取当前通知数组与 sha；网络抖动重试 3 次。"""
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(API, headers=headers, timeout=25)
            if resp.status_code == 200:
                data = resp.json()
                raw = base64.b64decode(data["content"].replace("\n", "")).decode("utf-8")
                return json.loads(raw), data["sha"]
            last_error = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            if resp.status_code in (401, 403, 404):
                break
        except Exception as exc:  # noqa: BLE001 - 网络层错误统一重试
            last_error = exc
        time.sleep(1 + attempt)
    raise RuntimeError(f"读取云端通知失败：{last_error}")


def verify_arrival(headers: dict[str, str], notice_id: str) -> bool:
    """写后读回核验（A35/A57）：PUT 200 不等于通知真的落在云端文件里。

    只做 2 次 GET（正常一次即中），避免网络异常时把 automation 卡死。
    返回 True 仅当云端通知数组里确实存在该 id。
    """
    for attempt in range(2):
        try:
            resp = requests.get(API, headers=headers, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                raw = base64.b64decode(data["content"].replace("\n", "")).decode("utf-8")
                if any(n.get("id") == notice_id for n in json.loads(raw)):
                    return True
        except Exception:  # noqa: BLE001 - 核验失败按未到达处理
            pass
        if attempt == 0:
            time.sleep(1)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="推送一条本地任务结果到手机 APP")
    parser.add_argument("--task", required=True, help="任务ID，如 weather_daily / etf_daily / flight_1400")
    parser.add_argument("--title", required=True, help="通知标题（建议 20 字内）")
    parser.add_argument("--body", required=True, help="通知正文摘要（超过 400 字自动截断）")
    parser.add_argument("--level", default="info", choices=["info", "warn", "error"],
                        help="级别：info 正常 / warn 关注 / error 失败")
    args = parser.parse_args()

    try:
        token = get_token()
    except Exception as exc:  # noqa: BLE001
        print(f"PUSH_FAIL 凭据不可用：{exc}")
        return 1

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    now = datetime.datetime.now(CST)
    stamp = now.strftime("%Y%m%d%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    notice = {
        "id": f"local-{stamp}-{suffix}",
        "decision_id": f"LOCAL-{stamp}-{suffix}",
        "task_id": args.task,
        "title": args.title.strip()[:60],
        "body": args.body.strip()[:400],
        "level": args.level,
        "created_at": now.isoformat(timespec="seconds"),
        "consumed": False,
    }

    for attempt in range(3):
        try:
            notices, sha = read_remote(headers)
            notices.append(notice)
            notices = notices[-MAX_NOTICES:]
            payload = {
                "message": f"notify: {args.task} from local automation",
                "content": base64.b64encode(
                    json.dumps(notices, ensure_ascii=False, indent=2).encode("utf-8")
                ).decode("ascii"),
                "sha": sha,
                "branch": BRANCH,
            }
            resp = requests.put(API, headers=headers, json=payload, timeout=30)
            if resp.status_code in (200, 201):
                # A57：PUT 200 只证明"服务器收过请求"，必须读回确认真在云端文件里。
                if not verify_arrival(headers, notice["id"]):
                    print(f"PUSH_FAIL 写后读回未找到 {notice['id']}（疑似假绿），需重试")
                    return 1
                print(f"PUSH_OK {notice['id']} {notice['title']} -> {args.task} (读回核验通过)")
                return 0
            if resp.status_code == 409:
                time.sleep(1 + attempt)  # 别人刚改过文件，重新读取后再试
                continue
            print(f"PUSH_FAIL 写入失败 HTTP {resp.status_code}: {resp.text[:200]}")
            return 1
        except Exception as exc:  # noqa: BLE001
            if attempt == 2:
                print(f"PUSH_FAIL {type(exc).__name__}: {exc}")
                return 1
            time.sleep(1 + attempt)

    print("PUSH_FAIL 重试 3 次仍冲突")
    return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安装本地 Git PII 钩子（pre-commit + pre-push），一次性操作。

用法：
    python tools/install_pii_guard.py             # 安装两个钩子
    python tools/install_pii_guard.py --uninstall  # 卸载

说明：钩子源码随仓库入库（tools/git-hooks/），但 .git/hooks/ 本身不入仓——
每个 clone 必须显式运行本脚本安装。CI 侧不依赖钩子，靠 CI 全树扫描 job 兜底。
"""
import argparse
import os
import shutil
import stat

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK_SRC = os.path.join(ROOT, "tools", "git-hooks")
HOOK_DST = os.path.join(ROOT, ".git", "hooks")
HOOKS = ("pre-commit", "pre-push")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uninstall", action="store_true")
    a = ap.parse_args()

    if not os.path.isdir(os.path.join(ROOT, ".git")):
        print("INSTALL: 当前目录不是 git 仓库根，跳过")
        return 1

    if a.uninstall:
        for h in HOOKS:
            p = os.path.join(HOOK_DST, h)
            if os.path.exists(p):
                os.remove(p)
                print("已卸载 " + h)
            else:
                print(h + " 未安装")
        return 0

    installed = 0
    for h in HOOKS:
        src = os.path.join(HOOK_SRC, h)
        if not os.path.isfile(src):
            print("INSTALL: 找不到钩子源 " + src)
            continue
        os.makedirs(HOOK_DST, exist_ok=True)
        dst = os.path.join(HOOK_DST, h)
        shutil.copyfile(src, dst)
        os.chmod(dst, os.stat(dst).st_mode
                 | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        installed += 1
        print("已安装 " + h + " -> .git/hooks/" + h)

    print("校验：python tools/pii_enforce.py  应输出 SELFTEST_OK")
    return 0 if installed == len(HOOKS) else 1


if __name__ == "__main__":
    raise SystemExit(main())

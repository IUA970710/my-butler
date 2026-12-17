#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Send a plain-text email via SMTP using mail_config.json in the same folder.

Usage:
    python send_mail.py "Subject" body.txt
    echo "body" | python send_mail.py "Subject"
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, "mail_config.json")

SHARED = os.environ.get("WB_SHARED") or r"C:/Users/MyUser/WorkBuddy/_shared"
if SHARED not in sys.path:
    sys.path.insert(0, SHARED)
import wb_common as common  # noqa: E402

GUARD_DIR = os.environ.get("WB_GUARD_DIR") or r"C:/Users/MyUser/WorkBuddy/2026-11-24-17-42-03/rebuild/guard"


def load_config():
    cfg = common.load_mail_config_chain(CFG_PATH)
    if not cfg:
        raise ValueError("mail_config.json 未配置有效的 auth_code")
    return cfg


def send(subject, body, to=None, subtype="plain"):
    def _gate(text):                       # 手机端排版门禁（只记录，不拦发送）
        if GUARD_DIR not in sys.path:
            sys.path.insert(0, GUARD_DIR)
        import mailkit
        text = mailkit.retheme(text)       # 护眼主题：默认 ink 方案2深墨青绿，避免纯白底刺眼
        mailkit.gate(text, "weather")
        return text

    return common.send_mail(
        subject, body, load_config(), to=to, subtype=subtype,
        sender_name="WorkBuddy 天气助手",
        gate=_gate if subtype == "html" else None,
    )


def main():
    if len(sys.argv) < 2:
        print("ERROR: missing subject")
        sys.exit(2)
    subject = sys.argv[1]
    if len(sys.argv) >= 3 and os.path.exists(sys.argv[2]):
        with open(sys.argv[2], "r", encoding="utf-8") as f:
            body = f.read()
    else:
        body = sys.stdin.read()
    rcpt = send(subject, body)
    print("SENT to " + ", ".join(rcpt))


if __name__ == "__main__":
    main()

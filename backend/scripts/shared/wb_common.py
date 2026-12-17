# -*- coding: utf-8 -*-
"""WorkBuddy 定时任务公共工具 —— 仅依赖标准库，可直接拷到任何项目使用。

提供能力：
    ensure_utf8()                      Windows 控制台 UTF-8 输出（替代各脚本顶部样板）
    load_json / save_json / save_if_changed   JSON 原子读写，可选保 mtime 去重
    http_get                           带退避重试的 HTTP 获取（文本 / JSON）
    load_mail_config / send_mail        统一 SMTP 发信（SSL / STARTTLS、授权码校验、门禁钩子）
    CheckSuite                         轻量自检框架（PASS / WARN / FAIL 汇总）
    log                                统一时间戳日志

用法：
    import sys
    sys.path.insert(0, r'C:/Users/MyUser/WorkBuddy/_shared')
    import wb_common as C
    C.ensure_utf8()

设计约束：
    - 不改变任何业务口径，只做" glue code "收敛
    - 发信保留 retheme + gate 钩子，不丢用户既定的手机端邮件规范
    - 不读取环境变量中的凭据，配置一律从文件加载
"""
import io
import json
import os
import smtplib
import sys
import time
import urllib.parse
import urllib.request
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

__all__ = [
    "ensure_utf8", "load_json", "save_json", "save_if_changed",
    "http_get", "load_mail_config", "load_mail_config_chain",
    "SHARED_MAIL_CONFIG", "send_mail", "CheckSuite", "log",
]


# ------------------------------ 启动与日志 ------------------------------
def ensure_utf8():
    """把 stdout/stderr 重配为 UTF-8，解决 Windows 控制台中文乱码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def log(message, path=None, level="INFO"):
    """打印带时间戳的日志；path 存在时同时追加到文件。"""
    import datetime
    line = "[%s] [%s] %s" % (
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), level, message
    )
    print(line, flush=True)
    if path:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    return line


# ------------------------------ JSON 存储 ------------------------------
def load_json(path, default=None):
    """读 JSON；文件不存在或解析失败时返回 default（不抛异常）。"""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj, *, indent=2):
    """原子写 JSON：先写 tmp 再 os.replace，避免中途崩溃留下半截文件。"""
    parent = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)
        f.write("\n")
    os.replace(tmp, path)


def save_if_changed(path, obj, *, indent=2):
    """内容未变则跳过写盘，保持文件 mtime（缓存指纹场景很有用）。

    返回 True 表示实际写入，False 表示内容一致已跳过。
    """
    text = json.dumps(obj, ensure_ascii=False, indent=indent) + "\n"
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    parent = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


# ------------------------------ HTTP ------------------------------
def http_get(url, *, params=None, headers=None, timeout=15, tries=3,
             backoff=1.5, as_json=False):
    """带指数退避的 GET。

    as_json=True 时解析 JSON；失败返回 None（不抛异常），由调用方决定降级。
    """
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    default_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) WorkBuddyTask/1.0",
        "Accept": "application/json, text/plain, */*",
    }
    if headers:
        default_headers.update(headers)
    last = None
    for attempt in range(max(1, tries)):
        try:
            req = urllib.request.Request(url, headers=default_headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
            if not as_json:
                return raw
            text = raw.strip()
            if text.startswith("(") and text.endswith(")"):
                text = text[1:-1]
            return json.loads(text)
        except Exception as exc:  # noqa: BLE001 - 网络层错误统一降级
            last = exc
            if attempt + 1 < max(1, tries):
                time.sleep(backoff * (attempt + 1))
    log("http_get failed: %s (%s)" % (url, last), level="WARN")
    return None


# ------------------------------ 邮件 ------------------------------
def load_mail_config(path):
    """加载并校验 mail_config.json；授权码仍是占位符时返回 None。"""
    cfg = load_json(path)
    if not isinstance(cfg, dict):
        return None
    code = str(cfg.get("auth_code") or "").strip()
    if not code or "授权码" in code or code.startswith("xxxx"):
        return None
    cfg["smtp_host"] = cfg.get("smtp_host") or "smtp.qq.com"
    cfg["smtp_port"] = int(cfg.get("smtp_port") or 465)
    return cfg


SHARED_MAIL_CONFIG = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "mail_config.json"
)


def load_mail_config_chain(local_path):
    """共享配置优先、项目本地配置兜底；两者都不可用返回 None。

    这样改授权码只需动 _shared/mail_config.json 一处，
    各项目原有的 mail_config.json 保留作为故障兜底。
    """
    for path in (SHARED_MAIL_CONFIG, local_path):
        try:
            cfg = load_mail_config(path)
        except (OSError, ValueError, TypeError):
            continue
        if cfg:
            return cfg
    return None


def send_mail(subject, body, cfg, *, to=None, subtype="html",
              sender_name="WorkBuddy", gate=None, timeout=30,
              images=None, text=None):
    """统一 SMTP 发信。

    gate:   可选回调 gate(body) -> body，用于接入 retheme + 门禁校验。
    images: {cid: png路径}，走 multipart/related 内嵌（ETF 日报用）。
    text:   同时提供纯文本部分，走 multipart/alternative（告警邮件用）。
    三者优先级：images > (text 且 html) > 单一 MIMEText。
    """
    if not isinstance(cfg, dict):
        raise ValueError("mail config is not loaded")
    if gate is not None:
        try:
            body = gate(body)
        except Exception as exc:  # noqa: BLE001 - 门禁失败只记录，不阻断发送
            log("mail gate failed: %s" % exc, level="WARN")

    recipients = to or cfg.get("to")
    if isinstance(recipients, str):
        recipients = [recipients]
    if not recipients:
        raise ValueError("no recipient")

    if images is not None:
        from email.mime.image import MIMEImage
        from email.mime.multipart import MIMEMultipart
        msg = MIMEMultipart("related")
        msg.attach(MIMEText(body, subtype, "utf-8"))
        for cid, path in images.items():
            try:
                with open(path, "rb") as f:
                    part = MIMEImage(f.read())
                part.add_header("Content-ID", "<%s>" % cid)
                part.add_header("Content-Disposition", "inline",
                                filename=os.path.basename(path))
                msg.attach(part)
            except OSError as exc:
                log("内嵌图片失败 %s: %s" % (cid, exc), level="WARN")
    elif text and subtype == "html":
        from email.mime.multipart import MIMEMultipart
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(text, "plain", "utf-8"))
        msg.attach(MIMEText(body, "html", "utf-8"))
    else:
        msg = MIMEText(body, subtype, "utf-8")

    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr((sender_name, cfg["sender"]))
    msg["To"] = ", ".join(recipients)

    host, port = cfg["smtp_host"], cfg["smtp_port"]
    if cfg.get("use_ssl", True):
        server = smtplib.SMTP_SSL(host, port, timeout=timeout)
    else:
        server = smtplib.SMTP(host, port, timeout=timeout)
        server.starttls()
    try:
        server.login(cfg["sender"], cfg["auth_code"])
        server.sendmail(cfg["sender"], recipients, msg.as_string())
    finally:
        try:
            server.quit()
        except Exception:  # noqa: BLE001
            pass
    return recipients


# ------------------------------ 自检框架 ------------------------------
class CheckSuite:
    """轻量自检框架：收集 PASS/WARN/FAIL 并统一汇总。"""

    def __init__(self, title="自检"):
        self.title = title
        self.results = []

    def ok(self, name, detail=""):
        self.results.append(("PASS", name, detail))

    def warn(self, name, detail=""):
        self.results.append(("WARN", name, detail))

    def fail(self, name, detail=""):
        self.results.append(("FAIL", name, detail))

    def run(self, name, fn):
        """执行检查函数；支持返回 (bool, detail) 或直接布尔值。"""
        try:
            result = fn()
        except Exception as exc:  # noqa: BLE001
            self.fail(name, str(exc))
            return False
        passed, detail = (result if isinstance(result, tuple) else (result, ""))
        if passed is True or passed == "PASS":
            self.ok(name, detail)
        elif passed in (False, "FAIL"):
            self.fail(name, detail)
        else:
            self.warn(name, detail)
        return bool(passed)

    def summary(self):
        """打印汇总，返回退出码（有 FAIL 返回 1）。"""
        print("\n%s" % self.title)
        for level, name, detail in self.results:
            print("[%s] %-22s %s" % (level, name, detail))
        p = sum(1 for r in self.results if r[0] == "PASS")
        w = sum(1 for r in self.results if r[0] == "WARN")
        f = sum(1 for r in self.results if r[0] == "FAIL")
        print("\n%d 通过 / %d 警告 / %d 失败" % (p, w, f))
        return 1 if f else 0

#!/usr/bin/env python3
"""衡序 APP L1 真机冒烟巡检（零期望巡检）。

设计原则：
- 只依赖 adb（platform-tools），不装 Java / Android SDK / uiautomator2。
- 零期望：不预设控件 ID、不写死断言；只遍历可点入口 + 抓 logcat 里的崩溃/ANR。
- 诚实报告：每项 passed / failed / not_run，没跑到就标 not_run 并写清原因。

用法：
    python run_smoke.py                    # 真机跑（需插线 + USB 调试）
    python run_smoke.py --self-test        # 无设备自检（验证解析/分类/报告逻辑）
    python run_smoke.py --package com.example.butler --max-taps 12
"""
from __future__ import annotations

import argparse
import datetime as _dt
import html
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PKG_DEFAULT = "com.example.butler"
ROOT = Path(__file__).resolve().parents[2]
APK_DEFAULT = ROOT / "apk" / "hengxu" / "衡序.apk"
OUT_DEFAULT = Path(__file__).resolve().parent / "out"
DUMP_REMOTE = "/sdcard/window.xml"

#  traversing 时禁止点的危险入口（避免清空数据 / 发信 / 删除）
BLOCK_WORDS = ("删除", "清空", "重置", "发送", "确认", "支付", "移除", "卸载", "clear", "delete", "send")

# 只把这些当作"不该出现的东西"（零期望巡检的核心）
CRASH_PATTERNS = (
    re.compile(r"FATAL EXCEPTION", re.I),
    re.compile(r"ANR in\s|ActivityManager:\s*ANR", re.I),
    re.compile(r"Process\s+\S+.*?has died", re.I),
    re.compile(r"AndroidRuntime.*?FATAL", re.I),
)

CLICKABLE_RE = re.compile(r'clickable="true"')
TEXT_RE = re.compile(r'text="([^"]*)"')
BOUNDS_RE = re.compile(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"')
CLASS_RE = re.compile(r'class="([^"]*)"')

STATUS_PASS = "passed"
STATUS_FAIL = "failed"
STATUS_SKIP = "not_run"


# ----------------------------- 纯逻辑（可单测） -----------------------------

def parse_ui_dump(xml_text: str) -> list[dict[str, Any]]:
    """从 uiautomator dump 的 XML 里提取安全可点的入口。

    返回 [{'x':int,'y':int,'text':str,'class':str}]，已按 BLOCK_WORDS 过滤。
    """
    entries: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    for line in xml_text.splitlines():
        if not CLICKABLE_RE.search(line):
            continue
        bounds = BOUNDS_RE.search(line)
        if not bounds:
            continue
        x1, y1, x2, y2 = (int(v) for v in bounds.groups())
        if x2 <= x1 or y2 <= y1:
            continue
        text_m = TEXT_RE.search(line)
        text = html.unescape(text_m.group(1)) if text_m else ""
        low = text.lower()
        if any(w.lower() in low for w in BLOCK_WORDS):
            continue
        class_m = CLASS_RE.search(line)
        cls = class_m.group(1) if class_m else ""
        x, y = (x1 + x2) // 2, (y1 + y2) // 2
        key = (x // 16, y // 16)  # 同区域去重，避免重复点同一个入口
        if key in seen:
            continue
        seen.add(key)
        entries.append({"x": x, "y": y, "text": text or cls.rsplit(".", 1)[-1], "class": cls})
    return entries


def classify_logcat(text: str) -> list[str]:
    """从 logcat 文本里挑出崩溃/ANR 行（零期望：只认这几类签名）。"""
    hits: list[str] = []
    for line in text.splitlines():
        if any(p.search(line) for p in CRASH_PATTERNS):
            clean = line.strip()
            if clean and clean not in hits:
                hits.append(clean)
    return hits[:40]


def build_report(results: list[dict[str, str]], out_dir: Path, meta: dict[str, str]) -> Path:
    """生成自包含 HTML 报告（本地文件，可用 <style>）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {s: sum(1 for r in results if r["status"] == s) for s in (STATUS_PASS, STATUS_FAIL, STATUS_SKIP)}
    rows = []
    for r in results:
        status = r["status"]
        color = {STATUS_PASS: "#3ED1A8", STATUS_FAIL: "#FF6B6B", STATUS_SKIP: "#98A5A6"}[status]
        detail = html.escape(r.get("detail", ""))
        shot = r.get("shot", "")
        shot_cell = f'<a href="{html.escape(shot)}" target="_blank">截图</a>' if shot else "—"
        rows.append(
            f"<tr><td>{html.escape(r['name'])}</td>"
            f'<td style="color:{color};font-weight:600">{status}</td>'
            f"<td>{detail}</td><td>{shot_cell}</td></tr>"
        )
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    meta_rows = "".join(f"<li>{html.escape(k)}：{html.escape(v)}</li>" for k, v in meta.items())
    doc = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>衡序 APP L1 冒烟报告</title><style>
body{{background:#14191D;color:#E6EBE9;font-family:system-ui,-apple-system,sans-serif;margin:0;padding:20px;line-height:1.6}}
h1{{font-size:20px;color:#2FB89A}} h2{{font-size:16px;color:#A8B5B4}}
table{{width:100%;border-collapse:collapse;font-size:14px;margin-top:12px}}
th,td{{border:1px solid #2B363C;padding:8px;text-align:left;vertical-align:top}}
th{{background:#1D2429}} .sum{{color:#A8B5B4;font-size:14px}}
ul{{color:#A8B5B4;font-size:13px}} a{{color:#2FB89A}}
</style></head><body>
<h1>衡序 APP · L1 真机冒烟巡检</h1>
<p class="sum">生成时间：{stamp}　|　通过 <b style="color:#3ED1A8">{counts[STATUS_PASS]}</b>　失败 <b style="color:#FF6B6B">{counts[STATUS_FAIL]}</b>　未跑 <b style="color:#98A5A6">{counts[STATUS_SKIP]}</b></p>
<ul>{meta_rows}</ul>
<h2>检查项</h2>
<table><tr><th>检查</th><th>状态</th><th>说明 / 证据</th><th>截图</th></tr>
{''.join(rows)}</table>
<p class="sum">口径：零期望巡检 = 不预设控件 ID、不写死断言，只遍历可点入口并抓 logcat 崩溃/ANR。
not_run 表示该项未执行（见说明），不等于通过。</p>
</body></html>"""
    path = out_dir / "smoke_report.html"
    path.write_text(doc, encoding="utf-8")
    return path


# ----------------------------- adb 操作 -----------------------------

def find_adb(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit if Path(explicit).exists() else None
    found = shutil.which("adb")
    if found:
        return found
    for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        base = os.environ.get(env)
        if base:
            candidate = Path(base) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
            if candidate.exists():
                return str(candidate)
    exe = "adb.exe" if os.name == "nt" else "adb"
    for candidate in (
        Path.home() / ".workbuddy/toolchain/android/sdk/platform-tools" / exe,
        Path.home() / "AppData/Local/Android/Sdk/platform-tools" / exe,
    ):
        if candidate.exists():
            return str(candidate)
    return None


def run_adb(adb: str, args: list[str], timeout: int = 30, binary: bool = False) -> tuple[bool, Any]:
    try:
        proc = subprocess.run(
            [adb, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if binary:
        return proc.returncode == 0, proc.stdout
    return proc.returncode == 0, proc.stdout.decode("utf-8", "replace").strip()


def devices(adb: str) -> list[str]:
    ok, out = run_adb(adb, ["devices"])
    if not ok or not isinstance(out, str):
        return []
    result = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            result.append(parts[0])
    return result


def add(results: list[dict[str, str]], name: str, status: str, detail: str, shot: str = "") -> None:
    results.append({"name": name, "status": status, "detail": detail, "shot": shot})


def snapshot(adb: str, path: Path) -> bool:
    ok, data = run_adb(adb, ["exec-out", "screencap", "-p"], timeout=40, binary=True)
    if ok and isinstance(data, (bytes, bytearray)) and data[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0"):
        path.write_bytes(data)
        return True
    return False


def smoke(adb: str, serial: str | None, apk: Path, out_dir: Path, max_taps: int, delay: float) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    base = [adb] + (["-s", serial] if serial else [])
    call = lambda args, timeout=30, binary=False: run_adb(base[0], base[1:] + args, timeout=timeout, binary=binary)

    # 1. 设备
    devs = devices(adb)
    if not devs:
        add(results, "设备连接", STATUS_SKIP, "adb devices 未发现在线设备：请插线、开 USB 调试、点手机上的「允许」")
        return results
    chosen = serial or devs[0]
    add(results, "设备连接", STATUS_PASS, f"在线设备 {chosen}" + ("" if len(devs) == 1 else f"（共 {len(devs)} 台，取第一台；多设备请用 --serial 指定）"))

    # 2. 安装
    if not apk.exists():
        add(results, "安装 APK", STATUS_SKIP, f"APK 不存在：{apk}")
        return results
    ok, out = call(["install", "-r", str(apk)], timeout=180)
    add(results, "安装 APK", STATUS_PASS if ok else STATUS_FAIL, f"{apk.name}：{out}")

    # 3. 清 logcat + 启动
    call(["logcat", "-c"], timeout=15)
    ok, _ = call(["shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1"], timeout=40)
    add(results, "冷启动", STATUS_PASS if ok else STATUS_FAIL, "monkey 拉起 Launcher Activity")
    time.sleep(2.5)

    ok, out = call(["shell", "pidof", PKG], timeout=15)
    alive = ok and bool(str(out).strip())
    add(results, "进程存活（不闪退）", STATUS_PASS if alive else STATUS_FAIL, f"pidof={out or '无'}")

    first = out_dir / "01_first_frame.png"
    got = snapshot(adb, first)
    add(results, "首帧截图", STATUS_PASS if got else STATUS_FAIL,
        "首帧截图已保存" if got else "screencap 失败（可能是设备不支持 exec-out，见 README）",
        first.name if got else "")

    # 4. UI 遍历（零期望）
    ok, dump = call(["shell", "uiautomator", "dump", DUMP_REMOTE], timeout=60)
    ok2, xml = call(["shell", "cat", DUMP_REMOTE], timeout=30)
    if not (ok and ok2 and isinstance(xml, str) and "hierarchy" in xml):
        add(results, "UI 入口遍历", STATUS_SKIP, "uiautomator dump 失败，无法遍历入口（不影响其他检查）")
    else:
        entries = parse_ui_dump(xml)[:max_taps]
        if not entries:
            add(results, "UI 入口遍历", STATUS_SKIP, "dump 成功但未解析到安全可点入口")
        else:
            for idx, ent in enumerate(entries, 1):
                call(["shell", "input", "tap", str(ent["x"]), str(ent["y"])], timeout=15)
                time.sleep(delay)
                shot = out_dir / f"entry_{idx:02d}.png"
                got = snapshot(adb, shot)
                okp, pid = call(["shell", "pidof", PKG], timeout=15)
                still = okp and bool(str(pid).strip())
                add(results, f"入口 {idx}：{ent['text'][:24]}",
                    STATUS_PASS if still else STATUS_FAIL,
                    f"tap({ent['x']},{ent['y']}) 后进程{'存活' if still else '消失'}",
                    shot.name if got else "")
                call(["shell", "input", "keyevent", "4"], timeout=15)  # BACK 回退，避免钻进子页
                time.sleep(0.3)

    # 5. logcat 巡检
    ok, log = call(["logcat", "-d", "-t", "800"], timeout=60)
    hits = classify_logcat(log) if ok and isinstance(log, str) else []
    add(results, "崩溃/ANR 巡检", STATUS_FAIL if hits else STATUS_PASS,
        "；".join(hits[:6]) if hits else "logcat 无 FATAL EXCEPTION / ANR / 进程死亡签名")
    return results


# ----------------------------- 自检 -----------------------------

def self_test(out_dir: Path) -> int:
    sample = """
<node index="0" text="执行动态" resource-id="com.example.butler:id/tab" class="android.widget.TextView" package="com.example.butler" clickable="true" bounds="[10,20][200,80]" />
<node index="1" text="删除" class="android.widget.Button" clickable="true" bounds="[10,90][200,150]" />
<node index="2" text="" class="android.widget.ImageButton" clickable="true" bounds="[300,20][380,100]" />
<node index="3" text="天气日报" class="android.widget.TextView" clickable="true" bounds="[10,160][200,220]" />
<node index="4" text="数据报告" class="android.widget.TextView" clickable="false" bounds="[10,230][200,290]" />
"""
    entries = parse_ui_dump(sample)
    assert {e["text"] for e in entries} == {"执行动态", "ImageButton", "天气日报"}, entries
    assert not any("删除" in e["text"] for e in entries)

    log_sample = """11-26 12:00:00.100  100  100 I Tag: normal
11-26 12:00:01.100  100  100 E AndroidRuntime: FATAL EXCEPTION: main
11-26 12:00:02.100  100  100 E ActivityManager: ANR in com.example.butler
11-26 12:00:03.100  100  100 I Tag: ok"""
    hits = classify_logcat(log_sample)
    assert len(hits) == 2 and any("FATAL" in h for h in hits) and any("ANR" in h for h in hits), hits
    assert classify_logcat("11-26 12:00:00 I Tag: healthy") == []

    fake = [
        {"name": "设备连接", "status": STATUS_PASS, "detail": "自检", "shot": ""},
        {"name": "崩溃巡检", "status": STATUS_FAIL, "detail": "自检", "shot": ""},
        {"name": "入口 3", "status": STATUS_SKIP, "detail": "自检", "shot": ""},
    ]
    path = build_report(fake, out_dir, {"模式": "self-test（未连接真机）"})
    text = path.read_text(encoding="utf-8")
    assert all(s in text for s in (STATUS_PASS, STATUS_FAIL, STATUS_SKIP))
    print(f"[self-test] OK：解析 {len(entries)} 个安全入口 / logcat 分类 {len(hits)} 条 / 报告 {path.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="衡序 APP L1 真机冒烟巡检（零依赖，仅 adb）")
    p.add_argument("--adb", help="adb 路径（默认自动查找 PATH / ANDROID_HOME）")
    p.add_argument("--serial", help="设备序列号（多设备时指定）")
    p.add_argument("--apk", default=str(APK_DEFAULT), help="APK 路径")
    p.add_argument("--out", default=str(OUT_DEFAULT), help="报告与截图输出目录")
    p.add_argument("--package", default=PKG_DEFAULT)
    p.add_argument("--max-taps", type=int, default=12, help="最多遍历多少个入口（默认 12）")
    p.add_argument("--delay", type=float, default=0.6, help="每次点击后等待秒数")
    p.add_argument("--self-test", action="store_true", help="无设备自检逻辑")
    a = p.parse_args(argv)
    global PKG
    PKG = a.package
    out_dir = Path(a.out).resolve()

    if a.self_test:
        return self_test(out_dir)

    adb = find_adb(a.adb)
    meta = {"APK": str(Path(a.apk).name), "输出": str(out_dir), "包名": a.package}
    if not adb:
        results = [{"name": "adb 环境", "status": STATUS_SKIP,
                    "detail": "未找到 adb：安装 platform-tools 并把 adb 加入 PATH，或用 --adb 指定路径", "shot": ""}]
        meta["adb"] = "未找到"
    else:
        meta["adb"] = adb
        results = smoke(adb, a.serial, Path(a.apk), out_dir, a.max_taps, a.delay)
        # A195：覆盖安装/uiautomator 后系统可能剥离无障碍绑定，巡检末尾幂等恢复并核验。
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "ensure_a11y", Path(__file__).resolve().parents[1] / "ensure_a11y.py")
            ensure_a11y = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ensure_a11y)
            ensure_a11y.restore(adb, a.serial)
            # A352：冒烟会重装 APK，必须同时恢复被 HyperOS 覆盖安装撤销的自启动权限。
            dspec = importlib.util.spec_from_file_location(
                "ensure_delivery", Path(__file__).resolve().parents[1] / "ensure_delivery.py")
            ensure_delivery = importlib.util.module_from_spec(dspec)
            dspec.loader.exec_module(ensure_delivery)
            ensure_delivery.restore(adb, a.serial)
        except Exception as exc:
            print(f"[smoke] 无障碍恢复异常：{exc}", flush=True)

    path = build_report(results, out_dir, meta)
    failed = sum(1 for r in results if r["status"] == STATUS_FAIL)
    skipped = sum(1 for r in results if r["status"] == STATUS_SKIP)
    print(f"[smoke] 报告：{path}")
    print(f"[smoke] 失败 {failed} / 未跑 {skipped} / 共 {len(results)} 项")
    return 1 if failed else 0


PKG = PKG_DEFAULT

if __name__ == "__main__":
    sys.exit(main())

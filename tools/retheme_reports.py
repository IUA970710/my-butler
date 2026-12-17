#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A111 效率快路径：只替换报告内嵌主题 CSS，不重抓行情/天气/机票数据。

背景（2026-12-10）：改 report_theme.py 的 _LAYOUT_CSS 只是改几行 padding，
却按「generator 变更」触发 weather/etf/flight 全量重算（约 10 分钟）。
artifact_manifest 已把 CSS 文本与生成器代码指纹拆开，本工具负责把新 CSS
写回已渲染产物：除 <style id="hd-app-theme"> 块外，正文一字不动。

硬约束：
  - 只换样式块；换完必须断言「除样式块外内容完全一致」，否则拒绝写入；
  - backend 与 app assets 两份同时写（v73 CI 失败就是只同步了一边）；
  - 两份数据部分若本来就不同，跳过 app 版并告警，绝不静默覆盖；
  - 写完重建 manifest，verify 门禁照常检查，绝不跳过。

用法：
  python tools/retheme_reports.py --dry-run   # 只报告会改哪些文件
  python tools/retheme_reports.py              # 落地 + 重建 manifest
  python tools/retheme_reports.py --check     # 守卫自检（不写文件）
"""
import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "shared"))
import artifact_manifest as am  # noqa: E402

BACKEND = ROOT / "backend" / "data" / "reports"
ASSETS = ROOT / "app" / "app" / "src" / "main" / "assets" / "reports"
MANIFEST_TOOL = ROOT / "backend" / "scripts" / "shared" / "artifact_manifest.py"
# 与 artifact_manifest.THEME_TRACKED 同源：只管理当前重算链的三份产物，
# 不碰数据部分已分叉的历史 flight_return。
NAMES = am.THEME_TRACKED
PLACEHOLDER = '<style id="hd-app-theme">__RETHEME__</style>'


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rewrite(html: str, block: str) -> str:
    """只用新样式块替换旧块，正文（数据、戳、时间戳）保持不变。"""
    m = am._STYLE_RE.search(html)
    if not m:
        raise RuntimeError("产物缺 <style id=\"hd-app-theme\">，不能用快路径，请走全量重算")
    out = html[:m.start()] + block + html[m.end():]
    if am._STYLE_RE.sub(PLACEHOLDER, html) != am._STYLE_RE.sub(PLACEHOLDER, out):
        raise RuntimeError("替换后除样式块外内容变化，拒绝写入")
    return out


def _data_part(html: str) -> str:
    return am._STYLE_RE.sub(PLACEHOLDER, html)


def plan():
    block = am.layout_style_block()
    rows = []
    for name in NAMES:
        src = BACKEND / name
        if not src.exists():
            continue
        text = src.read_text(encoding="utf-8")
        out = rewrite(text, block)
        asset = ASSETS / name
        asset_ok = True
        if asset.exists():
            asset_ok = _data_part(asset.read_text(encoding="utf-8")) == _data_part(text)
        rows.append((name, text, out, asset, asset_ok))
    return rows, block


def apply(rows, dry: bool) -> int:
    changed = 0
    for name, old, new, asset, asset_ok in rows:
        if old == new and (not asset.exists() or asset.read_text(encoding="utf-8") == new):
            print("  UNCHANGED %s" % name)
            continue
        if asset.exists() and not asset_ok:
            # 两份数据本来就分叉（如 flight_return），只更新一边会制造新的不一致。
            # 宁可整份跳过并告警，也不静默覆盖任一版本。
            print("  %-18s SKIP(两份数据不同，先对齐再换样式)" % name)
            continue
        changed += 1
        print("  %-18s css %s -> %s  assets=sync"
              % (name, am._text_hash(am._STYLE_RE.search(old).group(0))[:10],
                 am.theme_css_hash()[:10]))
        if dry:
            continue
        # write_bytes 防止 Windows 下 \n -> \r\n 改变 sha
        BACKEND.joinpath(name).write_bytes(new.encode("utf-8"))
        if asset_ok:
            asset.parent.mkdir(parents=True, exist_ok=True)
            asset.write_bytes(new.encode("utf-8"))
            if asset.read_bytes() != BACKEND.joinpath(name).read_bytes():
                raise RuntimeError("%s 两份产物写入后字节不一致" % name)
    return changed


def check():
    src = Path(__file__).read_text(encoding="utf-8")
    assert "artifact_manifest" in src, "快路径未复用 generator 源，可能手绘样式"
    assert "write_bytes" in src and "ASSETS" in src, "未同时写 backend 与 app assets"
    assert "除样式块外内容变化" in src, "缺正文不变断言"
    html = ('<html><body><div id="hd-stamp">2026-12-10 01:00</div>'
            '<style id="hd-app-theme">OLD</style><p>KEEP</p></body></html>')
    out = rewrite(html, '<style id="hd-app-theme">NEW</style>')
    assert "2026-12-10 01:00" in out and "KEEP" in out and "NEW" in out and "OLD" not in out, \
        "换样式时改到了正文"
    try:
        rewrite("<html><body>NO STYLE</body></html>", '<style id="hd-app-theme">NEW</style>')
    except RuntimeError:
        pass
    else:
        raise AssertionError("缺样式块时必须拒绝快路径")
    print("RETHEME GUARD OK")


def main(argv=None):
    ap = argparse.ArgumentParser(description="换主题 CSS 不重抓数据（A111 快路径）")
    ap.add_argument("--dry-run", action="store_true", help="只报告变更")
    ap.add_argument("--check", action="store_true", help="守卫自检，不写文件")
    a = ap.parse_args(argv)
    if a.check:
        check()
        return 0
    rows, _ = plan()
    print("[retheme] %d artifacts, target css=%s" % (len(rows), am.theme_css_hash()[:12]))
    changed = apply(rows, a.dry_run)
    if not a.dry_run:
        subprocess.run([sys.executable, str(MANIFEST_TOOL), "write"], cwd=str(ROOT), check=True)
        print("[retheme] manifest rebuilt; changed=%d" % changed)
    else:
        print("[retheme] dry-run changed=%d" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())

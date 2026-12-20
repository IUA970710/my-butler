#!/usr/bin/env bash
# A299（2026-12-20）CI 依赖快速路径。
#
# 背景：refresh-report 实测 04:46:25→04:46:56 的 31s 安装里，chromium 缓存已命中，
# 但 `playwright install --with-deps chromium` 仍每次重装字体/系统依赖（~20s），
# `apt-get update` 再吃 ~6s。全网成熟做法：缓存命中就只验二进制可执行，不再跑 with-deps。
#
# 规则（所有调用 workflow 共用）：
#   1. pip 先装；只有 pip 失败或 lxml 不可 import 时才补 apt 头文件并重试；
#   2. chromium 缓存目录里存在可执行 chrome 时跳过 `playwright install --with-deps`；
#   3. 缓存缺失/损坏时才走完整安装，保证首次运行和 requirements 升版不回归。
set -euo pipefail

REQ="${REQUIREMENTS:-backend/requirements.txt}"
PY="${PYTHON:-python}"

install_python_deps() {
  "$PY" -m pip install --disable-pip-version-check -q -r "$REQ"
}

if ! install_python_deps || ! "$PY" -c 'import lxml.html' >/dev/null 2>&1; then
  echo "[ci-deps] pip/lxml 未就绪，补装系统头文件后重试"
  sudo apt-get update -qq
  sudo apt-get install -y -qq libxml2-dev libxslt1-dev zlib1g-dev
  install_python_deps
  "$PY" -c 'import lxml.html' >/dev/null
fi

cached_chrome=''
# Playwright 1.65 headless 模式实际用 chromium_headless_shell-*/chrome-linux/headless_shell，
# 只查 chromium-*/chrome-linux/chrome 会误判 cache miss（A299 云端 run 50584729153 实证）。
for f in "$HOME"/.cache/ms-playwright/*chrom*/chrome-linux/chrome \
         "$HOME"/.cache/ms-playwright/*chrom*/chrome-linux/headless_shell \
         "$HOME"/.cache/ms-playwright/*chrom*/chrome-linux64/chrome; do
  if [ -x "$f" ]; then cached_chrome="$f"; break; fi
done
if [ -n "$cached_chrome" ]; then
  echo "[ci-deps] chromium cache hit: $cached_chrome — skip playwright install --with-deps"
else
  echo "[ci-deps] chromium cache miss — full playwright install --with-deps chromium"
  "$PY" -m playwright install --with-deps chromium
fi

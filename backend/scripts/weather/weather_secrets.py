#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A261 真值注入层：站点坐标/和风密钥从本机或云端 secrets 读取。

设计（用户 2026-12-17 拍板「真值 + 公开仓库兼得」）：
  公开仓库里只存脱敏占位值；真值存放在 weather_secrets.json（被 .gitignore 的
  **/*secret* 规则排除，永不入库）。本机运行时读本文件；云端由 workflow 从
  GitHub Secrets 在运行时生成同名文件（不 commit）。
  读取失败/字段缺失时一律回退到调用方传入的脱敏默认值，保证功能不中断。

真值文件字段（可选，缺哪个用哪个的默认）：
  {
    "ride": {"lat": .., "lon": .., "elev": .., "name": ..},
    "home": {"lat": .., "lon": .., "elev": .., "name": ..},
    "ra_ak": "...", "ra_nano": "...",
    "display_ride": "骑行点", "display_home": "居家点"   # 报告里显示的泛化名
  }
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
SECRETS_PATH = os.environ.get("WB_WEATHER_SECRETS") or os.path.join(BASE, "weather_secrets.json")


def _load():
    try:
        with open(SECRETS_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def point(key, default):
    """读站点 {lat,lon,elev,name}；真坐标来自 secrets，缺省用脱敏默认。

    name 真值（小区/绿道名）默认不取——报告要泛化显示；只有 secrets 里显式
    allow_real_name=true 时才用真名（本机/私有仓场景）。
    """
    d = _load()
    src = d.get(key) or {}
    out = dict(default)
    for k in ("lat", "lon", "elev"):
        if k in src and src[k] is not None:
            try:
                out[k] = float(src[k]) if k in ("lat", "lon") else int(src[k])
            except (TypeError, ValueError):
                pass
    if d.get("allow_real_name") and src.get("name"):
        out["name"] = str(src["name"])
    return out


def ra_keys(default_ak, default_nano):
    d = _load()
    return (str(d.get("ra_ak") or default_ak), str(d.get("ra_nano") or default_nano))


def display_name(which, default):
    """报告展示用的泛化地点名，避免暴露住址小区/楼栋。"""
    d = _load()
    return str(d.get("display_" + which) or default)


def enabled():
    return bool(_load())

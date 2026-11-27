# -*- coding: utf-8 -*-
"""守卫：APK 下载必须走并发分段 + 完整性校验（2026-11-27 下载慢痛点）。

背景：GitHub Actions 产物下载跳 Azure blob，单连接 43KB/s，10MB 要 4 分钟。
并发 8 段实测 215KB/s（48 秒）。且必须校验 zip/APK 结构、覆盖前备份旧包，
并禁止把 GitHub token 带到 blob（Azure 不认，401）。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.normpath(os.path.join(HERE, '..', '..', 'tools', 'fetch_apk.py'))


def _src():
    with open(TOOL, encoding='utf-8') as f:
        return f.read()


def test_concurrent_range_download():
    src = _src()
    assert 'ThreadPoolExecutor' in src, '必须并发下载，单连接只有 43KB/s'
    assert 'Range' in src and 'bytes={start}-{end}' in src, '必须分段 Range 请求'
    assert 'max_workers=a.workers' in src, '并发段数必须可配置'
    assert 'b"".join(parts)' in src, '必须按序合并分段'


def test_blob_no_auth_header():
    src = _src()
    assert 'resolve_blob_url' in src, '必须先解析 303 跳转拿 blob 直链'
    assert 'blob.core.windows.net' in src, '必须识别 Azure blob 域名'
    # fetch_range 里不得带 Authorization（Azure 不认 GitHub token -> 401）
    start = src.find('def fetch_range(')
    end = src.find('\n\ndef ', start + 1)
    body = src[start:end if end != -1 else len(src)]
    # 只看 headers 字典，不把 docstring 里的"不带 Authorization"说明算进去
    hdr = body[body.find('headers={'):body.find('})')]
    assert 'Authorization' not in hdr, 'blob 段请求禁止带 Authorization 头'


def test_integrity_and_backup():
    src = _src()
    assert 'testzip()' in src, '必须校验 zip CRC'
    assert '.dex' in src and 'AndroidManifest.xml' in src, '必须校验 APK 结构'
    assert '旧包已备份' in src and 'shutil.copy2' in src, '覆盖前必须备份旧包'
    assert 'ProxyHandler({})' in src, '必须显式绕开本地 502 代理'


def test_dry_run_and_default_repo():
    src = _src()
    assert '--dry-run' in src, '必须支持 dry-run 探测'
    assert 'IUA970710/my-butler' in src, '必须有默认 repo'

"""产物新鲜度门禁：manifest 把"源码 → 产物"的因果关系固化，防复发。

事故背景（2026-11-26）：
  改了天气算法源码，但 weather.html / weather_plan.json 没重算上云，用户手机
  永远看到 13:30。旧守卫扫源码字符串全绿，无法发现产物过期。

守卫内容：
  1) 四份 APP 报告产物必须存在（缺失 fail，不像旧守卫 continue）；
  2) manifest 记录的 sha256 与磁盘产物一致（产物被改但没更新 manifest → fail）；
  3) manifest 记录的生成器指纹与当前源码一致（改了源码但没重算产物 → fail）；
  4) weather_plan 与 weather.html 数据日期 == 当天（钉死跨日旧数据）。
"""
import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'backend' / 'scripts'
sys.path.insert(0, str(SCRIPTS / 'shared'))
import artifact_manifest as am  # noqa: E402


def test_manifest_exists():
    assert Path(am.MANIFEST).exists(), '产物清单缺失，无法证明产物新鲜'

    import json
    m = json.loads(Path(am.MANIFEST).read_text(encoding='utf-8'))
    for name in ('weather.html', 'weather_plan.json', 'etf.html', 'flight.html'):
        assert name in m['files'], 'manifest 缺少 %s' % name


def test_artifact_hashes_match_manifest():
    import json
    m = json.loads(Path(am.MANIFEST).read_text(encoding='utf-8'))
    for name, entry in m['files'].items():
        path = Path(am.REPORTS) / name
        assert path.exists(), '产物缺失: %s' % name
        assert am.sha256(str(path)) == entry['sha256'], \
            '%s 与 manifest hash 不符（产物被改但未更新清单）' % name


def test_generator_fingerprints_match_current_source():
    """改了生成器源码但没重算产物 → fail。这是"改算法看不到"的直接门禁。"""
    import json
    m = json.loads(Path(am.MANIFEST).read_text(encoding='utf-8'))
    for name, entry in m['files'].items():
        for gen, fingerprint in (entry.get('generators') or {}).items():
            full = Path(am.REPO) / gen.replace('/', os.sep)
            now = am.sha256(str(full)) if full.exists() else 'MISSING'
            assert now == fingerprint, \
                '%s 的生成器 %s 已改动但产物未重算（请重新生成并写 manifest）' % (name, gen)


def test_verify_command_passes():
    assert am.verify() == 0, 'artifact_manifest.py verify 必须全绿'

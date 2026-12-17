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


# [GUARD-REMOVED 2026-11-29 A46]
# 删了什么：test_artifact_hashes_match_manifest + test_generator_fingerprints_match_current_source（两条手写断言）
# 为什么：artifact_manifest.verify() 已同时校验产物存在/hash/生成器指纹（artifact_manifest.py:120-129），手写版是同一逻辑的重复
# 谁覆盖：artifact_manifest.py:verify() → 本文件 test_verify_command_passes
# 自验：python tools/audit_selfcheck.py --pattern 'test_artifact_hashes_match_manifest|test_generator_fingerprints_match_current_source' --glob '*.py' → 全命中逐条判读，仅本注释留痕
def test_verify_command_passes():
    """产物存在 + hash 匹配 + 生成器指纹匹配，一次 verify 全覆盖。"""
    assert am.verify() == 0, 'artifact_manifest.py verify 必须全绿'

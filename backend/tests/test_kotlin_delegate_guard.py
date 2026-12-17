# -*- coding: utf-8 -*-
"""守卫（A254）：Kotlin by 委托 import 静态门禁必须存在、全量覆盖、三路径接入。

背景（2026-12-16 v117 出包首轮失败 73.1s）：
  ReportWebHost.kt（包根目录，非 Screens*.kt）用了
  `var x by remember { mutableStateOf(...) }` 漏 getValue/setValue import，
  编译门禁跑满 70s 冷编译才报 "TypeVariable(T) has no method getValue"，
  白耗一次出包。委托 import 纯静态可判，0.2s 扫源码即可拦截。

A247 铁律：同类全查。门禁必须覆盖所有调用路径（CI / preflight / release_local），
且必须有故障注入行为断言，不能只做源码文本断言。
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "check_kotlin_delegates.py"
PREFLIGHT = ROOT / "tools" / "preflight_ci.py"
RELEASE = ROOT / "tools" / "release_local.py"
CI_WF = ROOT / ".github" / "workflows" / "build-apk.yml"
SRC = ROOT / "app" / "app" / "src"


def _run(*args: str):
    return subprocess.run([sys.executable, str(TOOL), *args],
                          cwd=str(ROOT), capture_output=True, text=True, timeout=120)


def test_delegate_gate_tool_exists_and_scans_all_src():
    """门禁必须存在且默认扫描 app/app/src 全量（含根目录非 Screens 文件）。"""
    assert TOOL.is_file(), "缺 check_kotlin_delegates.py（v117 73s 冷编译漏检根因）"
    s = TOOL.read_text(encoding="utf-8")
    assert 'SRC = ROOT / "app" / "app" / "src"' in s, \
        "门禁必须扫描全量 src，不能只 glob Screens*.kt（ReportWebHost.kt 在包根目录）"
    assert "rglob(\"*.kt\")" in s, "必须递归扫描所有 .kt"


def test_delegate_gate_fault_injection_blocks_missing_imports(tmp_path):
    """行为断言：缺 getValue/setValue 的真实源码必须红，正常源码必须绿（非文本断言）。"""
    bad = tmp_path / "Bad.kt"
    bad.write_text(
        "@Composable\nfun A() { var x by remember { mutableStateOf(0) } }\n",
        encoding="utf-8")
    r = _run(str(bad))
    assert r.returncode != 0, "缺 import 的源码未被拦截（假绿）"
    assert "getValue" in r.stdout and "setValue" in r.stdout, r.stdout

    good = tmp_path / "Good.kt"
    good.write_text(
        "import androidx.compose.runtime.*\n"
        "@Composable\nfun A() { var x by remember { mutableStateOf(0) } }\n",
        encoding="utf-8")
    r2 = _run(str(good))
    assert r2.returncode == 0, "通配 import 的正常源码被误报：" + r2.stdout


def test_delegate_gate_wired_into_all_three_paths():
    """A248：默认收集 / CI workflow / 本地出包，三条路径都必须挂委托门禁。"""
    pre = (ROOT / "tools" / "preflight_ci.py").read_text(encoding="utf-8")
    assert "check_kotlin_delegates.py" in pre, "preflight_ci 未挂委托门禁"
    rel = (ROOT / "tools" / "release_local.py").read_text(encoding="utf-8")
    assert "check_kotlin_delegates.py" in rel, "release_local 未挂委托门禁"
    wf = (ROOT / ".github/workflows/build-apk.yml").read_text(encoding="utf-8")
    assert "check_kotlin_delegates.py" in wf, "CI workflow 未挂委托门禁"


def test_delegate_gate_selftest_passes_on_real_sources():
    """自检必须含故障注入且对当前全量源码为真绿。"""
    r = _run("--check")
    assert r.returncode == 0, r.stdout
    assert "故障注入 2/2 拦截" in r.stdout, r.stdout

    # A247 边界：注释 / 三引号字符串里的 `by remember` 不得误报。
    # strip_noise 顺序错（普通串先于三引号）会让三引号块残留文本 → 假红。
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "Noise.kt"
        f.write_text(
            '// var a by remember { mutableStateOf(0) }\n'
            '/* var b by remember { mutableStateOf(0) } */\n'
            'val s = """var c by remember { mutableStateOf(0) }"""\n',
            encoding="utf-8")
        rn = _run(str(f))
        assert rn.returncode == 0, "注释/三引号文本被误报：" + rn.stdout


def test_compile_gate_dedup_does_not_weaken_any_path():
    """A254 去重：只 release_local 跳过 preflight 内部编译；CI 路径仍编译，门禁不减。

    A248 铁律：无条件 opt-out 必须穷举所有调用方并逐一声明职责，防止有人误删
    release_local 步骤6 编译后，本地出包与 CI 两条路径同时失去编译门禁。
    """
    pre = (ROOT / "tools" / "preflight_ci.py").read_text(encoding="utf-8")
    rel = (ROOT / "tools" / "release_local.py").read_text(encoding="utf-8")
    ci = (ROOT / "tools" / "ci_build.py").read_text(encoding="utf-8")
    # opt-out 参数存在且内部编译仍在（默认路径不被删）
    assert "--skip-compile" in pre and "a.skip_compile" in pre, \
        "缺 --skip-compile opt-out 机制"
    assert "local_compile_gate.compile_gate()" in pre, "preflight 默认编译门禁被删"
    # release_local 唯一声明 opt-out，且自己的步骤6 编译门禁仍在（门禁不减）
    assert '"--skip-compile"' in rel, "release_local 未声明 opt-out（白 fork 两次 daemon）"
    assert "编译门禁(主+测试)" in rel and "compileDebugKotlin" in rel, \
        "release_local 步骤6 编译门禁被删——去重变成门禁缺失"
    # CI 调用方不得 opt-out（ci_build 用 main([])，无参数）
    assert "preflight_ci.main([])" in ci, "CI 路径 opt-out 了编译门禁（回归）"

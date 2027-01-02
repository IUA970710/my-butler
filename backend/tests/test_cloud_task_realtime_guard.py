"""A44：云端任务增删显示延迟根治守卫。

2026-11-29 用户反馈：功能正确但「点新增后过一会儿才显示卡片、点删除后过一会儿
才消失」。代码已有乐观更新（cloudTasks = next），真因是两处覆盖：
  1) 保存成功后主动 loadCloudData，GitHub Contents API 边缘缓存 (~60s) 让 PUT 后
     立刻 GET 拿到旧列表，onDone 把新任务覆盖掉；
  2) 冷启动/下拉刷新那个 loadCloudData 最长 25s，在途期间用户增删，它完成时
     也用旧 tasks 覆盖。
修法：写入代次保护 + 不再用云端读取覆盖刚写入的 UI + 写本地快照 + GitHub 读绕缓存。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
import _app_src
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
MAIN = _app_src.MAIN
ALL = _app_src.activity_all()
API = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "data" / "GitHubApi.kt"


def test_mutation_generation_declared():
    src = ALL
    assert "var gen = 0" in src and "fun bump()" in src, "必须有写入代次计数器（CloudSync.gen）"


def test_save_and_delete_bump_generation():
    src = _app_src_mod.read("presentation/app/AppRootController.kt")
    save = src[src.index("fun saveCloudTask("):src.index("fun deleteCloudTask(")]
    assert "sync.bump()" in save, "新增/编辑云端任务必须递增代次"

    delete = src[src.index("fun deleteCloudTask("):src.index("// ---- 导航 ----")]
    assert "sync.bump()" in delete, "删除云端任务必须递增代次"


def test_save_does_not_reload_cloud_over_ui():
    src = _app_src_mod.read("presentation/app/AppRootController.kt")
    save = src[src.index("fun saveCloudTask("):src.index("fun deleteCloudTask(")]
    assert "loadCloudData(" not in save, \
        "保存成功后禁止再 loadCloudData（GitHub 边缘缓存会用旧列表覆盖乐观更新）"


def test_mutations_update_local_snapshot():
    src = ALL
    assert src.count("CloudData.saveSnapshot(") >= 3, \
        "增删成功后必须用最新 tasks 写本地快照（否则冷启动又显示旧列表）"


def test_inflight_load_cannot_overwrite_mutation():
    src = _app_src_mod.activity_all()
    assert "sync.gen == gen" in src, \
        "在途拉取回调必须校验代次，否则会撤销用户刚做的增删"


def test_github_read_bypasses_edge_cache():
    api = API.read_text(encoding="utf-8")
    assert "no-cache" in api, \
        "GitHub Contents API 读必须带 Cache-Control: no-cache，绕开 PUT 后的约 60s 边缘缓存"

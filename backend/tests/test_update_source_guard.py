# -*- coding: utf-8 -*-
"""守卫：2026-11-28 v14 更新源事故闭环。

事故：v13 发布时 Gitee 未补推（仍挂 v12 包），APP 优先 Gitee 下载到旧包；
版本清单 sha256/size 为空导致下载校验跳过，旧包被静默安装，系统安装页显示
「版本 0.2.1 → 0.2.1」，用户卡在旧版本无法升级。

闭环四道防线，缺一不可：
1. CI 构建成功后回填 app_update.json 的 sha256/size（校验真正生效）
2. Gitee release tag 与清单版本不一致时判源陈旧，直接回退 GitHub
3. 首选源下载/校验失败时自动换源重试，不许只报错
4. APP 下载层必须做 SHA256 校验（已有守卫，此处再锁一次）
"""
from pathlib import Path
import _app_src

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main"
REPO = (APP / "java" / "com" / "example" / "butler" / "data" / "UpdateRepository.kt").read_text(encoding="utf-8")
DOWNLOAD = (APP / "java" / "com" / "example" / "butler" / "data" / "ApkDownloader.kt").read_text(encoding="utf-8")
# A379 解耦：下载与 Gitee→GitHub 回退逻辑上提到 UpdateController，UI 只渲染状态/转发动作。
UI = _app_src.ui_all("ui/UpdateScreen.kt")
WF = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")


def test_ci_backfills_manifest_hash_after_build():
    """防线1：CI 构建后必须把真实 sha256/size 回填清单并推回仓库。"""
    assert "Sync version manifest (version + sha256 + size)" in WF, "缺 CI 回填步骤"
    assert 'd["sha256"] = sys.argv[1]' in WF, "CI 必须回填 sha256"
    assert 'd["size"] = int(sys.argv[2])' in WF, "CI 必须回填 size"
    assert 'd["versionCode"] = vc' in WF and 'd["versionName"] = vn' in WF, \
        "CI 必须从 gradle 同步版本号，不能让清单停在旧版本"
    assert 're.search(r"versionCode\\s*=\\s*(\\d+)"' in WF, "版本号必须从 build.gradle.kts 读取"
    # A84（2026-12-01 run 46632900307）：裸 git commit && git push 被并发推拒，
    # 导致 APK 白编译、Release 没发。改走 A70 同款 Git Data API 原子提交（重取 HEAD 重试3次）。
    assert "python tools/ci_commit_results.py" in WF, \
        "回填后必须用原子提交推回云端（裸 git push 会被并发推拒）"
    assert "--files backend/data/app_update.json" in WF, "必须只提交 manifest"
    assert "--no-notices" in WF, "不得覆盖云端新通知（CI checkout 的 notices 是旧的）"
    assert "GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}" in WF.split("Sync version manifest", 1)[1][:400], \
        "原子提交需注入 GH_TOKEN（scheduled.yml 同款），否则 CI 无凭据红灯"
    assert 'grep -Eq \'"sha256": "[0-9a-f]{64}"\'' in WF, \
        "回填后必须校验哈希格式，静默失败会让用户永远卡旧版本"
    # 回填必须发生在 Release 发布之后，才能拿到与 asset 完全一致的文件。
    assert WF.index("Publish APK to GitHub Release") < WF.index("Sync version manifest (version + sha256 + size)"), \
        "回填必须在 Release 发布之后（哈希须与 asset 一致）"


def test_gitee_release_tag_must_match_manifest_version():
    """防线2：Gitee 未补推时 latest 仍挂旧 tag，必须判源陈旧并回退。"""
    assert 'latestJson.get("tag_name")' in REPO, "必须读取 Gitee release tag 做版本校验"
    assert 'tag.equals("v${info.versionCode}"' in REPO, \
        "tag 必须匹配清单 versionCode（push_gitee.py 建的 tag 恒为 vN）"
    assert "contains(info.versionName" in REPO, "必须兼容旧版 vN 命名中含 versionName 的情况"
    assert "info.versionName.isNotBlank() && tag.contains(info.versionName" in REPO, \
        "versionName 为空时 contains('') 恒真会让 tag 校验失效，必须先判非空"
    assert "2026-11-28 事故闭环" in REPO, "必须写明根因，防止后人删掉校验"
    # 校验失败必须是 return null（触发 resolveDownload 的下一源），不能抛异常吞掉后继续用旧包。
    assert "tag.contains(info.versionName, ignoreCase = true))) return null" in REPO, \
        "tag 不匹配必须 return null 回退，不许继续下载旧包"


def test_download_failure_falls_back_to_other_source():
    """防线3：首选源失败必须自动换源，不许只报错让用户卡在旧版本。"""
    assert "preferGitHub: Boolean = false" in REPO, "resolveDownload 必须支持强制 GitHub 源"
    assert "if (!preferGitHub) resolveGitee(info)?.let { return it }" in REPO, \
        "preferGitHub=true 时必须跳过 Gitee"
    assert 'usedSource == "Gitee"' in UI, "必须识别首选源是 Gitee 才能触发回退"
    assert "preferGitHub = true" in UI, "UI 必须用 preferGitHub=true 请求回退源"
    assert "自动切换 GitHub 源" in UI, "回退时必须有可见状态反馈"
    assert "已自动回退" in UI, "两源都失败时须如实告知已尝试回退"


def test_check_fails_closed_while_manifest_hash_pending():
    """防线0：清单哈希未回填前不弹更新，否则两源都只有旧包会重演事故。"""
    assert "val ready = info != null && info.sha256.matches" in REPO, \
        "必须在检查层判清单就绪，不能只在下载层校验"
    assert "if (newer && ready) info else null" in REPO, "未就绪时必须 info=null（不弹更新）"
    assert '"新版本包生成中，请稍后再试"' in REPO, "未就绪必须给可读 error"
    assert "if (newer && !ready)" in REPO, "仅新版本未就绪才提示，已是最新不得误报"


def test_downloader_still_verifies_sha256():
    """防线4：下载层校验必须保留，且 Gitee 单连接也要经过同一校验。"""
    assert "info.sha256.isNotBlank() && sha256(target) != info.sha256.lowercase()" in DOWNLOAD, \
        "SHA256 校验必须覆盖所有源（含 Gitee 单连接）"
    assert "return@withContext null" in DOWNLOAD, "校验失败必须判下载失败（不能返回坏包）"

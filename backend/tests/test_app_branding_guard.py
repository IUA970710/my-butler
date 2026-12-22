# -*- coding: utf-8 -*-
"""A108 守卫：APP 品牌显示名「衡序」+ 高质量桌面图标，防回退。

用户要求（2026-12-02）：APP 安装到手机显示名称改为「衡序」，图标用方案A（三处
宝石修改 + 气泡修复）。真断链键只有仓库名 / asset 名 / 更新 URL，三项一律不改；
本地产物路径与中文文件名 A319 已改名（云端从未存过，零断链）。不改通知文案、不改历史记录。

图标质量事故：源图主体仅占画布 67%，直接缩放会让 xxxhdpi 192 的灰色方形只剩
126px → 桌面发虚。修法：先裁紧主体填满画布（占比 90%+）再一次性 LANCZOS 缩放，
并轻度锐化。本守卫锁定：
  1. Manifest application + activity 两处 label 都是「衡序」，无残留旧名
  2. 无 android:roundIcon（否则厂商桌面套圆形遮罩切掉灰色方形）
  3. 5 档 mipmap/ic_launcher.png 齐全，尺寸精确（48/72/96/144/192）
  4. xxxhdpi 文件 ≥ 45KB（主体裁紧+细节保留的代理指标，防发虚回退）
  5. 生成工具与源图固化在仓库（可复现），工具含裁紧 + 锐化 + LANCZOS
  6. 真断链键未改（仓库名 / asset 名 / 更新 URL）；本地产物路径按 A319 改名为 apk/hengxu/衡序.apk
"""
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "app" / "app" / "src" / "main" / "AndroidManifest.xml"
RES = ROOT / "app" / "app" / "src" / "main" / "res"
TOOL = ROOT / "tools" / "make_launcher_icons.py"
SOURCE = ROOT / "tools" / "assets" / "ic_launcher_source.png"
SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def _png_header(p):
    """纯标准库读 PNG IHDR（宽/高/色深/颜色类型），不引入 Pillow（CI 未装）。"""
    with open(p, "rb") as f:
        head = f.read(26)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", "%s 不是合法 PNG" % p
    w, h, depth, ctype = struct.unpack(">IIBB", head[16:26])
    return w, h, depth, ctype


def test_manifest_label_is_hengxu_both_places():
    s = MANIFEST.read_text(encoding="utf-8")
    assert s.count('android:label="衡序"') == 2, "application 与 activity label 都必须是衡序"
    assert 'android:label="昊动"' not in s, "Manifest 仍有旧名称昊动"


def test_no_round_icon():
    s = MANIFEST.read_text(encoding="utf-8")
    assert "roundIcon" not in s, "roundIcon 会让桌面套圆形遮罩切掉灰色方形"


def test_all_five_mipmap_present_with_exact_sizes():
    for density, px in SIZES.items():
        p = RES / ("mipmap-" + density) / "ic_launcher.png"
        assert p.exists(), "缺 %s 图标" % density
        w, h, depth, ctype = _png_header(p)
        assert (w, h) == (px, px), "%s 尺寸不是 %d×%d" % (density, px, px)
        # A109：必须全不透明（ctype=2 RGB 或 ctype=3 索引色无 alpha）。
        # ctype=6 是 RGBA，透明区会被桌面补白底 → 用户真机看到白边。
        assert ctype in (2, 3), "%s 是带 alpha 的 PNG(ctype=%d)，桌面会补白底出现白边" % (density, ctype)


def test_xxxhdpi_not_blurry():
    """主体裁紧后 xxxhdpi 应 ≥45KB；发虚版本仅 ~33KB。"""
    p = RES / "mipmap-xxxhdpi" / "ic_launcher.png"
    assert p.stat().st_size >= 45000, (
        "xxxhdpi 仅 %d bytes，疑似主体未裁紧导致桌面发虚" % p.stat().st_size)


def test_icon_generator_and_source_checked_in():
    assert SOURCE.exists() and SOURCE.stat().st_size > 500_000, "品牌源图缺失或过小"
    assert TOOL.exists(), "图标生成工具缺失，无法复现"
    t = TOOL.read_text(encoding="utf-8")
    assert "UnsharpMask" in t, "生成工具缺锐化步骤"
    assert "Image.LANCZOS" in t, "生成工具缺 LANCZOS 高质量缩放"
    assert "occupy >= 0.85" in t, "生成工具缺主体占比校验（防发虚）"


def test_no_old_brand_in_user_visible_source():
    """A109：用户可见的 Kotlin 源码/资源不许残留旧名「昊动」。

    事故（2026-12-02 用户真机）：桌面名称已改衡序，但通知栏仍显示
    「昊动·正在后台守护」、首页顶部仍显示「昊动」。这些文案散落在
    Notifier/ScreensHome/ScreensGuide/MainActivity Toast，必须一起改。
    """
    app = ROOT / "app" / "app" / "src" / "main"
    hits = []
    for p in list((app / "java").rglob("*.kt")) + list((app / "res").rglob("*.xml")):
        if "昊动" in p.read_text(encoding="utf-8", errors="replace"):
            hits.append(str(p.relative_to(ROOT)))
    assert not hits, "用户可见源码仍有旧品牌名：%s" % hits
    # 关键文案点必须在位
    home = (app / "java" / "com" / "example" / "butler" / "ui" / "ScreensHome.kt").read_text(encoding="utf-8")
    assert 'R.drawable.hengxu_logo' in home and 'contentDescription = "衡序' in home, "首页顶部品牌标题不是衡序艺术字（A183 点击切换日夜）"
    notifier = (app / "java" / "com" / "example" / "butler" / "notify" / "Notifier.kt").read_text(encoding="utf-8")
    assert 'setContentTitle("衡序 · 正在后台守护")' in notifier, "前台通知标题仍是旧名"


def test_icon_generator_fills_transparent_with_dark():
    """A109：生成工具必须把透明区填深灰，否则桌面补白底出现白边。"""
    t = TOOL.read_text(encoding="utf-8")
    assert "alpha_composite" in t, "生成工具未做 alpha 合成填充透明区"
    assert "convert(\"RGB\")" in t, "生成工具输出仍带 alpha 通道，桌面会补白底"
    assert "(52, 58, 66" in t, "生成工具缺深灰填充色"


def test_notification_icons_are_hengxu_not_old_haodong():
    """A110：通知栏图标必须是衡序品牌图，清掉旧版黄色笑脸。

    事故（2026-12-02 用户真机截图）：常驻通知左侧显示旧版黄色笑脸图标 +
    "昊动 · 正在后台守护"。根因：①Notifier 的 smallIcon 用系统 ic_dialog_info
    ②遗留 ic_launcher_foreground.png（黄色笑脸）被部分 ROM 当通知大图标。
    """
    notifier = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" /
                "example" / "butler" / "notify" / "Notifier.kt").read_text(encoding="utf-8")
    # 1. 两处 smallIcon 都必须用衡序单色图标，不许回退系统图标
    assert "setSmallIcon(R.drawable.ic_stat_hengxu)" in notifier, \
        "通知 smallIcon 仍是系统默认图标，状态栏会显示旧样式"
    assert "ic_dialog_info" not in notifier, "Notifier 仍残留系统 ic_dialog_info"
    # 2. 前台通知必须设置彩色大图标（方案A），否则 ROM 可能拿 application icon 兜底
    assert "setLargeIcon(largeIcon)" in notifier, "前台通知缺彩色大图标"
    assert "R.drawable.ic_notify_large" in notifier, "前台通知大图标不是衡序方案A"
    # 3. 旧黄色笑脸前景图必须删除
    old = RES / "mipmap-xxxhdpi" / "ic_launcher_foreground.png"
    assert not old.exists(), "遗留旧版黄色笑脸 ic_launcher_foreground.png 未删除"
    # 4. 通知渠道描述必须刷新（原逻辑只在渠道不存在时创建，旧描述"昊动"永久残留）
    assert "manager.createNotificationChannel(keep)" in notifier, \
        "前台渠道未强制重建，旧版品牌描述会残留"
    # 5. 通知图标生成工具固化
    tool = ROOT / "tools" / "make_notification_icons.py"
    assert tool.exists(), "通知图标生成工具缺失"
    t = tool.read_text(encoding="utf-8")
    assert "ic_stat_hengxu" in t and "ic_notify_large" in t, "生成工具缺通知图标输出"
    # 6. 5 档单色 + 5 档彩色图标齐全且尺寸精确
    for density, px in SMALL_EXPECT.items():
        small = RES / ("drawable-" + density) / "ic_stat_hengxu.png"
        large = RES / ("drawable-" + density) / "ic_notify_large.png"
        assert small.exists() and large.exists(), "%s 通知图标缺失" % density
        sw, sh, _, sctype = _png_header(small)
        lw, lh, _, lctype = _png_header(large)
        assert (sw, sh) == (px, px) and sctype == 6, "%s 小图标尺寸/alpha 异常" % density
        assert (lw, lh) == (px * 2, px * 2) and lctype == 6, "%s 大图标尺寸/alpha 异常" % density


SMALL_EXPECT = {"mdpi": 24, "hdpi": 36, "xhdpi": 48, "xxhdpi": 72, "xxxhdpi": 96}


def test_release_chain_keys_unchanged_local_paths_renamed():
    """A319 校正：真正断链键只有 3 个——GitHub 仓库名、Gitee 仓库名、asset 名。

    A108 曾把本地产物路径 apk/haodong/ 与中文文件名 昊动.apk 一并锁死，属过度保守：
    APP 更新只走 Releases API 按 asset 名匹配，从不访问仓库内的产物路径；
    云端实测这两个路径 404，从未上过云端。A319 用户拍板后安全改名，零断链风险。
    """
    fetch = (ROOT / "tools" / "fetch_apk.py").read_text(encoding="utf-8")
    publish = (ROOT / "tools" / "publish_gitee.py").read_text(encoding="utf-8")
    release = (ROOT / "tools" / "release_local.py").read_text(encoding="utf-8")
    verify = (ROOT / "tools" / "verify_release.py").read_text(encoding="utf-8")
    smoke = (ROOT / "tools" / "device_smoke" / "run_smoke.py").read_text(encoding="utf-8")
    common = (ROOT / "tools" / "_common.py").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
    prefs = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example"
             / "butler" / "data" / "Preferences.kt").read_text(encoding="utf-8")

    # 1) 真正断链键：旧 APK 已写死，必须保持旧值
    assert 'APK_ASSET_NAME = "haodong.apk"' in common, "云端 asset 名被误改，APP 更新会断"
    assert 'DEFAULT_REPO = "IUA970710/my-butler"' in common, "GitHub 仓库名被误改"
    assert 'private const val DEFAULT_REPO = "IUA970710/my-butler"' in prefs, "APP 内置仓库名被误改"
    assert 'GH_REPO_INPUT: \'IUA970710/my-butler\'' in workflow, "CI 注入的 GitHub 仓库被误改"
    assert 'GITEE_REPO_INPUT: \'iua970710/haodong-apk\'' in workflow, "CI 注入的 Gitee 仓库被误改"

    # 2) 本地产物路径与中文文件名：A319 已改名，六处调用方必须一致
    assert '"apk" / "hengxu" / "衡序.apk"' in fetch, "fetch_apk 本地产物路径未锁新值"
    assert '"apk" / "hengxu" / "衡序.apk"' in smoke, "run_smoke 本地产物路径未锁新值"
    assert 'apk/hengxu/衡序.apk' in publish, "Gitee 发布源路径未锁新值"
    assert 'APK_REL = "apk/hengxu/衡序.apk"' in release, "release_local 产物路径未锁新值"
    assert 'default="apk/hengxu/衡序.apk"' in verify, "verify_release 默认路径未锁新值"
    for label, src in (("fetch_apk", fetch), ("publish_gitee", publish), ("release_local", release),
                       ("verify_release", verify), ("run_smoke", smoke)):
        assert '"apk" / "haodong"' not in src and "apk/haodong/昊动.apk" not in src, \
            "%s 仍残留旧本地产物路径" % label

    # 3) 故障注入：任一链上键被改成新名，断言必须变红
    fake_common = common.replace('APK_ASSET_NAME = "haodong.apk"',
                                 'APK_ASSET_NAME = "hengxu.apk"', 1)
    assert 'APK_ASSET_NAME = "haodong.apk"' not in fake_common, "故障注入失效：asset 名改动未被识别"
    fake_fetch = fetch.replace('"apk" / "hengxu" / "衡序.apk"',
                               '"apk" / "haodong" / "昊动.apk"', 1)
    assert '"apk" / "hengxu" / "衡序.apk"' not in fake_fetch, "故障注入失效：本地路径回退未被识别"

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提醒卡三版审稿预览：临时改真实源码令牌/字号/开关 → Roborazzi 渲染 → 出图 → 恢复。

铁律：预览必须代码同源。这里改的就是本地真源码，渲染的就是 HomeCardSnapshotTest
的真实 LocalTaskCard，绝非手绘假图。全程本地：不推云、不触发 CI、不出包。
渲染完 try/finally 恢复源文件，绝不残留改造。

用法：
  python tools/render_taskcard_preview_variants.py
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"
SHOTS = ROOT / "docs" / "design" / "screenshots"
SRC_PNG = SHOTS / "HomeCard_task.png"
DELIVER = Path("C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/审稿_提醒卡三版_20261210d")
SCREENS = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
TOKENS = ROOT / "app/app/src/main/java/com/example/butler/ui/HomeCardTokens.kt"
TESTFILE = ROOT / "app/app/src/test/java/com/example/butler/ui/HomeCardSnapshotTest.kt"
BAK = ROOT / ".workbuddy/taskcard_variant_backup_20261210"

# ===== 当前真实源码原文（须逐字匹配，否则替换失败即报错中止）=====
ORIG_TITLE = "Text(task.name, fontSize = 21.sp,"
ORIG_TIME = "Text(task.time, fontSize = 28.sp, fontWeight = FontWeight(500), color = cs.primary)"
ORIG_PAD = "Column(Modifier.padding(10.dp, 10.dp)) {"
ORIG_GAPS = """    val TaskTitleToTimeGap = 4.dp
    val TaskTimeToDueGap = 4.dp
    val TaskDueToNoteGap = 4.dp
    val TaskToActionGap = 0.dp
    // A178（2026-12-10 用户选 B 版）：lift 16→20、offset 8→12，总高更低且按钮下间隙仍 8dp。
    val TaskActionLift = 20.dp
    val TaskActionOffset = 12.dp"""


def switch_block(w, h, thumb):
    """轨道 w×h、白圆 thumb；垂直居中、右侧留 3dp、圆角各取半。"""
    r = h // 2
    y = (h - thumb) // 2
    ox = w - thumb - y
    tr = thumb // 2
    return ('''                Box(
                    Modifier.width(%d.dp).height(%d.dp)
                        .clip(RoundedCornerShape(%d.dp))
                        .background(if (task.enabled) cs.primary else androidx.compose.ui.graphics.Color(0xFF6B7A76))
                        .clickable { onToggle(task) }
                ) {
                    androidx.compose.foundation.layout.Box(
                        Modifier.size(%d.dp).offset(x = if (task.enabled) %d.dp else 3.dp, y = %d.dp)
                            .clip(RoundedCornerShape(%d.dp))
                            .background(androidx.compose.ui.graphics.Color.White)
                    )
                }''' % (w, h, r, thumb, ox, y, tr))


SWITCH_ORIG = switch_block(48, 26, 22)  # 当前真实 B 版：48×26 白圆22 → y2 ox24 r13 tr11

# 三轮：基于用户认可的 A 版（标题24/绿28/开关48×24/pad10/行距4/4/4）不动。
# 用户要「按钮下边缘间隙加大 + 总高下降」——二者在纯 lift 下同向锁死，
# 故引入按钮上移偏移（文字在左、按钮在右，左右分栏不重叠，A173 已验证模式）：
#   间隙 = 16 - lift + offset；总高 = C + 48 - lift（与 offset 无关）。
LAYOUT_ORIG = '''            val actionLiftPx = with(LocalDensity.current) { t.TaskActionLift.toPx().roundToInt() }
            val actionOffsetPx = with(LocalDensity.current) { t.TaskActionOffset.toPx().roundToInt() }
            Row(
                modifier = Modifier.layout { measurable, constraints ->
                    val placeable = measurable.measure(constraints)
                    layout(placeable.width, placeable.height - actionLiftPx) {
                        placeable.place(0, -actionOffsetPx)
                    }
                },'''


def layout_block(offset):
    return '''            val actionLiftPx = with(LocalDensity.current) { t.TaskActionLift.toPx().roundToInt() }
            val actionOffsetPx = with(LocalDensity.current) { %d.dp.toPx().roundToInt() }
            Row(
                modifier = Modifier.layout { measurable, constraints ->
                    val placeable = measurable.measure(constraints)
                    layout(placeable.width, placeable.height - actionLiftPx) {
                        placeable.place(0, -actionOffsetPx)
                    }
                },''' % offset


VARIANTS = {
    "A": {"title": 22, "time": 28, "sw": (48, 26, 22), "pad": 10, "lift": 18, "offset": 10, "gaps": (4, 4, 4),
          "note": "A稳妥：标题22(缩)/开关48×26(高)/lift18+offset10(下间隙不变8dp)"},
    "B": {"title": 21, "time": 28, "sw": (48, 26, 22), "pad": 10, "lift": 20, "offset": 12, "gaps": (4, 4, 4),
          "note": "B推荐：标题21/开关48×26/lift20+offset12(下间隙不变8dp,总高更低)"},
    "C": {"title": 22, "time": 28, "sw": (48, 28, 22), "pad": 10, "lift": 22, "offset": 14, "gaps": (4, 4, 4),
          "note": "C明显：标题22/开关48×28(原高)/lift22+offset14(下间隙不变8dp,总高最低)"},
}


TEST = ROOT / "app/app/src/test/java/com/example/butler/ui/HomeCardSnapshotTest.kt"
TEST_ORIG_TASK = '''        val task = LocalTask(
            id = "demo", name = "借呗还一万元", time = "08:00",
            category = "居住", enabled = true, advanceDays = 3,
            repeatRule = "monthly_day", monthDay = 13, note = ""
        )'''
TEST_DEMO_TASK = '''        val task = LocalTask(
            id = "demo", name = "老爹生日", time = "09:00",
            category = "居住", enabled = true, advanceDays = 3,
            repeatRule = "yearly", yearMonth = 3, monthDay = 27, note = ""
        )'''


def backup():
    BAK.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SCREENS, BAK / "ScreensHome.kt")
    shutil.copy2(TOKENS, BAK / "HomeCardTokens.kt")
    shutil.copy2(TEST, BAK / "HomeCardSnapshotTest.kt")


def restore():
    shutil.copy2(BAK / "ScreensHome.kt", SCREENS)
    shutil.copy2(BAK / "HomeCardTokens.kt", TOKENS)
    shutil.copy2(BAK / "HomeCardSnapshotTest.kt", TEST)


def apply(cfg):
    # 预览用与用户截图一致的数据（老爹生日/09:00），仅测试夹具，不改产品逻辑。
    t0 = TEST.read_text(encoding="utf-8")
    if TEST_ORIG_TASK in t0:
        t0 = t0.replace(TEST_ORIG_TASK, TEST_DEMO_TASK, 1)
    TEST.write_text(t0, encoding="utf-8")

    s = SCREENS.read_text(encoding="utf-8")
    for old, new in (
        (ORIG_TITLE, "Text(task.name, fontSize = %d.sp," % cfg["title"]),
        (ORIG_TIME, "Text(task.time, fontSize = %d.sp, fontWeight = FontWeight(500), color = cs.primary)" % cfg["time"]),
        (ORIG_PAD, "Column(Modifier.padding(%d.dp, %d.dp)) {" % (cfg["pad"], cfg["pad"])),
        (SWITCH_ORIG, switch_block(*cfg["sw"])),
        (LAYOUT_ORIG, layout_block(cfg["offset"])),
    ):
        if old not in s:
            raise RuntimeError("源码匹配失败，中止（不会残留改造）：\n%s" % old[:120])
        s = s.replace(old, new, 1)
    SCREENS.write_text(s, encoding="utf-8")

    t = TOKENS.read_text(encoding="utf-8")
    if ORIG_GAPS not in t:
        raise RuntimeError("令牌匹配失败，中止")
    g = cfg["gaps"]
    new_gaps = """    val TaskTitleToTimeGap = %d.dp
    val TaskTimeToDueGap = %d.dp
    val TaskDueToNoteGap = %d.dp
    val TaskToActionGap = 0.dp
    val TaskActionLift = %d.dp
    val TaskActionOffset = %d.dp""" % (g[0], g[1], g[2], cfg["lift"], cfg["offset"])
    t = t.replace(ORIG_GAPS, new_gaps, 1)
    TOKENS.write_text(t, encoding="utf-8")


def render(tag):
    env = os.environ.copy()
    env.update({"JAVA_HOME": str(JDK), "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK),
                "PATH": str(JDK / "bin") + os.pathsep + env.get("PATH", "")})
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), ":app:testDebugUnitTest",
           "--tests", "com.example.butler.ui.HomeCardSnapshotTest.fullLocalTaskCard_renderedFromRealCode",
           "-Proborazzi.test.record=true",
           "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
           "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    t0 = time.time()
    print("[render] %s 渲染中..." % tag, flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=600).returncode
    if rc != 0 or not SRC_PNG.is_file():
        print("[render] FAIL %s rc=%d" % (tag, rc))
        return False
    DELIVER.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC_PNG, DELIVER / ("提醒卡_%s.png" % tag))
    from PIL import Image
    h = Image.open(SRC_PNG).size[1]
    print("[render] %s OK 高度=%dpx 耗时=%ds" % (tag, h, int(time.time() - t0)), flush=True)
    return True


def main():
    backup()
    try:
        for tag, cfg in VARIANTS.items():
            restore()
            apply(cfg)
            if not render(tag):
                return 1
    finally:
        restore()
        print("[render] 源码已恢复到原始状态", flush=True)
    print("[render] 三版输出: %s" % DELIVER, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

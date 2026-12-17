#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""整页审稿三版渲染：临时改设计令牌/组件片段 → Roborazzi 渲染整页 → 出图 → 恢复。

用途（2026-12-10）：用户要求两处改动各出三版整页预览：
  组1 stat	A/B/C：统计卡横向排列+放大字体 + 三个功能键区域/字体
  组2 card 	A/B/C：提醒卡删时钟符号+整体缩短+按钮增大
全程本地：不推云、不触发 CI、不出包。渲染完自动恢复源文件到原始状态。

用法：
  python tools/render_fullpage_variants.py stat   # 组1 三版
  python tools/render_fullpage_variants.py card   # 组2 三版
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
TOOLS = ROOT / "tools"
TOOLCHAIN = Path("C:/Users/MyUser/.workbuddy/toolchain")
JDK = TOOLCHAIN / "jdk-17.0.21.1+2"
SDK = TOOLCHAIN / "android" / "sdk"
SHOTS = ROOT / "docs" / "design" / "screenshots"
DELIVER = Path("C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/审稿_整页三版_20261210")

TOKENS = ROOT / "app/app/src/main/java/com/example/butler/ui/HomeCardTokens.kt"
SCREENS = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt"
BACKUP = Path("C:/Users/MyUser/WorkBuddy/2026-11-25-17-37-14/personal-butler/.workbuddy/variant_backup_20261210")

# ===== 令牌原始值（用于字符串替换）=====
ORIG = {
    "StatNumSp": 'const val StatNumSp = 15',
    "StatLabelSp": 'const val StatLabelSp = 9',
    "StatCardPadV": 'val StatCardPadV = 5.dp',
    "StatCardPadBottom": 'val StatCardPadBottom = 3.dp',
    "PrimaryBtnH": 'val PrimaryBtnH = 68.dp',
    "PrimaryBtnRadius": 'val PrimaryBtnRadius = 12.dp',
    "PrimaryBtnGap": 'val PrimaryBtnGap = 12.dp',
    "ActionMinW": 'val ActionMinW = 76.dp',
    "ActionVisibleH": 'val ActionVisibleH = 36.dp',
    "ActionTextSp": 'const val ActionTextSp = 13',
    "ActionRadius": 'val ActionRadius = 10.dp',
}

# 统计卡 StatBlock：原版数字在上标签在下（竖向堆叠）。
STATBLOCK_ORIG = '''    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, fontSize = t.StatNumSp.sp, fontWeight = FontWeight.Bold, color = cs.onPrimaryContainer)
        Text(label, fontSize = t.StatLabelSp.sp, color = cs.onPrimaryContainer)
    }'''

# 时钟行：删掉这段（含前导 Spacer）。
CLOCK_BLOCK = '''            // A151 方案 C：距下次触发还有多少天（独立一行；算不出规则时不渲染）。
            val dueText = daysUntilText(task, now)
            if (dueText.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text("◷ 距下次触发 · $dueText", fontSize = 13.sp,
                    color = cs.primary)
            }
'''

# 组1：统计卡 + 功能键三版（令牌替换 + StatBlock 结构）
STAT_VARIANTS = {
    "A": {
        "tokens": {"StatNumSp": 24, "StatLabelSp": 11, "StatCardPadV": 9, "StatCardPadBottom": 7,
                   "PrimaryBtnH": 64, "PrimaryBtnGap": 12},
        "statblock": '''    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, fontSize = t.StatNumSp.sp, fontWeight = FontWeight.Bold, color = cs.onPrimaryContainer)
        Spacer(Modifier.height(2.dp))
        Text(label, fontSize = t.StatLabelSp.sp, color = cs.onPrimaryContainer)
    }''',
        "note": "A稳妥：数字24sp粗+标签11sp竖向紧凑；按钮64dp",
    },
    "B": {
        "tokens": {"StatNumSp": 26, "StatLabelSp": 12, "StatCardPadV": 10, "StatCardPadBottom": 8,
                   "PrimaryBtnH": 60, "PrimaryBtnGap": 12},
        "statblock": '''    Row(modifier, verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center) {
        Text(label, fontSize = t.StatLabelSp.sp, color = cs.onPrimaryContainer)
        Spacer(Modifier.width(6.dp))
        Text(value, fontSize = t.StatNumSp.sp, fontWeight = FontWeight.Bold, color = cs.onPrimaryContainer)
    }''',
        "note": "B推荐：数字标签同一行横排，26sp粗；按钮60dp",
    },
    "C": {
        "tokens": {"StatNumSp": 28, "StatLabelSp": 13, "StatCardPadV": 8, "StatCardPadBottom": 6,
                   "PrimaryBtnH": 56, "PrimaryBtnGap": 10},
        "statblock": '''    Row(modifier, verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center) {
        Text(value, fontSize = t.StatNumSp.sp, fontWeight = FontWeight.Black, color = cs.onPrimaryContainer)
        Spacer(Modifier.width(8.dp))
        Text(label, fontSize = t.StatLabelSp.sp, color = cs.onPrimaryContainer)
    }''',
        "note": "C激进：数字28sp黑体在前+标签13sp在后；按钮56dp更紧凑",
    },
}

# 组2：提醒卡三版（删时钟 + 缩短 + 按钮增大）
# 改 LocalTaskCard 内 padding / spacer；按钮走 tokens。
CARD_VARIANTS = {
    "A": {
        "tokens": {"ActionMinW": 82, "ActionVisibleH": 38, "ActionTextSp": 14, "ActionRadius": 12},
        "card_pad": ('''            Column(Modifier.padding(12.dp, 12.dp)) {''', '''            Column(Modifier.padding(10.dp, 10.dp)) {'''),
        "note": "A稳妥：删时钟；卡内边距10dp；按钮82x38dp",
    },
    "B": {
        "tokens": {"ActionMinW": 88, "ActionVisibleH": 40, "ActionTextSp": 14, "ActionRadius": 12},
        "card_pad": ('''            Column(Modifier.padding(12.dp, 12.dp)) {''', '''            Column(Modifier.padding(9.dp, 9.dp)) {'''),
        "note": "B推荐：删时钟；卡内边距9dp；按钮88x40dp",
    },
    "C": {
        "tokens": {"ActionMinW": 92, "ActionVisibleH": 42, "ActionTextSp": 15, "ActionRadius": 14},
        "card_pad": ('''            Column(Modifier.padding(12.dp, 12.dp)) {''', '''            Column(Modifier.padding(8.dp, 8.dp)) {'''),
        "note": "C激进：删时钟；卡内边距8dp；按钮92x42dp",
    },
}

# ===== 澄清后新增：开启/关闭开关（Switch）三版 =====
# 用户澄清"按钮增大"指开关轨道+白圆，不是编辑/删除按钮；编辑/删除按钮保持原版 tokens 不动。
SWITCH_ORIG = '''                Box(
                    Modifier.width(42.dp).height(24.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(if (task.enabled) cs.primary else androidx.compose.ui.graphics.Color(0xFF6B7A76))
                        .clickable { onToggle(task) }
                ) {
                    androidx.compose.foundation.layout.Box(
                        Modifier.size(18.dp).offset(x = if (task.enabled) 21.dp else 3.dp, y = 3.dp)
                            .clip(RoundedCornerShape(9.dp))
                            .background(androidx.compose.ui.graphics.Color.White)
                    )
                }'''


def switch_block(w, h, r, thumb, thumbr, ox, oy):
    return '''                Box(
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
                }''' % (w, h, r, thumb, ox, oy, thumbr)


# sw = (轨道宽, 轨道高, 轨道圆角, 白圆直径, 白圆圆角, 开启时x偏移, y偏移)
SWITCH_VARIANTS = {
    "A": {"pad": ('''            Column(Modifier.padding(12.dp, 12.dp)) {''', '''            Column(Modifier.padding(10.dp, 10.dp)) {'''),
          "sw": (48, 28, 14, 22, 11, 23, 3),
          "note": "A稳妥：开关48x28 白圆22；删时钟；卡内边距10dp；编辑/删除按钮原版"},
    "B": {"pad": ('''            Column(Modifier.padding(12.dp, 12.dp)) {''', '''            Column(Modifier.padding(9.dp, 9.dp)) {'''),
          "sw": (54, 32, 16, 26, 13, 25, 3),
          "note": "B推荐：开关54x32 白圆26；删时钟；卡内边距9dp；编辑/删除按钮原版"},
    "C": {"pad": ('''            Column(Modifier.padding(12.dp, 12.dp)) {''', '''            Column(Modifier.padding(8.dp, 8.dp)) {'''),
          "sw": (60, 36, 18, 30, 15, 27, 3),
          "note": "C激进：开关60x36 白圆30；删时钟；卡内边距8dp；编辑/删除按钮原版"},
}


def restore():
    shutil.copy(BACKUP / "HomeCardTokens.kt", TOKENS)
    shutil.copy(BACKUP / "ScreensHome.kt", SCREENS)


def apply_tokens(values: dict):
    s = TOKENS.read_text(encoding="utf-8")
    for key, val in values.items():
        orig = ORIG[key]
        if key.endswith("Sp"):
            new = 'const val %s = %s' % (key, val)
        else:
            new = 'val %s = %s.dp' % (key, val)
        if orig not in s:
            print("[render] WARN token 原值未找到: %s (%s)" % (key, orig))
        s = s.replace(orig, new)
    TOKENS.write_text(s, encoding="utf-8")


def apply_statblock(screens_text: str, new_block: str) -> str:
    if STATBLOCK_ORIG not in screens_text:
        print("[render] WARN StatBlock 原块未找到")
    return screens_text.replace(STATBLOCK_ORIG, new_block)


def apply_card_shorten(screens_text: str, pad_oldnew) -> str:
    s = screens_text.replace(CLOCK_BLOCK, "")  # 删时钟行
    s = s.replace(pad_oldnew[0], pad_oldnew[1])
    return s


def apply_switch(screens_text: str, sw) -> str:
    if SWITCH_ORIG not in screens_text:
        print("[render] WARN 开关原块未找到")
    return screens_text.replace(SWITCH_ORIG, switch_block(*sw))


def render(tag: str) -> bool:
    env = os.environ.copy()
    env.update({
        "JAVA_HOME": str(JDK), "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK),
        "PATH": str(JDK / "bin") + os.pathsep + env.get("PATH", ""),
    })
    gradlew = APP / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), ":app:testDebugUnitTest",
           "--tests", "com.example.butler.ui.HomeFullPageSnapshotTest",
           "--no-daemon", "--build-cache", "-Proborazzi.test.record=true",
           "-PgithubToken=", "-PgithubRepo=IUA970710/my-butler",
           "-PgiteeToken=", "-PgiteeRepo=iua970710/haodong-apk"]
    t0 = time.time()
    print("[render] %s 开始渲染..." % tag, flush=True)
    rc = subprocess.run(cmd, cwd=str(APP), env=env, timeout=600).returncode
    print("[render] %s rc=%d 耗时=%ds" % (tag, rc, int(time.time() - t0)), flush=True)
    if rc != 0:
        return False
    src = SHOTS / "HomeFullPage.png"
    if not src.is_file():
        print("[render] FAIL 未生成 PNG")
        return False
    DELIVER.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, DELIVER / ("%s.png" % tag))
    print("[render] -> %s.png" % tag, flush=True)
    return True


def main(group: str):
    # 2026-12-10 v74 事故：--help / 无参数 / 非法 group 曾落进下方 else 分支，
    # 但 finally 无条件 restore() 把当时正在改的源码回滚成旧备份，导致逐项重建数分钟。
    # 修复：非法参数在任何文件操作之前直接返回，绝不进入 try/finally 的恢复流程。
    valid = ("stat", "card", "switch")
    if group not in valid:
        print("usage: render_fullpage_variants.py stat|card|switch")
        return 2
    if not BACKUP.is_dir():
        BACKUP.mkdir(parents=True)
        shutil.copy(TOKENS, BACKUP / "HomeCardTokens.kt")
        shutil.copy(SCREENS, BACKUP / "ScreensHome.kt")
    try:
        if group == "stat":
            for v, cfg in STAT_VARIANTS.items():
                restore()
                apply_tokens(cfg["tokens"])
                s = SCREENS.read_text(encoding="utf-8")
                s = apply_statblock(s, cfg["statblock"])
                SCREENS.write_text(s, encoding="utf-8")
                if not render("stat_%s" % v):
                    return 1
        elif group == "card":
            for v, cfg in CARD_VARIANTS.items():
                restore()
                apply_tokens(cfg["tokens"])
                s = SCREENS.read_text(encoding="utf-8")
                s = apply_card_shorten(s, cfg["card_pad"])
                SCREENS.write_text(s, encoding="utf-8")
                if not render("card_%s" % v):
                    return 1
        elif group == "switch":
            for v, cfg in SWITCH_VARIANTS.items():
                restore()
                s = SCREENS.read_text(encoding="utf-8")
                s = apply_card_shorten(s, cfg["pad"])
                s = apply_switch(s, cfg["sw"])
                SCREENS.write_text(s, encoding="utf-8")
                if not render("switch_%s" % v):
                    return 1
    finally:
        restore()
        print("[render] 源文件已恢复到原始状态", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))

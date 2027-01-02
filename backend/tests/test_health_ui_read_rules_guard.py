# -*- coding: utf-8 -*-
"""A378 P1 小米运动健康心率日页可见文本解析底座守卫；仅纯规则+合成测试，尚未接无障碍/真机自动采集/存储/发布。"""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/"app/app/src"
H=APP/"main/java/com/example/butler/health"
def _s(p): return p.read_text(encoding="utf-8")

def test_mi_heart_ui_parser_is_pure_requires_all_anchors_and_never_estimates():
    r=_s(H/"MiHealthUiRules.kt")
    for token in ('object MiHealthUiRules','data class TextNode(val text: String, val left: Int, val top: Int, val right: Int, val bottom: Int)','const val SOURCE_HEART_DAY = "MI_HEALTH_UI_HEART_DAY"','private const val MAX_BPM = 300','label(nodes, "心率")','label(nodes, "今日概览")','for (tab in listOf("日", "周", "月"))','it.bottom <= overview.top && it.top > title.bottom','hits.singleOrNull()','candidates.minOfOrNull','return nearest.singleOrNull()?.second','val avg = bpmValueAbove(nodes, avgLabel) ?: return Outcome(error = "缺少唯一且无歧义的平均心率值")','val resting = bpmValueAbove(nodes, restingLabel) ?: return Outcome(error = "缺少唯一且无歧义的静息心率值")','if (avg !in min..max) return Outcome(error = "平均心率不在所显示今日范围内，界面不一致不导入")','return Outcome(summary = HeartDaySummary(stamp, top, min, max, avg, resting))'):
        assert token in r, f"UI纯解析缺完整性/歧义拒绝/不猜值：{token}"
    for forbidden in ("android.","Context","AccessibilityService","SharedPreferences","HealthStore","FitCyclingImporter","Http","Socket","Notification","AlarmManager","WorkoutCalorie","70.0","parseDouble","toDoubleOrNull","runCatching","coerce"):
        assert forbidden not in r, f"当前纯解析底座不得接系统/存储/网络或静默修正：{forbidden}"

def test_sleep_detail_parser_is_strict_about_visible_units_bounds_ambiguity_and_no_raw_series():
    r=_s(H/"MiHealthUiRules.kt")
    for token in ('data class SleepPhase(val percent: BigDecimal, val hours: Int, val minutes: Int)','data class SleepDetailSnapshot(val awakeCount: Int, val awakeMinutes: Int, val rem: SleepPhase, val light: SleepPhase, val deep: SleepPhase, val efficiencyPercent: BigDecimal','const val SOURCE_SLEEP_DETAIL = "MI_HEALTH_UI_SLEEP_DETAIL"','fun parseSleepDetail(nodes: List<TextNode>): SleepOutcome','label(nodes, "清醒")','phase(nodes, "快速眼动")','phase(nodes, "浅睡")','phase(nodes, "深睡")','label(nodes, "睡眠效率")','it.second == "小时"','it.second == "分钟"','it.second == "次"','if (total <= 0 || total > 1440) return SleepOutcome(error = "分期总时长不在1..1440分钟内，拒绝导入")','return SleepOutcome(detail = SleepDetailSnapshot'):
        assert token in r, f"睡眠详情纯解析缺字段/单位/范围拒绝：{token}"
    for forbidden in ("android.","Context","AccessibilityService","SharedPreferences","HealthStore","Http","Socket","runCatching","coerceAtLeast","epoch","PPG","accelerometer"):
        assert forbidden not in r, f"不得越界采集原始序列或静默修正：{forbidden}"

def test_sleep_overview_classifies_only_wearable_source_and_never_stores_raw_device_name():
    r=_s(H/"MiHealthUiRules.kt")
    for token in ('enum class SleepSourceKind { XIAOMI_BAND }','data class SleepDayOverview(val dateLabel: String, val totalMinutes: Int, val sourceKind: SleepSourceKind','const val SOURCE_SLEEP_OVERVIEW = "MI_HEALTH_UI_SLEEP_OVERVIEW"','private val BAND_SOURCE = Regex("^小米手环[ ]?[0-9A-Za-z]{1,12}$")','fun parseSleepDayOverview(nodes: List<TextNode>): SleepOverviewOutcome','label(nodes, "全天睡眠")','for (stage in listOf("深睡", "浅睡", "快速眼动", "清醒"))','durationBelow(nodes, today, "小时")','durationBelow(nodes, today, "分钟")','if (h !in 0..24 || m !in 0..59 || h * 60 + m <= 0)','label(nodes, "数据来源：")','else -> return SleepOverviewOutcome(error = "当前记录来源不是可确认的小米手环，不归为手环分期")','return SleepOverviewOutcome(overview = SleepDayOverview(date, h * 60 + m, kind))'):
        assert token in r, f"睡眠顶部解析缺日期/时长/来源类别或拒绝：{token}"
    assert 'SleepDayOverview(date, h * 60 + m, kind)' in r and 'rawSource' not in r[r.index('return SleepOverviewOutcome(overview = SleepDayOverview'):], "概要对象不得保留原始设备名/账号"

def test_ui_parser_tests_are_synthetic_and_cover_failure_modes():
    t=_s(APP/"test/java/com/example/butler/health/MiHealthUiRulesTest.kt")
    for name in ("completeVisibleHeartDayFieldsAreParsedFromTextAndBoundsWithoutRawSamples","incompleteAmbiguousOrWrongPageNeverReturnsPartialSummary","malformedImpossibleOrInconsistentDisplayedValuesAreRejectedNotCoerced"):
        assert name in t
    assert "明显合成的界面定位夹具" in t
    for name in ("wornSleepDetailParsesStagePercentagesDurationsAndEfficiencyOnlyFromVisibleText","sleepDetailMissingAmbiguousOrWrongUnitsNeverReturnsPartialData","sleepDetailInvalidNumericsOutOfRangeOrOverOneDayAreRejected","wearableSleepOverviewParsesVisibleDateTotalDurationAndSourceClassOnly","phoneSourceMissingStageOrInvalidDurationNeverPromotedToWearableSleep"):
        assert name in t
    for forbidden in ("/sdcard","private-health-raw","com.mi.health","uiautomator","FitReader"):
        assert forbidden not in t

def test_mi_health_capture_reuses_single_accessibility_service_and_stays_isolated_read_only_local():
    bridge=_s(H/"MiHealthReadService.kt");auto=_s(APP/"main/java/com/example/butler/autobook/AutoBookService.kt");cap=_s(H/"MiHealthUiReadCapture.kt");mf=_s(APP/"main/AndroidManifest.xml");ui=_s(APP/"main/java/com/example/butler/ui/WorkoutPlanScreen.kt")+_s(APP/"main/java/com/example/butler/presentation/health/WorkoutPlanControllers.kt")
    # 用户2026-12-31要求合并两个无障碍开关：只保留AutoBookService，健康仅复用事件并先隔离返回。
    assert not (APP/"main/res/xml/mi_health_read_service.xml").exists()
    assert 'MiHealthReadService' not in mf and '.AutoBookService' in mf
    assert 'object MiHealthReadBridge' in bridge and 'AccessibilityService' in bridge
    for token in ('event?.packageName?.toString() != "com.mi.health"','!MiHealthUiReadCapture.isOptedIn(service)','root.packageName?.toString() != "com.mi.health"','MiHealthUiReadCapture.ingest(service.applicationContext, nodes, now)','now - lastAt < 1200L'):
        assert token in bridge, f"健康只读桥缺包/授权/节流门：{token}"
    for forbidden in ('performGlobalAction','performAction','dispatchGesture','takeScreenshot','getWindows','getSharedPreferences','File(','Http','AutoBookStore'):
        assert forbidden not in bridge, f"健康桥越权或串自动记账：{forbidden}"
    hook='if (com.example.butler.health.MiHealthReadBridge.handle(this, event)) return'
    assert hook in auto and auto.index(hook)<auto.index('syncMealTestOverlay()',auto.index('override fun onAccessibilityEvent'))
    for token in ('private const val OPT_IN = "mi_health_ui_read_opt_in_v1"','getBoolean(OPT_IN, false)','if (!isOptedIn(c)) return false','private const val PREFS = "butler_health_v1"','AutoBookService.isEnabled(c)','SleepSourceKind.XIAOMI_BAND.name'):
        assert token in cap, f"本地捕获缺默认关/只读状态/来源确认/界额：{token}"
    for forbidden in ('butler_health_v2','AutoTxn','AssetStore','CloudSync','putStringSet("enabled','Settings.Secure.putString','WRITE_SECURE_SETTINGS'):
        assert forbidden not in cap
    for token in ('MiHealthUiReadCapture.setOptedIn(ctx, !uiReadOptIn)','Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)','workout_ui_read_toggle','workout_ui_read_settings','非逐点原始流','界面分期汇总，非原始逐点','只需一个无障碍开关'):
        assert token in ui, f"UI缺显式授权/系统设置/来源说明：{token}"
    t=_s(APP/"test/java/com/example/butler/health/MiHealthUiReadCaptureTest.kt")
    assert 'captureDefaultsOffThenOnlyOptInBandOverviewAndMatchingDetailPersistLocally' in t and '/sdcard' not in t


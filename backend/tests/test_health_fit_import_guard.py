# -*- coding: utf-8 -*-
"""A378 P4 iGPSPORT FIT文件用户主动导入的源码契约守卫；行为主证FitCyclingImporterTest/ManualCyclingLogTest/WorkoutPlanUiTest。未实现自动采集或新APK真机验收。"""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/"app/app/src"
HEALTH=APP/"main/java/com/example/butler/health"
UI=APP/"main/java/com/example/butler/ui"
TESTS=APP/"test/java/com/example/butler"
def _s(p): return p.read_text(encoding="utf-8")

def test_fit_parser_is_bounded_checks_integrity_and_extracts_only_explicit_session_summary():
    p=_s(HEALTH/"FitCyclingImporter.kt")
    for token in ("const val MAX_BYTES = 4 * 1024 * 1024",'bytes[8]!=',"crc16(bytes,0,12)!=u16(bytes,12)","crc16(bytes,0,hs+ds)!=u16(bytes,hs+ds)","crc = if((crc and 1)!=0) (crc ushr 1) xor 0xA001 else crc ushr 1","if(pos!=end",'if(g==18)',"if(session!=null)", "if(sport==null||sport!=2L)","if(!little)","rawTimer/1000.0/60.0","rawKm/100000.0","IGPSPORT_FIT","MessageDigest.getInstance(\"SHA-256\")","if(!duration.isFinite()||duration<=0.0||duration>1440.0)","if(start<=0L||start>nowMs)","if(km!=null&&( !km.isFinite()||km>1000.0))"):
        assert token in p, f"FIT解析边界缺失：{token}"
    for forbidden in ("HttpURLConnection","okhttp","Socket(","Context","SharedPreferences","AlarmManager","Notification","WorkoutCalorie","position_lat","position_long","temperature","device_info","serial_number"):
        assert forbidden not in p, f"解析器越界读/传原始序列或猜公式：{forbidden}"
    assert "data class ParsedRide(" in p and "val samples: List<RideSample> = emptyList()" in p
    for token in ("if (rawRecords.size >= 50_000)", "val samples = rawRecords.mapNotNull", "it in 20..300", "it in 0..300", "it in 0..5000", "不读取经纬度", "m[3]?.toInt()", "m[4]?.toInt()", "m[7]?.toInt()"):
        assert token in p, f"FIT有界逐点/仅数值字段契约缺：{token}"

def test_store_only_adds_checked_device_ride_keeps_identity_and_old_manual_apis_untouched():
    s=_s(HEALTH/"HealthStore.kt"); a=s.index("fun importDeviceCyclingLogChecked("); b=s.index("/** 只撤销用户手动补录的骑行",a);seg=s[a:b]
    for token in ('v.source != "IGPSPORT_FIT"','v.type != WorkoutType.CYCLING','!v.id.matches(Regex("^igpsport-fit-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9a-f]{16}$"))','v.ts <= 0L || v.ts > System.currentTimeMillis()','v.sets != 0 || v.reps != 0 || v.weightKg != null','v.durationMin <= 0.0 || v.durationMin > 1440.0','v.distanceKm > 1000.0','v.kcal > 100000.0','WorkoutPlanRules.storedLocalDate(v) != dayKey(v.ts)','if (rows.any { it.firstOrNull() == v.id }) return@synchronized HealthWriteResult.OK','if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED','commitRows(ctx, KEY_WORKOUT_LOGS, rows)'):
        assert token in seg, f"文件导入检查式写缺：{token}"
    for forbidden in ("saveRows(","rows.clear(","AutoTxn","AssetStore"):
        assert forbidden not in seg, f"导入不得绕过提交/越权：{forbidden}"
    code="\n".join(l for l in _s(HEALTH/"DailyEnergyRules.kt").splitlines() if not l.lstrip().startswith(("//","*","/*")))
    assert '"IGPSPORT", "IGPSPORT_FIT", "DEVICE_REPORTED", "REPORTED" -> WorkoutEnergySourceKind.REPORTED_DEVICE' in code
    assert 'fun removeImportedCyclingLogChecked(ctx: Context, id: String)' in s
    ra=s.index("fun removeImportedCyclingLogChecked(");rb=s.index("// ---- device_vitals ----",ra);rem=s[ra:rb]
    for token in ('Regex("^igpsport-fit-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9a-f]{16}$")','if (matches.size != 1) return@synchronized HealthWriteResult.FAILED','raw.getOrNull(9) != "IGPSPORT_FIT" || raw.getOrNull(2) != WorkoutType.CYCLING.name','rows.removeAt(index)','commitRows(ctx, KEY_WORKOUT_LOGS, rows)'):
        assert token in rem, f"误导入移除缺身份/来源/提交校验：{token}"
    for forbidden in ("saveRows(","rows.clear(","removeAt(0)","MediaStore","deleteDocument","File("):
        assert forbidden not in rem, f"导入撤销不得动原文件/绕过提交/误删他行：{forbidden}"
    rules=_s(HEALTH/"WorkoutPlanRules.kt")
    assert 'log.source == "IGPSPORT_FIT"' in rules and 'log.id.startsWith("igpsport-fit-")' in rules

def test_ui_is_explicit_user_picked_read_only_and_leaves_automatic_device_collection_gray():
    u=(_s(UI/"WorkoutPlanScreen.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/WorkoutPlanControllers.kt"))
    for token in ('ActivityResultContracts.OpenDocument()','fitPicker.launch(arrayOf("*" + "/" + "*"))','ctx.contentResolver.openInputStream(uri)','total > FitCyclingImporter.MAX_BYTES','val fit = FitCyclingImporter.inspect(bytes, now)','HealthStore.importDeviceCyclingLogChecked(ctx, FitCyclingImporter.logFor(parsed), parsed.samples)','只读汇总+逐点，不自动同步','设备上报 · 非公式估算','不读不存GPS经纬度或设备名','只存本机逐点时间/距离/心率/踏频/功率','移除本机记录不会删除原FIT文件','移除这条导入骑行记录','移除这条FIT导入记录？','只移除本机健康账本中这次文件导入的骑行汇总，不删除或修改手机里的原FIT文件，不影响训练计划、手动骑行、其它导入或财务。移除后再次选择同一文件可重新导入。','手机里的原FIT文件未改动','App自动采集尚未开放'):
        assert token in u, f"FIT真实导入入口缺用户主动/有界只读/来源诚实说明：{token}"
    for forbidden in ("takePersistableUriPermission","FLAG_GRANT_WRITE_URI_PERMISSION","openOutputStream","deleteDocument","MediaStore","READ_EXTERNAL_STORAGE","MANAGE_EXTERNAL_STORAGE","File("):
        assert forbidden not in u, f"不得广泛读存储/改原文件：{forbidden}"
    m=_s(APP/"main/AndroidManifest.xml")
    assert not any(x in m for x in ("READ_EXTERNAL_STORAGE","WRITE_EXTERNAL_STORAGE","MANAGE_EXTERNAL_STORAGE")), "FIT选择不得添加共享存储权限"
    c=(_s(UI/"ScreensCategory.kt") + _s(ROOT/"app/app/src/main/java/com/example/butler/presentation/health/HealthBodyController.kt"))
    assert 'HubItem("骑", "骑行自动接入 · 手环", "iGPSPORT仍为只读探底 · 手环到货实测，未入账", badge = "规划中", enabled = false)' in c

def test_behavior_and_picker_tests_exist():
    p=_s(TESTS/"health/FitCyclingImporterTest.kt")
    for name in ("validCyclingSummaryExtractsStableHashUnitsAndLocalDateWithoutRawSamples","corruptCrcTruncationOrTrailingBytesNeverImport","nonCyclingFutureZeroDurationOrMultipleSessionsAreRejectedNotLabelledAsRides"):
        assert name in p
    s=_s(TESTS/"health/ManualCyclingLogTest.kt");assert "checkedFitImportIsDeviceReportedIdempotentNeverOverwritesAndNotManualUndo" in s;assert "removeImportedCyclingLogChecked" in s
    assert "importedFitSummaryRequiresExplicitConfirmationToRemoveOnlyLedgerRecordAndCanBeReimported" in _s(TESTS/"ui/WorkoutPlanUiTest.kt")
    u=_s(TESTS/"ui/WorkoutPlanUiTest.kt")
    for token in ("explicitFitImportButtonOpensReadOnlySystemChooserWithoutTouchingLogs","Intent.ACTION_OPEN_DOCUMENT","LocalActivityResultRegistryOwner provides composeRule.activity"):
        assert token in u, f"缺真实选择器/注册表宿主测试：{token}"
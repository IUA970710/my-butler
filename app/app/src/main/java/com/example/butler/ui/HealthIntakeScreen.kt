package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.LocalAppDark
import com.example.butler.autobook.AutoBookStore
import com.example.butler.health.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.math.BigDecimal
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

/** P2 摄入总账：真实餐饮支出只读列待办，逐单填写四项确认精校；不估算、不写财务。 */
@Composable
fun HealthIntakeScreen(onBack: () -> Unit) {
    val ctx = LocalContext.current
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    val pal = HealthNutritionTokens.palette(dark)
    var revision by remember { mutableStateOf(0) }
    var selectedDay by rememberSaveable { mutableStateOf(HealthStore.dayKey(System.currentTimeMillis())) }
    var editing by remember { mutableStateOf<IntakeMealRow?>(null) }
    var quickOpen by remember { mutableStateOf(false) }
    var quickNotice by remember { mutableStateOf<String?>(null) }
    val entries = remember(revision) { HealthStore.mealEntries(ctx) }
    val orders = remember(revision) { HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), HealthStore.mealPortions(ctx)) }
    val rows = remember(orders, entries) { HealthMealSources.bind(orders, entries) }
    val dayRows = rows.filter { HealthStore.dayKey(it.order.ts) == selectedDay }
    val activeIds = orders.map { it.txnId }.toSet()
    val dayEntries = entries.filter { HealthStore.dayKey(it.ts) == selectedDay }
    // 财务撤销/超500笔淘汰后，交易不再出现在有效支出源：营养事实保留供审计，但不计入总账且仍可撤销。
    val orphanEntries = dayEntries.filter { it.txnId != null && it.txnId !in activeIds }
    val countableEntries = dayEntries.filter { it.txnId == null || it.txnId in activeIds }
    val targets = remember(revision) { HealthStore.dailyTargets(ctx) }
    val summary = HealthIntakeRules.summarize(selectedDay, countableEntries, targets)
    val energyRecord = remember(revision, selectedDay, summary) { DailyEnergyRules.summarize(selectedDay, summary, HealthStore.workoutLogs(ctx).filter { WorkoutPlanRules.storedLocalDate(it) == selectedDay }) }
    // 每日净平衡只读身体档案与当天已记录摄入：缺项保持未知，不写财务/训练/目标任何数据。
    val bodyProfile = HealthStore.bodyProfile(ctx)
    val intakeKcal = if (summary.isComplete) summary.totals?.kcal?.takeIf { it.isFinite() && it >= 0.0 } else null
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp))
            AppBackButton(onBack = onBack)
            Spacer(Modifier.height(2.dp))
            Text("摄入总账与精校", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(3.dp))
            Text("外卖真实支出逐单填写 · 仅存本机 · 不改财务账", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(8.dp))
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Text("‹ 前一天", Modifier.testTag("intake_prev_day").clickable { selectedDay = shiftDay(selectedDay, -1) }.padding(8.dp), color = pal.accentText, fontWeight = FontWeight.SemiBold)
                Text(selectedDay, Modifier.testTag("intake_day"), fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text("后一天 ›", Modifier.testTag("intake_next_day").clickable { selectedDay = shiftDay(selectedDay, 1) }.padding(8.dp), color = pal.accentText, fontWeight = FontWeight.SemiBold)
            }
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 18.dp)) {
                IntakeSummaryCard(summary, pal, cs)
                Spacer(Modifier.height(9.dp))
                RecordedEnergyCard(energyRecord, pal, cs)
                Spacer(Modifier.height(8.dp))
                DailyBalanceCard(intakeKcal, bodyProfile, pal, cs)
                Spacer(Modifier.height(8.dp))
                HealthOutlinedButton("＋ 记录一份自有食物", { quickOpen = true; quickNotice = null }, Modifier.fillMaxWidth().testTag("intake_quick_food_open"))
                Text("把食物库中你已设好的四项营养按当前时刻记入总账；例如自己常吃的面包。不写财务支出，不伪造品牌或份量。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
                quickNotice?.let { Text(it, fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(top = 4.dp).testTag("intake_quick_notice")) }
                Spacer(Modifier.height(12.dp))
                Text("这一天的餐饮支出明细", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text("只列真实有效的餐饮外卖支出；退款、撤销与其它分类不进入。尚未填写的单不算 0 摄入。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 8.dp))
                if (dayRows.isEmpty()) {
                    Box(Modifier.fillMaxWidth().border(1.dp, pal.cardBorder.copy(alpha = 0.7f), RoundedCornerShape(12.dp)).padding(14.dp)) {
                        Text("这一天没有可精校的餐饮外卖支出。可切换其它日期；这里没有绑定财务单的外卖餐次，可用上方“记录一份自有食物”，或在其它日期的餐次弹层中手动发起公开库估算。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
                    }
                } else Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    for (row in dayRows) key(row.order.txnId) {
                        val usable = row.entry?.let(HealthIntakeRules::isUsable) == true
                        val label = when { usable && HealthIntakeRules.isCalibrated(row.entry!!) -> "已精校"; usable -> "估算 · 非精校"; else -> "待精校" }
                        Column(Modifier.fillMaxWidth().testTag("intake_order_" + row.order.txnId).background(cs.surfaceVariant.copy(alpha = 0.35f), RoundedCornerShape(12.dp))
                            .border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).clickable { editing = row }.padding(12.dp)) {
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                                Text(row.order.shop, Modifier.weight(1f), fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                                Text(label, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = if (label == "已精校") pal.accentText else cs.onSurfaceVariant)
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(row.order.dishName + " · 支出 ¥" + NumberFormat.fixed(row.order.displayAmount, 2), fontSize = 12.sp, color = cs.onSurfaceVariant)
                            if (usable) {
                                val f = row.entry!!.facts
                                Spacer(Modifier.height(4.dp))
                                Text("热量 " + trimNum(f.kcal) + " kcal · 碳水 " + trimNum(f.carbG) + " g · 蛋白质 " + trimNum(f.proteinG) + " g · 脂肪 " + trimNum(f.fatG) + " g", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                            }
                            Spacer(Modifier.height(5.dp))
                            Text(if (row.entry == null) "去填写四项营养 ›" else "修改精校值 ›", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = pal.accentText)
                        }
                    }
                }
                if (orphanEntries.isNotEmpty()) {
                    Spacer(Modifier.height(12.dp))
                    Text("来源已撤销或不在当前账本的营养记录", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                    Text("这些记录不计入当天总账，也不会自动删除；可点开查看，已确认精校可撤销。财务账是否退款/撤销由财务侧为准。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 7.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                        for (e in orphanEntries) key("orphan-" + e.id) {
                            val orphanRow = IntakeMealRow(IntakeMealOrder(e.txnId.orEmpty(), e.ts, e.name.ifBlank { "历史餐次" }, "来源已撤销或不在账本", e.dishKey, 0.0, false), e)
                            Column(Modifier.fillMaxWidth().testTag("intake_orphan_" + e.id).background(cs.surfaceVariant.copy(alpha = 0.35f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).clickable { editing = orphanRow }.padding(12.dp)) {
                                Text(e.name.ifBlank { "历史餐次" }, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                                val undoable = HealthIntakeRules.isUsable(e) && (HealthIntakeRules.isCalibrated(e) || e.precision == NutritionPrecision.ESTIMATED)
                                Text(if (undoable) "来源已失效 · 不计入总账 · 点开可撤销已保存的营养事实 ›" else "来源失效且为异常记录 · 不计入总账 · 仅可查看 ›", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
                            }
                        }
                    }
                }
                Spacer(Modifier.height(10.dp))
                LocalFoot("营养事实只写 butler_health_v1，不改财务流水；未填写的单不冒算热量。")
            }
        }
    }
    if (quickOpen) {
        val foods = remember(quickOpen, revision) { HealthStore.foodLibrary(ctx) }
        HealthBottomSheet(onDismiss = { quickOpen = false }) {
            SheetHandle(pal)
            SheetHeader("记录一份自有食物", { quickOpen = false })
            Text("仅列你自己登记并保存了四项营养的食物。点选即记一份；时间取当前本机时刻，请按实际吃到的份量维护库值。", fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(10.dp))
            if (foods.isEmpty()) Text("食物库为空，请先到“食物 · 补剂 · 达标线”的自有食物页签新增并保存四项营养。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("intake_quick_empty"))
            // 根治 v277 起真机点击「记录一份自有食物」闪退：HealthBottomSheet 外层 Column 已自带 verticalScroll，
            // 这里再嵌套 verticalScroll 会让内层拿到无限最大高度约束，Compose 测量直接抛 IllegalStateException（非空食物库才触发）。
            // 列表随弹层本身滚动即可，不另起第二层滚动容器。
            else Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
                for (f in foods) {
                    val fv = f.facts
                    HealthOutlinedButton(f.name + " · " + trimNum(fv.kcal) + " kcal｜碳" + trimNum(fv.carbG) + " 蛋" + trimNum(fv.proteinG) + " 脂" + trimNum(fv.fatG), {
                        val rr = HealthStore.quickLogFood(ctx, f.id, System.currentTimeMillis())
                        if (rr == HealthWriteResult.OK) { revision++; selectedDay = HealthStore.dayKey(System.currentTimeMillis()); quickOpen = false } else quickNotice = HealthNutritionTokens.writeMessage(rr, "自有食物", "记录")
                    }, Modifier.fillMaxWidth().testTag("intake_quick_food_" + f.id))
                }
            }
        }
        return
    }
    val target = editing
    if (target != null) IntakeEditorSheet(target, dark, allowSave = target.entry?.txnId == null || target.entry?.txnId in activeIds, suggestion = if (target.entry == null) HealthMealSources.reusableCalibration(target.order, entries) else null, onDismiss = { editing = null }, onSave = { draft, now, asEstimate ->
        val base = target.entry ?: HealthMealSources.pendingEntry(target.order)
        val checked = HealthIntakeRules.calibrate(base, draft, now).value
        if (checked == null) "请检查四项营养" else {
            // 公开库估算只能保存为ESTIMATED；必须由用户查看提示后主动确认，不能借精校标签冒充实测。
            val value = if (asEstimate) checked.copy(precision = NutritionPrecision.ESTIMATED, calibratedAt = null) else checked
            val result = when {
                asEstimate && target.entry == null -> HealthStore.createEstimatedMeal(ctx, value)
                asEstimate && target.entry?.precision == NutritionPrecision.ESTIMATED && target.entry.calibratedAt == null -> HealthStore.saveEstimatedMeal(ctx, value)
                !asEstimate && target.entry == null -> HealthStore.createCalibratedMeal(ctx, value)
                !asEstimate && target.entry?.precision == NutritionPrecision.CALIBRATED -> HealthStore.saveCalibratedMeal(ctx, value)
                else -> HealthWriteResult.FAILED
            }
            if (result == HealthWriteResult.OK) { revision++; editing = null; null } else HealthNutritionTokens.writeMessage(result, "摄入总账", if (asEstimate) "保存估算" else "保存")
        }
    }, onDelete = { row ->
        val entry = row.entry
        if (entry == null || !HealthIntakeRules.isUsable(entry)) "当前没有可撤销的营养记录" else {
            val result = if (entry.precision == NutritionPrecision.CALIBRATED) HealthStore.removeCalibratedMeal(ctx, entry.id) else if (entry.precision == NutritionPrecision.ESTIMATED && entry.calibratedAt == null) HealthStore.removeEstimatedMeal(ctx, entry.id) else HealthWriteResult.FAILED
            if (result == HealthWriteResult.OK) { revision++; editing = null; null } else HealthNutritionTokens.writeMessage(result, "摄入总账", "撤销")
        }
    })
}



@Composable
private fun RecordedEnergyCard(e: DailyEnergyRecord, pal: HealthNutritionPalette, cs: ColorScheme) {
    val intake = when (e.intakeStatus) {
        EnergyRecordStatus.KNOWN -> "已记录摄入：" + trimNum(e.recordedIntakeKcal ?: 0.0) + " kcal（仅来自已保存餐次）"
        EnergyRecordStatus.NO_RECORDS -> "已记录摄入：没有有效餐次记录（未知，不当作 0 摄入）"
        EnergyRecordStatus.INCOMPLETE -> "已记录摄入：记录不完整或来源已失效（未知，不采用部分合计）"
    }
    val activity = when (e.activityStatus) {
        EnergyRecordStatus.KNOWN -> "已记录活动消耗：" + trimNum(e.recordedActivityKcal ?: 0.0) + " kcal" + if (e.estimatedActivityCount > 0) "（其中公式估算 " + trimNum(e.estimatedActivityKcal) + " kcal、" + e.estimatedActivityCount + " 条，其他为上报名义值；不是全天消耗）" else "（均来自上报或手动记录，非本应用公式估算；不是全天消耗）"
        EnergyRecordStatus.NO_RECORDS -> "已记录活动消耗：没有训练/骑行消耗记录（未知，不当作 0 消耗）"
        EnergyRecordStatus.INCOMPLETE -> if (e.reportedActivityKcal + e.estimatedActivityKcal > 0.0) "已记录活动消耗：不完整，仅知部分 " + trimNum(e.reportedActivityKcal + e.estimatedActivityKcal) + " kcal，另有 " + e.missingActivityKcalCount + " 条缺有效热量或来源不支持；不当作完整总消耗" else "已记录活动消耗：有 " + e.missingActivityKcalCount + " 条记录缺有效热量或来源不支持，无法汇总（不当作 0）"
    }
    val diff = e.intakeMinusRecordedActivityKcal?.let { "已记录摄入 − 已记录活动消耗 = " + trimNum(it) + " kcal" } ?: "记录尚不完整，不计算摄入与活动差值。"
    Column(Modifier.fillMaxWidth().testTag("daily_energy_card").background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(12.dp)) {
        Text("每日已记录摄入与活动消耗", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(4.dp))
        Text(intake, fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurface, modifier = Modifier.testTag("daily_energy_intake"))
        Spacer(Modifier.height(2.dp))
        Text(activity, fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurface, modifier = Modifier.testTag("daily_energy_activity"))
        Spacer(Modifier.height(3.dp))
        Text(diff, fontSize = 12.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium, color = pal.accentText, modifier = Modifier.testTag("daily_energy_diff"))
        Spacer(Modifier.height(3.dp))
        Text(e.note, fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant)
    }
}

/**
 * A378 P2 每日净平衡卡（只读）：按公开公式估算基础代谢/每日总消耗/净平衡。
 * 缺体重、身高、年龄、性别、体脂率或当天摄入不完整时一律显示未知，不按 0 计算，也不推测填充；
 * 只读身体档案与已保存餐次，不写财务、训练或目标任何数据。
 */
@Composable
private fun DailyBalanceCard(intakeKcal: Double?, profile: BodyProfile, pal: HealthNutritionPalette, cs: ColorScheme) {
    val age = BodyMetrics.ageAt(profile.birthDate, Calendar.getInstance())
    val sex = when (profile.sex) {
        "男" -> BiologicalSex.MALE
        "女" -> BiologicalSex.FEMALE
        else -> BiologicalSex.UNKNOWN
    }
    val level = when (profile.activityLevel) {
        "轻度活动" -> ActivityLevel.LIGHT
        "中等活动" -> ActivityLevel.MODERATE
        "高活动" -> ActivityLevel.ACTIVE
        else -> ActivityLevel.SEDENTARY
    }
    val bmr = HealthMetabolismRules.basalMetabolicRate(
        HealthMetabolismRules.BmrInput(profile.weightKg, profile.heightCm, age, sex, profile.bodyFatPct)
    )
    val balance = HealthMetabolismRules.dailyBalance(
        HealthMetabolismRules.BalanceInput(intakeKcal, bmr.kcal, level, null)
    )
    val bmrKcal = bmr.kcal
    val tdeeKcal = balance.tdeeKcal
    val netKcal = balance.netKcal
    val levelNote = if (profile.activityLevel.isNullOrBlank()) " · 身体档案未设置活动水平，按久坐保守估算" else ""
    Column(Modifier.fillMaxWidth().testTag("intake_balance_card").background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(12.dp)) {
        Text("每日净平衡（估算）", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(4.dp))
        Text(
            if (intakeKcal != null) "已记录摄入：" + NumberFormat.fixed(intakeKcal, 1) + " kcal（仅来自已保存餐次）"
            else "已记录摄入：未知（没有完整餐次记录，不当作 0 摄入）",
            fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurface, modifier = Modifier.testTag("intake_balance_intake")
        )
        Spacer(Modifier.height(3.dp))
        if (bmr.status == HealthMetabolismRules.BmrStatus.KNOWN && bmrKcal != null) {
            Text("基础代谢：" + NumberFormat.fixed(bmrKcal, 1) + " kcal（" + bmr.formula + " 公式估算）",
                fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurface, modifier = Modifier.testTag("intake_balance_bmr"))
        } else {
            Text("基础代谢未知：" + bmr.reason, fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurface,
                modifier = Modifier.testTag("intake_balance_bmr"))
        }
        Spacer(Modifier.height(3.dp))
        Text("活动水平：" + level.label + "（系数 " + trimNum(level.factor) + "）" + levelNote,
            fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("intake_balance_level"))
        Spacer(Modifier.height(3.dp))
        if (tdeeKcal != null) {
            Text("每日总消耗估算：" + NumberFormat.fixed(tdeeKcal, 1) + " kcal（基础代谢 × 活动系数）",
                fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurface, modifier = Modifier.testTag("intake_balance_tdee"))
        } else {
            Text("每日总消耗估算：未知（缺基础代谢所需数据）", fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant,
                modifier = Modifier.testTag("intake_balance_tdee"))
        }
        Spacer(Modifier.height(3.dp))
        if (netKcal != null) {
            Text("净平衡：" + NumberFormat.fixed(netKcal, 1) + " kcal", fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
                color = pal.accentText, modifier = Modifier.testTag("intake_balance_net"))
        } else {
            Text("净平衡：未知（缺当天摄入或基础代谢数据）", fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
                color = cs.onSurfaceVariant, modifier = Modifier.testTag("intake_balance_net"))
        }
        Text("净平衡 = 已记录摄入 − 估算总消耗；已单独记录的训练消耗见每日能量卡，不重复叠加。",
            fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp).testTag("intake_balance_net_formula"))
        Text(balance.note, fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp))
        Spacer(Modifier.height(3.dp))
        Text(
            if (bmr.formula.isNotBlank()) "公式来源：" + bmr.formula + "（有体脂率用 Katch-McArdle，否则用 Mifflin-St Jeor）"
            else "公式来源：有体脂率用 Katch-McArdle，否则用 Mifflin-St Jeor（关键数据缺失，暂无法代入公式）",
            fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("intake_balance_formula")
        )
        Text(HealthMetabolismRules.EXPLANATION, fontSize = 10.5.sp, lineHeight = 15.sp, color = cs.onSurfaceVariant,
            modifier = Modifier.padding(top = 3.dp).testTag("intake_balance_explanation"))
        Text("这只是能量估算参考，不是医疗诊断，也不是热量缺口处方；如有健康需求请咨询专业人士。",
            fontSize = 10.5.sp, lineHeight = 15.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp).testTag("intake_balance_disclaimer"))
    }
}

@Composable
private fun IntakeSummaryCard(summary: DailyIntakeSummary, pal: HealthNutritionPalette, cs: ColorScheme) {
    Column(Modifier.fillMaxWidth().background(cs.surfaceVariant.copy(alpha = 0.35f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(12.dp)) {
        Text("每日摄入总账", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(5.dp))
        val t = summary.totals
        when {
            t == null -> Text("暂无有效营养记录：摄入未知，不按 0 计算，也不判断吃多或吃少。", fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("intake_unknown"))
            summary.excludedCount > 0 -> Text("有 " + summary.excludedCount + " 条餐次尚未填写或数据异常：总量与达标状态均未知，不判断吃多或吃少。", fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("intake_unknown"))
            else -> {
                for (n in nutrientRows(t)) {
                    Column(Modifier.padding(vertical = 4.dp)) {
                        Text(n.label + " " + trimNum(n.value) + " " + n.unit + " · " + IntakeDisplay.bandLabel(summary.band(n.key)), Modifier.testTag("intake_total_" + n.key), fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                        val gap = IntakeDisplay.gapText(summary, n.key, n.value)
                        if (gap != null) Text(gap, fontSize = 11.5.sp, color = cs.onSurfaceVariant)
                    }
                }
                if (!summary.targets.enabled) Text("达标线未开启：只显示摄入合计，不做吃多/吃少判断。可在「达标线」页签自行启用并调整上下限。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
                else if (summary.invalidTargetKeys.isNotEmpty()) Text("部分达标线配置无效：对应项不判断，请到「达标线」页签检查。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
                if (summary.bands.values.any { it == NutrientBand.ABOVE || it == NutrientBand.BELOW }) Text("以上仅对照你自设的目标区间，不是医疗诊断；数据来自已保存的估算/精校餐次。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 5.dp))
            }
        }
    }
}

object IntakeDisplay {
    fun bandLabel(band: NutrientBand): String = when (band) {
        NutrientBand.BELOW -> "低于自设下限"; NutrientBand.WITHIN -> "在自设范围内"; NutrientBand.ABOVE -> "高于自设上限"
        NutrientBand.NO_TARGET -> "未设该项目标"; NutrientBand.DISABLED -> "达标线未开启"; NutrientBand.UNKNOWN -> "数据不足"
    }
    fun gapText(summary: DailyIntakeSummary, key: String, value: Double): String? {
        val (lo, hi) = when (key) {
            "kcal" -> summary.targets.kcalMin to summary.targets.kcalMax; "carb" -> summary.targets.carbMin to summary.targets.carbMax
            "protein" -> summary.targets.proteinMin to summary.targets.proteinMax; "fat" -> summary.targets.fatMin to summary.targets.fatMax; else -> return null
        }
        return when (summary.band(key)) {
            NutrientBand.BELOW -> "距自设下限还差 " + trimNum(lo - value)
            NutrientBand.ABOVE -> "高于自设上限 " + trimNum(value - hi)
            NutrientBand.WITHIN -> "在自设范围内"; else -> null
        }
    }
}

private data class NutrientView(val key: String, val label: String, val unit: String, val value: Double)
private fun nutrientRows(t: NutritionFacts): List<NutrientView> = listOf(
    NutrientView("kcal", "热量", "kcal", t.kcal), NutrientView("carb", "碳水", "g", t.carbG),
    NutrientView("protein", "蛋白质", "g", t.proteinG), NutrientView("fat", "脂肪", "g", t.fatG)
)
private object NumberFormat { fun fixed(v: Double, digits: Int): String = String.format(Locale.US, "%." + digits + "f", v) }

@Composable
private fun IntakeEditorSheet(existing: IntakeMealRow, dark: Boolean, allowSave: Boolean, suggestion: MealEntry?, onDismiss: () -> Unit, onSave: (FoodDraft, Long, Boolean) -> String?, onDelete: (IntakeMealRow) -> String?) {
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val initial = existing.entry?.takeIf(HealthIntakeRules::isUsable)?.let(HealthIntakeRules::calibrationDraft) ?: suggestion?.let(HealthIntakeRules::calibrationDraft) ?: FoodDraft()
    var draft by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf(initial) }
    var attempted by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf(false) }
    var actionError by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf<String?>(null) }
    val base = existing.entry ?: HealthMealSources.pendingEntry(existing.order)
    val validation = HealthIntakeRules.calibrate(base, draft, System.currentTimeMillis())
    var confirmDelete by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf(false) }
    val errors = if (attempted) validation.errors else emptyMap()
    val canDelete = existing.entry?.let { HealthIntakeRules.isUsable(it) && (HealthIntakeRules.isCalibrated(it) || it.precision == NutritionPrecision.ESTIMATED) } == true
    val isSavedEstimate = existing.entry?.let { HealthIntakeRules.isUsable(it) && it.precision == NutritionPrecision.ESTIMATED } == true
    var asEstimate by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf(isSavedEstimate) }
    var gramsText by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf("") }
    var estimating by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf(false) }
    var estimateNotice by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf<String?>(null) }
    var estimateSource by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf("") }
    var estimateRequest by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf(0) }
    val canEstimate = allowSave && existing.order.reusableKey && PublicFoodCatalog.match(existing.order.dishName) != null && existing.entry?.precision != NutritionPrecision.CALIBRATED
    // 模板命中照旧自动整单估算；白名单可完全分解的未知复合菜也自动估算。只发基础食材通用词、结果低置信，需用户核对后才保存。
    // 已能按克重主动查询的单菜（鸡蛋/米饭等基础食材）不自动联网，保持「打开弹层不自动请求公开库」既有契约。
    val autoEligible = allowSave && existing.entry == null && suggestion == null && (WholeMealCatalog.match(existing.order.dishNames) != null || (WholeMealDecomposer.match(existing.order.dishNames) != null && !canEstimate))
    var autoBusy by remember(existing.order.txnId, existing.entry?.id) { mutableStateOf(false) }
    LaunchedEffect(existing.order.txnId, existing.entry?.id, allowSave, suggestion?.id) {
        if (!autoEligible) return@LaunchedEffect
        val token = ++estimateRequest; autoBusy = true; estimateNotice = null; actionError = null
        val res = withContext(Dispatchers.IO) { PublicEstimateCacheService.estimateWholeMeal(ctx, existing.order.dishNames) }
        if (token != estimateRequest) return@LaunchedEffect
        autoBusy = false
        val f = res.facts
        if (f != null && draft == FoodDraft()) { draft = FoodDraft(carb = estimateInput(f.carbG), protein = estimateInput(f.proteinG), fat = estimateInput(f.fatG), kcal = estimateInput(f.kcal)); asEstimate = true; attempted = false; estimateSource = res.source; estimateNotice = "已自动联网估算整单并预填四项，尚未保存。" + res.reason + " 置信度 " + res.confidence + "（低）。" }
        else if (f == null) estimateNotice = res.reason
    }
    val deleteWord = if (existing.entry?.precision == NutritionPrecision.ESTIMATED) "估算" else "精校"
    if (confirmDelete && canDelete) {
        HealthBottomSheet(onDismiss = onDismiss) {
            SheetHandle(pal)
            Text("撤销这次" + deleteWord + "？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Spacer(Modifier.height(8.dp))
            val afterText = if (allowSave) "撤销后该单回到待填写，可重新填写；其它餐次不受影响。" else "来源已失效，撤销后不会恢复为可填写餐次；其它餐次不受影响。"
            Text("将移除「" + existing.order.shop + " · " + existing.order.dishName + "」这一天的营养" + deleteWord + "值，原财务支出保留，不会删除或退款。" + afterText, fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(9.dp))
            EditorStatus(actionError, true, pal, cs)
            Spacer(Modifier.height(12.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                HealthOutlinedButton("保留记录", { confirmDelete = false; actionError = null }, Modifier.weight(1f).testTag("cancel_delete_intake"))
                HealthDangerButton("确认撤销", {
                    val error = onDelete(existing)
                    if (error != null) { actionError = error; confirmDelete = false }
                }, Modifier.weight(1f).testTag("confirm_delete_intake"))
            }
        }
        return
    }
    HealthBottomSheet(onDismiss = onDismiss) {
        SheetHandle(pal)
        SheetHeader(if (existing.entry == null) "精校这单营养" else if (!allowSave) if (isSavedEstimate) "失效来源估算" else "失效来源精校" else if (isSavedEstimate) "修改已保存的估算" else "修改精校值", onDismiss)
        Text(existing.order.shop + " · " + existing.order.dishName + " · 支出 ¥" + NumberFormat.fixed(existing.order.displayAmount, 2), fontSize = 12.5.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium, color = cs.onSurface)
        Text(if (existing.entry == null) "这一单还未填写营养，下面四项都不会预设为 0。可按实际份量手动填写为精校；或主动查询公开库作为低置信估算参考，保存后诚实标为估算、非精校。" else if (isSavedEstimate) "这是你确认保存的公开库估算，始终标为估算·非精校，不会冒充实测。修改只原位更新这一条，不改交易金额/账户，也不重复记一单。" else "精校是你确认过的营养事实。修改只原位更新这一条，不改交易金额/账户，也不会重复记一单。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 8.dp))
        if (suggestion != null) Text("已带入上次同款精校值供参考（上次热量 " + trimNum(suggestion.facts.kcal) + " kcal）。这不是本单已经确认的营养，也不会计入；请按本次实际份量核对再保存。", fontSize = 11.5.sp, lineHeight = 17.sp, fontWeight = FontWeight.Medium, color = pal.accentText, modifier = Modifier.padding(bottom = 6.dp).testTag("intake_reuse_hint"))
        if (autoEligible) {
            Text(if (autoBusy) "正在自动联网估算整单…（仅发送基础食材通用词，不含店名/订单/金额）" else "整单自动估算已尝试；结果只是低置信估算（份量为常见做法假设、非商家实测），需你核对后才保存为“估算·非精校”。", fontSize = 11.5.sp, lineHeight = 17.sp, fontWeight = FontWeight.Medium, color = pal.accentText, modifier = Modifier.padding(bottom = 6.dp).testTag("intake_auto_estimate_hint"))
        }
        if (canEstimate) {
            Text("公开库估算（可选）", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface, modifier = Modifier.padding(top = 2.dp, bottom = 3.dp))
            Text("只发送本地映射后的通用基础食材英文词（本单：" + existing.order.dishName + "），绝不上传店名、订单、金额或账户。公开库是众包包装数据，不代表这份外卖实测。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(5.dp))
            HealthInputBox(gramsText, { if (it.length <= 8) { gramsText = it; estimateNotice = null; actionError = null; estimateRequest++; estimating = false; estimateSource = ""; if (asEstimate) { draft = FoodDraft(); asEstimate = false; attempted = false } } }, "本次食用克重", Modifier.fillMaxWidth().testTag("intake_est_grams"), unit = "g", minHeight = 58.dp)
            Spacer(Modifier.height(5.dp))
            HealthOutlinedButton(if (estimating) "查询中…" else "按克重查询公开营养库", {
                if (!estimating) {
                    val grams = gramsText.trim().toDoubleOrNull()
                    if (grams == null) { estimateNotice = "请先输入本次食用的克重（克），再查询；不会发送请求。"; asEstimate = isSavedEstimate }
                    else {
                        // 每次主动查询都作废旧结果与旧估算预填；请求代次阻止在途旧克重结果回写当前草稿。
                        estimateRequest++; val token = estimateRequest
                        if (asEstimate) { draft = FoodDraft(); asEstimate = false; attempted = false }
                        estimateSource = ""
                        estimating = true; estimateNotice = null; actionError = null
                        scope.launch {
                            val res = withContext(Dispatchers.IO) { PublicEstimateCacheService.query(ctx, existing.order.dishName, grams) }
                            if (token != estimateRequest) return@launch
                            estimating = false
                            val f = res.facts
                            if (f != null) {
                                draft = FoodDraft(carb = estimateInput(f.carbG), protein = estimateInput(f.proteinG), fat = estimateInput(f.fatG), kcal = estimateInput(f.kcal))
                                asEstimate = true; attempted = false; estimateSource = res.source
                                estimateNotice = "已预填四项，尚未保存。公开库估算置信度 " + res.confidence + "（低）：" + res.reason + " 来源：" + res.source
                            } else { estimateSource = ""; estimateNotice = res.reason + "。本次查询未取得可用估算，未用查询结果预填或自动保存任何数值。" }
                        }
                    }
                }
            }, Modifier.fillMaxWidth().testTag("intake_est_lookup"))
            estimateNotice?.let { Text(it, fontSize = 11.sp, lineHeight = 16.sp, color = pal.accentText, modifier = Modifier.padding(top = 4.dp, bottom = 3.dp).testTag("intake_est_notice")) }
            if (estimateSource.isNotBlank()) Text("估算来源：" + estimateSource, fontSize = 10.5.sp, lineHeight = 15.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 3.dp).testTag("intake_est_source"))
            Spacer(Modifier.height(3.dp))
        } else if (allowSave && existing.order.reusableKey && existing.entry?.precision != NutritionPrecision.CALIBRATED) {
            Text("这单是复合菜或未收录为单一基础食材，不按菜名猜公开库估算；请按实际配料和份量手动填写。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp, bottom = 4.dp))
        }
        val metrics = listOf(Triple("carb", "碳水", "g"), Triple("protein", "蛋白质", "g"), Triple("fat", "脂肪", "g"), Triple("kcal", "热量", "kcal"))
        for ((metric, label, unit) in if (allowSave) metrics else emptyList()) {
            val raw = when (metric) { "carb" -> draft.carb; "protein" -> draft.protein; "fat" -> draft.fat; else -> draft.kcal }
            val factsError = errors.containsKey("facts")
            Spacer(Modifier.height(7.dp))
            HealthInputBox(raw, { v ->
                draft = when (metric) { "carb" -> draft.copy(carb = v); "protein" -> draft.copy(protein = v); "fat" -> draft.copy(fat = v); else -> draft.copy(kcal = v) }
                actionError = null
            }, label, Modifier.fillMaxWidth().testTag("intake_" + metric), unit = unit, isError = errors.containsKey(metric) || factsError, minHeight = 58.dp)
            errors[metric]?.let { Text(it, fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(start = 2.dp, top = 2.dp)) }
            if (factsError) Text(errors.getValue("facts"), fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(start = 2.dp, top = 2.dp))
        }
        Spacer(Modifier.height(8.dp))
        EditorStatus(actionError ?: errors.values.firstOrNull(), actionError != null || (attempted && errors.isNotEmpty()), pal, cs)
        if (errors.isEmpty() && actionError == null) Text("四项须完整非负；没有吃到的项目请明确填 0。热量与宏量分别按你确认的值保存。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 6.dp))
        if (!allowSave) {
            if (actionError == null) Text("这条原精校的营养来源已不可用，不再计入总账。只能撤销此营养记录，不能在这里修改重记。", fontSize = 11.5.sp, lineHeight = 17.sp, fontWeight = FontWeight.Medium, color = pal.accentText, modifier = Modifier.padding(bottom = 8.dp))
            EditorStatus(actionError, true, pal, cs)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                HealthOutlinedButton("关闭", onDismiss, Modifier.weight(0.72f).testTag("cancel_intake_button"))
                if (canDelete) HealthDangerButton("撤销这条精校", { confirmDelete = true; actionError = null }, Modifier.weight(1.28f).testTag("delete_intake_button"))
            }
        } else Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            if (canDelete) HealthDangerButton("撤销" + deleteWord, { confirmDelete = true; actionError = null }, Modifier.weight(0.82f).testTag("delete_intake_button"))
            else HealthOutlinedButton("取消", onDismiss, Modifier.weight(0.72f).testTag("cancel_intake_button"))
            HealthPrimaryButton(if (asEstimate) "保存估算" else "保存精校", {
                attempted = true; actionError = null
                val value = validation.value
                if (value != null) actionError = onSave(draft, System.currentTimeMillis(), asEstimate)
            }, Modifier.weight(1.28f).testTag("save_intake_button"))
        }
    }
}

private fun shiftDay(day: String, delta: Int): String {
    val fmt = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA)
    val cal = Calendar.getInstance()
    try { fmt.parse(day)?.let { cal.time = it } } catch (_: Exception) { return day }
    cal.add(Calendar.DAY_OF_MONTH, delta)
    return fmt.format(cal.time)
}

internal fun trimNum(v: Double): String = if (!v.isFinite()) "" else BigDecimal.valueOf(v).stripTrailingZeros().toPlainString()

/** 估算预填避免二进制乘法尾差（如1.7999999999999998）；最多四位小数，仍交由用户核对后保存。 */
private fun estimateInput(v: Double): String = if (!v.isFinite()) "" else BigDecimal.valueOf(v).setScale(4, java.math.RoundingMode.HALF_UP).stripTrailingZeros().toPlainString()

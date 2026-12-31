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
                Spacer(Modifier.height(12.dp))
                Text("这一天的餐饮支出明细", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text("只列真实有效的餐饮外卖支出；退款、撤销与其它分类不进入。尚未填写的单不算 0 摄入。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 8.dp))
                if (dayRows.isEmpty()) {
                    Box(Modifier.fillMaxWidth().border(1.dp, pal.cardBorder.copy(alpha = 0.7f), RoundedCornerShape(12.dp)).padding(14.dp)) {
                        Text("这一天没有可精校的餐饮外卖支出。可切换其它日期；自动估算和打卡尚未上线。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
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
                                val undoable = HealthIntakeRules.isUsable(e) && HealthIntakeRules.isCalibrated(e)
                                Text(if (undoable) "原精校来源已失效 · 不计入总账 · 点开撤销 ›" else "来源失效且非已确认精校 · 不计入总账 · 仅可查看 ›", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
                            }
                        }
                    }
                }
                Spacer(Modifier.height(10.dp))
                LocalFoot("营养事实只写 butler_health_v1，不改财务流水；未填写的单不冒算热量。")
            }
        }
    }
    val target = editing
    if (target != null) IntakeEditorSheet(target, dark, allowSave = target.entry?.txnId == null || target.entry?.txnId in activeIds, suggestion = if (target.entry == null) HealthMealSources.reusableCalibration(target.order, entries) else null, onDismiss = { editing = null }, onSave = { draft, now ->
        val base = target.entry ?: HealthMealSources.pendingEntry(target.order)
        val value = HealthIntakeRules.calibrate(base, draft, now).value
        if (value == null) "请检查四项营养" else {
            val result = if (target.entry == null) HealthStore.createCalibratedMeal(ctx, value) else HealthStore.saveCalibratedMeal(ctx, value)
            if (result == HealthWriteResult.OK) { revision++; editing = null; null } else HealthNutritionTokens.writeMessage(result, "摄入总账", "保存")
        }
    }, onDelete = { row ->
        val entry = row.entry
        if (entry == null) "当前没有可撤销的精校记录" else {
            val result = HealthStore.removeCalibratedMeal(ctx, entry.id)
            if (result == HealthWriteResult.OK) { revision++; editing = null; null } else HealthNutritionTokens.writeMessage(result, "摄入总账", "撤销")
        }
    })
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
private fun IntakeEditorSheet(existing: IntakeMealRow, dark: Boolean, allowSave: Boolean, suggestion: MealEntry?, onDismiss: () -> Unit, onSave: (FoodDraft, Long) -> String?, onDelete: (IntakeMealRow) -> String?) {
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
    val canDelete = existing.entry?.let { HealthIntakeRules.isUsable(it) && HealthIntakeRules.isCalibrated(it) } == true
    if (confirmDelete && canDelete) {
        HealthBottomSheet(onDismiss = onDismiss) {
            SheetHandle(pal)
            Text("撤销这次精校？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Spacer(Modifier.height(8.dp))
            val afterText = if (allowSave) "撤销后该单回到待精校，可重新填写；其它餐次不受影响。" else "来源已失效，撤销后不会恢复为可填写餐次；其它餐次不受影响。"
            Text("将移除「" + existing.order.shop + " · " + existing.order.dishName + "」这一天的营养精校值，原财务支出保留，不会删除或退款。" + afterText, fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(9.dp))
            EditorStatus(actionError, true, pal, cs)
            Spacer(Modifier.height(12.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                HealthOutlinedButton("保留精校", { confirmDelete = false; actionError = null }, Modifier.weight(1f).testTag("cancel_delete_intake"))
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
        SheetHeader(if (existing.entry == null) "精校这单营养" else if (!allowSave) "失效来源精校" else "修改精校值", onDismiss)
        Text(existing.order.shop + " · " + existing.order.dishName + " · 支出 ¥" + NumberFormat.fixed(existing.order.displayAmount, 2), fontSize = 12.5.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium, color = cs.onSurface)
        Text(if (existing.entry == null) "这一单还未填写营养，下面四项都不会预设为 0。请按实际吃到的量填写；保存后标记为已精校。" else "精校是你确认过的营养事实。修改只原位更新这一条，不改交易金额/账户，也不会重复记一单。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 8.dp))
        if (suggestion != null) Text("已带入上次同款精校值供参考（上次热量 " + trimNum(suggestion.facts.kcal) + " kcal）。这不是本单已经确认的营养，也不会计入；请按本次实际份量核对再保存。", fontSize = 11.5.sp, lineHeight = 17.sp, fontWeight = FontWeight.Medium, color = pal.accentText, modifier = Modifier.padding(bottom = 6.dp).testTag("intake_reuse_hint"))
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
            if (canDelete) HealthDangerButton("撤销精校", { confirmDelete = true; actionError = null }, Modifier.weight(0.82f).testTag("delete_intake_button"))
            else HealthOutlinedButton("取消", onDismiss, Modifier.weight(0.72f).testTag("cancel_intake_button"))
            HealthPrimaryButton("保存精校", {
                attempted = true; actionError = null
                val value = validation.value
                if (value != null) actionError = onSave(draft, System.currentTimeMillis())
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

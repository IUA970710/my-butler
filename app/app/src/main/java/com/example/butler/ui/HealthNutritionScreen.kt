package com.example.butler.ui

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.view.WindowManager
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.LocalAppDark
import com.example.butler.presentation.health.FoodEditorController
import com.example.butler.presentation.health.HealthNutritionController
import com.example.butler.presentation.health.HealthNutritionDisplay
import com.example.butler.presentation.health.SupplementEditorController
import com.example.butler.health.DailyTargets
import com.example.butler.health.DraftValidation
import com.example.butler.health.FoodDraft
import com.example.butler.health.FoodItem
import com.example.butler.health.HealthStore
import com.example.butler.health.HealthWriteResult
import com.example.butler.health.SupplementDraft
import com.example.butler.health.SupplementItem
import com.example.butler.health.TargetsDraft

/**
 * A375 P1-B 饮食资料库：食物库 / 补剂库 / 每日达标线。
 * 仅读写 butler_health_v1；不自动估算、不打卡、不发提醒、不接云端。
 */
@Composable
fun HealthNutritionScreen(onBack: () -> Unit, showBack: Boolean = true) {
    val ctx = LocalContext.current
    val dark = LocalAppDark.current
    val cs = MaterialTheme.colorScheme
    val controller = remember { HealthNutritionController(ctx) }
    val tab = controller.tab
    val foods = controller.foods
    val supplements = controller.supplements
    val targetsDraft = controller.targetsDraft
    val targetsAttempted = controller.targetsAttempted
    val targetsNotice = controller.targetsNotice
    val targetsActionError = controller.targetsActionError
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp))
            if (showBack) AppBackButton(onBack = onBack)
            Spacer(Modifier.height(2.dp))
            Text("饮食资料库", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(4.dp))
            Text("自己填的食物、补剂和每日目标线 · 仅存本机", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(14.dp))
            LibraryTabs(tab, foods.size, supplements.size) { controller.selectTab(it) }
            when (tab) {
                "supplements" -> SupplementsTab(
                    supplements, dark, Modifier.weight(1f),
                    onAdd = { controller.openAddSupplement() },
                    onEdit = { controller.openEditSupplement(it) }
                )
                "targets" -> TargetsTab(
                    targetsDraft, controller.targetsErrors, targetsNotice, targetsActionError,
                    onDraftChange = { controller.updateTargetsDraft(it) },
                    onSave = { controller.saveTargets() },
                    modifier = Modifier.weight(1f)
                )
                else -> FoodsTab(
                    foods, dark, Modifier.weight(1f),
                    onAdd = { controller.openAddFood() },
                    onEdit = { controller.openEditFood(it) }
                )
            }
        }
    }

    if (controller.addingFood || controller.editingFood != null) {
        val editor = remember(controller.editingFood?.id, controller.addingFood) { controller.foodEditorFor(controller.editingFood) }
        FoodEditorSheet(dark, editor)
    }
    if (controller.addingSupplement || controller.editingSupplement != null) {
        val editor = remember(controller.editingSupplement?.id, controller.addingSupplement) { controller.supplementEditorFor(controller.editingSupplement) }
        SupplementEditorSheet(dark, editor)
    }
}

@Composable
private fun LibraryTabs(active: String, foodCount: Int, supplementCount: Int, onSelect: (String) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(LocalAppDark.current)
    val tabs = listOf("food" to "食物库 $foodCount", "supplements" to "补剂库 $supplementCount", "targets" to "达标线")
    Row(
        Modifier.fillMaxWidth().height(46.dp).background(cs.surfaceVariant.copy(alpha = if (LocalAppDark.current) 0.55f else 0.72f), RoundedCornerShape(12.dp))
            .border(1.dp, pal.cardBorder.copy(alpha = 0.65f), RoundedCornerShape(12.dp)).padding(4.dp).selectableGroup(),
        verticalAlignment = Alignment.CenterVertically
    ) {
        for ((key, label) in tabs) {
            val selected = active == key
            Box(
                Modifier.weight(1f).fillMaxHeight().clip(RoundedCornerShape(9.dp))
                    .background(if (selected) pal.accentSoft else Color.Transparent)
                    .border(1.dp, if (selected) pal.accentBorder else Color.Transparent, RoundedCornerShape(9.dp))
                    .selectable(selected = selected, role = Role.Tab, onClick = { onSelect(key) }).testTag("tab_$key"),
                contentAlignment = Alignment.Center
            ) {
                Text(label, color = if (selected) pal.accentText else cs.onSurfaceVariant,
                    fontSize = 13.5.sp, fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

@Composable
private fun FoodsTab(foods: List<FoodItem>, dark: Boolean, modifier: Modifier, onAdd: () -> Unit, onEdit: (FoodItem) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    Column(modifier.fillMaxWidth()) {
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(top = 17.dp)) {
            SectionHeader("我的食物", "${foods.size} 种 · 仅本机")
            Text("每条按你常吃的一份填写四项，之后添加记录时一键计入", fontSize = 11.5.sp, lineHeight = 17.sp,
                color = cs.onSurfaceVariant.copy(alpha = 0.82f), modifier = Modifier.padding(start = 1.dp, end = 1.dp, top = 3.dp, bottom = 10.dp))
            if (foods.isEmpty()) {
                EmptyLibraryCard("还没有食物", "点下方「新增食物」，按你常吃的一份填写四项营养。", "例如：全麦面包 / 鸡蛋 / 酸奶（只是提示，不会自动写入）", pal, cs)
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    for (item in foods) key(item.id) { FoodCard(item, dark, onEdit) }
                }
            }
            Spacer(Modifier.height(8.dp))
        }
        Spacer(Modifier.height(10.dp))
        HealthPrimaryButton("＋ 新增食物", onAdd, Modifier.fillMaxWidth().testTag("add_food_button"))
        Spacer(Modifier.height(8.dp))
        LocalFoot("只存本机 · 不上传、不自动估算、不写财务流水")
        Spacer(Modifier.height(6.dp))
    }
}

@Composable
private fun SupplementsTab(supplements: List<SupplementItem>, dark: Boolean, modifier: Modifier, onAdd: () -> Unit, onEdit: (SupplementItem) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    Column(modifier.fillMaxWidth()) {
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(top = 17.dp)) {
            SectionHeader("我的补剂", "${supplements.size} 种 · 仅本机")
            Text("名称、单次剂量与单位、每日目标都可以自己改", fontSize = 11.5.sp, lineHeight = 17.sp,
                color = cs.onSurfaceVariant.copy(alpha = 0.82f), modifier = Modifier.padding(start = 1.dp, end = 1.dp, top = 3.dp, bottom = 10.dp))
            if (supplements.isEmpty()) {
                EmptyLibraryCard("还没有补剂", "点下方「新增补剂」，只登记你自己正在吃的内容。", "例如：甘氨酸镁 / 维生素 C（只是提示，不是推荐剂量）", pal, cs)
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    for (item in supplements) key(item.id) { SupplementCard(item, dark, onEdit) }
                    Spacer(Modifier.height(1.dp))
                    Box(Modifier.fillMaxWidth().border(1.dp, pal.inputBorder.copy(alpha = 0.65f), RoundedCornerShape(9.dp))
                        .padding(horizontal = 10.dp, vertical = 9.dp)) {
                        Text("每日目标是可选项。只用于之后的打卡汇总，不会现在提醒，也不会替你推荐剂量。",
                            fontSize = 11.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                    }
                }
            }
            Spacer(Modifier.height(8.dp))
        }
        Spacer(Modifier.height(10.dp))
        HealthPrimaryButton("＋ 新增补剂", onAdd, Modifier.fillMaxWidth().testTag("add_supplement_button"))
        Spacer(Modifier.height(8.dp))
        LocalFoot("只存本机 · 不设推荐剂量、不连接商城或云端")
        Spacer(Modifier.height(6.dp))
    }
}

@Composable
private fun SectionHeader(title: String, countText: String) {
    val cs = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(horizontal = 1.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Text(title, fontSize = 16.sp, lineHeight = 22.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Text(countText, fontSize = 11.5.sp, color = cs.onSurfaceVariant.copy(alpha = 0.82f))
    }
}

@Composable
private fun EmptyLibraryCard(title: String, line1: String, line2: String, pal: HealthNutritionPalette, cs: ColorScheme) {
    val shape = RoundedCornerShape(13.dp)
    Column(Modifier.fillMaxWidth().background(cs.surface.copy(alpha = 0.45f), shape)
        .border(1.dp, pal.cardBorder.copy(alpha = 0.62f), shape).padding(horizontal = 18.dp, vertical = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Text(title, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(7.dp))
        Text(line1, fontSize = 13.sp, lineHeight = 20.sp, color = cs.onSurfaceVariant, textAlign = TextAlign.Center)
        Spacer(Modifier.height(8.dp))
        Text(line2, fontSize = 11.5.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant.copy(alpha = 0.78f), textAlign = TextAlign.Center)
    }
}

@Composable
internal fun LocalFoot(text: String) {
    Text(text, modifier = Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.68f),
        fontSize = 10.5.sp, lineHeight = 15.sp, textAlign = TextAlign.Center)
}

@Composable
private fun FoodCard(item: FoodItem, dark: Boolean, onEdit: (FoodItem) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val shape = RoundedCornerShape(13.dp)
    val nums = HealthNutritionDisplay.foodNums(item)
    Column(
        Modifier.fillMaxWidth().clip(shape)
            .background(cs.surface.copy(alpha = if (dark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight), shape)
            .border(1.dp, pal.cardBorder.copy(alpha = 0.70f), shape)
            .clickable(role = Role.Button, onClickLabel = "编辑${item.name}") { onEdit(item) }
            .testTag("food_item_${item.id}").padding(start = 13.dp, end = 13.dp, top = 11.dp, bottom = 10.dp)
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
            Text(item.name, modifier = Modifier.weight(1f), fontSize = 15.5.sp, lineHeight = 22.sp,
                fontWeight = FontWeight.SemiBold, color = cs.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.width(8.dp))
            EditHint(pal, cs)
        }
        Spacer(Modifier.height(8.dp))
        Box(Modifier.fillMaxWidth().height(1.dp).background(pal.cardBorder.copy(alpha = 0.24f)))
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            MacroCell("碳水", nums.carb, "g", pal.carb, Modifier.weight(1f))
            MacroCell("蛋白质", nums.protein, "g", pal.protein, Modifier.weight(1f))
            MacroCell("脂肪", nums.fat, "g", pal.fat, Modifier.weight(1f))
            MacroCell("热量", nums.kcal, "kcal", pal.kcal, Modifier.weight(1.12f))
        }
    }
}

@Composable
private fun EditHint(pal: HealthNutritionPalette, cs: ColorScheme) {
    val shape = RoundedCornerShape(6.dp)
    Text("✎ 编辑", fontSize = 11.5.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant,
        modifier = Modifier.background(cs.surfaceVariant.copy(alpha = 0.55f), shape)
            .border(1.dp, pal.inputBorder.copy(alpha = 0.8f), shape).padding(horizontal = 6.dp, vertical = 2.dp))
}

@Composable
private fun MacroCell(label: String, value: String, unit: String, color: Color, modifier: Modifier) {
    val cs = MaterialTheme.colorScheme
    Column(modifier.padding(start = 2.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(5.dp).background(color, RoundedCornerShape(50)))
            Spacer(Modifier.width(4.dp))
            Text(label, fontSize = 11.sp, lineHeight = 15.sp, color = cs.onSurfaceVariant, maxLines = 1)
        }
        Spacer(Modifier.height(2.dp))
        Row(verticalAlignment = Alignment.Bottom) {
            Text(value, fontSize = 15.sp, lineHeight = 20.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface, maxLines = 1)
            Spacer(Modifier.width(2.dp))
            Text(unit, fontSize = 10.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 1.dp), maxLines = 1)
        }
    }
}

@Composable
private fun SupplementCard(item: SupplementItem, dark: Boolean, onEdit: (SupplementItem) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val shape = RoundedCornerShape(13.dp)
    val nums = HealthNutritionDisplay.supplementNums(item)
    val unit = item.unit.trim()
    val detail = buildString {
        append("单次 ").append(nums.dosage)
        if (unit.isNotEmpty()) append(" ").append(unit)
        if (nums.targetAmount.isNotBlank()) {
            append(" · 每日目标 ").append(nums.targetAmount)
            if (unit.isNotEmpty()) append(" ").append(unit)
        }
    }
    Row(
        Modifier.fillMaxWidth().clip(shape)
            .background(cs.surface.copy(alpha = if (dark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight), shape)
            .border(1.dp, pal.cardBorder.copy(alpha = 0.70f), shape)
            .clickable(role = Role.Button, onClickLabel = "编辑${item.name}") { onEdit(item) }
            .testTag("supplement_item_${item.id}").padding(horizontal = 11.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(Modifier.size(36.dp).background(pal.accentSoft, RoundedCornerShape(9.dp))
            .border(1.dp, pal.accentBorder.copy(alpha = 0.65f), RoundedCornerShape(9.dp)), contentAlignment = Alignment.Center) {
            Text(item.name.trim().lastOrNull()?.toString()?.uppercase() ?: "补", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = pal.accentText)
        }
        Spacer(Modifier.width(11.dp))
        Column(Modifier.weight(1f)) {
            Text(item.name, fontSize = 15.sp, lineHeight = 21.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(2.dp))
            Text(detail, fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.width(8.dp))
        EditHint(pal, cs)
    }
}

@Composable
private fun TargetsTab(
    draft: TargetsDraft, errors: Map<String, String>, notice: Boolean, actionError: String?,
    onDraftChange: (TargetsDraft) -> Unit, onSave: () -> Unit, modifier: Modifier
) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    val pal = HealthNutritionTokens.palette(dark)
    Column(modifier.fillMaxWidth()) {
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(top = 16.dp)) {
            SectionHeader("每日达标线", "四项 · 上下限自定")
            Spacer(Modifier.height(9.dp))
            EnableRow(draft.enabled, dark, onToggle = { onDraftChange(draft.copy(enabled = it)) })
            val enabledError = errors["enabled"]
            if (enabledError != null) {
                Text(enabledError, color = cs.error, fontSize = 11.5.sp, lineHeight = 17.sp,
                    modifier = Modifier.padding(start = 2.dp, end = 2.dp, top = 5.dp, bottom = 1.dp))
            }
            Spacer(Modifier.height(8.dp))
            TargetCard("热量", "kcal / 天", draft.kcalMin, draft.kcalMax, pal.kcal, dark,
                rowError(errors, "kcal", "kcalMin", "kcalMax"),
                "target_kcal_min", "target_kcal_max",
                { onDraftChange(draft.copy(kcalMin = it)) }, { onDraftChange(draft.copy(kcalMax = it)) })
            TargetCard("碳水", "g / 天", draft.carbMin, draft.carbMax, pal.carb, dark,
                rowError(errors, "carb", "carbMin", "carbMax"),
                "target_carb_min", "target_carb_max",
                { onDraftChange(draft.copy(carbMin = it)) }, { onDraftChange(draft.copy(carbMax = it)) })
            TargetCard("蛋白质", "g / 天", draft.proteinMin, draft.proteinMax, pal.protein, dark,
                rowError(errors, "protein", "proteinMin", "proteinMax"),
                "target_protein_min", "target_protein_max",
                { onDraftChange(draft.copy(proteinMin = it)) }, { onDraftChange(draft.copy(proteinMax = it)) })
            TargetCard("脂肪", "g / 天", draft.fatMin, draft.fatMax, pal.fat, dark,
                rowError(errors, "fat", "fatMin", "fatMax"),
                "target_fat_min", "target_fat_max",
                { onDraftChange(draft.copy(fatMin = it)) }, { onDraftChange(draft.copy(fatMax = it)) })
            Text("留空或 0 = 不限制。若下限高于上限，则不允许保存，并就地标出该行。",
                fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant.copy(alpha = 0.82f),
                modifier = Modifier.padding(start = 2.dp, end = 2.dp, top = 1.dp, bottom = 13.dp))
        }
        HealthPrimaryButton("保存达标线", onSave, Modifier.fillMaxWidth().testTag("save_targets_button"))
        Spacer(Modifier.height(7.dp))
        val statusText = actionError ?: when {
            notice -> "已保存到本机"
            else -> "仅本机保存 · 不设推荐值、不发提醒"
        }
        Text(statusText, modifier = Modifier.fillMaxWidth(), textAlign = TextAlign.Center,
            color = when { actionError != null -> cs.error; notice -> pal.accentText; else -> cs.onSurfaceVariant.copy(alpha = 0.72f) },
            fontSize = 11.sp, lineHeight = 16.sp)
        Spacer(Modifier.height(7.dp))
    }
}

private fun rowError(errors: Map<String, String>, row: String, minKey: String, maxKey: String): String? =
    errors[row] ?: errors[minKey] ?: errors[maxKey]

@Composable
private fun EnableRow(checked: Boolean, dark: Boolean, onToggle: (Boolean) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val shape = RoundedCornerShape(11.dp)
    Row(
        Modifier.fillMaxWidth().background(cs.surface.copy(alpha = if (dark) 0.50f else 0.82f), shape)
            .border(1.dp, pal.cardBorder.copy(alpha = 0.60f), shape).padding(start = 11.dp, end = 8.dp, top = 7.dp, bottom = 7.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Text("启用达标判断", fontSize = 14.sp, lineHeight = 19.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Text("只保存判定依据 · 本阶段不发提醒", fontSize = 10.5.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant.copy(alpha = 0.85f))
        }
        Spacer(Modifier.width(8.dp))
        Switch(checked = checked, onCheckedChange = onToggle,
            modifier = Modifier.testTag("targets_enabled").semantics { contentDescription = "启用达标判断" },
            colors = SwitchDefaults.colors(checkedThumbColor = Color.White, checkedTrackColor = pal.accent,
                checkedBorderColor = pal.accent, uncheckedThumbColor = cs.onSurfaceVariant,
                uncheckedTrackColor = cs.surfaceVariant, uncheckedBorderColor = pal.inputBorder))
    }
}

@Composable
private fun TargetCard(
    label: String, unit: String, minValue: String, maxValue: String, dot: Color, dark: Boolean, error: String?,
    minTag: String, maxTag: String, onMin: (String) -> Unit, onMax: (String) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val shape = RoundedCornerShape(12.dp)
    Column(
        Modifier.fillMaxWidth().background(cs.surface.copy(alpha = if (dark) 0.46f else 0.82f), shape)
            .border(1.dp, if (error != null) cs.error.copy(alpha = 0.72f) else pal.cardBorder.copy(alpha = 0.60f), shape)
            .padding(start = 11.dp, end = 11.dp, top = 9.dp, bottom = 10.dp)
    ) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(5.dp).background(dot, RoundedCornerShape(50)))
                Spacer(Modifier.width(6.dp))
                Text(label, fontSize = 14.sp, lineHeight = 19.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            }
            Text(unit, fontSize = 10.5.sp, lineHeight = 15.sp, color = cs.onSurfaceVariant.copy(alpha = 0.82f))
        }
        Spacer(Modifier.height(7.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            HealthInputBox(minValue, onMin, "下限", Modifier.weight(1f).testTag(minTag), valueSize = 16.sp,
                isError = error != null && !minValue.isBlank(), minHeight = 42.dp)
            Text("–", color = cs.onSurfaceVariant.copy(alpha = 0.62f), fontSize = 12.sp, modifier = Modifier.padding(horizontal = 7.dp))
            HealthInputBox(maxValue, onMax, "上限", Modifier.weight(1f).testTag(maxTag), valueSize = 16.sp,
                isError = error != null && !maxValue.isBlank(), minHeight = 42.dp)
        }
        if (error != null) {
            Spacer(Modifier.height(5.dp))
            Text(error, color = cs.error, fontSize = 11.5.sp, lineHeight = 16.sp)
        }
    }
    Spacer(Modifier.height(8.dp))
}

@Composable
internal fun HealthInputBox(
    value: String, onValueChange: (String) -> Unit, label: String, modifier: Modifier = Modifier,
    unit: String? = null, dotColor: Color? = null, placeholder: String? = null, isError: Boolean = false,
    minHeight: Dp = 68.dp, valueSize: TextUnit = 20.sp, keyboardType: KeyboardType = KeyboardType.Decimal,
    showLabel: Boolean = true
) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(LocalAppDark.current)
    val shape = RoundedCornerShape(10.dp)
    BasicTextField(
        value = value, onValueChange = onValueChange, singleLine = true,
        textStyle = TextStyle(color = cs.onSurface, fontSize = valueSize, fontWeight = FontWeight.SemiBold),
        keyboardOptions = KeyboardOptions(keyboardType = keyboardType), cursorBrush = SolidColor(pal.accent),
        modifier = modifier.semantics { contentDescription = label }
    ) { inner ->
        Column(Modifier.fillMaxWidth().heightIn(min = minHeight).background(pal.inputBg, shape)
            .border(1.dp, if (isError) cs.error else pal.inputBorder, shape)
            .padding(horizontal = 11.dp, vertical = if (showLabel) 6.dp else 0.dp),
            verticalArrangement = if (showLabel) Arrangement.Top else Arrangement.Center) {
            if (showLabel && label.isNotBlank()) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (dotColor != null) {
                        Box(Modifier.size(5.dp).background(dotColor, RoundedCornerShape(50)))
                        Spacer(Modifier.width(4.dp))
                    }
                    Text(label, fontSize = 11.sp, lineHeight = 15.sp, color = if (isError) cs.error else cs.onSurfaceVariant, maxLines = 1)
                }
                Spacer(Modifier.height(1.dp))
            }
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Bottom) {
                Box(Modifier.weight(1f)) {
                    if (value.isEmpty() && placeholder != null) {
                        Text(placeholder, color = cs.onSurfaceVariant.copy(alpha = 0.62f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                            fontSize = if (minHeight < 50.dp) 11.sp else 12.sp, lineHeight = if (valueSize > 15.sp) 26.sp else 20.sp)
                    }
                    inner()
                }
                if (unit != null) {
                    Spacer(Modifier.width(4.dp))
                    Text(unit, color = cs.onSurfaceVariant, fontSize = 11.5.sp, fontWeight = FontWeight.Medium,
                        modifier = Modifier.padding(bottom = 3.dp), maxLines = 1)
                }
            }
        }
    }
}

@Composable
private fun HealthNameField(value: String, onValueChange: (String) -> Unit, placeholder: String?, modifier: Modifier) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(LocalAppDark.current)
    OutlinedTextField(
        value = value, onValueChange = onValueChange, modifier = modifier.fillMaxWidth(), singleLine = true,
        label = null, placeholder = placeholder?.let { { Text(it, color = cs.onSurfaceVariant.copy(alpha = 0.62f)) } },
        shape = RoundedCornerShape(10.dp),
        textStyle = MaterialTheme.typography.bodyLarge.copy(color = cs.onSurface, fontWeight = FontWeight.Medium),
        colors = OutlinedTextFieldDefaults.colors(
            focusedTextColor = cs.onSurface, unfocusedTextColor = cs.onSurface, cursorColor = pal.accent,
            focusedBorderColor = pal.accent, unfocusedBorderColor = pal.inputBorder,
            focusedLabelColor = pal.accent, unfocusedLabelColor = cs.onSurfaceVariant,
            focusedContainerColor = Color.Transparent, unfocusedContainerColor = Color.Transparent
        )
    )
}

@Composable
internal fun HealthPrimaryButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val pal = HealthNutritionTokens.palette(LocalAppDark.current)
    Button(onClick = onClick, modifier = modifier.heightIn(min = 50.dp), shape = RoundedCornerShape(12.dp),
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
        colors = ButtonDefaults.buttonColors(containerColor = pal.accent, contentColor = pal.onAccent)) {
        Text(text, fontSize = 15.sp, lineHeight = 21.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
internal fun HealthOutlinedButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(LocalAppDark.current)
    OutlinedButton(onClick = onClick, modifier = modifier.heightIn(min = 50.dp), shape = RoundedCornerShape(12.dp),
        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp), border = BorderStroke(1.dp, pal.inputBorder),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = cs.onSurface)) {
        Text(text, fontSize = 15.sp, lineHeight = 21.sp, fontWeight = FontWeight.SemiBold, maxLines = 1)
    }
}

@Composable
internal fun HealthDangerButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val pal = HealthNutritionTokens.palette(LocalAppDark.current)
    Button(onClick = onClick, modifier = modifier.heightIn(min = 50.dp), shape = RoundedCornerShape(12.dp),
        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp), border = BorderStroke(1.dp, pal.dangerBorder),
        colors = ButtonDefaults.buttonColors(containerColor = pal.dangerBg, contentColor = pal.dangerFg)) {
        Text(text, fontSize = 15.sp, lineHeight = 21.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

// ADJUST_RESIZE 在新 SDK 标记 deprecated，但 Compose Dialog 的实测默认 ADJUST_PAN 会盖住输入；
// 保留该原生窗口模式用于兼容全部 minSdk24+，未来框架统一 advisory resize 后再评估替换。
// ADJUST_RESIZE 在新SDK标记deprecated，但Android15/小米Sogou真机实证只有切Activity窗口RESIZE后
// 整张表单与保存才真正抬到键盘上方（此前Dialog PAN/edge-to-edge RESIZE均被盖住）；仅作用于本轮弹层窗口。
@Suppress("DEPRECATION")
@Composable
internal fun HealthBottomSheet(onDismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    val pal = HealthNutritionTokens.palette(dark)
    val shape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp)
    // A375真机四轮实证：独立Dialog窗口与默认pan的Activity都被Sogou盖住保存。弹层改同Activity后绘制，
    // 打开期间把真实Activity窗口切到ADJUST_RESIZE，离开立即恢复原软输入模式；不写系统/全局设置。
    val activity = LocalView.current.context.findActivity()
    DisposableEffect(activity) {
        val window = activity?.window
        val oldMode = window?.attributes?.softInputMode
        window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        onDispose { if (window != null && oldMode != null) window.setSoftInputMode(oldMode) }
    }
    BackHandler(enabled = true, onBack = onDismiss)
    BoxWithConstraints(Modifier.fillMaxSize().background(Color(0xAA040709)).imePadding(), contentAlignment = Alignment.BottomCenter) {
        Box(Modifier.matchParentSize().clickable { onDismiss() })
        Column(
            Modifier.fillMaxWidth().heightIn(max = maxHeight * 0.94f).background(cs.surface, shape)
                .border(1.dp, pal.inputBorder.copy(alpha = 0.55f), shape)
                // 弹层空白区也要消费点按，不能透传到底层遮罩把用户正在填的表单关掉。
                .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = {})
                .verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(top = 8.dp, bottom = 20.dp),
            content = content
        )
    }
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}

@Composable
internal fun SheetHandle(pal: HealthNutritionPalette) {
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        Box(Modifier.width(36.dp).height(4.dp).background(pal.inputBorder, RoundedCornerShape(4.dp)))
    }
    Spacer(Modifier.height(11.dp))
}

@Composable
internal fun SheetHeader(title: String, onDismiss: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
        Text(title, modifier = Modifier.weight(1f).padding(top = 7.dp), fontSize = 19.sp, lineHeight = 26.sp,
            fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Box(Modifier.size(44.dp).clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button, onClick = onDismiss)
            .semantics { contentDescription = "关闭" }.testTag("close_sheet"), contentAlignment = Alignment.Center) {
            Text("✕", fontSize = 19.sp, lineHeight = 24.sp, color = cs.onSurfaceVariant)
        }
    }
}

@Composable
internal fun EditorStatus(message: String?, isError: Boolean, pal: HealthNutritionPalette, cs: ColorScheme) {
    if (message != null) {
        Text(message, fontSize = 11.5.sp, lineHeight = 17.sp, color = if (isError) cs.error else pal.accentText,
            modifier = Modifier.padding(start = 1.dp, end = 1.dp, top = 1.dp, bottom = 2.dp))
    }
}

@Composable
private fun FoodEditorSheet(dark: Boolean, controller: FoodEditorController) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val existing = controller.existing
    val draft = controller.draft
    val attempted = controller.attempted
    val actionError = controller.actionError
    val confirmDelete = controller.confirmDelete
    val errors = controller.errors
    val errorKeys = controller.errorKeys
    val statusMessage = controller.statusMessage
    if (confirmDelete && existing != null) {
        HealthBottomSheet(onDismiss = { controller.dismiss() }) {
            SheetHandle(pal)
            Text("删除这个食物？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Spacer(Modifier.height(8.dp))
            Text("将删除「${existing.name}」。删除后无法恢复，其他食物和已有数据不受影响。",
                fontSize = 13.sp, lineHeight = 20.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(10.dp))
            EditorStatus(actionError, true, pal, cs)
            Spacer(Modifier.height(14.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                HealthOutlinedButton("取消", { controller.cancelDelete() }, Modifier.weight(1f).testTag("cancel_delete_food"))
                HealthDangerButton("确认删除", { controller.confirmDelete() }, Modifier.weight(1f).testTag("confirm_delete_food"))
            }
        }
        return
    }
    HealthBottomSheet(onDismiss = { controller.dismiss() }) {
        SheetHandle(pal)
        SheetHeader(if (existing == null) "新增食物" else "编辑食物", { controller.dismiss() })
        Text("按你常吃的一份填写；保存只改本机食物库，不上传。", fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(13.dp))
        Text("食物名称", fontSize = 11.5.sp, fontWeight = FontWeight.Medium, color = cs.onSurfaceVariant, modifier = Modifier.padding(start = 2.dp, bottom = 4.dp))
        HealthNameField(draft.name, { controller.updateName(it) }, "例如：全麦面包（1 片）", Modifier.testTag("food_name"))
        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("营养基准", fontSize = 11.5.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.width(7.dp))
            Text("每 1 份", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = pal.accentText)
            Spacer(Modifier.width(4.dp))
            Text("（按你常吃的量）", fontSize = 11.5.sp, color = cs.onSurfaceVariant)
        }
        Spacer(Modifier.height(8.dp))
        val factsError = errorKeys.contains("facts")
        Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                HealthInputBox(draft.carb, { controller.updateCarb(it) }, "碳水", Modifier.weight(1f).testTag("food_carb"), unit = "g", dotColor = pal.carb, isError = errorKeys.contains("carb") || factsError)
                HealthInputBox(draft.protein, { controller.updateProtein(it) }, "蛋白质", Modifier.weight(1f).testTag("food_protein"), unit = "g", dotColor = pal.protein, isError = errorKeys.contains("protein") || factsError)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                HealthInputBox(draft.fat, { controller.updateFat(it) }, "脂肪", Modifier.weight(1f).testTag("food_fat"), unit = "g", dotColor = pal.fat, isError = errorKeys.contains("fat") || factsError)
                HealthInputBox(draft.kcal, { controller.updateKcal(it) }, "热量", Modifier.weight(1f).testTag("food_kcal"), unit = "kcal", dotColor = pal.kcal, isError = errorKeys.contains("kcal") || factsError)
            }
        }
        Spacer(Modifier.height(9.dp))
        EditorStatus(statusMessage, actionError != null || (attempted && errors.isNotEmpty()), pal, cs)
        Spacer(Modifier.height(10.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            if (existing != null) {
                HealthDangerButton("删除", { controller.requestDelete() }, Modifier.weight(0.76f).testTag("delete_food_button"))
            }
            HealthPrimaryButton("保存食物", { controller.save() }, Modifier.weight(if (existing == null) 1f else 1.24f).testTag("save_food_button"))
        }
    }
}

@Composable
private fun SupplementEditorSheet(dark: Boolean, controller: SupplementEditorController) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val existing = controller.existing
    val draft = controller.draft
    val attempted = controller.attempted
    val actionError = controller.actionError
    val confirmDelete = controller.confirmDelete
    val errors = controller.errors
    val errorKeys = controller.errorKeys
    val statusMessage = controller.statusMessage
    if (confirmDelete && existing != null) {
        HealthBottomSheet(onDismiss = { controller.dismiss() }) {
            SheetHandle(pal)
            Text("删除这个补剂？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Spacer(Modifier.height(8.dp))
            Text("将删除「${existing.name}」。删除后无法恢复，其他补剂和已有数据不受影响。",
                fontSize = 13.sp, lineHeight = 20.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(10.dp))
            EditorStatus(actionError, true, pal, cs)
            Spacer(Modifier.height(14.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                HealthOutlinedButton("取消", { controller.cancelDelete() }, Modifier.weight(1f).testTag("cancel_delete_supplement"))
                HealthDangerButton("确认删除", { controller.confirmDelete() }, Modifier.weight(1f).testTag("confirm_delete_supplement"))
            }
        }
        return
    }
    HealthBottomSheet(onDismiss = { controller.dismiss() }) {
        SheetHandle(pal)
        SheetHeader(if (existing == null) "新增补剂" else "编辑补剂", { controller.dismiss() })
        Text("只登记你自己正在吃的补剂；不判断品牌、不推荐剂量。", fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(13.dp))
        Text("补剂名称", fontSize = 11.5.sp, fontWeight = FontWeight.Medium, color = cs.onSurfaceVariant, modifier = Modifier.padding(start = 2.dp, bottom = 4.dp))
        HealthNameField(draft.name, { controller.updateName(it) }, "例如：甘氨酸镁", Modifier.testTag("supplement_name"))
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            Column(Modifier.weight(1.35f)) {
                Text("单次剂量", fontSize = 11.5.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(start = 2.dp, bottom = 4.dp))
                HealthInputBox(draft.dosage, { controller.updateDosage(it) }, "单次剂量", Modifier.fillMaxWidth().testTag("supplement_dosage"), isError = errorKeys.contains("dosage"), placeholder = "如 200", showLabel = false)
            }
            Column(Modifier.weight(1f)) {
                Text("单位", fontSize = 11.5.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(start = 2.dp, bottom = 4.dp))
                HealthInputBox(draft.unit, { controller.updateUnit(it) }, "单位", Modifier.fillMaxWidth().testTag("supplement_unit"),
                    placeholder = "如 mg / g / 粒", isError = errorKeys.contains("unit"), valueSize = 18.sp, keyboardType = KeyboardType.Text, showLabel = false)
            }
        }
        Spacer(Modifier.height(7.dp))
        Text("单位可自由填写，如 mg / μg / g / IU / 粒", fontSize = 10.8.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant.copy(alpha = 0.80f))
        Spacer(Modifier.height(11.dp))
        Text("每日目标 · 可选", fontSize = 11.5.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(start = 2.dp, bottom = 4.dp))
        HealthInputBox(draft.targetAmount, { controller.updateTargetAmount(it) }, "每日目标 · 可选",
            Modifier.fillMaxWidth().testTag("supplement_target"), unit = draft.unit.trim().ifBlank { null }, placeholder = "留空或 0 表示暂不设置",
            isError = errorKeys.contains("targetAmount"), minHeight = 58.dp, valueSize = 16.sp, showLabel = false)
        Spacer(Modifier.height(7.dp))
        Text("目标与单次使用同一单位；留空或 0 表示未设置，不按体重给建议。", fontSize = 10.8.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant.copy(alpha = 0.80f))
        Spacer(Modifier.height(11.dp))
        Text("多成分（可选 · 填写后替代上面的单成分）", fontSize = 11.5.sp, fontWeight = FontWeight.Medium, color = cs.onSurfaceVariant, modifier = Modifier.padding(start = 2.dp, bottom = 4.dp))
        BasicTextField(draft.components, { controller.updateComponents(it) },
            Modifier.fillMaxWidth().heightIn(min = 74.dp).background(cs.surfaceVariant.copy(alpha = 0.35f), RoundedCornerShape(10.dp)).border(1.dp, if (errors.containsKey("components")) cs.error else pal.cardBorder, RoundedCornerShape(10.dp)).padding(10.dp).testTag("supplement_components"),
            textStyle = TextStyle(fontSize = 13.sp, color = cs.onSurface),
            decorationBox = { inner -> if (draft.components.isEmpty()) Text("甘氨酸镁|100|mg|300\n维生素B6|2|mg|", fontSize = 12.sp, color = cs.onSurfaceVariant) else inner() })
        Text("每行：成分名|单次剂量|单位|每日目标（目标可空）。一次打卡同时计入各成分；例如镁和B6可同属一个补剂。", fontSize = 10.8.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant.copy(alpha = 0.80f), modifier = Modifier.padding(top = 5.dp))
        errors["components"]?.let { Text(it, fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(start = 2.dp, top = 3.dp)) }
        Spacer(Modifier.height(9.dp))
        EditorStatus(statusMessage, actionError != null || (attempted && errors.isNotEmpty()), pal, cs)
        Spacer(Modifier.height(10.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            when {
                existing != null -> {
                    HealthDangerButton("删除", { controller.requestDelete() }, Modifier.weight(0.76f).testTag("delete_supplement_button"))
                    HealthPrimaryButton("保存补剂", { controller.save() }, Modifier.weight(1.24f).testTag("save_supplement_button"))
                }
                else -> {
                    HealthOutlinedButton("取消", { controller.dismiss() }, Modifier.weight(0.66f).testTag("cancel_supplement_button"))
                    HealthPrimaryButton("保存补剂", { controller.save() }, Modifier.weight(1.34f).testTag("save_supplement_button"))
                }
            }
        }
    }
}

package com.example.butler.ui

import android.content.Context
import android.webkit.JavascriptInterface
import android.webkit.WebView
import com.example.butler.data.CloudData
import com.example.butler.data.HabitTracker
import com.example.butler.data.HabitTracker.HabitDay
import com.example.butler.data.Preferences
import java.util.Calendar

/**
 * 执行记录注入层（2026-12-21）。
 *
 * 报告 HTML 是服务端生成的邮件模板，不改它、不触发云端重算/manifest 漂移。
 * 在天气 WebView 里用 evaluateJavascript 做两件事：
 *  1) 三张建议卡右侧空白插入勾选圈（幂等 id），点击经 [HabitBridge] 写本地；
 *  2) 三张卡下方插入"执行概览"（周月统计 + 智能提醒）。
 *
 * 与 LiveWeatherInject 同款模式：只叠加 DOM、不重绘整页、不改原报告戳。
 */
class HabitBridge(private val ctx: Context) {

    private fun today(): String = Calendar.getInstance().run {
        "%04d-%02d-%02d".format(
            get(Calendar.YEAR), get(Calendar.MONTH) + 1, get(Calendar.DAY_OF_MONTH)
        )
    }

    private fun loadDays(): List<HabitDay> =
        Preferences.getHabitLog(ctx).mapNotNull { HabitDay.parse(it) }

    private fun saveDays(days: List<HabitDay>) {
        val t = today()
        Preferences.setHabitLog(ctx, HabitTracker.prune(days, t).map { it.encode() })
    }

    private fun upsertToday(transform: (HabitDay) -> HabitDay) {
        val t = today()
        val days = loadDays().toMutableList()
        val idx = days.indexOfFirst { it.date == t }
        val base = if (idx >= 0) days[idx] else HabitDay(t, false, false, false, false, false, false)
        val next = transform(base)
        if (idx >= 0) days[idx] = next else days.add(next)
        saveDays(days)
    }

    /** 从卡片徽章文本回写"今日是否适宜"；"适宜/谨慎"视为有窗口，"不建议"视为无。 */
    @JavascriptInterface
    fun setSuitability(ride: String, vent: String, dry: String) {
        fun ok(s: String) = s == "适宜" || s == "谨慎"
        upsertToday { it.copy(rideOk = ok(ride), ventOk = ok(vent), dryOk = ok(dry)) }
    }

    @JavascriptInterface
    fun isDone(key: String): Boolean =
        loadDays().firstOrNull { it.date == today() }?.done(key) ?: false

    /** 切换打钩，返回切换后状态。 */
    @JavascriptInterface
    fun toggle(key: String): Boolean {
        upsertToday { d ->
            when (key) {
                HabitTracker.KEY_RIDE -> d.copy(rideDone = !d.rideDone)
                HabitTracker.KEY_VENT -> d.copy(ventDone = !d.ventDone)
                HabitTracker.KEY_DRY -> d.copy(dryDone = !d.dryDone)
                else -> d
            }
        }
        return isDone(key)
    }

    /** 生成"执行概览"整块 HTML（深色/浅色）。统计客观显示；提醒已按 W/E 规则过滤。 */
    @JavascriptInterface
    fun summaryHtml(dark: Boolean): String {
        val t = today()
        val days = loadDays()
        val cardBg = if (dark) "#1b2128" else "#fbfdff"
        val border = if (dark) "#2c3947" else "#e6f0ec"
        val sub = if (dark) "#8fa0b2" else "#7b8794"
        val accent = "#2fb89a"
        val green = if (dark) "#37b98a" else "#0f766e"
        val numBg = if (dark) "#202830" else "#ffffff"

        fun statCell(e: Int, label: String): String =
            "<td style='padding:8px 6px;background:$numBg;border:1px solid $border;border-radius:8px;text-align:center;'>" +
                "<div style='font-size:16px;font-weight:800;color:$green;'>$e</div>" +
                "<div style='font-size:10px;color:$sub;line-height:1.3;margin-top:2px;'>$label</div></td>"

        val cells1 = buildString {
            for (k in HabitTracker.ACTIVITIES) {
                append(statCell(HabitTracker.weekDone(days, t, k), "本周${HabitTracker.Rules.label(k)}"))
            }
        }
        val cells2 = buildString {
            for (k in HabitTracker.ACTIVITIES) {
                append(statCell(HabitTracker.monthDone(days, t, k), "本月${HabitTracker.Rules.label(k)}"))
            }
        }

        val reminders = HabitTracker.reminders(days, t, CloudData.loadWeatherOutlook(ctx)).sortedByDescending {
            when (it.level) {
                HabitTracker.LEVEL_HIGH -> 2
                HabitTracker.LEVEL_MID -> 1
                else -> 0
            }
        }
        fun esc(s: String) = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        val remHtml = buildString {
            for (r in reminders) {
                // 深色主题用深色底+亮字，避免浅色块嵌在深色卡里造成双主题视觉不一致。
                val (bg, bar, fg) = when (r.level) {
                    HabitTracker.LEVEL_HIGH ->
                        if (dark) Triple("#3a2226", "#e5606a", "#ffb9bd")
                        else Triple("#fff2f0", "#e5606a", "#8a3a3f")
                    HabitTracker.LEVEL_MID ->
                        if (dark) Triple("#3a3020", "#f0a020", "#ffd893")
                        else Triple("#fff8e8", "#f0a020", "#8a6320")
                    else ->
                        if (dark) Triple("#1e2c38", "#3ba7e0", "#a9d6f5")
                        else Triple("#eef7ff", "#3ba7e0", "#2b5d80")
                }
                append("<div style='background:$bg;border-left:4px solid $bar;border-radius:0 8px 8px 0;" +
                    "padding:9px 10px;font-size:12px;line-height:1.6;color:$fg;margin-top:8px;'>" +
                    esc(r.text) + "</div>")
            }
        }

        return "<div id='hd-habit-summary' style='border:1px solid $accent;border-radius:12px;padding:12px;margin-top:14px;background:$cardBg;'>" +
            "<div style='font-size:12px;font-weight:800;color:$accent;margin-bottom:9px;'>执行概览 · 本周 / 本月</div>" +
            "<table role='presentation' width='100%' cellpadding='0' cellspacing='0'><tr>$cells1</tr></table>" +
            "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='margin-top:6px;'><tr>$cells2</tr></table>" +
            remHtml +
            "</div>"
    }
}

object HabitInject {

    /** 注入到天气 WebView。幂等：固定 id，重复注入只更新内容与勾选态。 */
    fun inject(webView: WebView, dark: Boolean) {
        val script = """
(function(){
  var DARK = $dark;
  // 消除 Android WebView 默认点击高亮溢出圆角：透明化系统高亮，改用内缩动效。
  if(!document.getElementById('hd-habit-style')){
    var st = document.createElement('style');
    st.id = 'hd-habit-style';
    st.textContent = '.hd-habit-box{-webkit-tap-highlight-color:transparent;outline:none;}'+
      '.hd-habit-box:active{transform:scale(.92);opacity:.85;}';
    (document.head||document.body).appendChild(st);
  }
  var KEYS = {'骑行':'ride','开窗通风':'vent','晾晒被子':'dry'};
  var LABEL = {ride:'骑行',vent:'开窗通风',dry:'晾晒被子'};
  var STYLE = {
    ride:{on:DARK?'#2fb89a':'#0b9d6d',off:DARK?'#5a6b7d':'#c3ceda',bg:DARK?'#1b2128':'#ffffff'},
    vent:{on:DARK?'#2fb89a':'#0b9d6d',off:DARK?'#5a6b7d':'#c3ceda',bg:DARK?'#1b2128':'#ffffff'},
    dry:{on:DARK?'#2fb89a':'#0b9d6d',off:DARK?'#5a6b7d':'#c3ceda',bg:DARK?'#1b2128':'#ffffff'}
  };
  var tds = document.querySelectorAll('td');
  var badges = {ride:'',vent:'',dry:''};
  for (var i=0;i<tds.length;i++){
    var td = tds[i];
    var title = (td.textContent||'').trim();
    var key = KEYS[title];
    if(!key || !td.style || td.style.fontSize!=='16px') continue;
    // HTML5 解析会在 <table> 与 <tr> 之间自动补 <tbody>，固定三层 parentElement 会停在
    // 内层 <table>（不含徽章 <span>）→ badges 全空 → 每天回写 000 → 连续不宜误报。
    // 从父级向上找最近的 <td>，有无 tbody 都稳定落到卡片文案列。
    var col = td.parentElement ? td.parentElement.closest('td') : null;
    if(!col || !col.querySelector('span')) continue;
    // 明细右移，给勾选圈留位，避免压住副文案。
    col.style.paddingRight = '48px';
    // 真机 12-21 反馈：仅靠 td padding 仍会被勾选圈压住末尾文字。
    // 直接给主/副文案块留右侧空间并显式允许换行。
    var textDivs = col.querySelectorAll('div');
    for (var ti=0; ti<textDivs.length; ti++){
      var td2 = textDivs[ti];
      if (td2.className === 'hd-habit-box') continue;
      if (td2.style.fontSize === '14px' || td2.style.fontSize === '11px'){
        td2.style.paddingRight = '46px';
        td2.style.whiteSpace = 'normal';
        td2.style.wordBreak = 'break-word';
      }
    }
    var spans = col.querySelectorAll('span');
    for (var s=0;s<spans.length;s++){
      var st = (spans[s].textContent||'').trim();
      if(st==='适宜'||st==='谨慎'||st==='不建议'){ badges[key]=st; break; }
    }
    var done = window.butlerHabit.isDone(key);
    var box = document.getElementById('hd-habit-'+key);
    if(!box){
      box = document.createElement('div');
      box.id = 'hd-habit-'+key;
      col.appendChild(box);
    }
    box.className = 'hd-habit-box';
    // 真机 12-21 二次反馈：圈钉在卡片底部会压住副文案末行，padding 挤不开。
    // 改钉在主文案行右侧（top:36px）——那里只有短时段文本，右侧大片空白，绝不压副文案。
    box.setAttribute('style','position:absolute;right:12px;top:36px;width:28px;height:28px;'+
      'border-radius:8px;border:2px solid '+(done?STYLE[key].on:STYLE[key].off)+';'+
      'background:'+(done?STYLE[key].on:STYLE[key].bg)+';color:#ffffff;font-size:18px;'+
      'line-height:24px;text-align:center;cursor:pointer;z-index:6;');
    box.textContent = done ? '✓' : '';
    (function(k,el){
      el.onclick = function(){
        var nd = window.butlerHabit.toggle(k);
        el.textContent = nd ? '✓' : '';
        el.style.background = nd ? STYLE[k].on : STYLE[k].bg;
        el.style.borderColor = nd ? STYLE[k].on : STYLE[k].off;
        refreshSummary();
        showUndo(k, nd ? '已记录' : '已取消');
      };
    })(key, box);
  }
  // 锚点：三张卡各自 <table> 的共同祖先 <td>（卡片列表外层），概览插在其后。
  function findCardsContainer(){
    var boxes = document.querySelectorAll('.hd-habit-box');
    if(boxes.length < 3) return null;
    var b0 = boxes[0]; var p = b0;
    while(p){
      var inside = true;
      for(var i=1;i<boxes.length;i++){ if(!p.contains(boxes[i])){ inside=false; break; } }
      if(inside && p.tagName==='TABLE' && p.querySelectorAll('.hd-habit-box').length===3) return p;
      p = p.parentElement;
    }
    return null;
  }
  // 防误触（NN/g + Material Design + Apple HIG 一致）：可逆操作立即执行 + 撤销条，
  // 不做事前确认弹窗（对可逆操作是反模式，会训练用户盲点确认）。打钩/取消均可撤销。
  function showUndo(k, verb){
    var oldBar = document.getElementById('hd-habit-undo');
    if(oldBar && oldBar.parentNode) oldBar.parentNode.removeChild(oldBar);
    var bar = document.createElement('div');
    bar.id = 'hd-habit-undo';
    bar.setAttribute('style','display:flex;align-items:center;justify-content:space-between;'+
      'background:#323232;color:#fff;border-radius:8px;padding:9px 12px;'+
      'font-size:12px;line-height:1.4;margin-top:8px;');
    var msg = document.createElement('span');
    msg.textContent = verb + LABEL[k];
    var btn = document.createElement('span');
    btn.textContent = '撤销';
    btn.setAttribute('style','color:#4fd1b0;font-weight:800;padding:4px 9px;cursor:pointer;');
    btn.onclick = function(){
      var nd = window.butlerHabit.toggle(k);
      var el2 = document.getElementById('hd-habit-'+k);
      if(el2){
        el2.textContent = nd ? '✓' : '';
        el2.style.background = nd ? STYLE[k].on : STYLE[k].bg;
        el2.style.borderColor = nd ? STYLE[k].on : STYLE[k].off;
      }
      if(bar.parentNode) bar.parentNode.removeChild(bar);
      refreshSummary();
    };
    bar.appendChild(msg);
    bar.appendChild(btn);
    var wrap = document.getElementById('hd-habit-summary-wrap');
    if(wrap && wrap.parentNode) wrap.parentNode.insertBefore(bar, wrap);
    else if(document.body) document.body.appendChild(bar);
    if(window.hdHabitUndoTimer) clearTimeout(window.hdHabitUndoTimer);
    window.hdHabitUndoTimer = setTimeout(function(){
      if(bar.parentNode) bar.parentNode.removeChild(bar);
    }, 3500);
  }
  // 幂等且会自纠位置：只在三张卡共同表格之后；若旧 DOM 曾把 wrap 插到 body 顶部/末尾，这里移回正确锚点。
  function anchorSummaryWrap(wrap){
    var container = findCardsContainer();
    if(!container || !container.parentNode) return false;
    var expected = container.nextSibling;
    var already = wrap.parentNode === container.parentNode && (wrap === expected || wrap.nextSibling === expected);
    if(!already) container.parentNode.insertBefore(wrap, expected);
    return true;
  }
  function refreshSummary(){
    var old = document.getElementById('hd-habit-summary');
    if(old && old.parentNode) old.parentNode.removeChild(old);
    var wrap = document.getElementById('hd-habit-summary-wrap');
    if(!wrap){
      wrap = document.createElement('div');
      wrap.id = 'hd-habit-summary-wrap';
      if(!anchorSummaryWrap(wrap)) return;
    } else if(!anchorSummaryWrap(wrap)){
      return;
    }
    wrap.innerHTML = window.butlerHabit.summaryHtml(DARK);
  }
  // 先回写今日适宜性，再算概览，保证提醒读到当天 ok 位。
  // 入口契约：三枚徽章必须全部识别且合法才回写，DOM 结构变化宁可不写也不污染历史为 000。
  var BADGE = {'适宜':1,'谨慎':1,'不建议':1};
  if(BADGE[badges.ride] && BADGE[badges.vent] && BADGE[badges.dry]){
    window.butlerHabit.setSuitability(badges.ride, badges.vent, badges.dry);
  }
  refreshSummary();
})()
""".trimIndent()
        webView.evaluateJavascript(script, null)
    }
}

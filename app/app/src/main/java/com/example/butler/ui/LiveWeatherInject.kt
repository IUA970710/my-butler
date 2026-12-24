package com.example.butler.ui

import android.webkit.WebView
import com.example.butler.data.LiveWeather

/**
 * 天气实况秒更条注入（2026-11-28 用户拍板）。
 *
 * 报告 HTML 是服务端生成的邮件模板，无稳定 DOM 锚点、且"气温/湿度"位置是全天预报
 * 区间不是实况。秒级刷新不改原报告、不重绘整页，而是在 body 顶部叠加一条带 id 的
 * "实况秒更条"，显示刚从 gd121 抓到的实况数字 + 刷新时间戳。
 *
 * 幂等：固定 id="hd-live-strip"，重复注入先清旧节点与旧计时器，不叠加、不提前收起。
 * 与更新时间戳的关系：秒更条自带"实况 HH:MM"，原报告顶部 stamp 不动
 * （原 stamp 代表云端整页重算时刻，两者语义不同，不冲突）。
 *
 * A311/A312（2026-12-21 用户拍板）：秒更条是临时状态反馈，无操作 3s 后淡出收起，点击立即收起。
 * Material Design Snackbar 常规 4–10s；用户明确要求 3s（与撤销条 3.5s 同档），以用户拍板为准。
 */
object LiveWeatherInject {

    /**
     * 注入实况秒更条。dark 用于配色跟随系统。
     * @param now 实况快照；为 null 时不动页面（调用方不调本方法）。
     */
    fun inject(webView: WebView, now: LiveWeather.Now, dark: Boolean) {
        val card = if (dark) "#252B30" else "#FFFFFF"
        val text = if (dark) "#E2DDD2" else "#2C3630"
        val sub = if (dark) "#B6B0A3" else "#5A665E"
        val accent = "#2FB89A"

        // 文案里的值来自接口，可能含中文/括号；用 JSON 转义避免 JS 字符串注入破坏。
        val homeTemp = js(now.homeTemp)
        val homeFeel = js(now.homeFeel)
        val homeRh = js(now.homeRh)
        val wind = js(now.rideWind)
        val windSource = js(now.windSource)
        val aqi = js(now.aqi)
        val obs = js(now.obsTime)
        val stamp = js(now.stamp)

        val script = """
(function(){
  var el = document.getElementById('hd-live-strip');
  if(!el){
    el = document.createElement('div');
    el.id = 'hd-live-strip';
    var body = document.body;
    if(body && body.firstChild){ body.insertBefore(el, body.firstChild); }
    else if(body){ body.appendChild(el); }
  }
  // 重复注入：清旧计时器，保证每次下拉都重新计时 6s，不被上一次的 timer 提前收起。
  if(window.hdLiveStripTimer){ clearTimeout(window.hdLiveStripTimer); window.hdLiveStripTimer = null; }
  el.setAttribute('style',
    'max-width:640px;margin:0 auto;padding:9px 12px;'+
    'background:$card;color:$text;border-radius:8px;'+
    'border:1px solid $accent;font-size:12px;line-height:1.7;'+
    'cursor:pointer;transition:opacity 220ms ease,transform 220ms ease;');
  el.innerHTML =
    '<div style="font-weight:700;color:$accent;margin-bottom:3px;">'+
      '实况秒更 · '+ $stamp +'</div>'+
    '<div>居家点 气温 '+$homeTemp+'℃（体感 '+$homeFeel+'℃）· 湿度 '+$homeRh+'%</div>'+
    '<div>骑行点 十分钟平均风 '+$wind+'</div>'+
    '<div style="color:$sub;">AQI '+$aqi+' · 观测 '+$obs+' · 风源 '+$windSource+'</div>';
  function dismiss(){
    if(!el.parentNode){ return; }
    el.style.opacity = '0';
    el.style.transform = 'translateY(-6px)';
    setTimeout(function(){ if(el.parentNode){ el.parentNode.removeChild(el); } }, 240);
  }
  el.onclick = dismiss;                       // 点击立即收起
  el.style.opacity = '1'; el.style.transform = 'translateY(0)';  // 重复注入重置淡入态
  window.hdLiveStripTimer = setTimeout(dismiss, 3000);   // 无操作 3s 淡出（用户拍板）
})()
""".trimIndent()
        webView.evaluateJavascript(script, null)
    }

    /** 简单 JS 字符串转义（引号/反斜杠/换行）。 */
    private fun js(s: String): String = "\"" + s
        .replace("\\", "\\\\")
        .replace("\"", "\\\"")
        .replace("\n", "\\n")
        .replace("\r", "") + "\""
}

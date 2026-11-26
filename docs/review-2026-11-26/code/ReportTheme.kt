package com.example.butler.ui

import android.webkit.WebView

/**
 * 报告 WebView 的统一护眼主题层（闭环核心）。
 *
 * 背景：三份报告 HTML 由后端生成，本质是邮件模板，写死了浅色背景
 * （#ffffff / #eef2f7 / #f4f6fa 等）。APP 深色模式下 WebView 若裸加载，
 * 就会出现"外壳深色护眼、内容刺眼白底"的割裂。
 *
 * 方案：不改动后端邮件模板（邮件仍需浅色），而是在 APP 展示层统一注入。
 * 所有报告 WebView 必须经 [inject] 注入，禁止裸加载——这是防止"新报告
 * 又漏主题"的唯一入口。
 *
 * 关键：不能一刀切覆盖 color（会毁掉红涨绿跌等语义色）。改为遍历 DOM，
 * 按"亮度 + 中性度"判断：只把中性深色文字/中性浅色背景互换，
 * 彩色（红/绿/蓝/渐变）一律保留。
 *
 * 配色与 MainActivity 的 LightColors / DarkColors 一致：
 * - 深色：背景 #1B2024 / 卡片 #252B30 / 文字 #E2DDD2 / 次要 #B6B0A3
 * - 浅色：背景 #F7FAF5 / 卡片 #FFFFFF / 文字 #2C3630 / 次要 #5A665E
 */
object ReportTheme {

    /** 统一注入脚本。dark=true 切夜读深灰，false 切豆绿柔光。 */
    private fun script(dark: Boolean): String {
        val bg = if (dark) "#1B2024" else "#F7FAF5"
        val card = if (dark) "#252B30" else "#FFFFFF"
        val text = if (dark) "#E2DDD2" else "#2C3630"
        // 深色模式：浅色底(中性且亮)→卡片深色；深色字(中性且暗)→浅色字
        // 浅色模式：反向把冷灰底→豆绿底（纯白卡片保留）
        return """
(function(){
  var DARK = $dark;
  var BG = '$bg', CARD = '$card', TEXT = '$text';
  // 红涨绿跌（中国习惯）：流入/上涨红，流出/下跌绿。
  // 报告末由后端 finalize 注入首帧深色，这里只补语义色，避免整体换肤。
  var POS = '#FF6B6B', NEG = '#3ED1A8';
  function colorSigns(){
    document.querySelectorAll('.sumcard .v').forEach(function(v){
      var neg = (v.textContent || '').trim().indexOf('-') >= 0;
      v.style.setProperty('color', neg ? NEG : POS, 'important');
      v.style.setProperty('font-weight', '800', 'important');
    });
    document.querySelectorAll('.pos').forEach(function(el){ el.style.setProperty('color', POS, 'important'); });
    document.querySelectorAll('.neg').forEach(function(el){ el.style.setProperty('color', NEG, 'important'); });
  }
  // 后端已落地方案2终版（inline 深色 + 排版 CSS）：只着色涨跌，不重复换肤，
  // 否则会把方案2 #14191D 覆盖成外壳色 #1B2024，产生割裂。
  var finalized = document.querySelector('[data-hd-theme="ink2"]');
  if(finalized){ colorSigns(); return; }
  function parse(c){
    if(!c) return null;
    var m = c.match(/rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)/);
    return m ? [parseInt(m[1]),parseInt(m[2]),parseInt(m[3])] : null;
  }
  function lum(rgb){ return 0.299*rgb[0]+0.587*rgb[1]+0.114*rgb[2]; }
  // 中性度：max-min 越小越接近灰阶；彩色（语义色）保留
  function neutral(rgb){ return (Math.max(rgb[0],rgb[1],rgb[2])-Math.min(rgb[0],rgb[1],rgb[2])) < 45; }

  document.documentElement.style.setProperty('color-scheme', DARK?'dark':'light');
  document.body.style.setProperty('background-color', BG, 'important');
  document.body.style.setProperty('color', TEXT, 'important');

  var all = document.querySelectorAll('body,div,section,article,table,td,th,span,p,h1,h2,h3,h4,li,ul,ol');
  for (var i=0;i<all.length;i++){
    var el = all[i];
    var cs = window.getComputedStyle(el);
    // 背景：有渐变图的元素不动（保住头图），只处理纯色且中性的浅/深背景
    var hasGradient = cs.backgroundImage && cs.backgroundImage.indexOf('gradient')>=0;
    var bgc = parse(cs.backgroundColor);
    if(!hasGradient && bgc && neutral(bgc)){
      if(DARK && lum(bgc) > 205){ el.style.setProperty('background-color', CARD, 'important'); }
      else if(!DARK && lum(bgc) > 205 && lum(bgc) < 248){ el.style.setProperty('background-color', BG, 'important'); }
    }
    // 文字：只把中性深色字改浅（深色模式），彩色字保留
    var fg = parse(cs.color);
    if(DARK && fg && neutral(fg) && lum(fg) < 110){
      el.style.setProperty('color', TEXT, 'important');
    }
  }
  // ETF 用 CSS 变量换肤，覆盖变量即可（其语义色变量 --red/--green 不动）
  var rs = document.documentElement.style;
  rs.setProperty('--bg', BG, 'important');
  rs.setProperty('--card', CARD, 'important');
  rs.setProperty('--ink', TEXT, 'important');
  rs.setProperty('--sub', DARK?'#B6B0A3':'#5A665E', 'important');
  rs.setProperty('--line', DARK?'#3A4249':'#E4E9F0', 'important');
  colorSigns();
})()
""".trimIndent()
    }

    /**
     * 页面加载完成后注入主题。用追加 <style>/执行 JS 而非重载页面，
     * 切系统深浅色时无需重新联网拉报告。所有报告 WebView 必须调用本方法。
     */
    fun inject(webView: WebView, dark: Boolean) {
        webView.evaluateJavascript(script(dark), null)
    }
}

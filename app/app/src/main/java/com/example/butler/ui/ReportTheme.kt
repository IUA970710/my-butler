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
 * - 深色：背景 #101215 / 卡片 #181C1F / 文字 #E4E8EA / 次要 #969FA5
 * - 浅色：背景 #F2F4F5 / 卡片 #FFFFFF / 文字 #171D21 / 次要 #616A70
 */
object ReportTheme {

    /** 统一注入脚本。dark=true 切夜读深灰，false 切豆绿柔光。 */
    private fun script(dark: Boolean): String {
        val bg = if (dark) "#101215" else "#F2F4F5"
        val card = if (dark) "#181C1F" else "#FFFFFF"
        val text = if (dark) "#E4E8EA" else "#171D21"
        // 深色模式：浅色底(中性且亮)→卡片深色；深色字(中性且暗)→浅色字
        // 浅色模式：反向把冷灰底→豆绿底（纯白卡片保留）
        return """
/* A45：悬浮「回到顶部」(back-to-top) 按钮。必须放在 finalized early-return 之前，
   因为三份报告(html data-hd-theme=ink2)都会命中那个 return。 */
(function(){
  var ID = '__hd_backtop', DARK = $dark;
  var old = document.getElementById(ID);
  if (old) old.remove();                       // 幂等：切深浅色重注入不叠加
  // 监听器也幂等：先摘掉旧 handler，避免切主题多次后累积监听（对已删节点的无效回调）。
  if (window.__hdBacktopSync) {
    window.removeEventListener('scroll', window.__hdBacktopSync);
    window.removeEventListener('resize', window.__hdBacktopSync);
    window.__hdBacktopSync = null;
  }
  var oldStyle = document.getElementById('__hd_backtop_style');
  if (oldStyle) oldStyle.remove();
  var btn = document.createElement('div');
  btn.id = ID;
  btn.setAttribute('role', 'button');
  // A127 无障碍：补语义标签 + 键盘可聚焦（Tab 可达），TalkBack/读屏读出「回到顶部」。
  btn.setAttribute('aria-label', '回到顶部');
  btn.setAttribute('tabindex', '0');
  btn.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" ' +
    'stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">' +
    '<path d="M12 19V5M6 11l6-6 6 6"/></svg>';
  // 48px 触控热区；position:fixed 悬浮右下角；opacity 淡入淡出，不用硬切。
  // A127：bottom 加 safe-area-inset-bottom，避免手势条/刘海屏机型贴边被挡。
  btn.style.cssText = 'position:fixed;right:18px;bottom:calc(22px + env(safe-area-inset-bottom, 0px));width:48px;height:48px;' +
    'border-radius:50%;display:flex;align-items:center;justify-content:center;' +
    'box-sizing:border-box;z-index:2147483000;opacity:0;pointer-events:none;' +
    'transition:opacity .15s ease,transform .15s ease;transform:translateY(8px);' +
    'touch-action:manipulation;cursor:pointer;' +
    '-webkit-tap-highlight-color:transparent;outline:none;' +
    '-webkit-user-select:none;user-select:none;' +
    'background:' + (DARK ? '#181C1F' : '#FFFFFF') + ';' +
    'color:' + (DARK ? '#E4E8EA' : '#171D21') + ';' +
    'border:1px solid ' + (DARK ? '#333B41' : '#D5DBDE') + ';';
  // A126：WebView 默认点击会在按钮后面浮出矩形高亮（用户红框反馈）。关掉默认高亮，
  // 按压反馈只作用于按钮自身：背景变色 + 轻微缩放，样式节点同样幂等避免叠加。
  var pressStyle = document.createElement('style');
  pressStyle.id = '__hd_backtop_style';
  pressStyle.textContent = '#__hd_backtop:active{background:' +
    (DARK ? '#272D32' : '#E3E8EA') + '!important;transform:scale(.94)!important;}';
  (document.head || document.documentElement).appendChild(pressStyle);
  function sync(){
    var y = window.scrollY || window.pageYOffset || document.documentElement.scrollTop || 0;
    // A126：约半屏(≈300-400px)即出现，早于用户要求的一屏，主流组件常见阈值 300-500px。
    var show = y > (window.innerHeight || 0) * 0.5;
    btn.style.opacity = show ? '1' : '0';
    btn.style.pointerEvents = show ? 'auto' : 'none';
    btn.style.transform = show ? 'translateY(0)' : 'translateY(8px)';
  }
  function backToTop(e){
    e.stopPropagation();
    window.scrollTo({ top: 0, behavior: 'smooth' });   // 平滑回顶
  }
  btn.addEventListener('click', backToTop);
  // A127 无障碍：键盘 Enter / Space 也能触发（与 click 共用处理），Space 阻止默认滚动。
  btn.addEventListener('keydown', function(e){
    if (e.key === 'Enter' || e.key === ' ' || e.key === 'Spacebar') {
      e.preventDefault();
      backToTop(e);
    }
  });
  window.__hdBacktopSync = sync;
  window.addEventListener('scroll', sync, { passive: true });
  window.addEventListener('resize', sync, { passive: true });
  (document.body || document.documentElement).appendChild(btn);
  sync();
})();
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
  // 否则会把方案2 #14191D 覆盖成旧外壳色，产生割裂。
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
  rs.setProperty('--sub', DARK?'#969FA5':'#616A70', 'important');
  rs.setProperty('--line', DARK?'#333B41':'#D5DBDE', 'important');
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

// In-page audit used by the UX / accessibility / mobile eval. Served from the throwaway frontend's /public.
// Load in the page with:  eval(await (await fetch('/ux_audit.js')).text()); await window.__uxAudit()
// Returns a compact JSON-able object: overflow, tap targets, axe violations, structure, text size, motion.
window.__uxAudit = async function () {
  if (!window.axe) {
    const s = await (await fetch('/axe.min.js')).text();
    (0, eval)(s);
  }
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
  };
  const out = { url: location.pathname, vw: innerWidth, title: document.title };
  out.overflowX = Math.max(0, document.documentElement.scrollWidth - innerWidth);
  const sel = 'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=tab],summary';
  const small = [];
  let interactive = 0;
  document.querySelectorAll(sel).forEach((el) => {
    if (!vis(el)) return;
    if (el.closest('[aria-hidden=true]')) return;
    interactive++;
    const r = el.getBoundingClientRect();
    // a link inside running text is exempt from the target-size rule (WCAG 2.5.8 inline exception)
    const inline = el.tagName === 'A' && getComputedStyle(el).display === 'inline';
    if ((r.width < 44 || r.height < 44) && !inline) {
      small.push({ tag: el.tagName.toLowerCase(), text: (el.getAttribute('aria-label') || el.textContent || el.placeholder || '').trim().slice(0, 30), w: Math.round(r.width), h: Math.round(r.height) });
    }
  });
  out.interactive = interactive;
  out.smallTargets = small.length;
  out.tinyTargets = small.filter((s) => s.w < 24 || s.h < 24).length; // under the WCAG 2.2 AA minimum of 24px
  out.smallSample = small.slice(0, 6);
  // structure
  out.h1 = document.querySelectorAll('h1').length;
  const levels = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis).map((h) => +h.tagName[1]);
  out.headingSkips = levels.filter((l, i) => i > 0 && l - levels[i - 1] > 1).length;
  out.main = document.querySelectorAll('main,[role=main]').length;
  out.nav = document.querySelectorAll('nav,[role=navigation]').length;
  out.lang = document.documentElement.lang;
  out.skipLink = !!document.querySelector('a[href="#main"],a[href^="#main"],a[href="#content"],a[class*="skip"],a[href^="#"][class*="sr-only"]');
  out.currentPage = !!document.querySelector('[aria-current]');
  // text smaller than 12px, among visible leaf text nodes
  let tiny = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    if (!n.nodeValue.trim()) continue;
    const el = n.parentElement;
    if (!el || !vis(el) || /^(SCRIPT|STYLE|NOSCRIPT)$/.test(el.tagName)) continue;
    if (parseFloat(getComputedStyle(el).fontSize) < 12) tiny++;
  }
  out.textUnder12px = tiny;
  // live regions for toasts, reduced motion support
  out.liveRegions = document.querySelectorAll('[aria-live],[role=status],[role=alert]').length;
  let reduced = false;
  try {
    for (const ss of document.styleSheets) {
      for (const r of ss.cssRules || []) {
        if (r.media && /prefers-reduced-motion/.test(r.conditionText || r.media.mediaText || '')) reduced = true;
      }
    }
  } catch (e) { /* cross-origin sheet */ }
  out.reducedMotionCss = reduced;
  // viewport meta
  out.viewportMeta = !!document.querySelector('meta[name=viewport]');
  // axe
  const res = await axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'] } });
  out.axe = res.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, sample: v.nodes.slice(0, 2).map((x) => x.target.join(' ').slice(0, 80)) }));
  out.axeContrast = (res.violations.find((v) => v.id === 'color-contrast') || { nodes: [] }).nodes.length;
  out.axeSerious = out.axe.filter((v) => v.impact === 'serious' || v.impact === 'critical').reduce((s, v) => s + v.nodes, 0);
  return out;
};

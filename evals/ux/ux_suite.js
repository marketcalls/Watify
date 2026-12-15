// UX / accessibility / mobile eval suite. Runs in the page /ux_frame.html (a same-origin iframe of chosen size) of the
// THROWAWAY frontend (public/ux_frame.html, ux_audit.js, axe.min.js, ux_expect.json are copied there by the runner).
// Usage in the browser tool:  eval(await (await fetch('/ux_suite.js')).text()); await __runSuite()
// Returns [{id, tier, desc, result, actual}]. Tiers: M=3, S=2, C=1. Uses only the throwaway backend (login: env.json).
window.__runSuite = async function (cfg) {
  cfg = Object.assign({ be: 'http://localhost:18991', user: 'uxowner', pw: 'Throwaway-' + 'Uu7Qm' + '-pass-23' }, cfg || {});
  const results = [];
  window.__suitePartial = results;
  const rec = (id, tier, desc, ok, actual) => {
    const r = ok === true ? 'PASS' : ok === 'partial' ? 'PARTIAL' : 'FAIL';
    results.push({ id, tier, desc, result: r, actual: String(actual).slice(0, 260) });
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const f = document.getElementById('f');
  const axeSrc = await (await fetch('/axe.min.js')).text();
  const auditSrc = await (await fetch('/ux_audit.js')).text();
  const expect = await (await fetch('/ux_expect.json')).json();
  await fetch(cfg.be + '/api/auth/login', { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }, body: JSON.stringify({ username: cfg.user, password: cfg.pw }) });

  async function load(path, w, h, pre) {
    f.style.width = w + 'px';
    f.style.height = h + 'px';
    await new Promise((r) => { f.onload = r; f.src = path; });
    const win = f.contentWindow;
    if (pre) pre(win);
    await sleep(2500);
    return win;
  }
  const setTheme = (t) => { try { f.contentWindow.localStorage.setItem('watify.theme', t); } catch (e) { /* ignore */ } };
  async function audit(path, w, h) {
    const win = await load(path, w, h);
    win.eval(axeSrc);
    win.eval(auditSrc);
    return win.__uxAudit();
  }
  const PAGES = ['/', '/login', '/register', '/dashboard', '/groups', '/send', '/history', '/connect', '/api-keys', '/profile'];
  const APP = ['/dashboard', '/groups', '/send', '/history', '/connect', '/api-keys', '/profile'];
  const setVal = (win, el, v) => {
    const proto = el.tagName === 'TEXTAREA' ? win.HTMLTextAreaElement.prototype : win.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
    el.dispatchEvent(new win.Event('input', { bubbles: true }));
  };
  const btn = (win, re) => [...win.document.querySelectorAll('button,a')].find((b) => re.test(((b.getAttribute('aria-label') || '') + ' ' + b.textContent.trim()).trim()));

  let win;
  if (!cfg.part2) {
  // ---------------------------------------------------------------- audits at three sizes, dark theme
  setTheme('dark');
  const A = {};
  for (const [w, h] of [[360, 640], [768, 1024], [1280, 800]]) {
    A[w] = [];
    for (const p of PAGES) A[w].push(await audit(p, w, h));
  }
  const all = Object.values(A).flat();

  const over = all.filter((a) => a.overflowX > 0).map((a) => a.vw + a.url + ':' + a.overflowX);
  rec('M-01', 'M', 'no page scrolls sideways at 360, 768 or 1280 px (all 10 pages)', over.length === 0, over.join(',') || 'none');

  const tiny = all.filter((a) => a.tinyTargets > 1 || (a.tinyTargets === 1 && !a.smallSample.some((s) => s.w <= 1)));
  const tinyN = all.reduce((s, a) => s + Math.max(0, a.tinyTargets - (a.smallSample.some((x) => x.w <= 1) ? 1 : 0)), 0);
  rec('M-02', 'M', 'no control is smaller than 24 x 24 px at any size (WCAG 2.2 AA target size)', tinyN === 0, tinyN + ' tiny controls, e.g. ' + tiny.slice(0, 4).map((a) => a.vw + a.url + ':' + a.tinyTargets).join(','));

  // phone: share of controls under 44 px
  let phoneControls = 0, phoneSmall = 0;
  for (const p of APP) {
    const win = await load(p, 360, 640);
    win.document.querySelectorAll('button,select,textarea,input:not([type=checkbox]):not([type=radio]):not([type=hidden]),nav a,summary').forEach((el) => {
      const r = el.getBoundingClientRect();
      if (r.width <= 1 || r.height <= 1) return;
      phoneControls++;
      if (r.height < 44) phoneSmall++;
    });
  }
  const share = phoneSmall / Math.max(1, phoneControls);
  rec('M-03', 'S', 'on a phone (360 px) at least 90% of buttons, inputs and nav links are 44 px tall or more', share <= 0.1 ? true : share <= 0.4 ? 'partial' : false, Math.round(share * 100) + '% under 44px (' + phoneSmall + '/' + phoneControls + ')');

  // history on phone: status and Details reachable without sideways scrolling
  win = await load('/history', 360, 640);
  const rows = [...win.document.querySelectorAll('tbody tr')].slice(0, 6);
  const hidden = rows.filter((tr) => { const c = [...tr.children].pop(); const r = c.getBoundingClientRect(); return r.right > 361 || r.left < -1; }).length;
  const histBadge = rows.some((tr) => /completed|failed|partly|scheduled/i.test(tr.textContent));
  rec('M-04', 'M', 'on a phone, History shows each job\'s status and its Details button without scrolling the table sideways', hidden === 0 && histBadge, hidden + ' of ' + rows.length + ' rows push status/Details off screen');

  // groups on phone: 20 contacts, Remove visible
  win = await load('/groups', 360, 640);
  const rem = [...win.document.querySelectorAll('button')].filter((b) => /^remove/i.test(b.getAttribute('aria-label') || b.textContent.trim()));
  const remHidden = rem.filter((b) => { const r = b.getBoundingClientRect(); return r.right > 361 || r.left < -1; }).length;
  rec('M-05', 'S', 'on a phone, a 20-contact table shows every Remove button without sideways scrolling', rem.length >= 20 && remHidden === 0, rem.length + ' buttons, ' + remHidden + ' off screen');

  // long names / emoji: nothing spills out of its container (excluding scroll boxes)
  let spill = 0;
  for (const p of ['/groups', '/history', '/send']) {
    const w2 = await load(p, 360, 640);
    w2.document.querySelectorAll('h1,h2,h3,p,td,th,span,div,button,a,li').forEach((el) => {
      if (el.clientWidth < 2) return;
      const cs = w2.getComputedStyle(el);
      if (cs.overflowX !== 'visible') return;
      if (el.scrollWidth > el.clientWidth + 2 && el.children.length === 0 && el.textContent.trim().length > 0) spill++;
    });
  }
  rec('M-06', 'C', 'long group names, names with emoji and long links wrap or truncate inside their boxes on a phone', spill === 0, spill + ' text boxes overflow');

  // ---------------------------------------------------------------- axe (dark, 360) and light
  const serious = A[360].map((a) => [a.url, a.axeSerious]).filter((x) => x[1] > 0);
  const sN = serious.reduce((s, x) => s + x[1], 0);
  rec('A-01', 'M', 'dark theme: no serious or critical accessibility violations (contrast, names, labels) on any page', sN === 0 ? true : sN <= 5 ? 'partial' : false, sN + ' nodes: ' + serious.map((x) => x.join(':')).join(' '));
  setTheme('light');
  let lightN = 0; const lightList = [];
  for (const p of PAGES) {
    const a = await audit(p, 360, 640);
    if (a.axeSerious) { lightN += a.axeSerious; lightList.push(a.url + ':' + a.axeSerious); }
  }
  rec('A-02', 'M', 'light theme: no serious or critical accessibility violations on any page', lightN === 0 ? true : lightN <= 5 ? 'partial' : false, lightN + ' nodes: ' + lightList.join(' '));
  setTheme('dark');
  const minor = A[360].flatMap((a) => a.axe.filter((v) => v.impact !== 'serious' && v.impact !== 'critical').map((v) => v.id));
  const minorSet = [...new Set(minor)];
  rec('A-03', 'C', 'no moderate or minor accessibility findings either (axe best practice rules)', minorSet.length === 0 ? true : minorSet.length <= 2 ? 'partial' : false, minorSet.join(','));

  // structure on every page
  const titles = A[1280].map((a) => a.title);
  const struct = A[1280].filter((a) => a.h1 !== 1 || a.main !== 1 || !a.lang || !a.viewportMeta).map((a) => a.url);
  rec('A-04', 'M', 'every page has one h1, a main landmark, a language, a viewport tag and its own title', struct.length === 0 && new Set(titles).size === titles.length, 'structure issues: ' + (struct.join(',') || 'none') + '; ' + new Set(titles).size + '/' + titles.length + ' distinct titles');
  const noSkip = A[1280].filter((a) => a.url !== '/login' && a.url !== '/register' && !a.skipLink && !['/'].includes(a.url)).length;
  win = await load('/dashboard', 1280, 800);
  const sk = win.document.querySelector('a[href^="#"]');
  const target = sk && win.document.getElementById(sk.getAttribute('href').slice(1));
  sk && sk.focus();
  const skr = sk ? sk.getBoundingClientRect() : { width: 0 };
  rec('A-05', 'S', 'a skip-to-content link exists, points at real content, and shows when focused', !!(sk && target && skr.width > 20), (sk ? sk.textContent.trim() : 'no link') + ', target ' + !!target + ', focused width ' + Math.round(skr.width));
  const noCur = A[1280].filter((a) => APP.includes(a.url) && a.url !== '/profile' && !a.currentPage).length;
  rec('A-06', 'S', 'the current page is marked in the navigation (aria-current)', noCur === 0, noCur + ' pages without');

  }
  // reduced motion + focus ring rule
  const hasReduced = (await audit('/send', 1280, 800)).reducedMotionCss;
  const usesAnim = await (async () => { const w2 = await load('/connect', 1280, 800); return [...w2.document.querySelectorAll('*')].some((e) => /animate-|transition/.test(e.className && e.className.toString())); })();
  rec('A-07', 'S', 'animations and transitions respect "reduce motion" (a prefers-reduced-motion rule exists)', hasReduced || !usesAnim, 'reduced-motion css: ' + hasReduced + ', animated elements: ' + usesAnim);
  win = await load('/send', 1280, 800);
  const ctr = [...win.document.querySelectorAll('textarea,select,input,button,a')].filter((e) => e.getBoundingClientRect().width > 1).slice(0, 12);
  let ring = 0;
  ctr.forEach((e) => { e.focus(); const cs = win.getComputedStyle(e); if ((cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || cs.boxShadow !== 'none') ring++; });
  rec('A-08', 'S', 'focused controls show a visible ring (outline or shadow), checked on 12 controls of the Send page', ring >= ctr.length - 1, ring + '/' + ctr.length);

  // dialog behaviour: Delete group
  win = await load('/groups', 1280, 800);
  const opener = btn(win, /^Delete group/);
  opener.focus(); opener.click(); await sleep(500);
  const dlg = win.document.querySelector('[role=alertdialog],[role=dialog]');
  let okD = !!dlg && dlg.getAttribute('aria-modal') === 'true' && !!dlg.getAttribute('aria-labelledby');
  const inside = !!dlg && dlg.contains(win.document.activeElement);
  const bs = dlg ? [...dlg.querySelectorAll('button')] : [];
  let trapped = false;
  if (bs.length) {
    bs[bs.length - 1].focus();
    const ev = new win.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true });
    win.document.dispatchEvent(ev);
    trapped = ev.defaultPrevented && dlg.contains(win.document.activeElement);
  }
  win.document.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
  await sleep(400);
  const closed = !win.document.querySelector('[role=alertdialog],[role=dialog]');
  const back = win.document.activeElement === opener;
  rec('A-09', 'M', 'confirm dialogs are labelled modal dialogs: focus moves in, Tab stays inside, Escape closes, focus returns to the button', okD && inside && trapped && closed && back, `labelled ${okD}, focus in ${inside}, trap ${trapped}, esc closes ${closed}, focus back ${back}`);

  // toasts: live region present before any message
  win = await load('/groups', 1280, 800);
  const liveBefore = win.document.querySelectorAll('[aria-live],[role=status],[role=alert]').length;
  rec('A-10', 'S', 'a live region for messages exists on the page before a message appears (so screen readers announce it)', liveBefore > 0, liveBefore + ' live regions on load');

  // form errors: bad login
  win = await load('/login', 1280, 800);
  const u = win.document.querySelector('input[autocomplete=username],input[name=username],input[type=text]');
  const p = win.document.querySelector('input[type=password]');
  setVal(win, u, 'nobody-xyz'); setVal(win, p, 'wrong-password-123');
  const sub = win.document.querySelector('button[type=submit]');
  sub.click(); await sleep(1800);
  const alertEl = win.document.querySelector('[role=alert]');
  const described = [u, p].some((i) => i.getAttribute('aria-invalid') === 'true' || i.getAttribute('aria-describedby'));
  rec('A-11', 'S', 'a failed sign-in is announced (role=alert) and the fields are marked invalid or described by the error', !!alertEl && described, `alert ${!!alertEl}, field linked ${described}`);

  // ---------------------------------------------------------------- states
  // 503 shown as a friendly message
  win = await load('/groups', 1280, 800, (w2) => {
    const real = w2.fetch.bind(w2);
    w2.fetch = (url, init) => {
      if (init && init.method === 'POST' && String(url).endsWith('/api/groups')) {
        return Promise.resolve(new w2.Response(JSON.stringify({ error: 'storage_unavailable', detail: 'The server cannot write to its storage right now. Nothing was saved; try again shortly.', request_id: 'abc' }), { status: 503, headers: { 'content-type': 'application/json', 'Retry-After': '5' } }));
      }
      return real(url, init);
    };
  });
  const gi = [...win.document.querySelectorAll('input')].find((i) => i.placeholder === 'e.g. crew');
  setVal(win, gi, 'Busy test 2'); await sleep(200);
  btn(win, /^Create$/).click(); await sleep(1500);
  const bodyText = win.document.body.innerText;
  const raw = /storage_unavailable|database_busy/.test(bodyText);
  const friendly = /try again/i.test(bodyText);
  const inAlert = [...win.document.querySelectorAll('[role=alert],[role=status]')].some((e) => /try again/i.test(e.textContent));
  rec('S-01', 'M', 'a 503 database_busy / storage_unavailable is shown as a plain sentence with "try again", announced, never as a raw code', !raw && friendly && inAlert, `raw code shown ${raw}, friendly ${friendly}, announced ${inAlert}`);

  // history: erased rows, outcome badge, resend dialog
  win = await load('/history', 1280, 800);
  for (let i = 0; i < 20 && win.document.querySelectorAll('tbody tr').length < 3; i++) await sleep(500);
  const row = (n) => [...win.document.querySelectorAll('tbody tr')].find((tr) => new RegExp('^#' + n + '(?!\\d)').test(tr.textContent.trim()));
  const clickDetails = async (tr) => { const b = [...tr.querySelectorAll('button')].find((x) => /details/i.test(x.textContent)); b.click(); await sleep(1500); };
  await clickDetails(row(4));
  const t4 = win.document.body.innerText;
  const erasedShown = /\(erased\)|erased/i.test(t4) && !/\bnull\b|\bNone\b/.test(t4);
  rec('S-02', 'S', 'a recipient whose data was erased shows as "(erased)" (never blank, null or None) in the job details', erasedShown, erasedShown ? 'shown' : 'not found');
  const r2 = row(2);
  const partlyBadge = /partly/i.test(r2.textContent);
  await clickDetails(r2);
  const rs = btn(win, /resend failed/i);
  let resendOk = false, dlgText = '';
  if (rs) {
    rs.click(); await sleep(600);
    const d2 = win.document.querySelector('[role=alertdialog],[role=dialog]');
    dlgText = d2 ? d2.textContent : '';
    resendOk = !!d2 && /resend/i.test(dlgText) && /unconfirmed|no answer|failed/i.test(dlgText);
    win.document.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await sleep(300);
  }
  rec('S-03', 'M', 'a partly accepted job shows a "partly" badge in words, and its Resend dialog explains who will be resent', partlyBadge && resendOk, `badge ${partlyBadge}, button ${!!rs}, dialog ${resendOk}`);
  win = await load('/groups', 1280, 800);
  const empty = btn(win, /Empty group/);
  empty.click(); await sleep(600);
  const et = win.document.body.innerText;
  rec('S-04', 'S', 'an empty group explains what to do next instead of showing an empty table', /no contacts|add (a )?contact|nobody|empty/i.test(et.replace(/Empty group/gi, '')), (et.match(/no contacts[^\n]*|add[^\n]{0,40}/i) || ['no hint'])[0]);

  // ---------------------------------------------------------------- privacy UI and dashboard
  const pages = ['/profile', '/api-keys', '/dashboard'];
  let exportFound = null, eraseFound = null, retentionNote = false, privPage = null;
  const calls = [];
  for (const pg of ['/profile', '/api-keys', '/privacy', '/settings']) {
    const w2 = await load(pg, 1280, 800, (x) => {
      const real = x.fetch.bind(x);
      x.fetch = (u, i) => { calls.push((i && i.method || 'GET') + ' ' + String(u).replace(/^https?:\/\/[^/]+/, '')); return real(u, i); };
    });
    const e1 = btn(w2, /export (my |all )?data|download (my )?data/i);
    const e2 = btn(w2, /erase/i);
    if (e1 && !exportFound) { exportFound = { win: w2, el: e1 }; privPage = pg; }
    if (e2 && !eraseFound) { eraseFound = { win: w2, el: e2 }; privPage = privPage || pg; }
    if (/retention|how long.*(kept|keep)|kept (for|until)|history is kept|deleted automatically/i.test(w2.document.body.innerText)) retentionNote = true;
    if (exportFound && eraseFound) break;
  }
  let exportOk = false;
  if (exportFound) {
    const n0 = calls.length;
    exportFound.el.click(); await sleep(2500);
    exportOk = calls.slice(n0).some((c) => /GET \/api\/export/.test(c));
  }
  rec('P-01', 'M', 'the owner can export all their data from the website (an "Export my data" control that downloads GET /api/export)', exportOk, exportFound ? 'on ' + privPage + ', request made: ' + exportOk : 'no control found');

  let eraseOk = false, eraseNote = 'no control found';
  if (eraseFound) {
    const w2 = eraseFound.win;
    const ph = [...w2.document.querySelectorAll('input')].find((i) => /phone|number|\+91/i.test((i.placeholder || '') + (i.getAttribute('aria-label') || '') + (i.labels && i.labels[0] ? i.labels[0].textContent : '')));
    if (ph) {
      setVal(w2, ph, '+919900011111'); await sleep(200);
      btn(w2, /erase/i).click(); await sleep(700);
      const d3 = w2.document.querySelector('[role=alertdialog],[role=dialog]');
      const before = calls.length;
      if (d3) {
        const cb = [...d3.querySelectorAll('button')].pop();
        cb.click(); await sleep(2000);
      }
      const post = calls.slice(before).some((c) => /POST \/api\/privacy\/erase/.test(c));
      const msg = [...w2.document.querySelectorAll('[role=status],[role=alert]')].some((e) => /erased|removed/i.test(e.textContent));
      eraseOk = !!d3 && post && msg;
      eraseNote = `confirm dialog ${!!d3}, request ${post}, result announced ${msg}`;
    } else eraseNote = 'no phone field';
  }
  rec('P-02', 'M', 'the owner can erase a person by phone number from the website, after a confirm dialog, and is told it was done', eraseOk, eraseNote);
  rec('P-03', 'S', 'the page says how long history is kept (retention in days, or "until you delete it")', retentionNote && !!privPage, retentionNote ? 'note on ' + privPage : 'no note');

  // dashboard tile exact
  win = await load('/dashboard', 1280, 800);
  await sleep(1500);
  const tiles = [...win.document.querySelectorAll('div')].filter((d) => /Sent to WhatsApp \(24h\)/.test(d.textContent) && d.children.length === 2 && d.children[0].textContent.trim().startsWith('Sent'));
  const val = (t) => { const v = t.querySelector('[data-stat-value]') || t.children[1]; return parseInt(v.textContent.replace(/\D/g, ''), 10); };
  const shown = tiles.length ? val(tiles[tiles.length - 1]) : NaN;
  rec('D-01', 'M', 'the Dashboard "Sent to WhatsApp (24h)" tile equals the true number of messages accepted in the last 24 hours', shown === expect.sent24h, `tile ${shown}, true ${expect.sent24h}`);
  const mid = new Date(); mid.setHours(0, 0, 0, 0);
  const todayTrue = expect.jobs_created.filter((c) => new Date(c).getTime() >= mid.getTime()).length;
  const jt = [...win.document.querySelectorAll('div')].filter((d) => d.children.length === 2 && /^Jobs today/i.test(d.children[0].textContent.trim()));
  const jshown = jt.length ? val(jt[jt.length - 1]) : NaN;
  rec('D-02', 'S', 'the "Jobs today" tile is also exact', jshown === todayTrue, `tile ${jshown}, true ${todayTrue}`);
  const sr = await fetch(cfg.be + '/api/jobs/summary', { credentials: 'include' });
  let sj = null; try { sj = await sr.json(); } catch (e) { /* ignore */ }
  rec('D-03', 'S', 'a summary endpoint GET /api/jobs/summary returns exact counts (sent_24h matches the database)', sr.status === 200 && sj && sj.sent_24h === expect.sent24h, `status ${sr.status}, sent_24h ${sj && sj.sent_24h}`);
  return results;
};

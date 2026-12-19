// Helpers shared by the site scripts. Injected together with one site script into the task's tab.
if (!window.__bhasha) {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const visible = el => {
    if (!el) return false;
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05;
  };
  // Really visible: the element (or something inside it) is what is on top at its centre. Sites stack hidden
  // buttons under visible ones (e.g. Swiggy's ADD / "− 1 +"), and CSS visibility alone says they are all visible.
  const onTop = el => {
    if (!visible(el)) return false;
    const r = el.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!t && (t === el || el.contains(t));
  };
  async function waitFor(fn, timeout = 15000, every = 300) {
    const end = Date.now() + timeout;
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch {} await sleep(every); }
    return null;
  }
  const text = el => (el?.innerText || el?.getAttribute?.('aria-label') || '').trim();
  const buttons = (root = document) => [...root.querySelectorAll('button, [role=button], a[href], [role=option], li[tabindex]')].filter(visible);
  const findButton = (re, root) => buttons(root).find(b => re.test(text(b)));

  let ctx = { id: null, task: null };
  const report = (message, detail) => chrome.runtime.sendMessage({ bhasha: 'progress', id: ctx.id, message, detail });
  const finish = (status, message, detail) =>
    chrome.runtime.sendMessage({ bhasha: 'done', id: ctx.id, status, message, detail, focus: ctx.focus || null });
  const nextStage = stage => chrome.runtime.sendMessage({ bhasha: 'next_stage', id: ctx.id, stage });

  // Never press the booking / payment button, whatever a site script asks for.
  function safeClick(el) {
    const finalRe = ctx.task?.final ? new RegExp(ctx.task.final, 'i') : null;
    if (finalRe && finalRe.test(text(el))) throw new Error('refused to press the final button: ' + text(el).slice(0, 40));
    el.scrollIntoView({ block: 'center' });
    el.click();
  }

  // Point at the final button and leave it to the user.
  function handOver(el, label) {
    document.getElementById('bhasha-hint')?.remove();
    el = el.closest('button, [role=button], a') || el;      // outline the whole button, not the text inside it
    el.scrollIntoView({ block: 'center' });
    el.style.outline = '4px solid #0d9488';
    el.style.outlineOffset = '3px';
    el.style.boxShadow = '0 0 0 10px rgba(13,148,136,.25)';
    const r = el.getBoundingClientRect();
    // centre of the button on the physical screen, as fractions (for the Qwen3-VL screen check's crop)
    const top = screenY + (outerHeight - innerHeight), left = screenX + (outerWidth - innerWidth) / 2;
    ctx.focus = { fx: (left + r.left + r.width / 2) / screen.width, fy: (top + r.top + r.height / 2) / screen.height };
    const tip = document.createElement('div');
    tip.id = 'bhasha-hint';
    tip.textContent = label;
    Object.assign(tip.style, {
      position: 'fixed', zIndex: 2147483647, left: Math.max(8, Math.min(r.left, innerWidth - 330)) + 'px',
      top: Math.max(8, r.top - 58) + 'px', maxWidth: '320px', padding: '10px 14px', borderRadius: '10px',
      background: '#0f172a', color: '#fff', font: '600 14px/1.35 system-ui, sans-serif', boxShadow: '0 8px 24px rgba(0,0,0,.3)',
      pointerEvents: 'none',
    });
    document.body.appendChild(tip);
  }

  function banner(message) {   // shown when the assistant hands over without a final button (sign-in, problem)
    document.getElementById('bhasha-hint')?.remove();
    const b = document.createElement('div');
    b.id = 'bhasha-hint'; b.textContent = 'BHASHA AI: ' + message;
    Object.assign(b.style, { position: 'fixed', zIndex: 2147483647, left: '50%', top: '12px', transform: 'translateX(-50%)',
      padding: '10px 16px', borderRadius: '10px', background: '#0f172a', color: '#fff', font: '600 14px system-ui, sans-serif' });
    document.body.appendChild(b);
    setTimeout(() => b.remove(), 12000);
  }

  // Name matching shared by the shop scripts: exact > contains > share of words. Returns null below `min`.
  const norm = t => (t || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
  function score(want, have) {
    want = norm(want); have = norm(have);
    if (!want || !have) return 0;
    if (have === want) return 100;
    if (have.includes(want)) return 80 - Math.min(30, (have.length - want.length) / 10);
    const words = want.split(' ').filter(w => w.length > 1);
    return words.length ? words.filter(w => have.includes(w)).length / words.length * 50 : 0;
  }
  function best(want, list, nameOf, min = 40) {
    let top = null, topScore = 0;
    for (const el of list) { const sc = score(want, nameOf(el)); if (sc > topScore) { top = el; topScore = sc; } }
    return topScore >= min ? top : null;
  }
  // Visible element whose own text matches (sites often use plain divs and spans as buttons). Returns the innermost
  // match: a click there bubbles up to every handler (Zomato puts onClick on a <span> inside its <button>).
  function byText(re, maxLen = 60, root = document) {
    const els = [...root.querySelectorAll('button, [role=button], a, div, span, p')].filter(e => {
      const t = (e.innerText || '').trim();
      return t && t.length <= maxLen && re.test(t) && visible(e);
    });
    const inner = els.filter(e => !els.some(o => o !== e && e.contains(o)));
    const el = inner[inner.length - 1];
    return el || null;
  }
  // Walk up from `el` until `test(node)` (at most `levels` steps).
  function up(el, test, levels = 8) {
    for (let n = el, i = 0; n && i <= levels; n = n.parentElement, i++) if (test(n)) return n;
    return null;
  }
  const money = t => ((t || '').match(/₹\s?[\d,]+(\.\d+)?/) || [])[0] || null;

  window.__bhasha = { sleep, visible, onTop, waitFor, text, buttons, findButton, report, finish, nextStage, safeClick, handOver, banner,
                      norm, score, best, byText, up, money,
                      setCtx: c => { ctx = c; }, get ctx() { return ctx; } };
}

// Any-website mode: for a site we have no script for (or when a site script gets stuck), read what is clickable on
// the page, ask BHASHA's server (Google Gemini) for the next step, do it, and repeat. Our rules, here and on the
// server, not the model's: the final pay / book / send button is never clicked (it is highlighted for the user),
// passwords, OTPs and card details are never typed, and nothing typed in boxes is sent anywhere (labels only).
if (!window.__bhashaAgent) {
  window.__bhashaAgent = true;
  const B = window.__bhasha;
  const FINAL = /\b(pay|payment|place (your )?order|buy now|book( now| tickets?| ride)?|confirm( (order|booking|payment))?|request( (ride|uber|auto|cab))?|send|submit|subscribe|purchase|checkout|proceed to (pay|checkout)|transfer|donate)\b/i;
  const PICK = 'a[href], button, input:not([type=hidden]), textarea, select, summary, [role=button], [role=link], [role=tab], ' +
    '[role=menuitem], [role=option], [role=checkbox], [role=radio], [role=searchbox], [role=combobox], [role=switch], ' +
    '[contenteditable=true], [contenteditable=""]';
  const sensitive = el => /password/i.test(el.type || '') || /cc-|one-time-code|current-password|new-password/i.test(el.autocomplete || '');
  let els = [];

  function label(el) {
    const own = el.getAttribute('aria-label') || el.getAttribute('title') || '';
    const txt = (el.innerText || '').replace(/\s+/g, ' ').trim();
    const img = el.querySelector?.('img[alt]')?.alt || '';
    const val = el.tagName === 'INPUT' && /^(button|submit|reset)$/i.test(el.type) ? el.value : '';
    // what the user sees first; a long tooltip ("You're encouraged to log in...") only for icon-only buttons
    return (txt || own || img || val).replace(/\s+/g, ' ').trim().slice(0, 80);
  }
  function kind(el) {
    if (el.isContentEditable) return 'text box';
    if (el.tagName === 'INPUT') return `input (${el.type || 'text'})`;
    if (el.tagName === 'TEXTAREA') return 'text box';
    if (el.tagName === 'SELECT') return 'dropdown';
    if (el.tagName === 'A') return 'link';
    return el.getAttribute('role') || 'button';
  }
  function snapshot() {
    const seen = new Set();
    els = [...document.querySelectorAll(PICK)].filter(el => {
      if (!B.visible(el)) return false;
      const r = el.getBoundingClientRect();
      if (r.bottom < -50 || r.top > innerHeight * 2) return false;          // this screen and the next
      const key = kind(el) + '|' + label(el) + '|' + (el.placeholder || '');
      if (seen.has(key) && !/input|text box/.test(kind(el))) return false;    // the same link repeated
      seen.add(key);
      return label(el) || el.placeholder || /input|text box|dropdown/.test(kind(el));
    }).slice(0, 120);
    return { url: location.href, title: document.title, elements: els.map((el, id) => ({
      id, kind: kind(el), text: label(el), placeholder: (el.placeholder || '').slice(0, 60), sensitive: sensitive(el) })) };
  }

  function typeInto(el, text, submit) {
    el.scrollIntoView({ block: 'center' });
    el.focus();
    if (el.isContentEditable) {
      document.execCommand('selectAll', false, null);
      document.execCommand('insertText', false, text);
    } else {
      const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, text);   // works with React-style inputs too
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    }
    if (submit) {
      for (const type of ['keydown', 'keypress', 'keyup'])
        el.dispatchEvent(new KeyboardEvent(type, { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
      if (el.form && !el.form.querySelector('[type=password]')) setTimeout(() => el.form?.requestSubmit?.(), 300);
    }
  }

  function stopAtFinal(el, reason) {
    B.handOver(el, 'BHASHA AI stopped here. Check everything, then press it yourself.');
    return B.finish('ready', 'final_step', { button: B.text(el).slice(0, 40), via: 'agent', reason });
  }

  async function agentStage(task) {
    window.__bhashaAgentBusy = true;
    try {
      await B.waitFor(() => document.readyState === 'complete', 8000, 200);
      await B.sleep(1200);                                        // let the page draw its buttons
      for (let step = 0; step < 15; step++) {
        const page = snapshot();
        const a = await chrome.runtime.sendMessage({ bhasha: 'agent_step', id: B.ctx.id, page });
        if (!a || a.error) {
          B.banner('the any-website helper could not answer' + (a?.error ? ': ' + String(a.error).slice(0, 80) : '.'));
          return B.finish('needs_user', 'agent_unavailable', a?.error || '');
        }
        B.report('agent', `${a.action}${a.id !== undefined ? ' #' + a.id : ''} ${a.reason || ''}`.trim());
        const el = els[a.id];
        if (a.action === 'done') return B.finish('done', 'agent_done', a.say || '');
        if (a.action === 'ask_user') { B.banner(a.say || 'please take over here.'); return B.finish('needs_user', 'agent_ask', a.say || ''); }
        if (a.action === 'final') {
          if (!el) return B.finish('needs_user', 'agent_ask', a.say || '');
          return stopAtFinal(el, a.reason);
        }
        if (a.action === 'scroll') { scrollBy({ top: innerHeight * 0.8, behavior: 'instant' }); await B.sleep(700); continue; }
        if (a.action === 'wait') { await B.sleep(1500); continue; }
        if (!el) continue;
        B.nextStage('agent');                     // if this opens a new page, carry on there
        if (a.action === 'click') {
          if (FINAL.test(label(el))) return stopAtFinal(el, 'final button');   // our rule, whatever the model chose
          B.safeClick(el);
        } else if (a.action === 'type') {
          if (sensitive(el)) { B.banner('please fill this in yourself.'); return B.finish('needs_user', 'agent_ask', 'sensitive field'); }
          typeInto(el, String(a.text || ''), !!a.submit);
        }
        await B.sleep(1800);
        chrome.runtime.sendMessage({ bhasha: 'stay', id: B.ctx.id });   // still on this page: no need to start over
      }
      B.banner('this is taking too many steps. Please finish it here.');
      return B.finish('needs_user', 'agent_ask', 'step limit');
    } finally {
      window.__bhashaAgentBusy = false;
    }
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage !== 'agent') return;
    B.setCtx({ id: msg.id, task: { ...msg.task, final: FINAL.source } });
    agentStage(msg.task).catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

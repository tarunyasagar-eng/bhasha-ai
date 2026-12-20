// Blinkit and Zepto: search each item, add the best-matching product with the right quantity, open the cart and
// point at the shop's own pay / proceed button (or its sign-in). One search page per item.
if (!window.__bhashaGrocery) {
  window.__bhashaGrocery = true;
  const B = window.__bhasha;
  const SITES = {
    blinkit: {
      search: q => 'https://blinkit.com/s/?q=' + encodeURIComponent(q),
      adds: () => [...document.querySelectorAll('div, button')].filter(e => e.children.length === 0 && (e.innerText || '').trim() === 'ADD' && B.visible(e)),
      plus: card => card.querySelector('.icon-plus')?.closest('button'),
      minus: card => card.querySelector('.icon-minus')?.closest('button'),
      openCart: async () => { B.nextStage('cart'); location.href = 'https://blinkit.com/cart'; return 'navigating'; },
    },
    zepto: {
      search: q => 'https://www.zepto.com/search?query=' + encodeURIComponent(q),
      adds: () => [...document.querySelectorAll('button')].filter(b => /^\s*add\s*$/i.test(b.innerText || '') && B.visible(b)),
      plus: card => card.querySelector('button[aria-label="Increase quantity"]'),
      minus: card => card.querySelector('button[aria-label="Decrease quantity"]'),
      openCart: async () => { document.querySelector('[data-testid="cart-btn"], button[aria-label="Cart"]')?.click(); await B.sleep(2500); return 'open'; },
    },
  };
  const site = () => SITES[B.ctx.task.site];
  const cardOf = el => B.up(el, n => (n.innerText || '').includes('₹') && (n.innerText || '').length > 30, 8);
  const NOT_NAME = /₹|^add$|mins?$|^\d+$|off$|options?$|^\d+(\.\d+)?\s*(g|kg|ml|l|ltr|litre|pc|pcs|pack|x)\b/i;
  const nameOf = card => (card.innerText || '').split('\n').map(s => s.trim()).filter(s => s && !NOT_NAME.test(s))
    .sort((a, b) => b.length - a.length)[0] || '';
  const qtyOf = card => {   // the number between the shop's - and + buttons (0 when it still shows ADD)
    const p = site().plus(card), m = site().minus(card);
    const box = p && m && B.up(p.parentElement, n => n.contains(m), 3);
    const n = box && [...box.querySelectorAll('*')].find(e => e.children.length === 0 && /^\d+$/.test((e.innerText || '').trim()));
    return n ? +n.innerText.trim() : 0;
  };

  // With no delivery location the shop lays a location box over the page and swallows every ADD click.
  const locationPrompt = () => document.querySelector('[class*=LocationOverlay]') ||
    B.byText(/provide your delivery location|select (your )?(delivery )?location|enter (your )?delivery location/i, 90);
  async function locationGate() {
    if (!locationPrompt()) return true;
    B.report('needs_location');
    B.banner('set your delivery location here (Detect my location, or type your area). I will carry on by myself.');
    const detect = B.byText(/^detect my location$/i, 30);
    if (detect) B.safeClick(detect);                     // the browser then asks you to allow location
    return !!await B.waitFor(() => !locationPrompt(), 90000, 500);
  }
  const sizePicker = () => [...document.querySelectorAll('[role=dialog], [aria-modal=true], [class*=Modal], [class*=modal]')]
    .find(d => B.visible(d) && /ADD/.test(d.innerText || ''));

  async function addOne(card, want) {
    const add = site().adds().find(a => card.contains(a));
    if (add && !qtyOf(card)) {
      card.scrollIntoView({ block: 'center' }); await B.sleep(300);
      B.safeClick(add);
      await B.waitFor(() => qtyOf(card) || sizePicker(), 3000, 200);
      const picker = !qtyOf(card) && sizePicker();
      if (picker) {   // a size picker opened: take the first size it offers
        const choice = [...picker.querySelectorAll('div, button')].find(e => e.children.length === 0 && (e.innerText || '').trim() === 'ADD' && B.visible(e));
        if (choice) { B.safeClick(choice); await B.sleep(1200); document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); }
      } else if (!qtyOf(card)) {                         // the click didn't land: try once more, on the button itself
        B.safeClick(add.closest('[role=button], button') || add);
        await B.waitFor(() => qtyOf(card), 3000, 200);
      }
    }
    for (let i = 0; i < want + 4 && qtyOf(card) && qtyOf(card) < want; i++) {
      const before = qtyOf(card); B.safeClick(site().plus(card)); await B.waitFor(() => qtyOf(card) !== before, 2000, 150);
    }
    for (let i = 0; i < 10 && qtyOf(card) > want; i++) {
      const before = qtyOf(card); B.safeClick(site().minus(card)); await B.waitFor(() => qtyOf(card) !== before, 2000, 150);
    }
    return qtyOf(card);
  }

  async function searchStage(task, i) {
    const item = task.items[i];
    if (!await locationGate()) {
      B.banner('set your delivery location, then ask me again.');
      return B.finish('needs_user', 'address');
    }
    const ok = await B.waitFor(() => site().adds().length > 0, 15000);
    const added = task.added || [];
    if (!ok) {
      B.report('not found', item.query);
    } else {
      // The shop's own ranking is good for plain words ("milk"); prefer a product that names what was asked.
      const cards = site().adds().map(cardOf).filter(Boolean);
      const card = B.best(item.query, cards, nameOf) || B.best(item.name, cards, nameOf) || cards[0];
      const got = await addOne(card, item.quantity);
      B.report('added', `${got} × ${nameOf(card)}`);
    }
    if (i + 1 < task.items.length) {
      B.nextStage('search:' + (i + 1));
      location.href = site().search(task.items[i + 1].query);
      return;
    }
    if (await site().openCart() === 'navigating') return;
    return cartStage(task);
  }

  async function cartStage(task) {
    const finalRe = new RegExp(task.final, 'i');
    const btn = await B.waitFor(() => B.byText(/login to proceed|login to (continue|checkout)/i, 30) || B.byText(finalRe, 40) ||
      B.byText(/select (delivery )?address|add (new )?address|enter (delivery )?address|select location/i, 40) ||
      B.byText(/^proceed\b|^checkout$|^continue\b/i, 30), 15000);
    if (!btn) return B.finish('needs_user', 'no_pay_button');
    const box = B.up(btn, n => /₹/.test(n.innerText || ''), 4);
    const total = B.money(box?.innerText) || B.money((B.byText(/grand total|to pay/i, 80) || {}).innerText);
    const t = B.text(btn);
    if (/login/i.test(t)) {
      B.handOver(btn, `BHASHA AI: your cart is ready${total ? ' (' + total + ')' : ''}. Sign in here yourself to continue.`);
      return B.finish('needs_user', 'sign_in', { total });
    }
    if (/address|location/i.test(t)) {
      B.handOver(btn, 'BHASHA AI: choose the delivery address, then pay yourself.');
      return B.finish('needs_user', 'address', { total });
    }
    // Signed in: the cart's main button leads to payment. Point at it; the user presses it.
    B.handOver(btn, `BHASHA AI stopped here. Check the cart${total ? ' (' + total + ')' : ''}, then press it yourself.`);
    return B.finish('ready', 'final_step', { total, button: t.slice(0, 40) });
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const [stage, arg] = String(msg.stage).split(':');
    const run = { search: t => searchStage(t, +arg || 0), cart: cartStage }[stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

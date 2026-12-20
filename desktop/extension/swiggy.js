// Swiggy: search the dish, add it, add the other dishes from the same restaurant, set quantities in the cart,
// then point at the pay button. Selectors are Swiggy's own data-testid labels (its CSS class names change).
if (!window.__bhashaSwiggy) {
  window.__bhashaSwiggy = true;
  const B = window.__bhasha;
  const norm = s => (s || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();

  function dishName(card) {   // the readable description starts "Veg Item. Masala Dosa. ..."
    const m = (card.innerText || '').match(/(?:Veg|Non-veg|Egg) Item\.\s*([^.]+)\./i);
    return m ? m[1].trim() : (card.innerText || '').split('\n').map(s => s.trim()).find(s => s.length > 2) || '';
  }

  function bestCard(name, root = document) {
    const want = norm(name), words = want.split(' ');
    let best = null, bestScore = 0;
    for (const card of root.querySelectorAll('[data-testid="normal-dish-item"]')) {
      if (!B.visible(card)) continue;
      const have = norm(dishName(card));
      const score = have === want ? 100 : have.includes(want) ? 80 - (have.length - want.length) / 10
                  : words.filter(w => have.includes(w)).length / words.length * 50;
      if (score > bestScore) { best = card; bestScore = score; }
    }
    return bestScore >= 40 ? best : null;
  }

  // "Items already in cart. Your cart contains items from other restaurant... reset your cart?" (no ARIA labels)
  const otherRestaurantPrompt = () => [...document.querySelectorAll('div')].find(d =>
    /^items already in cart/i.test((d.innerText || '').trim()) && (d.innerText || '').length < 60 && B.visible(d));

  // A new order replaces the cart from another restaurant (Swiggy's cart holds one restaurant). Not a payment step.
  async function replaceCart() {
    const yes = B.byText(/^(yes,? )?start afresh$|^replace( cart)?$|^yes,? (replace|clear)/i, 30);
    if (!yes) return false;
    B.safeClick(yes);
    B.report('replaced_cart');
    return !!await B.waitFor(() => document.querySelector('[data-testid="menu-view-cart-footer"]'), 8000);
  }

  async function addCard(card) {
    // Both ADD and "− 1 +" are always in the markup; whichever is clickable on top shows the real state.
    // "+" on top = already in the cart (the quantity is set later, in the cart).
    card.scrollIntoView({ block: 'center', inline: 'center' });
    await B.sleep(400);
    const btns = [...card.querySelectorAll('button')].filter(B.onTop);
    if (btns.some(b => b.innerText.trim() === '+')) return 'added';
    const add = btns.find(b => /^\s*ADD\s*$/i.test(b.innerText));
    if (!add) return 'no_add_button';
    B.safeClick(add);
    // Either a customisation sheet (extras are optional: keep the default), a "replace cart?" question, or done.
    const outcome = await B.waitFor(() => {
      if (otherRestaurantPrompt()) return 'other_restaurant';
      const dlg = document.querySelector('[role=dialog], [aria-modal=true]');
      if (dlg && B.visible(dlg)) return dlg;
      if (document.querySelector('[data-testid="menu-view-cart-footer"]')) return 'added';
      return null;
    }, 8000);
    if (outcome === 'other_restaurant') return await replaceCart() ? 'added' : 'cart_has_other_restaurant';
    if (outcome && outcome !== 'added') {
      const t = outcome.innerText || '';
      if (/replace|start afresh|items already in cart|discard/i.test(t)) return await replaceCart() ? 'added' : 'cart_has_other_restaurant';
      const confirm = B.findButton(/add item to cart|add item|continue/i, outcome);
      if (!confirm) return 'customisation_needed';
      B.safeClick(confirm);
      await B.waitFor(() => document.querySelector('[data-testid="menu-view-cart-footer"]'), 8000);
    }
    return document.querySelector('[data-testid="menu-view-cart-footer"]') ? 'added' : 'not_added';
  }

  async function searchStage(task) {
    const first = task.items[0];
    B.report('searching', first.name);
    if (!await B.waitFor(() => document.querySelector('[data-testid="normal-dish-item"]'), 20000))
      return B.finish('needs_user', 'no_results', first.name);
    const card = bestCard(first.name);
    if (!card) return B.finish('needs_user', 'no_match', first.name);
    B.report('adding', `${dishName(card)}`);
    const r = await addCard(card);
    if (r === 'cart_has_other_restaurant') {
      B.banner('your cart has items from another restaurant. Choose what to keep, then ask again.');
      return B.finish('needs_user', r);
    }
    if (r !== 'added') return B.finish('needs_user', r, first.name);

    const missing = [];
    for (const item of task.items.slice(1)) {          // same restaurant: Swiggy's cart holds one restaurant
      await B.sleep(1200);
      const c = bestCard(item.name);
      if (!c || await addCard(c) !== 'added') missing.push(item.name);
      else B.report('adding', dishName(c));
    }
    if (missing.length) B.report('not_on_menu', missing.join(', '));

    const footer = await B.waitFor(() => document.querySelector('[data-testid="menu-view-cart-footer"]'), 8000);
    B.nextStage('cart');                               // the cart opens as a new page; continue there
    B.safeClick(footer);
    await B.sleep(4000);
    if (/cart/i.test(location.href)) { B.nextStage(null); return cartStage(task); }   // opened without a reload
  }

  async function cartStage(task) {
    B.report('cart');
    if (!await B.waitFor(() => document.querySelector('[data-testid="CART_ITEM"]'), 15000))
      return B.finish('needs_user', 'cart_empty');
    for (const item of task.items) {
      const row = [...document.querySelectorAll('[data-testid="CART_ITEM"]')]
        .find(r => norm(r.querySelector('[data-testid="CART_ITEM_NAME"]')?.innerText).includes(norm(item.name))
                || norm(item.name).includes(norm(r.querySelector('[data-testid="CART_ITEM_NAME"]')?.innerText)));
      if (!row) continue;
      for (let guard = 0; guard < 10; guard++) {
        const qty = parseInt(row.querySelector('[data-testid="CART_ITEM_QUANTITY"]')?.innerText, 10) || 1;
        if (qty === item.quantity) break;
        B.safeClick(row.querySelector(`[data-testid="CART_ITEM_${qty < item.quantity ? 'INCREMENT' : 'DECREMENT'}_BUTTON"]`));
        await B.sleep(900);
        const dlg = document.querySelector('[role=dialog], [aria-modal=true]');   // "repeat last customisation?"
        const repeat = dlg && B.findButton(/repeat|same|add/i, dlg);
        if (repeat) { B.safeClick(repeat); await B.sleep(900); }
      }
    }
    await B.sleep(800);
    const total = document.querySelector('[data-testid="grand_total_ITEM_VALUE"]')?.innerText?.trim();
    const login = document.querySelector('[data-testid="CART_FOOTER_LOGIN_TO_CONTINUE"]');
    if (login && B.visible(login)) {
      const btn = B.findButton(/phone|login|log in|sign in|continue/i, login) || login;
      B.handOver(btn, 'BHASHA AI: sign in to Swiggy here once. Your cart is ready.');
      return B.finish('needs_user', 'sign_in', { total });
    }
    const finalRe = new RegExp(task.final, 'i');
    const pay = await B.waitFor(() => B.buttons().find(b => finalRe.test(B.text(b))), 8000);
    if (!pay) {
      const addr = B.findButton(/add (new )?address|select address|choose address/i);
      if (addr) { B.handOver(addr, 'BHASHA AI: choose the delivery address, then press Proceed to Pay.'); return B.finish('needs_user', 'address', { total }); }
      return B.finish('needs_user', 'no_pay_button', { total });
    }
    B.handOver(pay, `BHASHA AI stopped here. Check the order${total ? ' (' + total + ')' : ''} and address, then press to pay.`);
    return B.finish('ready', 'final_step', { total, button: B.text(pay).slice(0, 40) });
  }

  async function ordersStage(task) {
    B.banner(task.cancel ? 'here are your orders. To cancel, open the order and use Help: you decide.' : 'here are your orders.');
    return B.finish('ready', task.cancel ? 'cancel_here' : 'orders_open');
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const run = { search: searchStage, cart: cartStage, orders: ordersStage }[msg.stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

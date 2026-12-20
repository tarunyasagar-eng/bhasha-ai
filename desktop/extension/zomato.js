// Zomato: open the dish's delivery page, pick the top restaurant, add the dishes from its menu with the right
// quantities, press Continue (not a payment step), then point at Zomato's own order/pay button or its sign-in.
// Zomato's class names are generated, so this goes by visible text, <h4> dish names and its +/- icon links.
if (!window.__bhashaZomato) {
  window.__bhashaZomato = true;
  const B = window.__bhasha;
  const OTHER_RESTAURANT = /items from (another|other|a different) restaurant|replace cart|clear (the )?cart|start afresh/i;

  // Zomato's sign-in box is a frame from accounts.zomato.com laid over the page.
  const loginFrame = () => [...document.querySelectorAll('iframe')].find(f => /accounts\.zomato\.com/.test(f.src) && B.visible(f));
  const loginOpen = () => !!loginFrame();
  const otherRestaurant = () => [...document.querySelectorAll('div, p, span')].some(d => OTHER_RESTAURANT.test(d.innerText || '') && (d.innerText || '').length < 200 && B.visible(d));

  async function listStage(task, i) {
    if (/404/.test(document.title)) {
      const next = (task.fallbacks || [])[i];
      if (next) { B.nextStage('list:' + (i + 1)); location.href = next; return; }
      return B.finish('needs_user', 'no_match', task.items[0].name);
    }
    // Each restaurant has a few links to its /order page (an offer badge, the name card): use the name cards.
    // A restaurant named after the dish ("Madras Filter Coffee" for filter coffee) wins; else Zomato's top one.
    const nameOf = a => (a.innerText || '').trim().split('\n').map(x => x.trim()).find(x => x && !/^₹|OFF$|^promoted$/i.test(x)) || '';
    const cards = await B.waitFor(() => {
      const l = [...document.querySelectorAll('a[href*="/order"]')].filter(a => B.visible(a) && /\n/.test(a.innerText || '') && nameOf(a));
      return l.length && l.slice(0, 8);
    }, 15000);
    if (!cards) return B.finish('needs_user', 'no_match', task.items[0].name);
    const link = cards.find(a => B.score(task.items[0].name, nameOf(a)) >= 50) || cards[0];
    B.report('restaurant', nameOf(link));
    B.nextStage('menu');
    location.href = link.href;
  }

  // A dish card: the smallest block around the dish name that has its own price and ADD / -1+ control.
  const cardOf = h => B.up(h, n => (n.querySelector('use[href="#plus-icon"]') || [...n.querySelectorAll('span')].some(s => s.innerText.trim() === 'ADD'))
                                   && ((n.innerText || '').match(/₹/g) || []).length === 1, 7);
  const qtyOf = card => {
    const ctl = B.up(card.querySelector('use[href="#plus-icon"]'), n => n.querySelector('use[href="#minus-icon"]'), 5);
    return ctl ? parseInt((ctl.innerText || '').trim(), 10) || 0 : 0;
  };
  const press = (card, icon) => card.querySelector(`use[href="#${icon}-icon"]`).closest('svg').parentElement.click();

  async function settle() {   // customisation sheet ("Add item"), repeat question, or another restaurant's cart
    await B.sleep(1200);
    if (otherRestaurant()) {    // a new order replaces the other restaurant's cart (not a payment step)
      const yes = B.byText(/^(yes,? )?(replace|start afresh|clear cart)|^yes$/i, 30);
      if (!yes) return 'cart_has_other_restaurant';
      B.safeClick(yes);
      B.report('replaced_cart');
      await B.sleep(1200);
    }
    const repeat = B.byText(/^repeat( last)?$/i, 20);
    if (repeat) { B.safeClick(repeat); await B.sleep(900); return 'ok'; }
    const addItem = B.byText(/^add (item|to (order|cart))/i, 40);   // "Add to order - ₹70" (size picker: keep the default)
    if (addItem) { B.safeClick(addItem); await B.sleep(1200); }   // keep the restaurant's default options
    return 'ok';
  }

  async function setQty(card, want) {
    for (let tries = 0; tries < want + 4 && qtyOf(card) < want; tries++) {
      if (!card.querySelector('use[href="#plus-icon"]') || qtyOf(card) === 0 && [...card.querySelectorAll('span')].some(s => s.innerText.trim() === 'ADD')) {
        const add = [...card.querySelectorAll('span')].find(s => s.innerText.trim() === 'ADD');
        add.scrollIntoView({ block: 'center' }); await B.sleep(300); add.click();
      } else {
        press(card, 'plus');
      }
      const r = await settle();
      if (r !== 'ok') return r;
    }
    while (qtyOf(card) > want) { press(card, 'minus'); await B.sleep(900); }
    return qtyOf(card) === want ? 'ok' : 'qty_mismatch';
  }

  async function menuStage(task) {
    const ok = await B.waitFor(() => [...document.querySelectorAll('h4')].filter(h => B.visible(h) && cardOf(h)).length > 2, 20000);
    if (!ok) return B.finish('needs_user', 'no_match', task.items[0].name);
    const missing = [];
    for (const item of task.items) {
      const dishes = [...document.querySelectorAll('h4')].filter(h => B.visible(h) && cardOf(h));
      const h = B.best(item.name, dishes, d => d.innerText);
      if (!h) { missing.push(item.name); continue; }
      B.report('adding', `${item.quantity} × ${h.innerText.trim()}`);
      const r = await setQty(cardOf(h), item.quantity);
      if (r === 'cart_has_other_restaurant') {
        B.banner('your cart has items from another restaurant. Choose whether to replace them: I left it to you.');
        return B.finish('needs_user', 'cart_has_other_restaurant');
      }
    }
    if (missing.length === task.items.length) return B.finish('needs_user', 'no_match', missing.join(', '));
    const cont = B.byText(/^continue$/i, 12);
    if (!cont) return B.finish('needs_user', 'no_pay_button', { missing });
    B.nextStage('checkout');              // in case Continue opens a new page
    B.safeClick(cont);
    await B.sleep(2500);
    return checkoutStage(task, missing);
  }

  async function checkoutStage(task, missing = []) {
    const finalRe = new RegExp(task.final, 'i');
    const found = await B.waitFor(() => (loginOpen() && 'login') || B.byText(finalRe, 40) || B.byText(/add (new )?address|select (an )?address|choose (an )?address/i, 40), 15000);
    if (found === 'login' || !found && loginOpen()) {
      const frame = loginFrame();
      if (frame) B.handOver(frame, 'BHASHA AI: sign in to Zomato here yourself (phone and OTP), then ask me again.');
      return B.finish('needs_user', 'sign_in', { missing });
    }
    if (!found) return B.finish('needs_user', 'no_pay_button', { missing });
    const total = B.money((B.byText(/(grand total|to pay|total)/i, 80) || {}).innerText);
    if (!finalRe.test(B.text(found))) {
      B.handOver(found, 'BHASHA AI: choose the delivery address, then place the order yourself.');
      return B.finish('needs_user', 'address', { total, missing });
    }
    B.handOver(found, `BHASHA AI stopped here. Check the order${total ? ' (' + total + ')' : ''} and address, then press it yourself.`);
    return B.finish('ready', 'final_step', { total, missing, button: B.text(found).slice(0, 40) });
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const [stage, arg] = String(msg.stage).split(':');
    const run = { list: t => listStage(t, +arg || 0), menu: menuStage, checkout: t => checkoutStage(t) }[stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

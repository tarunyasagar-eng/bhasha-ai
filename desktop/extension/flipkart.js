// Flipkart: search the product, open the best-rated close match, Add to cart (not a payment step), open the cart and
// point at "Place Order" (or the sign-in button). Flipkart's class names are generated: this goes by text and links.
if (!window.__bhashaFlipkart) {
  window.__bhashaFlipkart = true;
  const B = window.__bhasha;

  const cards = () => [...document.querySelectorAll('div[data-id]')].filter(d => B.visible(d) && d.querySelector('a[href*="/p/"]'));
  const info = card => {
    const t = card.innerText || '';
    const m = t.match(/(\d\.\d)\s*\(\s*([\d,]+)\s*\)/);
    return { name: t.split('\n').map(s => s.trim()).find(s => s.length > 12 && !/₹|off|deal|offer/i.test(s)) || '',
             rating: m ? +m[1] : 0, reviews: m ? +m[2].replace(/,/g, '') : 0, price: B.money(t),
             url: card.querySelector('a[href*="/p/"]').href, sponsored: /sponsored/i.test(t) };
  };

  async function searchStage(task) {
    if (!await B.waitFor(() => cards().length, 15000)) return B.finish('needs_user', 'no_match', task.items[0].name);
    const list = cards().slice(0, 12).map(info).filter(p => !p.sponsored);
    // Close matches first (the search can drift to accessories), then the best rated among well-reviewed ones.
    const close = list.filter(p => B.score(task.items[0].name, p.name) >= 25);
    const pool = (close.length ? close : list);
    const trusted = pool.filter(p => p.reviews >= 500);
    const pick = (trusted.length ? trusted : pool).sort((a, b) => b.rating - a.rating || b.reviews - a.reviews)[0];
    B.report('product', `${pick.name} ${pick.price || ''} (${pick.rating}★, ${pick.reviews} ratings)`);
    B.nextStage('product');
    location.href = pick.url;
  }

  async function productStage(task) {
    const add = await B.waitFor(() => B.byText(/^(add to cart|go to cart)$/i, 20), 15000);
    if (!add) return B.finish('needs_user', 'no_match', 'add to cart');
    const name = (document.querySelector('h1') || {}).innerText || document.title.split(' Price')[0];
    if (/^add to cart$/i.test(B.text(add))) {
      B.safeClick(add);
      if (!await B.waitFor(() => B.byText(/^go to cart$/i, 20), 8000)) return B.finish('needs_user', 'no_match', 'add to cart');
    }
    B.report('added to cart', name.slice(0, 80));
    B.nextStage('cart');
    location.href = 'https://www.flipkart.com/viewcart?marketplace=FLIPKART';
  }

  async function cartStage(task) {
    const btn = await B.waitFor(() => B.byText(/^login to proceed$/i, 25) || B.byText(new RegExp(task.final, 'i'), 25), 15000);
    if (!btn) return B.finish('needs_user', 'no_pay_button');
    const total = B.money(((document.body.innerText || '').match(/total amount\s*₹\s?[\d,]+/i) || [])[0]);
    if (/login/i.test(B.text(btn))) {
      B.handOver(btn, `BHASHA AI: it's in your cart${total ? ' (' + total + ')' : ''}. Sign in to Flipkart here yourself.`);
      return B.finish('needs_user', 'sign_in', { total });
    }
    B.handOver(btn, `BHASHA AI stopped here. Check the cart${total ? ' (' + total + ')' : ''} and press Place Order yourself.`);
    return B.finish('ready', 'final_step', { total, button: B.text(btn) });
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const run = { search: searchStage, product: productStage, cart: cartStage }[msg.stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

// Uber (web): the link already carries pickup and drop. Pick the vehicle type, then point at the Request button.
// Uber's booking page needs a signed-in account, so it is matched by visible text and prices, not internal labels.
if (!window.__bhashaUber) {
  window.__bhashaUber = true;
  const B = window.__bhasha;

  const signInNeeded = () => /auth\.uber\.com|\/login/i.test(location.href) ||
    !!B.buttons().find(b => /^(log in|sign in|sign up|continue with)/i.test(B.text(b)));

  async function productsStage(task) {
    B.report('loading_rides');
    await B.sleep(2500);
    if (signInNeeded()) {
      B.banner('sign in to Uber here once, then ask again.');
      return B.finish('needs_user', 'sign_in');
    }
    // Ride options are the clickable rows that show a fare.
    const rows = await B.waitFor(() => {
      const r = [...document.querySelectorAll('[role=option], [role=radio], li, button, [data-testid*=product], [data-test*=product]')]
        .filter(el => B.visible(el) && /₹\s?\d/.test(el.innerText || '') && (el.innerText || '').length < 220);
      return r.length ? r : null;
    }, 25000);
    if (!rows) return B.finish('needs_user', 'no_rides');
    const want = new RegExp(task.product, 'i');
    const row = rows.find(el => want.test(el.innerText || ''));
    if (!row) {
      B.banner(`no ${task.vehicle} option here right now. Pick a ride, then press Request.`);
      return B.finish('needs_user', 'vehicle_unavailable', { options: rows.slice(0, 6).map(r => r.innerText.split('\n')[0]) });
    }
    B.report('choosing', row.innerText.split('\n')[0]);
    B.safeClick(row);
    const finalRe = new RegExp(task.final, 'i');
    const request = await B.waitFor(() => B.buttons().find(b => finalRe.test(B.text(b))), 10000);
    if (!request) return B.finish('needs_user', 'no_request_button');
    const fare = (row.innerText.match(/₹\s?[\d,.]+/) || [''])[0];
    B.handOver(request, `BHASHA AI stopped here. Check pickup, drop${fare ? ' and fare (' + fare + ')' : ''}, then press to book.`);
    return B.finish('ready', 'final_step', { option: row.innerText.split('\n')[0], fare, button: B.text(request).slice(0, 40) });
  }

  async function ordersStage(task) {
    B.banner(task.cancel ? 'here are your trips. To cancel, open the trip: you decide.' : 'here are your trips.');
    return B.finish('ready', task.cancel ? 'cancel_here' : 'orders_open');
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const run = { products: productsStage, orders: ordersStage }[msg.stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

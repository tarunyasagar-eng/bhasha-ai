// redBus: the route's bus list for the date is already open. Pick the bus closest to the asked time (or redBus's
// top result) and point at it. Seats are the user's choice, so the assistant stops at the list.
if (!window.__bhashaRedbus) {
  window.__bhashaRedbus = true;
  const B = window.__bhasha;

  const rows = () => {
    const all = [...document.querySelectorAll('li, div')].filter(e => {
      const t = e.innerText || '';
      return t.length > 50 && t.length < 450 && /\b\d{2}:\d{2}\b/.test(t) && /₹\s?[\d,]+/.test(t) && /seats?/i.test(t) && B.visible(e);
    });
    return all.filter(r => !all.some(o => o !== r && r.contains(o)));
  };
  const info = row => {
    const lines = (row.innerText || '').split('\n').map(s => s.trim()).filter(Boolean);
    const time = lines.find(l => /^\d{2}:\d{2}$/.test(l)) || ((row.innerText.match(/\b\d{2}:\d{2}\b/) || [])[0]);
    const idx = lines.findIndex(l => /^onwards$/i.test(l));
    return { time, fare: B.money(row.innerText), bus: idx >= 0 ? lines[idx + 1] : lines.find(l => /travels|tours|rtc|bus/i.test(l)) || '' };
  };

  async function resultsStage(task) {
    const found = await B.waitFor(() => rows().length || /\b0 buses\b|no buses found/i.test(document.body.innerText) && 'none', 20000);
    if (!found || found === 'none') return B.finish('needs_user', 'no_match', 'buses');
    await B.sleep(800);
    const list = rows();
    let pick = list[0];
    if (task.hour != null) {
      const mins = r => { const [h, m] = (info(r).time || '00:00').split(':').map(Number); return h * 60 + m; };
      pick = list.reduce((a, r) => Math.abs(mins(r) - task.hour * 60) < Math.abs(mins(a) - task.hour * 60) ? r : a, list[0]);
    }
    const d = info(pick);
    const count = +((document.body.innerText.match(/(\d+)\s+buses/i) || [])[1] || list.length);
    B.handOver(pick, `BHASHA AI: ${d.bus || 'this bus'} at ${d.time} (${d.fare}). Tap it to pick your seat, then book yourself.`);
    return B.finish('ready', 'bus_list', { count, ...d });
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const run = { results: resultsStage }[msg.stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

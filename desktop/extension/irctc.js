// IRCTC: fill From / To (by station code) and the date, press Search Trains, and point at the first train.
// Choosing the train and class, signing in and the captcha are the user's: the assistant stops at the list.
if (!window.__bhashaIrctc) {
  window.__bhashaIrctc = true;
  const B = window.__bhasha;
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

  async function station(id, code) {   // PrimeNG autocomplete: type the code, then choose the "NAME - CODE" option
    const input = document.getElementById(id), host = input.closest('p-autocomplete') || input.parentElement;
    input.focus(); input.value = ''; input.dispatchEvent(new Event('input', { bubbles: true })); await B.sleep(200);
    for (const ch of code) {
      input.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, key: ch }));
      input.value += ch;
      input.dispatchEvent(new InputEvent('input', { bubbles: true, data: ch, inputType: 'insertText' }));
      input.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true, key: ch }));
      await B.sleep(120);
    }
    const re = new RegExp(' - ' + code + '\\b');
    const opt = await B.waitFor(() => [...host.querySelectorAll('li[role=option]')].find(o => B.visible(o) && re.test(o.innerText)), 6000, 250);
    if (!opt) return false;
    opt.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); opt.click();
    await B.sleep(500);
    return re.test(input.value);
  }

  async function date([day, month, year]) {
    const input = document.getElementById('jDate');
    input.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); input.click(); input.focus();
    if (!await B.waitFor(() => document.querySelector('.ui-datepicker-title'), 4000)) return false;
    for (let k = 0; k < 6; k++) {
      const t = document.querySelector('.ui-datepicker-title').innerText;
      if (t.includes(MONTHS[month - 1]) && t.includes(String(year))) break;
      document.querySelector('.ui-datepicker-next')?.click(); await B.sleep(250);
    }
    const cell = [...document.querySelectorAll('.ui-datepicker-calendar td:not(.ui-datepicker-other-month) a')].find(a => a.innerText.trim() === String(day));
    if (!cell) return false;
    cell.click(); await B.sleep(400);
    return input.value.startsWith(String(day).padStart(2, '0'));
  }

  async function searchStage(task) {
    if (!await B.waitFor(() => document.getElementById('origin'), 20000)) return B.finish('needs_user', 'no_match', 'IRCTC page');
    const lang = [...document.querySelectorAll('button')].find(b => b.innerText.trim() === 'English' && B.visible(b));
    if (lang) { lang.click(); await B.sleep(600); }
    if (!await station('origin', task.from_code) || !await station('destination', task.to_code))
      return B.finish('needs_user', 'form_partly_filled', 'stations');
    if (!await date(task.date)) return B.finish('needs_user', 'form_partly_filled', 'date');
    B.report('searching trains', `${task.from_code} → ${task.to_code}`);
    const search = [...document.querySelectorAll('button')].find(b => /^search trains?$/i.test(b.innerText.trim()));
    B.safeClick(search);
    const out = await B.waitFor(() => {
      const toast = [...document.querySelectorAll('.ui-toast-detail, .ui-toast-message, [role=alert]')].find(B.visible);
      if (toast && toast.innerText.trim()) return { toast: toast.innerText.trim() };
      // each train's title row, e.g. "VISAKHA EXPRESS (17015)" (its <app-train-avl-enq> wrapper has no size of its own)
      const trains = [...document.querySelectorAll('.train-heading')].filter(B.visible);
      return trains.length ? { trains } : null;
    }, 25000);
    if (!out) return B.finish('needs_user', 'no_match', 'trains');
    if (out.toast) { B.banner(out.toast.slice(0, 160)); return B.finish('needs_user', 'site_message', out.toast.slice(0, 200)); }
    await B.sleep(800);
    const trains = [...document.querySelectorAll('.train-heading')].filter(B.visible);
    const card = B.up(trains[0], n => B.visible(n) && /\b\d{2}:\d{2}\b/.test(n.innerText || ''), 6) || trains[0];   // title + times
    B.handOver(card, 'BHASHA AI: here are the trains. Pick your train and class, then sign in and book yourself.');
    return B.finish('ready', 'train_list', { count: trains.length, first: trains[0].innerText.trim() });
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const run = { search: searchStage }[msg.stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}

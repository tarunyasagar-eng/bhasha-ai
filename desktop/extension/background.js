// BHASHA AI extension: connects to the desktop app on this computer only (ws://127.0.0.1), opens the page for each
// task and runs the site script in it, stage by stage (a stage ends when the site loads a new page).
const BRIDGE = 'ws://127.0.0.1:8765';
let ws = null;
const running = new Map();   // tabId -> { task, stage }
const finished = new Map();  // task id -> tabId, so the any-website helper can carry on where a site script stopped
const agentWaiting = new Map();   // request id -> reply function of the page asking for its next step

function status(on) {
  chrome.action.setBadgeText({ text: on ? 'ON' : '' });
  chrome.action.setBadgeBackgroundColor({ color: '#0d9488' });
  chrome.action.setTitle({ title: on ? 'BHASHA AI: connected to the desktop app' : 'BHASHA AI: desktop app not running' });
}

function send(msg) { if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg)); }

function connect() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try { ws = new WebSocket(BRIDGE); } catch { return; }
  ws.onopen = () => { status(true); send({ type: 'hello', agent: 'chrome-extension', version: chrome.runtime.getManifest().version }); };
  ws.onclose = () => { status(false); ws = null; setTimeout(connect, 3000); };
  ws.onerror = () => {};
  ws.onmessage = ev => {
    let msg; try { msg = JSON.parse(ev.data); } catch { return; }
    if (msg.type === 'task') startTask(msg.id, msg.task);
    if (msg.type === 'media') mediaControl(msg.action);
    if (msg.type === 'agent_reply') { const reply = agentWaiting.get(msg.req); agentWaiting.delete(msg.req); reply?.(msg.action); }
    if (msg.type === 'ping') send({ type: 'pong' });
  };
}

// The service worker sleeps when idle: an alarm wakes it to reconnect, and traffic every 20 s keeps it awake.
chrome.alarms?.create('bhasha-reconnect', { periodInMinutes: 0.5 });
chrome.alarms?.onAlarm.addListener(connect);
setInterval(() => send({ type: 'keepalive' }), 20000);
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
connect();

const FIRST_STAGE = { order_food: 'search', book_ride: 'products', open_orders: 'orders', order_groceries: 'search:0',
                      bus_search: 'results', train_search: 'search' };
const SCRIPT = { blinkit: 'grocery.js', zepto: 'grocery.js' };   // site -> script file (default: <site>.js)

// "gaane band karo" / "next song": pause, resume or skip in the music and video tabs that are open.
const MEDIA_TABS = ['https://www.youtube.com/*', 'https://music.youtube.com/*', 'https://open.spotify.com/*',
                    'https://www.jiosaavn.com/*'];
async function mediaControl(action) {
  let count = 0;
  const tabs = await chrome.tabs.query({ url: MEDIA_TABS }).catch(() => []);
  // resume / next: only the tab that was playing last (the audible one, else the most recent)
  const pick = action === 'pause' ? tabs : tabs.sort((a, b) => (b.audible - a.audible) || (b.lastAccessed - a.lastAccessed)).slice(0, 1);
  for (const t of pick) {
    try {
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: t.id }, args: [action], func: act => {
        const media = [...document.querySelectorAll('video, audio')];
        if (act === 'pause') { const on = media.filter(m => !m.paused); on.forEach(m => m.pause()); return on.length; }
        if (act === 'resume') { const m = media.find(x => x.paused && x.currentTime > 0) || media[0]; if (!m) return 0; m.play(); return 1; }
        const next = document.querySelector('.ytp-next-button, [data-testid=control-button-skip-forward], .c-player__btn--next, [aria-label*="Next" i]');
        if (!next) return 0; next.click(); return 1;
      } });
      count += result || 0;
    } catch { /* tab not ready or not allowed: skip it */ }
  }
  send({ type: 'media_done', action, count });
}

async function runIn(tabId, job, stage) {
  const file = stage === 'agent' ? 'agent.js' : (SCRIPT[job.task.site] || `${job.task.site}.js`);
  await chrome.scripting.executeScript({ target: { tabId }, files: ['common.js', file] });
  await chrome.tabs.sendMessage(tabId, { bhasha: 'run', id: job.id, task: job.task, stage });
}

async function startTask(id, task) {
  send({ type: 'progress', id, message: 'opening ' + task.site });
  const stage = task.stage || FIRST_STAGE[task.action];
  // The any-website helper taking over from a site script: stay on the same page.
  const oldTab = task.continue_id && finished.get(task.continue_id);
  if (oldTab && await chrome.tabs.get(oldTab).catch(() => null)) {
    const job = { id, task, stage: null, current: stage };
    running.set(oldTab, job);
    try { await runIn(oldTab, job, stage); }
    catch (e) { running.delete(oldTab); send({ type: 'done', id, status: 'failed', message: 'script_error', detail: String(e).slice(0, 200) }); }
    return;
  }
  // Chrome can be running with no window open (background apps): then open one instead of a tab.
  const wins = await chrome.windows.getAll({ windowTypes: ['normal'] });
  let tab;
  if (!wins.length) {
    const w = await chrome.windows.create({ url: task.url, focused: true, state: 'maximized' });
    tab = w.tabs[0];
  } else {
    const target = wins.find(w => w.focused) || wins[wins.length - 1];
    tab = await chrome.tabs.create({ url: task.url, active: true, windowId: target.id });
  }
  // Maps and other pages: opening the right page is the whole task (simple). Otherwise run the site script.
  running.set(tab.id, { id, task, stage: stage || null, simple: !stage });   // before the page can finish loading
  const win = await chrome.windows.get(tab.windowId);
  // Windows may refuse to bring Chrome forward from the background; drawAttention flashes it in the taskbar,
  // and the desktop app also raises the window.
  chrome.windows.update(tab.windowId, { ...(win.state === 'minimized' ? { state: 'maximized' } : {}), focused: true, drawAttention: true });
}

chrome.tabs.onUpdated.addListener(async (tabId, info) => {
  const job = running.get(tabId);
  if (!job || info.status !== 'complete') return;
  if (job.simple) { running.delete(tabId); send({ type: 'done', id: job.id, status: 'done', message: 'page_open' }); return; }
  let stage = job.stage;
  if (!stage) {
    // No new stage was asked for. Either the stage's script is still running (an in-page change), or the site
    // reloaded the page under it (YouTube re-opens its results page with "&themeRefresh=1"), which wipes the
    // script out: then run the same stage again, a few times at most.
    if (!job.current || (job.reruns || 0) >= (job.current === 'agent' ? 10 : 3)) return;
    try {
      const [{ result: alive }] = await chrome.scripting.executeScript({ target: { tabId }, func: () => !!window.__bhasha });
      if (alive) return;
    } catch { return; }
    stage = job.current; job.reruns = (job.reruns || 0) + 1;
  } else {
    job.reruns = 0;
  }
  job.stage = null; job.current = stage;              // the content script sets the next stage if it navigates
  try {
    await runIn(tabId, job, stage);
  } catch (e) {
    running.delete(tabId);
    send({ type: 'done', id: job.id, status: 'failed', message: 'script_error', detail: String(e).slice(0, 200) });
  }
});

chrome.tabs.onRemoved.addListener(tabId => {
  const job = running.get(tabId);
  if (job) { running.delete(tabId); send({ type: 'done', id: job.id, status: 'cancelled', message: 'tab_closed' }); }
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg?.bhasha || !sender.tab) return;
  const tabId = sender.tab.id, job = running.get(tabId);
  if (msg.bhasha === 'agent_step') {          // ask the desktop app (which asks the server) for the next step
    if (!ws || ws.readyState !== WebSocket.OPEN) { sendResponse({ error: 'the desktop app is not connected' }); return; }
    const req = Math.random().toString(36).slice(2, 12);
    agentWaiting.set(req, sendResponse);
    send({ type: 'agent_step', id: msg.id, req, page: msg.page });
    setTimeout(() => { const r = agentWaiting.get(req); if (r) { agentWaiting.delete(req); r({ error: 'no answer in time' }); } }, 45000);
    return true;                               // the reply comes later
  }
  if (msg.bhasha === 'stay' && job) job.stage = null;                     // the step did not open a new page
  if (msg.bhasha === 'progress') send({ type: 'progress', id: msg.id, message: msg.message, detail: msg.detail });
  if (msg.bhasha === 'next_stage' && job) job.stage = msg.stage;          // continue after the page loads
  if (msg.bhasha === 'done') { running.delete(tabId); finished.set(msg.id, tabId); send({ type: 'done', id: msg.id, status: msg.status, message: msg.message, detail: msg.detail, focus: msg.focus }); }
});

import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import {
  AudioLines, ExternalLink, Mic, Square, Upload, History, Ticket, Bus, Car, ShoppingBag, Bell, MapPin, Search,
  XCircle, Check, X, Volume2, VolumeX, Send, RotateCcw, Database, Sparkles, Activity, Headphones, Play, Settings,
  Download, ShieldCheck, Braces, Globe, Monitor, Waves, Languages, Brain, MousePointerClick, ChevronDown
} from 'lucide-react';
const RELEASE = 'https://github.com/tarunyasagar-eng/bhasha-ai/releases/latest';
const REPO = 'https://github.com/tarunyasagar-eng/bhasha-ai';

// Set VITE_API_URL when hosting (e.g. https://voxnova-api.onrender.com); defaults to the local backend.
// Dev: the Vite page talks to the local backend. Production: the backend serves this page, so same origin.
const API = (import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')).replace(/\/$/, '');
const newSession = () => Math.random().toString(36).slice(2, 10);
const SAMPLES = [
  'Shamshabad nunchi Kukatpally ki cab book cheyi',
  'రెండు పాల ప్యాకెట్లు ఆర్డర్ చేయి',
  'Majestic inda Whitefield ge naale belige 9 ge metro ticket book maadi, ibbaru jana',
  'ಎರಡು masala dosa ಮತ್ತು ಒಂದು filter coffee order ಮಾಡಿ',
  'Bhaiya Connaught Place se Noida ke liye auto book karo abhi',
  'अर्जित सिंह के गाने बजाओ',
  'myntra lo black shoes search cheyi',
  'Mera order kahan hai?',
];
const INTENTS = ['BOOK_TRANSIT_TICKET', 'BOOK_RIDE', 'ORDER_DELIVERY', 'SET_REMINDER', 'NAVIGATE', 'CHECK_STATUS', 'CANCEL_BOOKING', 'UNKNOWN'];
const ICONS = { transit_ticket: Ticket, ride: Car, delivery_order: ShoppingBag, reminder: Bell, navigation: MapPin, status: Search, cancellation: XCircle,
  shopping: ShoppingBag, movie: Ticket, message: Send, media: Play, device: Settings };

/* ------------------------------------------------------------ helpers */

let player = null;
async function speak(text, lang, enabled) {
  if (!enabled || !text) return;
  const short = (lang || 'en').slice(0, 2);
  if (['te', 'kn', 'hi'].includes(short)) {
    // Phones and laptops rarely have a Telugu or Kannada voice: the server speaks those (Gemini, cached).
    try {
      const r = await axios.post(`${API}/api/tts`, { text, lang: short }, { responseType: 'blob', timeout: 12000 });
      player?.pause(); player = new Audio(URL.createObjectURL(r.data));
      await new Promise(res => { player.onended = res; player.onerror = res; player.play().catch(res); setTimeout(res, 15000); });
      return;
    } catch { /* fall back to the browser's own voice below */ }
  }
  return speakBrowser(text, lang);
}

function speakBrowser(text, lang) {
  if (!window.speechSynthesis) return Promise.resolve();
  const want = lang || 'en-IN', voices = window.speechSynthesis.getVoices();
  const voice = voices.find(v => v.lang?.replace('_', '-') === want) ||
                voices.find(v => v.lang?.startsWith(want.split('-')[0]));
  // No voice for this language on the phone: reading Telugu/Kannada/Hindi text with an English voice is gibberish
  // and on some phones never finishes, so stay quiet (the reply is on screen).
  if (voices.length && !voice && !want.startsWith('en')) return Promise.resolve();
  return new Promise(resolve => {
    let finished = false; const end = () => { if (!finished) { finished = true; resolve(); } };
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = want; if (voice) u.voice = voice;
    u.rate = 1.02; u.onend = end; u.onerror = end;
    window.speechSynthesis.speak(u);
    setTimeout(end, Math.min(12000, 1500 + text.length * 90));   // some phones never fire onend
  });
}

function scheduleReminder(r) {
  const ms = new Date(r.remind_at).getTime() - Date.now();
  if (ms < 0 || ms > 24 * 3600e3) return;
  const fire = () => {
    if ('Notification' in window && Notification.permission === 'granted') new Notification('⏰ Reminder', { body: r.text });
    else alert('⏰ Reminder: ' + r.text);
    speak('Reminder: ' + r.text, 'en-IN', true);
  };
  setTimeout(fire, ms);
}

const LANGS = [['auto', 'Auto'], ['kn', 'ಕನ್ನಡ'], ['te', 'తెలుగు'], ['hi', 'हिन्दी'], ['en', 'English']];

/** Records until the speaker goes quiet, or until they tap again.
 *  End of speech = 0.9 s below a threshold that follows the background noise (slowly-tracked floor) and the
 *  speaker's own loudness (a fraction of their peak), so street noise or the phone's auto-gain ramping up
 *  doesn't keep the recording open until the time limit. */
async function recordUtterance({ onLevel, signal, maxMs = 10000 }) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  const ctx = new AudioContext();
  const analyser = ctx.createAnalyser(); analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const buf = new Float32Array(analyser.fftSize);
  const mr = new MediaRecorder(stream);
  const chunks = [];
  mr.ondataavailable = e => e.data.size && chunks.push(e.data);
  const done = new Promise(res => (mr.onstop = res));
  mr.start(250);
  const t0 = Date.now(); let floor = null, peak = 0, spoke = false, voiced = 0, lastVoice = Date.now();
  await new Promise(resolve => {
    const tick = setInterval(() => {
      analyser.getFloatTimeDomainData(buf);
      const rms = Math.sqrt(buf.reduce((s, x) => s + x * x, 0) / buf.length);
      onLevel?.(Math.min(1, rms * 12));
      const t = Date.now() - t0;
      if (t < 300) return;                                                  // skip the tap / mic-open click
      // background level: drops quickly to quieter moments, rises slowly (so speech doesn't raise it much)
      floor = floor === null ? rms : rms < floor ? floor * 0.7 + rms * 0.3 : floor * 0.995 + rms * 0.005;
      const thresh = Math.max(0.01, floor * 2.0, peak * 0.22);
      if (rms > thresh) { voiced += 80; lastVoice = Date.now(); if (voiced > 160) spoke = true; peak = Math.max(peak, rms); }
      const silentFor = Date.now() - lastVoice;
      if (signal.stop || t > maxMs || (spoke && silentFor > 900) || (!spoke && t > 6000)) { clearInterval(tick); resolve(); }
    }, 80);
  });
  mr.stop(); await done;
  stream.getTracks().forEach(t => t.stop()); ctx.close(); onLevel?.(0);
  return new File([new Blob(chunks, { type: mr.mimeType || 'audio/webm' })], 'utterance.webm', { type: mr.mimeType || 'audio/webm' });
}

const fmtTime = iso => iso ? new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '';
const pct = x => Math.round((x || 0) * 100);
const errMsg = e => e.response?.data?.detail || e.message || 'Cannot reach backend. Start FastAPI first.';

/* ------------------------------------------------------------ result cards */

function ResultCard({ r }) {
  if (!r) return null;
  const I = ICONS[r.kind] || Activity;
  if (r.kind === 'status' || r.kind === 'cancellation') {
    return r.booking ? <ResultCard r={r.booking} /> : <div className="rcard"><I size={18} /> {r.message}</div>;
  }
  return <div className={`rcard ${r.status === 'cancelled' ? 'dim' : ''}`}>
    <div className="rcard-head"><I size={18} /><b>{r.id}</b><span className={`badge s-${r.status}`}>{(r.status || 'ready').replaceAll('_', ' ')}</span></div>
    {r.kind === 'transit_ticket' && <div className="ticket">
      <div><div className="route">{r.from} <span>→</span> {r.to}</div>
        <p>{r.mode.toUpperCase()} · {r.passengers} passenger(s) · {r.distance_km} km</p>
        <p>Valid {fmtTime(r.valid_from)} – {fmtTime(r.valid_until)}</p>
        <div className="amount">₹{r.total_fare}</div></div>
      <div className="qr" dangerouslySetInnerHTML={{ __html: r.qr_svg }} /></div>}
    {r.kind === 'ride' && <><div className="route">{r.from} <span>→</span> {r.to}</div>
      <p>{r.vehicle_type.toUpperCase()} · {r.driver} · {r.vehicle_no}</p>
      <p>{r.status === 'scheduled' ? `Pickup ${fmtTime(r.pickup_time)}` : `Arriving in ${r.eta_min} min`} · {r.distance_km} km</p>
      <div className="amount">₹{r.fare_estimate}</div></>}
    {r.kind === 'delivery_order' && <>{r.items.map((it, i) => <p key={i}>{it.quantity} × {it.name} <span className="muted">₹{it.amount}</span></p>)}
      <p className="muted">Delivery ₹{r.delivery_fee} · {r.address} · {r.payment}</p>
      <div className="amount">₹{r.total}</div></>}
    {r.kind === 'reminder' && <><div className="route">{r.text}</div><p>{fmtTime(r.remind_at)}</p></>}
    {r.kind === 'navigation' && <><div className="route">{r.from ? `${r.from} → ` : ''}{r.to}</div>
      {!r.handoff && <a className="secondary" href={r.maps_url} target="_blank" rel="noreferrer"><MapPin size={14} /> Open in Google Maps</a>}</>}
    {r.kind === 'shopping' && <>{(r.slots.items || []).map((it, i) => <div key={i} className="route">{it.name}</div>)}
      {r.slots.app && <p className="muted">on {r.slots.app}</p>}</>}
    {r.kind === 'movie' && <div className="route">{r.slots.movie}</div>}
    {r.kind === 'message' && <><div className="route">To {r.slots.contact || '…'}</div><p>“{r.slots.message_text}”</p></>}
    {r.kind === 'media' && <div className="route">{r.slots.media_query || 'songs'}</div>}
    {r.kind === 'device' && <><div className="route">{[r.slots.device_action, r.slots.setting || r.slots.app].filter(Boolean).join(' ')}</div>
      <p className="muted">Windows controls run in the BHASHA desktop app.</p></>}
    {r.handoff?.length > 0 && <div className="handoff">
      <small>Continue in the real app (you confirm there)</small>
      <div className="handoff-btns">{r.handoff.map(l => <a key={l.url} className={l.primary ? 'primary' : 'secondary'}
        href={l.url.startsWith('/') ? API + l.url : l.url} target="_blank" rel="noopener noreferrer">
        <ExternalLink size={14} /> {l.label}</a>)}</div>
    </div>}
  </div>;
}

function Meta({ t }) {
  if (!t.intent) return null;
  const b = t.confidence_breakdown || {};
  return <div className="meta">
    <span className="chip strong">{t.intent}</span>
    {t.dialog_act && <span className="chip">{t.dialog_act}</span>}
    {t.detected_languages?.length > 0 && <span className="chip">{t.detected_languages.join(' + ')}</span>}
    {t.confidence != null && <span className="chip" title={`NLU ${pct(b.nlu)}% × ASR factor ${b.asr_factor}`}>
      confidence {pct(t.confidence)}% <i className="mini-bar"><i style={{ width: `${pct(t.confidence)}%` }} /></i></span>}
    {t.asr?.latency_ms != null && <span className="chip" title={t.asr.provider}>ASR {t.asr.latency_ms} ms</span>}
    {t.asr?.language_code && <span className="chip" title={t.asr.language_source === 'chosen' ? 'language you chose' : 'detected language'}>
      {t.asr.language_source === 'chosen' ? '' : 'heard '}{t.asr.language_code.slice(0, 2)}</span>}
    {t.nlu_latency_ms != null && <span className="chip">NLU {t.nlu_latency_ms} ms</span>}
    {t.asr?.preprocessing?.denoised && <span className="chip">denoised</span>}
    {t.nlu_error && <span className="chip warn" title={t.nlu_error}>rules fallback</span>}
    {t.english_gloss && <div className="gloss">“{t.english_gloss}”</div>}
    <ActionJson t={t} />
    {Object.entries(t.slots || {}).filter(([, v]) => v !== null && !(Array.isArray(v) && !v.length)).length > 0 &&
      <div className="slots">{Object.entries(t.slots).filter(([, v]) => v !== null && !(Array.isArray(v) && !v.length)).map(([k, v]) =>
        <span key={k}><em>{k}</em> {Array.isArray(v) ? v.map(i => `${i.quantity}×${i.name}`).join(', ') : String(v)}</span>)}</div>}
  </div>;
}

/** The structured action the brief asks for: what the pipeline hands to an executor, with its confidence. */
function ActionJson({ t }) {
  const [open, setOpen] = useState(false);
  const slots = Object.fromEntries(Object.entries(t.slots || {}).filter(([, v]) => v !== null && !(Array.isArray(v) && !v.length)));
  const action = {
    intent: t.intent, slots, confidence: t.confidence != null ? Number(t.confidence.toFixed(3)) : null,
    language: t.asr?.language_code || t.reply_language, transcript: t.transcript,
    status: t.status, needs_confirmation: t.status === 'awaiting_confirmation',
    ...(t.missing_fields?.length ? { missing: t.missing_fields } : {}),
  };
  return <div className="json-wrap">
    <button className="json-toggle" onClick={() => setOpen(o => !o)}><Braces size={13} /> Structured action (JSON)
      <ChevronDown size={13} style={{ transform: open ? 'rotate(180deg)' : 'none' }} /></button>
    {open && <pre className="json">{JSON.stringify(action, null, 2)}</pre>}
  </div>;
}

/* ------------------------------------------------------------ pages */

const PIPELINE = [
  [Mic, 'Noisy speech', 'Phone or laptop mic, at a bus stop or in traffic'],
  [Waves, 'Clean-up', 'ffmpeg band-pass, denoise, loudness; the end of speech found automatically'],
  [Languages, 'Which language', 'Kannada, Telugu, Hindi or English, chosen or detected'],
  [AudioLines, 'Speech → text', 'Whisper models we fine-tuned on noisy Indian speech'],
  [Brain, 'Understanding', 'Our MuRIL model: request type + details (places, dishes, times, counts)'],
  [ShieldCheck, 'Ask or confirm', 'Missing details asked for; money actions need a yes'],
  [Braces, 'Structured action', 'JSON with a calibrated confidence'],
  [MousePointerClick, 'Done in the real app', 'Desktop app + Chrome extension fill the real site and stop before Pay'],
];

function Overview({ health, go }) {
  return <section className="overview">
    <div className="hero ov-hero">
      <div>
        <span className="pill"><Sparkles size={12} /> PS-02 · VOICE TO ACTION · CODE-MIXED INDIA</span>
        <h2>Say it the way you speak.<br /><em>BHASHA does it.</em></h2>
        <p>Kanglish, Tenglish, Hinglish, in a noisy auto or at a bus stop. BHASHA turns the speech into a structured
          action with a confidence score, asks when something is missing, and carries it out in the real app, stopping
          before the final pay or book button, which you press yourself.</p>
        <div className="hero-actions">
          <button className="primary" onClick={() => go('Assistant')}><Mic size={15} /> Try it here</button>
          <a className="secondary" href={RELEASE} target="_blank" rel="noreferrer"><Download size={15} /> Get the desktop app</a>
        </div>
      </div>
    </div>

    <div className="notice ov-note"><Monitor size={20} /><div>
      <b>What this website does, and what the desktop app does</b>
      <small>This page runs our real speech and understanding models on the server: speak or type, and you get the
        transcript, the request, its details, the confidence and the JSON action. A website can't operate other apps,
        so the bookings here are <b>previews</b>. The <b>BHASHA desktop app</b> (Windows, with its Chrome extension)
        does the task for real: it opens Swiggy, Blinkit, Uber, YouTube, Myntra and more in your own Chrome, fills them
        in, and leaves the final button to you.</small></div></div>

    <div className="section-head"><div><span className="eyebrow">HOW IT WORKS</span><h3>From noisy speech to a done task</h3></div></div>
    <div className="pipe">{PIPELINE.map(([I, t, d], i) => <div className="pipe-step" key={t}>
      <span>{String(i + 1).padStart(2, '0')}</span><I size={18} /><b>{t}</b><small>{d}</small></div>)}</div>

    <div className="section-head"><div><span className="eyebrow">WHAT YOU CAN SAY</span><h3>Twelve kinds of request, four languages</h3></div></div>
    <div className="cando">
      {[[Car, 'Rides', '“naa location nunchi Charminar ki auto”', 'Uber, pickup = where you are'],
        [ShoppingBag, 'Food & groceries', '“rendu paala packet order cheyi”', 'Swiggy, Zomato, Blinkit, Zepto'],
        [Bus, 'Tickets', '“Majestic inda Whitefield ge metro ticket”', 'Metro, redBus, IRCTC'],
        [Play, 'Songs & videos', '“arijit singh ke gaane bajao”', 'Plays on YouTube'],
        [Globe, 'Any website', '“myntra lo black shoes search cheyi”', 'Any-website helper (Gemini) clicks through, safely'],
        [Ticket, 'Movies, shopping, more', '“em cinema undi”', 'BookMyShow, Flipkart, Amazon, Maps, reminders, WhatsApp']
      ].map(([I, t, ex, where]) => <div className="cando-card" key={t}><I size={18} /><b>{t}</b><p>{ex}</p><small>{where}</small></div>)}
    </div>

    <div className="section-head"><div><span className="eyebrow">RESULTS SO FAR</span><h3>Measured on recorded speech</h3></div>
      <a className="secondary" href={`${REPO}#evaluation-the-required-1-hour-local-test-set`} target="_blank" rel="noreferrer">How we test</a></div>
    <div className="panel results">
      <table><thead><tr><th>Condition</th><th>Right request</th><th>Right details</th><th>Wrong action without asking</th></tr></thead>
        <tbody>{[['Quiet', '89%', '76%', '0'], ['Bus noise', '89%', '74%', '0'], ['Street traffic', '82%', '70%', '0'],
          ['Train station', '57%', '48%', '1 (a harmless status check)']].map(r =>
          <tr key={r[0]}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody></table>
      <p className="muted">28 recorded Kannada and Telugu clips sent to the live server, clean and mixed with real bus,
        street and station noise (DEMAND) at 5 dB; 84/84 hand-written everyday requests in four languages. The full
        1-hour test set recorded by our team replaces these numbers when it is scored.</p>
    </div>

    <div className="section-head"><div><span className="eyebrow">SAFETY</span><h3>It never pays for you</h3></div></div>
    <div className="cando">
      {[[ShieldCheck, 'Final button is yours', 'Pay, place order, book, send: highlighted, never pressed'],
        [Check, 'Asks before money', 'A yes is required; a “no” always cancels; an unsure yes asks again'],
        [Globe, 'Any-website helper rules', 'No passwords, OTPs or card details; phone numbers and emails blanked; 15 steps at most']
      ].map(([I, t, d]) => <div className="cando-card" key={t}><I size={18} /><b>{t}</b><small>{d}</small></div>)}
    </div>

    <div className="panel ov-get">
      <div><span className="eyebrow">DESKTOP APP</span><h3>Run it on your laptop</h3>
        <p className="muted">Windows 10/11 and Chrome. Download <b>BHASHA.exe</b> and <b>BHASHA-extension.zip</b> from
          the release, load the extension in chrome://extensions (Developer mode → Load unpacked; the app's Set up
          button walks you through it), then press Ctrl+Alt+B and speak.</p></div>
      <div className="ov-get-btns">
        <a className="primary" href={RELEASE} target="_blank" rel="noreferrer"><Download size={15} /> Download</a>
        <a className="secondary" href={REPO} target="_blank" rel="noreferrer"><ExternalLink size={15} /> Source code</a></div>
    </div>
    {health?.asr && <p className="muted ov-models">Running now: {health.asr.split(' (')[0]} · {health.nlu_model?.split(' (')[0]}</p>}
  </section>;
}


function Assistant({ voiceOn, setVoiceOn, onBooking }) {
  const [session, setSession] = useState(newSession);
  const [turns, setTurns] = useState([]);
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [level, setLevel] = useState(0);
  const [text, setText] = useState('');
  const [handsFree, setHandsFree] = useState(true);
  const [lang, setLangState] = useState(() => localStorage.getItem('voxnova-lang') || 'auto');
  const setLang = l => { setLangState(l); localStorage.setItem('voxnova-lang', l); };
  const [error, setError] = useState('');
  const stopSig = useRef({ stop: false });
  const endRef = useRef(null);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [turns, busy]);

  async function handle(res, userText) {
    setTurns(t => [...t, { role: 'user', text: userText ?? res.transcript, asr: res.asr }, { role: 'bot', ...res }]);
    if (res.result) {
      onBooking();
      if (res.result.kind === 'reminder') scheduleReminder(res.result);
      if (res.result.kind === 'navigation') window.open(res.result.maps_url, '_blank');
    }
    await speak(res.reply, res.reply_language, voiceOn);
    if (handsFree && voiceOn && ['needs_info', 'awaiting_confirmation'].includes(res.status)) listen();
  }

  async function listen() {
    setError(''); stopSig.current = { stop: false }; setListening(true);
    let file;
    try { file = await recordUtterance({ onLevel: setLevel, signal: stopSig.current }); }
    catch { setError('Microphone permission was blocked or is unavailable.'); setListening(false); return; }
    setListening(false);
    await sendAudio(file);
  }

  async function sendAudio(file) {
    setBusy(true);
    try {
      const fd = new FormData(); fd.append('file', file); fd.append('session_id', session); fd.append('language', lang);
      const r = await axios.post(`${API}/api/voice`, fd);
      setBusy(false);
      await handle(r.data);
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  }

  async function sendText(t) {
    const msg = (t ?? text).trim(); if (!msg) return;
    setText(''); setBusy(true); setError('');
    try { const r = await axios.post(`${API}/api/text`, { text: msg, session_id: session }); await handle(r.data, msg); }
    catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  }

  async function confirm(accept) {
    setBusy(true);
    try {
      const r = await axios.post(`${API}/api/confirm`, { session_id: session, accept });
      setTurns(t => [...t, { role: 'user', text: accept ? '✔ Confirm' : '✖ Cancel' }, { role: 'bot', ...r.data }]);
      if (r.data.result) { onBooking(); if (r.data.result.kind === 'reminder') scheduleReminder(r.data.result); }
      speak(r.data.reply, r.data.reply_language, voiceOn);
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  }

  function reset() { axios.post(`${API}/api/session/reset`, { session_id: session }).catch(() => {}); setSession(newSession()); setTurns([]); }
  const last = turns[turns.length - 1];

  return <section className="assistant">
    {error && <div className="error">{error}</div>}
    <div className="chat panel">
      {turns.length === 0 && <div className="empty"><Headphones size={34} /><h3>Tap the mic and just say it.</h3>
        <p>Kanglish, Hinglish, Tenglish — mix freely. I'll ask if something's missing and confirm before booking anything.
          Bookings here are previews; the desktop app does them in the real apps.</p>
        <div className="samples">{SAMPLES.map(s => <button key={s} onClick={() => sendText(s)}>{s}</button>)}</div></div>}
      {turns.map((t, i) => t.role === 'user'
        ? <div key={i} className="bubble user">{t.text || <i className="muted">(nothing heard)</i>}{t.asr?.language_code && <small> · {t.asr.language_code}</small>}</div>
        : <div key={i} className="bubble bot">
            <div className="reply"><AudioLines size={15} /> {t.reply}</div>
            <Meta t={t} />
            {t.status === 'awaiting_confirmation' && t === last && <div className="confirm">
              <div><small className="muted">ACTION PREVIEW</small><b>{t.action_preview}</b><small className="muted">Say “haan / houdu / avunu / yes” or tap</small></div>
              <button className="primary" disabled={busy} onClick={() => confirm(true)}><Check size={16} /> Confirm</button>
              <button className="secondary" disabled={busy} onClick={() => confirm(false)}><X size={16} /> Cancel</button></div>}
            {t.status === 'needs_info' && t.missing_fields?.length > 0 && <div className="missing">Waiting for: {t.missing_fields.join(', ').replaceAll('_', ' ')}</div>}
            <ResultCard r={t.result} />
          </div>)}
      {busy && <div className="bubble bot thinking"><span /><span /><span /></div>}
      <div ref={endRef} />
    </div>
    <div className="dock panel">
      <button className={`mic-btn ${listening ? 'on' : ''}`} disabled={busy} onClick={() => listening ? (stopSig.current.stop = true) : listen()}
        style={{ '--lvl': level }} title={listening ? 'Stop' : 'Speak'}>{listening ? <Square size={22} /> : <Mic size={26} />}</button>
      <div className="dock-mid">
        <div className="dock-status">{listening ? 'Listening… tap again when you finish' : busy ? 'Understanding…' : 'Tap to speak'}</div>
        <div className="lang-row" role="radiogroup" aria-label="Spoken language">
          {LANGS.map(([code, label]) => <button key={code} role="radio" aria-checked={lang === code}
            className={`lang-chip ${lang === code ? 'on' : ''}`} onClick={() => setLang(code)}>{label}</button>)}
        </div>
        <div className="text-row">
          <input value={text} onChange={e => setText(e.target.value)} onKeyDown={e => e.key === 'Enter' && sendText()} placeholder="…or type a code-mixed command" />
          <button className="icon" onClick={() => sendText()} disabled={busy}><Send size={16} /></button>
          <label className="icon" title="Upload audio"><Upload size={16} /><input type="file" accept="audio/*" hidden onChange={e => e.target.files?.[0] && sendAudio(e.target.files[0])} /></label>
        </div>
      </div>
      <div className="toggles">
        <button className="icon" onClick={() => setVoiceOn(v => !v)} title="Spoken replies">{voiceOn ? <Volume2 size={16} /> : <VolumeX size={16} />}</button>
        <button className={`icon ${handsFree ? 'active' : ''}`} onClick={() => setHandsFree(h => !h)} title="Auto-listen for follow-up answers"><Headphones size={16} /></button>
        <button className="icon" onClick={reset} title="New conversation"><RotateCcw size={16} /></button>
      </div>
    </div>
  </section>;
}

function Bookings({ items, reload }) {
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t); }, []);
  return <section>
    <div className="section-head"><div><span className="eyebrow">EXECUTED ACTIONS</span><h3>My bookings & orders</h3></div><button className="secondary" onClick={reload}>Refresh</button></div>
    {items.length === 0 ? <div className="panel empty"><Bus size={30} /><h3>Nothing yet</h3><p>Ask the assistant to book a ticket, ride or order.</p></div>
      : <div className="cards-grid">{items.map(b => <ResultCard key={b.id} r={b} />)}</div>}
  </section>;
}

function HistoryPage() {
  const [rows, setRows] = useState([]);
  const load = () => axios.get(`${API}/api/history`).then(r => setRows(r.data)).catch(() => {});
  useEffect(() => { load(); }, []);
  return <section><div className="section-head"><div><span className="eyebrow">EVERY TURN</span><h3>Understanding history</h3></div><button className="secondary" onClick={load}>Refresh</button></div>
    <div className="panel history-table">{rows.length === 0 ? <div className="empty"><History size={30} /><h3>No history yet</h3></div> :
      rows.map(item => <div className="history-row" key={item.id}><div className="history-icon"><Activity size={17} /></div>
        <div className="history-text"><b>{item.intent} {item.status && <span className={`badge s-${item.status}`}>{item.status.replaceAll('_', ' ')}</span>}</b><p>{item.transcript}</p><small>{item.created_at} · {item.provider}</small></div>
        <strong>{pct(item.confidence)}%</strong></div>)}</div></section>;
}

function Recorder() {
  const [file, setFile] = useState(null);
  const [rec, setRec] = useState(false);
  const [form, setForm] = useState({ ref_transcript: '', intent: 'BOOK_TRANSIT_TICKET', slots_json: '{"from_location":"","to_location":""}', noise: 'noisy', speaker: '', language_mix: 'kn-en', environment: 'bus stop' });
  const [msg, setMsg] = useState('');
  const [secs, setSecs] = useState(0);
  const mr = useRef(null), chunks = useRef([]), t0 = useRef(0);
  const set = k => e => setForm(f => ({ ...f, [k]: e.target.value }));

  async function start() {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    const m = new MediaRecorder(stream); mr.current = m; chunks.current = [];
    m.ondataavailable = e => e.data.size && chunks.current.push(e.data);
    m.onstop = () => { stream.getTracks().forEach(t => t.stop()); setFile(new File([new Blob(chunks.current, { type: m.mimeType })], 'clip.webm', { type: m.mimeType })); setSecs(s => s + (Date.now() - t0.current) / 1000); };
    t0.current = Date.now(); m.start(); setRec(true);
  }
  async function save() {
    try { JSON.parse(form.slots_json || '{}'); } catch { setMsg('Slots must be valid JSON'); return; }
    const fd = new FormData(); fd.append('file', file); Object.entries(form).forEach(([k, v]) => fd.append(k, v));
    try { const r = await axios.post(`${API}/api/dataset`, fd); setMsg(`Saved ${r.data.saved} — ${r.data.clips_in_manifest} clips in test set`); setFile(null); setForm(f => ({ ...f, ref_transcript: '' })); }
    catch (e) { setMsg(errMsg(e)); }
  }
  return <section className="content-narrow"><div className="panel">
    <div className="panel-kicker"><Database size={16} /> 1-HOUR LOCAL TEST SET</div>
    <h2>Record labelled clips</h2>
    <div className="notice"><Mic size={18} /><div>Easiest way: open <b>{window.location.origin}/collect</b> on each person's phone. It shows a scenario card, records, and labels the clip for you.<small>This page is for adding a single clip by hand.</small></div></div>
    <p className="muted">Recorded raw (no browser noise suppression) so the test set keeps real street noise. Aim for ~350 clips of ~10 s across several speakers and places. Recorded this session: {Math.round(secs)} s.</p>
    <div className="center-actions" style={{ margin: '18px 0' }}>{!rec ? <button className="primary big" onClick={start}><Mic size={18} /> Record clip</button>
      : <button className="danger big" onClick={() => { mr.current.stop(); setRec(false); }}><Square size={16} /> Stop</button>}</div>
    {file && <audio controls src={URL.createObjectURL(file)} style={{ width: '100%' }} />}
    <div className="form">
      <label>Exact transcript (what was said, as you'd write it)<textarea value={form.ref_transcript} onChange={set('ref_transcript')} /></label>
      <label>Intent<select value={form.intent} onChange={set('intent')}>{INTENTS.map(i => <option key={i}>{i}</option>)}</select></label>
      <label>Slots (JSON, only the ones said)<input value={form.slots_json} onChange={set('slots_json')} /></label>
      <div className="form-row">
        <label>Noise<select value={form.noise} onChange={set('noise')}><option>clean</option><option>noisy</option><option>very_noisy</option></select></label>
        <label>Language mix<select value={form.language_mix} onChange={set('language_mix')}><option>kn-en</option><option>hi-en</option><option>te-en</option><option>other</option></select></label>
      </div>
      <div className="form-row">
        <label>Speaker ID<input value={form.speaker} onChange={set('speaker')} placeholder="spk01" /></label>
        <label>Environment<input value={form.environment} onChange={set('environment')} /></label>
      </div>
      <button className="primary full" disabled={!file || !form.ref_transcript} onClick={save}>Save to test set</button>
      {msg && <p className="muted">{msg}</p>}
    </div></div></section>;
}

/* ------------------------------------------------------------ shell */

export default function App() {
  const [page, setPage] = useState('Overview');
  const [voiceOn, setVoiceOn] = useState(true);
  const [bookings, setBookings] = useState([]);
  const [health, setHealth] = useState(null);
  const loadBookings = () => axios.get(`${API}/api/bookings`).then(r => setBookings(r.data)).catch(() => {});
  useEffect(() => {
    loadBookings();
    axios.get(`${API}/api/bookings`).then(r => r.data.filter(b => b.kind === 'reminder' && b.status === 'scheduled').forEach(scheduleReminder)).catch(() => {});
    axios.get(`${API}/api/health`).then(r => setHealth(r.data)).catch(() => setHealth({ status: 'offline' }));
    if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission();
  }, []);
  const nav = [['Overview', Globe], ['Assistant', Sparkles], ['Bookings', Ticket], ['History', History], ['Test Set', Database]];
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><AudioLines size={23} /></div><div><b>BHASHA AI <span>2.0</span></b><small>VOXNOVA PLATFORM</small></div></div>
      <div className="nav-label">WORKSPACE</div>
      {nav.map(([n, I]) => <button key={n} className={`nav-item ${page === n ? 'active' : ''}`} onClick={() => setPage(n)}><I size={18} />{n}{n === 'Bookings' && bookings.length > 0 && <span className="count">{bookings.length}</span>}</button>)}
      <div className="side-bottom">
        <div><div className={`status-dot ${health?.status === 'healthy' ? '' : 'off'}`} /> API {health?.status || '…'}</div>
        {health?.asr && <small>ASR: {health.asr}</small>}<br />
        {health?.nlu_model && <small>NLU: {health.nlu_model}</small>}<br />
        {health && <small>Denoise: {health.ffmpeg_denoise ? 'ffmpeg on' : 'off'}</small>}
      </div>
    </aside>
    <main className="main">
      <header className="topbar"><div><span className="eyebrow">VOICE → ACTION · CODE-MIXED INDIA</span><h1>{page === 'Overview' ? 'BHASHA AI' : page}</h1></div></header>
      {page === 'Overview' && <Overview health={health} go={setPage} />}
      {page === 'Assistant' && <Assistant voiceOn={voiceOn} setVoiceOn={setVoiceOn} onBooking={loadBookings} />}
      {page === 'Bookings' && <Bookings items={bookings} reload={loadBookings} />}
      {page === 'History' && <HistoryPage />}
      {page === 'Test Set' && <Recorder />}
      <footer>BHASHA AI 2.0 <span>·</span> Built by VOXNOVA{health?.asr && <> <span>·</span> {health.asr.split(' (')[0]} speech</>}{health?.nlu_model && <> <span>·</span> {health.nlu_model.split(' (')[0]}</>}</footer>
    </main>
  </div>;
}

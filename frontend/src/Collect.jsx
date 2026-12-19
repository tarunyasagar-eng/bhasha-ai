import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { Mic, Square, RotateCcw, SkipForward, Check, Pencil, UserRound, MapPin, AudioLines } from 'lucide-react';

const API = (import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')).replace(/\/$/, '');
const MAX_SECONDS = 20;
const LANGS = [['kn', 'ಕನ್ನಡ Kannada'], ['te', 'తెలుగు Telugu'], ['hi', 'हिन्दी Hindi']];
const PLACES = [['Home / indoors', 'clean'], ['Office / college', 'clean'], ['Street / traffic', 'noisy'],
  ['Bus stop / metro', 'noisy'], ['Market / shop', 'noisy'], ['Inside auto / cab / bus', 'very_noisy'], ['Canteen / crowd', 'very_noisy']];
const NOISE = [['clean', 'Quiet'], ['noisy', 'Noisy'], ['very_noisy', 'Very noisy']];
const DAY = { now: 'right now', today: 'today', tomorrow: 'tomorrow', day_after: 'day after tomorrow' };
const LABEL = { from_location: 'From', to_location: 'To', passengers: 'People', transit_mode: 'Mode', vehicle_type: 'Vehicle',
  items: 'Items', delivery_address: 'Deliver to', reminder_text: 'Remind about', travel_datetime: 'When', reminder_datetime: 'When' };

const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const save = (k, v) => localStorage.setItem(k, JSON.stringify(v));
const fmt = v => (v && typeof v === 'object') ? (v.day === 'now' ? 'right now' : `${DAY[v.day] || v.day} ${v.time || ''}`.trim()) : String(v);
const errText = e => e?.response?.data?.detail || e?.message || 'Something went wrong';

function Setup({ onDone, initial }) {
  const [p, setP] = useState(initial);
  const set = k => e => setP({ ...p, [k]: e.target.value });
  const toggle = l => setP({ ...p, langs: p.langs.includes(l) ? p.langs.filter(x => x !== l) : [...p.langs, l] });
  const [err, setErr] = useState('');
  const start = async () => {
    setErr('');
    if (!p.code || !p.speaker || !p.langs.length || !p.consent) { setErr('Fill the team code, a nickname, at least one language, and agree to the recording.'); return; }
    try { await axios.get(`${API}/api/collect/status`, { headers: { 'X-Collect-Code': p.code } }); onDone(p); }
    catch (e) { setErr(errText(e)); }
  };
  return <div className="c-card">
    <h2>Record test clips</h2>
    <p className="muted">You'll see a situation, like "book a cab from Charminar to Kukatpally". Say it the way you'd normally talk, mixing English in. About 20 clips take 10 minutes.</p>
    <label>Team code<input value={p.code} onChange={set('code')} autoCapitalize="none" autoComplete="off" /></label>
    <label>Your nickname or initials (not your full name)<input value={p.speaker} onChange={set('speaker')} placeholder="e.g. tarun, ps, ravi2" maxLength={24} /></label>
    <div className="c-label">Languages you can speak</div>
    <div className="c-chips">{LANGS.map(([l, n]) => <button key={l} className={`c-chip ${p.langs.includes(l) ? 'on' : ''}`} onClick={() => toggle(l)}>{n}</button>)}</div>
    <div className="c-row">
      <label>Gender (optional)<select value={p.gender} onChange={set('gender')}><option value="">—</option><option>female</option><option>male</option><option>other</option></select></label>
      <label>Age (optional)<select value={p.age} onChange={set('age')}><option value="">—</option><option>under 18</option><option>18-25</option><option>26-40</option><option>41-60</option><option>60+</option></select></label>
    </div>
    <label>Home language (optional)<input value={p.home_lang} onChange={set('home_lang')} placeholder="e.g. Telugu" /></label>
    <label className="c-consent"><input type="checkbox" checked={p.consent} onChange={e => setP({ ...p, consent: e.target.checked })} />
      <span>I agree that my voice recordings and the details above are stored privately by team VOXNOVA and used only to test BHASHA AI for the AICUXORA hackathon. I can ask for them to be deleted.</span></label>
    {err && <div className="error">{err}</div>}
    <button className="primary full big" onClick={start}>Start recording</button>
  </div>;
}

function LabelEditor({ spec, setSpec }) {
  const set = (k, v) => setSpec({ ...spec, [k]: v });
  return <div className="c-edit">{Object.keys(spec).map(k => {
    const v = spec[k];
    if (k.endsWith('_datetime')) return <div key={k} className="c-row">
      <label>{LABEL[k]}<select value={v?.day || 'today'} onChange={e => set(k, { ...v, day: e.target.value })}>
        {Object.entries(DAY).map(([d, n]) => <option key={d} value={d}>{n}</option>)}</select></label>
      {v?.day !== 'now' && <label>Time<input type="time" value={v?.time || ''} onChange={e => set(k, { ...v, time: e.target.value })} /></label>}
    </div>;
    if (k === 'transit_mode') return <label key={k}>{LABEL[k]}<select value={v} onChange={e => set(k, e.target.value)}><option>metro</option><option>bus</option></select></label>;
    if (k === 'vehicle_type') return <label key={k}>{LABEL[k]}<select value={v} onChange={e => set(k, e.target.value)}><option>auto</option><option>cab</option><option>bike</option></select></label>;
    if (k === 'passengers') return <label key={k}>{LABEL[k]}<input type="number" min="1" max="20" value={v} onChange={e => set(k, e.target.value)} /></label>;
    return <label key={k}>{LABEL[k] || k}{k === 'items' && <small> (like "2 masala dosa, 1 coffee")</small>}<input value={v} onChange={e => set(k, e.target.value)} /></label>;
  })}<small className="muted">Change what you said differently. Clear a box if you didn't say it at all.</small></div>;
}

export default function Collect() {
  const [profile, setProfile] = useState(() => load('voxnova-collector', null));
  const [place, setPlace] = useState(() => load('voxnova-place', PLACES[0]));
  const [noise, setNoise] = useState(() => load('voxnova-noise', PLACES[0][1]));
  const [card, setCard] = useState(null);
  const [skipped, setSkipped] = useState([]);
  const [rec, setRec] = useState(false);
  const [secs, setSecs] = useState(0);
  const [blob, setBlob] = useState(null);
  const [transcript, setTranscript] = useState('');
  const [editing, setEditing] = useState(false);
  const [spec, setSpec] = useState({});
  const [stats, setStats] = useState(null);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const media = useRef(null), timer = useRef(null);
  const headers = profile ? { 'X-Collect-Code': profile.code } : {};

  const nextCard = async (skipList = skipped) => {
    setErr(''); setBlob(null); setTranscript(''); setEditing(false);
    try {
      const r = await axios.get(`${API}/api/collect/next`, { headers, params: { langs: profile.langs.join(','), speaker: profile.speaker, skip: skipList.join(',') } });
      setCard(r.data); setSpec(r.data.spec);
    } catch (e) { setErr(errText(e)); }
  };
  useEffect(() => {
    if (!profile) return;
    nextCard();
    axios.get(`${API}/api/collect/status`, { headers }).then(r => setStats(r.data)).catch(() => {});
  }, [profile]);

  const choosePlace = p => { setPlace(p); setNoise(p[1]); save('voxnova-place', p); save('voxnova-noise', p[1]); };
  const chooseNoise = n => { setNoise(n); save('voxnova-noise', n); };

  const startRec = async () => {
    setErr(''); setBlob(null);
    try {
      // raw audio: keep the real background noise in the test set
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
      const mr = new MediaRecorder(stream); const chunks = [];
      mr.ondataavailable = e => e.data.size && chunks.push(e.data);
      mr.onstop = () => { stream.getTracks().forEach(t => t.stop()); setBlob(new Blob(chunks, { type: mr.mimeType || 'audio/webm' })); };
      mr.start(); media.current = mr; setRec(true); setSecs(0);
      const t0 = Date.now();
      timer.current = setInterval(() => { const s = (Date.now() - t0) / 1000; setSecs(s); if (s >= MAX_SECONDS) stopRec(); }, 200);
    } catch { setErr('Microphone blocked. Allow microphone access for this site in your browser settings, then reload.'); }
  };
  const stopRec = () => { clearInterval(timer.current); if (media.current?.state === 'recording') media.current.stop(); setRec(false); };

  const submit = async () => {
    if (!blob || !transcript.trim()) return;
    setBusy(true); setErr('');
    const ext = blob.type.includes('mp4') ? 'm4a' : blob.type.includes('ogg') ? 'ogg' : 'webm';
    const fd = new FormData();
    fd.append('file', blob, `clip.${ext}`); fd.append('card_id', card.id); fd.append('speaker', profile.speaker);
    fd.append('transcript', transcript); fd.append('noise', noise); fd.append('place', place[0]);
    fd.append('gender', profile.gender || ''); fd.append('age', profile.age || ''); fd.append('home_lang', profile.home_lang || '');
    fd.append('consent', 'true');
    if (editing) fd.append('spec_json', JSON.stringify(spec));
    try {
      const r = await axios.post(`${API}/api/collect/clip`, fd, { headers });
      setStats(s => ({ ...(s || {}), clips: r.data.total_clips, minutes: r.data.total_minutes }));
      setMsg(`Saved ✓  You've recorded ${r.data.your_clips} clip${r.data.your_clips === 1 ? '' : 's'}.`);
      setTimeout(() => setMsg(''), 2500);
      await nextCard();
    } catch (e) { setErr(errText(e)); }
    setBusy(false);
  };

  if (!profile) return <div className="collect"><Brand /><Setup initial={load('voxnova-collector-draft', { code: '', speaker: '', langs: [], gender: '', age: '', home_lang: '', consent: false })}
    onDone={p => { save('voxnova-collector', p); save('voxnova-collector-draft', { ...p, speaker: '', consent: false }); setProfile(p); }} /></div>;

  const minutes = stats?.minutes ?? 0;
  return <div className="collect">
    <Brand right={<button className="c-link" onClick={() => { localStorage.removeItem('voxnova-collector'); setProfile(null); setCard(null); }}><UserRound size={14} />{profile.speaker} · switch</button>} />
    <div className="c-progress"><div><b>{stats?.clips ?? 0}</b> clips · <b>{minutes}</b> of 60 min</div><div className="bar"><i style={{ width: `${Math.min(100, minutes / 60 * 100)}%` }} /></div></div>
    {stats && stats.persistent === false && <div className="error">Heads up: this server isn't saving clips permanently yet. Tell your team lead.</div>}

    <div className="c-card">
      <div className="c-label"><MapPin size={13} /> Where are you right now?</div>
      <div className="c-chips">{PLACES.map(p => <button key={p[0]} className={`c-chip ${place[0] === p[0] ? 'on' : ''}`} onClick={() => choosePlace(p)}>{p[0]}</button>)}</div>
      <div className="c-seg">{NOISE.map(([n, l]) => <button key={n} className={noise === n ? 'on' : ''} onClick={() => chooseNoise(n)}>{l}</button>)}</div>
    </div>

    {card && <div className="c-card c-scenario">
      <div className="c-top"><span className="c-lang">{card.language} + English</span><span className="muted">card {card.id}</span></div>
      <p className="c-text">{card.text}</p>
      <p className="muted">Say it in <b>{card.language}</b> mixed with English, your own words, like talking to a friend. Don't read this out.</p>

      <div className="c-mic">
        {!rec ? <button className={`c-rec ${blob ? 'again' : ''}`} onClick={startRec}>{blob ? <RotateCcw size={26} /> : <Mic size={30} />}</button>
          : <button className="c-rec on" onClick={stopRec}><Square size={26} /></button>}
        <small>{rec ? `Recording… ${secs.toFixed(0)}s, tap to stop` : blob ? 'Tap to record again' : 'Tap, speak, tap again to stop'}</small>
      </div>
      {blob && !rec && <audio controls src={URL.createObjectURL(blob)} className="c-audio" />}

      {blob && !rec && <>
        <label>Type exactly what you said (English letters are fine)
          <textarea value={transcript} onChange={e => setTranscript(e.target.value)} rows={3} placeholder="e.g. naale belige Majestic inda Whitefield ge metro ticket beku" /></label>
        {Object.keys(card.spec).length > 0 && <div className="c-labels">
          <div className="c-label">Did you say all of this?</div>
          <div className="c-summary">{Object.entries(editing ? spec : card.spec).filter(([, v]) => v !== '' && v != null).map(([k, v]) => <span key={k} className="chip">{LABEL[k] || k}: {fmt(v)}</span>)}</div>
          <div className="c-seg">
            <button className={!editing ? 'on' : ''} onClick={() => { setEditing(false); setSpec(card.spec); }}><Check size={14} /> Yes, all of it</button>
            <button className={editing ? 'on' : ''} onClick={() => setEditing(true)}><Pencil size={14} /> Something was different</button>
          </div>
          {editing && <LabelEditor spec={spec} setSpec={setSpec} />}
        </div>}
        <button className="primary full big" disabled={busy || !transcript.trim()} onClick={submit}>{busy ? 'Saving…' : 'Save and next'}</button>
      </>}
      <button className="c-link c-skip" onClick={() => { const s = [...skipped, card.id]; setSkipped(s); nextCard(s); }}><SkipForward size={14} /> Skip this card</button>
    </div>}
    {msg && <div className="c-toast">{msg}</div>}
    {err && <div className="error">{err}</div>}
    <p className="muted c-foot">Tips: hold the phone like you're talking to an assistant · one request per clip · change "Where are you" when you move.</p>
  </div>;
}

function Brand({ right }) {
  return <div className="c-brand"><div className="brand-icon"><AudioLines size={20} /></div><div><b>BHASHA AI</b><small>VOXNOVA · test-set recorder</small></div><div className="c-brand-right">{right}</div></div>;
}

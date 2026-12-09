// KALI phone client. All dynamic text is set with textContent (never innerHTML): server, PC and user data can't inject markup.
import { KaliApi, fingerprint } from './api.js';
import { KeyStore } from './crypto.js';
import { describeResult, timeAgo } from './format.js';
import { downloadFile, uploadFile } from './transfer.js';
import { applyTheme, PRESETS } from './theme.js';
import { pickVoice, VoiceController } from './voice.js';

const ALL_SCOPES = ['device.status', 'apps.launch', 'web.open', 'media.open', 'files.read', 'files.open', 'files.organize', 'files.transfer'];
const keystore = new KeyStore();
const root = document.getElementById('app');
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const S = { api: null, signer: null, deviceId: null, pinned: {}, agents: [], agentId: null, settings: null, conv: null, tab: 'chat',
  incognito: false, speak: localStorage.getItem('kali.speak') !== '0', wakeActive: false, chatEl: null, recog: null, ptt: false, busy: false };

// ------------------------------------------------------------------ helpers
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('aria-') && typeof v === 'boolean') { el.setAttribute(k, String(v)); continue; }   // aria-pressed="false" must be present, not omitted
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k.startsWith('aria-') || k === 'role' || k === 'for') el.setAttribute(k, v === true ? 'true' : String(v));
    else if (k in el) el[k] = v;
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let toastTimer;
function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2600);
}
const name = () => S.settings?.assistant_name || 'KALI';
const isOn = () => S.settings?.power_on !== false;
function saveLocal() {
  localStorage.setItem('kali.deviceId', S.deviceId || ''); localStorage.setItem('kali.pinned', JSON.stringify(S.pinned));
  localStorage.setItem('kali.agent', S.agentId || '');
}
function loadLocal() {
  S.deviceId = localStorage.getItem('kali.deviceId') || null;
  try { S.pinned = JSON.parse(localStorage.getItem('kali.pinned') || '{}'); } catch { S.pinned = {}; }
  S.agentId = localStorage.getItem('kali.agent') || null;
}
const agent = () => S.agents.find((a) => a.id === S.agentId) || null;

// ------------------------------------------------------------------ boot
async function boot() {
  loadLocal();
  S.signer = await keystore.load();
  S.api = new KaliApi({ baseUrl: location.origin, deviceId: S.deviceId, signer: S.signer });
  await S.api.syncClock();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/app/sw.js', { scope: '/app/' }).catch(() => {});
  const code = new URLSearchParams(location.search).get('code');
  if (!S.signer || !S.deviceId || !Object.keys(S.pinned).length) return renderPair({ code });
  const ok = await loadSettings();
  if (!ok) return;
  await refreshDevices();
  renderMain();
  restoreHistory();
}

async function loadSettings() {
  const r = await S.api.settings();
  if (!r.ok) {
    if (['unknown_device', 'device_revoked', 'device_pending'].includes(r.code)) {   // this phone was removed on the server: start over cleanly
      S.deviceId = null; S.pinned = {}; S.agentId = null; saveLocal(); await keystore.clear(); S.signer = null; S.api.signer = null;
      renderPair({ notice: 'This phone is no longer paired. Pair it again to continue.' });
    } else {
      root.replaceChildren(h('p', { class: 'boot', text: r.message || 'Cannot reach the KALI server.' }), h('button', { class: 'btn', text: 'Retry', onclick: () => location.reload() }));
    }
    return false;
  }
  S.settings = r.body; applyTheme(S.settings.accent_color);
  return true;
}

async function refreshDevices() {
  const r = await S.api.devices();
  if (!r.ok) return;
  S.agents = r.body.devices.map((d) => ({ ...d, trust: !S.pinned[d.id] ? 'unpinned' : S.pinned[d.id].fingerprint === d.fingerprint ? 'ok' : 'changed' }));
  const prevAgent = S.agentId;
  if (!S.agents.find((a) => a.id === S.agentId)) S.agentId = S.agents[0]?.id || null;
  if (S.agentId !== prevAgent) saveLocal();      // only write storage when something actually changed
  const sig = JSON.stringify([S.agentId, S.agents.map((a) => [a.id, a.name, a.online, a.session_active, a.trust])]);
  if (document.getElementById('hdr') && sig !== S.sig) { S.sig = sig; renderHeader(); }
}

// ------------------------------------------------------------------ pairing
function renderPair({ code = '', notice = '', adding = false } = {}) {
  const codeIn = h('input', { type: 'text', id: 'code', value: code || '', placeholder: 'ABCD-2345', autocomplete: 'off', autocapitalize: 'characters', maxLength: 12, 'aria-label': 'Pairing code' });
  const nameIn = h('input', { type: 'text', id: 'devname', value: localStorage.getItem('kali.devname') || 'My phone', maxLength: 40, 'aria-label': 'This phone\'s name' });
  const err = h('p', { class: 'muted', id: 'pairerr', role: 'alert' });
  const go = h('button', { class: 'btn', id: 'pairgo', text: 'Pair', onclick: () => startPair(codeIn.value, nameIn.value, err, go) });
  root.replaceChildren(h('div', { class: 'hero' }, h('div', { class: 'brand', text: adding ? 'Add a PC' : 'KALI' }), h('p', { class: 'muted', text: 'Your personal AI assistant for your PCs.' })),
    h('main', {}, notice && h('p', { class: 'msg note', text: notice }),
      h('div', { class: 'card' },
        h('p', { text: 'On your PC run:' }), h('p', { class: 'fp', text: 'kali_agent pair' }),
        h('p', { class: 'muted', text: 'Then enter the code it shows. It is valid for 2 minutes and works once.' }),
        h('div', { class: 'field' }, h('label', { for: 'code', text: 'Pairing code' }), codeIn),
        h('div', { class: 'field' }, h('label', { for: 'devname', text: 'Name of this phone' }), nameIn), err, go),
      adding && h('button', { class: 'btn ghost', text: 'Cancel', onclick: () => renderMain() })));
}

async function startPair(code, devName, err, btn) {
  err.textContent = ''; btn.disabled = true;
  try {
    if (!S.signer) S.signer = await keystore.create();      // private key is generated non-extractable and never leaves this browser profile
    S.api.signer = S.signer;
    localStorage.setItem('kali.devname', devName);
    const r = await S.api.redeem(code, devName.trim() || 'My phone', ALL_SCOPES);
    if (!r.ok) { err.textContent = r.code === 'rate_limited' ? 'Too many attempts. Wait a minute.' : (r.message || 'Could not pair.'); btn.disabled = false; return; }
    S.deviceId = r.body.phone_id; S.api.deviceId = S.deviceId; saveLocal();
    await waitForApproval(r.body);
  } catch (e) { err.textContent = 'Something went wrong. Try again.'; btn.disabled = false; }
}

async function waitForApproval(info) {
  const a = info.agent;
  root.replaceChildren(h('div', { class: 'hero' }, h('div', { class: 'brand', text: 'Approve on your PC' })),
    h('main', {}, h('div', { class: 'card' },
      h('p', { text: `A request is waiting on “${a.name}”. Check that it shows this phone fingerprint:` }), h('p', { class: 'fp', id: 'phonefp', text: info.phone_fingerprint }),
      h('p', { class: 'muted', text: 'Waiting for you to approve it on the PC…' }))));
  for (let i = 0; i < 300; i++) {
    const g = await S.api.getPairing(info.pairing_id);
    const st = g.body.state;
    if (st === 'approved') return confirmScreen(info);
    if (['denied', 'expired', 'cancelled', 'locked'].includes(st)) return renderPair({ notice: st === 'denied' ? 'The PC owner declined this pairing.' : 'Pairing expired. Start again.' });
    await sleep(1000);
  }
  renderPair({ notice: 'Timed out waiting for approval.' });
}

async function confirmScreen(info) {
  const a = info.agent;
  if ((await fingerprint(a.public_key)) !== a.fingerprint) {
    return renderPair({ notice: 'Security check failed: the PC key does not match its fingerprint. Pairing stopped.' });
  }
  root.replaceChildren(h('div', { class: 'hero' }, h('div', { class: 'brand', text: 'Confirm' })),
    h('main', {}, h('div', { class: 'card' },
      h('p', { text: `You approved this phone on “${a.name}”. Check both fingerprints against what the PC shows:` }),
      h('p', { class: 'muted', text: 'This phone' }), h('p', { class: 'fp', id: 'phonefp2', text: info.phone_fingerprint }),
      h('p', { class: 'muted', text: `PC “${a.name}”` }), h('p', { class: 'fp', id: 'agentfp', text: a.fingerprint }),
      h('div', { class: 'row' },
        h('button', { class: 'btn', id: 'confirmfp', text: 'They match', onclick: async () => {
          const c = await S.api.confirmPairing(info.pairing_id);
          if (!c.ok) return toast(c.message || 'Could not confirm.');
          S.pinned[a.id] = { name: a.name, public_key: a.public_key, fingerprint: a.fingerprint };   // identity pinned: results are verified against THIS key
          S.agentId = a.id; saveLocal();
          if (await loadSettings()) { await refreshDevices(); renderMain(); toast(`Paired with ${a.name}`); }
        } }),
        h('button', { class: 'btn danger', text: 'They differ', onclick: () => renderPair({ notice: 'Pairing cancelled. Nothing was saved.' }) })))));
}

// ------------------------------------------------------------------ main shell
function renderMain() {
  S.chatEl = S.tab === 'chat' ? S.chatEl : S.chatEl;   // keep the conversation while switching tabs
  if (!S.poll) S.poll = setInterval(() => { if (document.visibilityState === 'visible' && S.api && document.getElementById('hdr')) refreshDevices(); }, 5000);
  root.replaceChildren(h('header', { id: 'hdr' }), h('main', { id: 'view' }), h('div', { id: 'micbar' }), h('div', { id: 'composer-slot' }),
    h('nav', { role: 'tablist' }, ...['chat', 'files', 'activity', 'settings'].map((t) =>
      h('button', { role: 'tab', 'aria-selected': S.tab === t, text: t === 'settings' ? 'Setup' : t[0].toUpperCase() + t.slice(1), onclick: () => { S.tab = t; renderMain(); } }))));
  renderHeader(); renderView();
}

function renderHeader() {
  const hd = document.getElementById('hdr'); if (!hd) return;
  const a = agent();
  const sel = h('select', { 'aria-label': 'Active PC', id: 'pcsel', onchange: (e) => { S.agentId = e.target.value; saveLocal(); renderHeader(); } },
    ...S.agents.map((d) => h('option', { value: d.id, selected: d.id === S.agentId, text: `${d.online ? '●' : '○'} ${d.name}${d.online ? '' : ' (offline)'}` })));
  const btn = a && h('button', { class: 'btn small ghost', id: 'conbtn', text: a.session_active ? 'Disconnect' : 'Connect', disabled: !a.online || a.trust !== 'ok',
    onclick: async () => { const r = a.session_active ? await S.api.disconnect(a.id) : await S.api.connect(a.id); if (!r.ok) toast(r.message); await refreshDevices(); } });
  hd.replaceChildren(h('div', { class: 'brand', id: 'brand', text: name() }),
    h('div', { class: 'hright' },
      h('span', { class: 'pill', id: 'status' }, h('span', { class: `dot ${a?.online && isOn() ? 'on' : ''}` }), !isOn() ? 'off' : a ? (a.session_active ? 'connected' : a.online ? 'online' : 'offline') : 'no PC'),
      h('button', { class: 'power', id: 'power', 'aria-pressed': isOn(), 'aria-label': 'KALI power', title: isOn() ? 'Switch KALI off' : 'Switch KALI on', text: isOn() ? 'ON' : 'OFF', onclick: togglePower })),
    h('div', { class: 'pcrow' }, S.agents.length ? sel : h('span', { class: 'muted', text: 'No PC paired yet' }), btn));
}

function renderView() {
  const v = document.getElementById('view'); const slot = document.getElementById('composer-slot');
  slot.replaceChildren(); document.getElementById('micbar').replaceChildren();
  if (S.tab === 'chat') { v.replaceChildren(chatView()); slot.replaceChildren(composer()); renderMicState(); }
  else if (S.tab === 'files') v.replaceChildren(filesView());
  else if (S.tab === 'activity') { v.replaceChildren(h('p', { class: 'muted', text: 'Loading…' })); activityView(v); }
  else settingsView(v);
}

// ------------------------------------------------------------------ chat
function chatView() {
  if (!S.chatEl) {
    S.chatEl = h('div', { id: 'msgs', 'aria-live': 'polite' });
    addMsg('note', `Say or type a command. Try “open Blinding Lights in Spotify”.`);
  }
  return S.chatEl;
}
function addMsg(kind, text) {
  if (!S.chatEl) S.chatEl = h('div', { id: 'msgs', 'aria-live': 'polite' });
  const el = h('div', { class: `msg ${kind}`, text }); S.chatEl.append(el);
  document.getElementById('view')?.scrollTo?.({ top: 1e9 });
  return el;
}
function composer() {
  const off = !isOn();
  const input = h('input', { type: 'text', id: 'msginput', disabled: off, placeholder: off ? 'KALI is off' : `Ask ${name()}…`, autocomplete: 'off', 'aria-label': 'Message', maxLength: 2000 });
  const send = () => { const t = input.value.trim(); if (!t) return; input.value = ''; submit(t); };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); send(); } });
  return h('div', { class: 'composer' }, h('button', { class: 'mic', id: 'mic', 'aria-label': 'Microphone', disabled: off, 'aria-pressed': S.wakeActive || S.ptt, text: 'MIC', onclick: onMic }),
    input, h('button', { class: 'btn', id: 'sendbtn', disabled: off, text: 'Send', onclick: send }));
}

async function restoreHistory() {
  if (!S.settings.save_history) return;
  const c = await S.api.conversations();
  const latest = c.ok && c.body.conversations[0];
  if (!latest) return;
  const m = await S.api.messages(latest.id);
  if (!m.ok || !m.body.messages.length) return;
  S.conv = latest.id;
  S.chatEl = h('div', { id: 'msgs', 'aria-live': 'polite' });
  for (const x of m.body.messages) addMsg(x.role === 'user' ? 'user' : 'assistant', x.text);
  addMsg('note', 'Earlier conversation restored.');
  if (S.tab === 'chat') renderView();
}

function stopVoice() {
  S.wakeActive = false; S.ptt = false; vc.disable();
  try { S.recog?.abort(); } catch { /* not running */ }
  window.speechSynthesis?.cancel?.();
}
async function togglePower() {
  const turningOn = !isOn();
  if (!turningOn) stopVoice();                                   // release the microphone first, then tell the server
  if (await saveSettings({ power_on: turningOn }, true)) { await refreshDevices(); renderMain(); toast(turningOn ? 'KALI is on' : 'KALI is off'); }
}

async function submit(text) {
  if (!isOn()) return void addMsg('error', 'KALI is switched off. Tap ON (top right) to use it.');
  if (S.busy) return toast('One moment…');
  S.busy = true;
  try {
    addMsg('user', text);
    const a = agent();
    if (!a) return void addMsg('error', 'Pair a PC first (Setup tab).');
    const r = await S.api.chat(a.id, text, S.conv, S.incognito);
    if (!r.ok) return void addMsg('error', r.message || 'Something went wrong.');
    if (r.body.conversation_id) S.conv = r.body.conversation_id;
    const plan = r.body.plan;
    if (plan.notice && S.lastNotice !== plan.notice) { S.lastNotice = plan.notice; addMsg('note', plan.notice); }   // once per session, not on every message
    if (plan.reply) addMsg('assistant', plan.reply);
    for (const rej of plan.rejected) addMsg('note', `Blocked: ${rej.tool} (${rej.reason.replaceAll('_', ' ')})`);
    let spoken = plan.reply;
    for (const p of plan.proposals) {
      const auto = S.settings.auto_run_low_risk && p.risk === 'low' && !p.requires_confirmation;
      if (auto) spoken = (await executeProposal(p)) || spoken; else proposalCard(p);
    }
    speak(spoken);
  } finally { S.busy = false; }
}

function describeProposal(p) {
  const a = p.args;
  if (p.tool === 'media.open_in_app') return `Open ${a.provider.replace('_', ' ')} at “${a.query}”`;
  if (p.tool === 'files.find_and_open') return `Find and open “${a.query}”${a.category ? ` (${a.category})` : ''}`;
  if (p.tool === 'device.open_application') return `Start ${a.app_id}`;
  if (p.tool === 'device.open_url') return `Open ${a.url}`;
  return `${p.tool} ${JSON.stringify(a)}`;
}
function proposalCard(p) {
  const card = h('div', { class: 'msg proposal' }, h('div', { text: `${name()} proposes: ${describeProposal(p)}` }), h('div', { class: 'muted', text: `Risk: ${p.risk}` }));
  card.append(h('div', { class: 'row' },
    h('button', { class: 'btn small', text: 'Run', onclick: async () => { card.remove(); await executeProposal(p); } }),
    h('button', { class: 'btn small ghost', text: 'Dismiss', onclick: () => card.remove() })));
  S.chatEl.append(card);
}

async function readyDevice(report = (m) => addMsg('error', m)) {
  await refreshDevices();
  const dev = agent();
  if (!dev) { report('Pick a PC first.'); return null; }
  if (dev.trust !== 'ok') { report(`I won't send commands to ${dev.name}: its identity doesn't match what you approved. Remove it and pair again.`); return null; }
  if (!dev.online) { report(`${dev.name} is offline, so I did not queue anything.`); return null; }
  if (!dev.session_active) {
    const c = await S.api.connect(dev.id);
    if (!c.ok) { report(c.message || 'Could not connect.'); return null; }
    dev.session_active = true; renderHeader();
  }
  return dev;
}

async function executeProposal(p) {
  const dev = await readyDevice();
  if (!dev) return null;
  const res = await S.api.runTool(dev.id, S.pinned[dev.id].public_key, p.tool, p.args);
  return handleResult(dev, p.tool, res);
}

function handleResult(dev, tool, res) {
  const d = describeResult(tool, res);
  if (d.confirm) { confirmCard(dev, tool, res); return 'I need your confirmation first.'; }
  addMsg(d.ok ? 'ok' : 'error', d.text);
  if (d.ok && tool === 'files.search') searchResults(dev, res.data);
  return d.text;
}

function confirmCard(dev, tool, res) {
  const s = res.data.summary || {};
  const card = h('div', { class: 'msg proposal' }, h('div', { text: `Confirm: ${s.action || tool}` }),
    h('div', { class: 'muted', text: `${s.count ?? ''} item(s). ${(s.examples || []).join(' · ')}` }),
    h('div', { class: 'muted', text: s.never_deletes_or_overwrites ? 'Never deletes or overwrites. You can undo.' : '' }));
  card.append(h('div', { class: 'row' },
    h('button', { class: 'btn small', id: 'confirmbtn', text: 'Confirm', onclick: async () => {
      card.remove(); const r = await S.api.confirmTool(dev.id, S.pinned[dev.id].public_key, res.commandId, res.data.confirmation_id); handleResult(dev, tool, r); } }),
    h('button', { class: 'btn small ghost', text: 'Cancel', onclick: () => { card.remove(); addMsg('note', 'Cancelled. Nothing changed.'); } })));
  S.chatEl.append(card);
}

function searchResults(dev, data) {
  const box = h('div', { class: 'msg assistant' });
  for (const f of data.results.slice(0, 8)) {
    box.append(h('div', { class: 'item' }, h('div', { class: 't', text: f.name }), h('div', { class: 's', text: `${f.path} · ${data.device?.name || dev.name}` }),
      h('button', { class: 'btn small ghost', text: 'Open', onclick: async () => handleResult(dev, 'files.open', await S.api.runTool(dev.id, S.pinned[dev.id].public_key, 'files.open', { file_id: f.file_id })) })));
  }
  S.chatEl.append(box);
}

// ------------------------------------------------------------------ files / activity
function filesView() {
  const q = h('input', { type: 'search', id: 'fq', placeholder: 'Search your approved folders', 'aria-label': 'Search files' });
  const cat = h('select', { id: 'fcat', 'aria-label': 'Type' }, ...['', 'pdf', 'document', 'spreadsheet', 'presentation', 'image', 'audio', 'video', 'text'].map((c) => h('option', { value: c, text: c || 'Any type' })));
  const out = h('div', { id: 'fout' });
  const go = async () => {
    const a = agent(); if (!a) return toast('Pair a PC first');
    out.replaceChildren(h('p', { class: 'muted', text: 'Searching…' }));
    if (!a.online) return out.replaceChildren(h('p', { class: 'msg error', text: `${a.name} is offline.` }));
    if (!a.session_active) await S.api.connect(a.id);
    const args = { sort: 'newest', limit: 20 }; if (q.value.trim()) args.query = q.value.trim(); if (cat.value) args.category = cat.value;
    const r = await S.api.runTool(a.id, S.pinned[a.id].public_key, 'files.search', args);
    if (!r.ok || r.status !== 'ok') return out.replaceChildren(h('p', { class: 'msg error', text: describeResult('files.search', r).text }));
    out.replaceChildren(h('p', { class: 'muted', text: `${r.data.count} result(s) on ${r.data.device?.name || a.name}` }), ...r.data.results.map((f) =>
      h('div', { class: 'card item' }, h('div', { class: 't', text: f.name }), h('div', { class: 's', text: f.path }), h('div', { class: 's', text: `${f.category} · ${(f.size / 1024).toFixed(0)} KB · ${f.modified.slice(0, 10)}` }),
        h('div', { class: 'row' },
          h('button', { class: 'btn small', text: 'Open on PC', onclick: async () => toast(describeResult('files.open', await S.api.runTool(a.id, S.pinned[a.id].public_key, 'files.open', { file_id: f.file_id })).text) }),
          h('button', { class: 'btn small ghost', text: 'Download', onclick: (ev) => doDownload(a, f, ev.currentTarget) })))));
  };
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  return h('div', {}, h('div', { class: 'row' }, q, h('button', { class: 'btn', id: 'fgo', text: 'Search', onclick: go })), h('div', { class: 'field' }, cat), out, uploadPanel());
}

function saveBytes(bytes, name) {
  const url = URL.createObjectURL(new Blob([bytes]));
  const a = h('a', { href: url, download: name }); document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
async function doDownload(a, f, btn) {
  const label = btn.textContent; btn.disabled = true;
  try {
    const r = await downloadFile(S.api, a.id, S.pinned[a.id].public_key, f.file_id, (i, n) => { btn.textContent = `${i}/${n}`; });
    saveBytes(r.bytes, r.name); toast(`Saved ${r.name} (checksum verified)`);
  } catch (e) { toast(e.message); }
  btn.disabled = false; btn.textContent = label;
}

function uploadPanel() {
  const file = h('input', { type: 'file', id: 'upfile', 'aria-label': 'File to send' });
  const root = h('select', { id: 'uproot', 'aria-label': 'Destination folder on the PC' });
  const status = h('div', { id: 'upstatus', class: 'muted', role: 'status' });
  const box = h('div', { id: 'upconfirmbox' });
  const say = (kind, text) => status.replaceChildren(h('div', { class: kind ? `msg ${kind}` : '', text }));
  (async () => {
    const dev = agent(); if (!dev || !dev.online) return;
    const r = await S.api.runTool(dev.id, S.pinned[dev.id]?.public_key, 'files.list_roots', {});
    const roots = r.ok && r.status === 'ok' ? r.data.roots.filter((x) => x.enabled) : [];
    root.replaceChildren(...(roots.length ? roots.map((x) => h('option', { value: x.root_id, text: x.path })) : [h('option', { value: '', text: 'No approved folders on the PC' })]));
  })();
  const send = h('button', { class: 'btn', id: 'upsend', text: 'Send to PC', onclick: async () => {
    const f = file.files[0]; if (!f) return say('', 'Choose a file first.');
    if (!root.value) return say('error', 'Approve a folder on the PC first.');
    send.disabled = true; say('', 'Contacting the PC…');
    try {
      const dev = await readyDevice((m) => { throw new Error(m); });
      const res = await uploadFile(S.api, dev.id, S.pinned[dev.id].public_key, Number(root.value), f, {
        onProgress: (i, n) => say('', `Sending ${i}/${n}…`),
        confirm: (sum) => new Promise((ok) => {
          box.replaceChildren(h('div', { class: 'card' }, h('div', { text: `Send “${sum.name}” (${(sum.size / 1024).toFixed(0)} KB) to ${dev.name}?` }),
            h('div', { class: 'muted', id: 'updest', text: `Will be saved in: ${sum.destination}. Nothing is overwritten.` }),
            h('div', { class: 'row' }, h('button', { class: 'btn small', id: 'upconfirm', text: 'Send', onclick: () => { box.replaceChildren(); ok(true); } }),
              h('button', { class: 'btn small ghost', id: 'upcancel', text: 'Cancel', onclick: () => { box.replaceChildren(); ok(false); } }))));
          say('', 'Waiting for your confirmation…');
        }),
      });
      say(res.cancelled ? '' : 'ok', res.cancelled ? 'Cancelled. Nothing was sent.' : `Saved on ${res.device?.name || dev.name} as “${res.saved_as}” (checksum verified).`);
    } catch (e) { box.replaceChildren(); say('error', e.message); }
    send.disabled = false;
  } });
  return h('div', {}, h('h2', { text: 'Send a file to this PC' }), h('div', { class: 'card' },
    h('div', { class: 'field' }, h('label', { for: 'upfile', text: 'File (max 25 MB, no programs or scripts)' }), file),
    h('div', { class: 'field' }, h('label', { for: 'uproot', text: 'Into the “KALI Inbox” folder inside' }), root), send, box, status));
}

async function activityView(v) {
  const r = await S.api.activity();
  if (!r.ok) return v.replaceChildren(h('p', { class: 'msg error', text: r.message }));
  v.replaceChildren(h('h2', { text: 'Recent activity' }), ...r.body.events.map((e) =>
    h('div', { class: 'item' }, h('div', { class: 't', text: e.event.replaceAll('.', ' · ') }), h('div', { class: 's', text: `${timeAgo(e.ts)}${e.details?.tool ? ' · ' + e.details.tool : ''}${e.details?.status ? ' · ' + e.details.status : ''}` }))));
}

// ------------------------------------------------------------------ settings
async function saveSettings(patch, quiet = false) {
  const r = await S.api.saveSettings(patch);
  if (!r.ok) { toast(r.message || 'Could not save.'); return false; }
  S.settings = r.body; applyTheme(S.settings.accent_color); renderHeader();
  const inp = document.getElementById('msginput'); if (inp) inp.placeholder = `Ask ${name()}…`;
  if (!quiet) toast('Saved');
  return true;
}
const toggleRow = (label, desc, key) => h('label', { class: 'toggle' }, h('span', {}, h('div', { text: label }), h('div', { class: 'muted', text: desc })),
  h('input', { type: 'checkbox', id: `t-${key}`, checked: !!S.settings[key], onchange: (e) => saveSettings({ [key]: e.target.checked }) }));

async function settingsView(v) {
  const st = S.settings;
  const nameIn = h('input', { type: 'text', id: 'nameinput', value: st.assistant_name, maxLength: 24, 'aria-label': 'Assistant name' });
  const color = h('input', { type: 'color', id: 'colorinput', value: st.accent_color.toLowerCase(), 'aria-label': 'Custom colour',
    oninput: (e) => applyTheme(e.target.value.toUpperCase()), onchange: (e) => saveSettings({ accent_color: e.target.value.toUpperCase() }) });
  const swatches = h('div', { class: 'swatches' }, ...PRESETS.map((p) => h('button', { class: 'swatch', id: `sw-${p.id}`, title: p.name, 'aria-label': p.name,
    'aria-pressed': st.accent_color.toUpperCase() === p.hex, style: undefined, onclick: async () => { if (await saveSettings({ accent_color: p.hex })) settingsView(v); } })), color);
  swatches.querySelectorAll('.swatch').forEach((b, i) => { b.style.background = PRESETS[i].hex; b.style.color = PRESETS[i].hex; });
  const profiles = [['feminine_warm', 'Female · warm'], ['masculine_deep', 'Male · deep'], ['neutral', 'Neutral']];
  const voiceSel = h('select', { id: 'voicesel', 'aria-label': 'Voice', onchange: (e) => saveSettings({ voice: { voice_name: e.target.value || null } }) });
  const fillVoices = () => {
    const vs = window.speechSynthesis?.getVoices?.() || [];
    voiceSel.replaceChildren(h('option', { value: '', text: 'Automatic (best match)' }), ...vs.map((x) => h('option', { value: x.name, text: `${x.name} (${x.lang})`, selected: x.name === st.voice.voice_name })));
  };
  fillVoices(); window.speechSynthesis?.addEventListener?.('voiceschanged', fillVoices);
  const voiceNote = h('p', { class: 'muted', id: 'voicenote' });
  const checkVoice = () => {
    const vs = window.speechSynthesis?.getVoices?.() || [];
    const res = pickVoice(vs, { profile: S.settings.voice.profile, voiceName: S.settings.voice.voice_name });
    voiceNote.textContent = !vs.length ? 'No speech voices found on this device.' : res.matched ? `Using: ${res.voice.name}` : `No ${S.settings.voice.profile === 'masculine_deep' ? 'male' : 'female'} voice is installed; using ${res.voice.name}. Install more voices in your device's text-to-speech settings.`;
  };
  checkVoice();
  const rate = h('input', { type: 'range', min: 0.5, max: 1.5, step: 0.01, value: st.voice.rate, id: 'rate', 'aria-label': 'Speaking speed', onchange: (e) => saveSettings({ voice: { rate: +e.target.value } }, true) });
  const pitch = h('input', { type: 'range', min: 0.5, max: 1.5, step: 0.01, value: st.voice.pitch, id: 'pitch', 'aria-label': 'Voice pitch', onchange: (e) => saveSettings({ voice: { pitch: +e.target.value } }, true) });

  const mem = h('div', { id: 'memlist' });
  const loadMem = async () => {
    const r = await S.api.memory();
    mem.replaceChildren(...(r.ok && r.body.items.length ? r.body.items.map((i) => h('div', { class: 'item row' }, h('div', { class: 't', text: i.text }),
      h('button', { class: 'btn small danger', text: 'Forget', onclick: async () => { await S.api.forgetMemory(i.id); loadMem(); } })))
      : [h('p', { class: 'muted', text: 'Nothing remembered. Say “remember that …” or add a note below.' })]));
  };
  const memIn = h('input', { type: 'text', id: 'meminput', placeholder: 'Something for me to remember', maxLength: 500 });

  v.replaceChildren(
    h('h2', { text: 'Identity' }),
    h('div', { class: 'card' },
      h('div', { class: 'field' }, h('label', { for: 'nameinput', text: 'Assistant name (wake phrase becomes “Hey <name>”)' }),
        h('div', { class: 'row' }, nameIn, h('button', { class: 'btn', id: 'namesave', text: 'Save', onclick: () => saveSettings({ assistant_name: nameIn.value }) }))),
      h('div', { class: 'field' }, h('label', { text: 'Interface colour' }), swatches)),
    h('h2', { text: 'Voice' }),
    h('div', { class: 'card' },
      h('div', { class: 'segmented', role: 'group', 'aria-label': 'Voice profile' }, ...profiles.map(([id, label]) => h('button', { id: `vp-${id}`, text: label, 'aria-pressed': st.voice.profile === id,
        onclick: async () => { if (await saveSettings({ voice: { profile: id } })) settingsView(v); } }))),
      h('div', { class: 'field' }, h('label', { text: 'Specific voice on this device' }), voiceSel), voiceNote,
      h('div', { class: 'field' }, h('label', { for: 'rate', text: 'Speed' }), rate), h('div', { class: 'field' }, h('label', { for: 'pitch', text: 'Pitch' }), pitch),
      h('button', { class: 'btn', id: 'voicetest', text: 'Test voice', onclick: () => speak(`Hello, I'm ${name()}. How can I help?`, true) }),
      h('label', { class: 'toggle' }, h('span', { text: 'Speak replies aloud' }), h('input', { type: 'checkbox', id: 't-speak', checked: S.speak, onchange: (e) => { S.speak = e.target.checked; localStorage.setItem('kali.speak', S.speak ? '1' : '0'); } }))),
    h('h2', { text: 'Hands-free' }),
    h('div', { class: 'card' }, toggleRow(`Say “Hey ${name()}” / “Bye ${name()}”`, SR ? 'Then tap the mic to start listening. Works while this app is open on screen; the microphone indicator is always shown. While asleep, nothing you say is sent or saved.' : 'Speech recognition is not available in this browser (use Chrome on Android).', 'wake_enabled')),
    h('h2', { text: 'Privacy' }),
    h('div', { class: 'card' },
      toggleRow('Run safe commands immediately', 'Low-risk actions (open an app, a song, a file) run as soon as you ask. Anything that changes files always asks first.', 'auto_run_low_risk'),
      toggleRow('Keep chat history', 'Stored on your KALI server only.', 'save_history'),
      toggleRow('Use my memory', 'Let me use the notes below when answering.', 'memory_enabled'),
      h('label', { class: 'toggle' }, h('span', {}, h('div', { text: 'Private chat' }), h('div', { class: 'muted', text: 'Nothing from this session is saved or remembered.' })),
        h('input', { type: 'checkbox', id: 't-incognito', checked: S.incognito, onchange: (e) => { S.incognito = e.target.checked; toast(S.incognito ? 'Private chat on' : 'Private chat off'); } }))),
    h('h2', { text: 'Memory' }),
    h('div', { class: 'card' }, mem, h('div', { class: 'row' }, memIn, h('button', { class: 'btn', id: 'memadd', text: 'Add', onclick: async () => { if (!memIn.value.trim()) return; const r = await S.api.addMemory(memIn.value); if (!r.ok) return toast(r.message); memIn.value = ''; loadMem(); } })),
      h('div', { class: 'row' }, h('button', { class: 'btn danger small', id: 'forgetall', text: 'Forget everything', onclick: async () => { if (confirm('Delete everything I remember about you?')) { await S.api.forgetMemory(null); loadMem(); } } }),
        h('button', { class: 'btn danger small', id: 'delhist', text: 'Delete chat history', onclick: async () => { if (confirm('Delete all saved conversations?')) { await S.api.deleteConversations(); S.conv = null; S.chatEl = null; toast('History deleted'); } } }))),
    h('h2', { text: 'My PCs' }),
    h('div', { class: 'card' }, ...S.agents.map((d) => h('div', { class: 'item' }, h('div', { class: 't', text: `${d.online ? '●' : '○'} ${d.name}` }),
      h('div', { class: 's', text: `${d.trust === 'ok' ? 'Identity verified' : d.trust === 'changed' ? 'IDENTITY CHANGED — commands blocked' : 'Not verified — pair again'} · ${d.fingerprint}` }),
      h('button', { class: 'btn danger small', text: 'Forget this PC', onclick: async () => { if (confirm(`Forget ${d.name}?`)) { await S.api.forget(d.id); delete S.pinned[d.id]; saveLocal(); await refreshDevices(); settingsView(v); } } }))),
      h('button', { class: 'btn', id: 'addpc', text: 'Add another PC', onclick: () => renderPair({ adding: true }) })));
  loadMem();
}

// ------------------------------------------------------------------ voice
const vc = new VoiceController({ getName: name, onCommand: (t) => submit(t), onState: (st) => { if (st !== 'awake') window.speechSynthesis?.cancel?.(); renderMicState(); } });   // going to sleep silences her
function renderMicState() {
  const bar = document.getElementById('micbar'); const mic = document.getElementById('mic'); if (!bar) return;
  if (mic) mic.setAttribute('aria-pressed', String(S.wakeActive || S.ptt));
  const n = name();
  let msg;
  if (!isOn()) msg = ['KALI is off. The microphone is released and nothing will run. Tap ON to resume.'];
  else if (S.settings?.wake_enabled && SR) msg = S.wakeActive ? (vc.state === 'awake' ? ['Awake — listening. Say “Bye ', n, '” to sleep.'] : ['Mic on — waiting for “Hey ', n, '”.']) : ['Hands-free is ready. Tap the mic to start listening.'];
  else msg = S.ptt ? ['Listening…'] : ['Mic is off. Tap it to speak one command.'];
  bar.replaceChildren(h('div', { class: 'micstate', id: 'micstate' }, ...(msg.length === 3 ? [msg[0], h('b', { text: msg[1] }), msg[2]] : msg)));
}
function startRecognition(continuous) {
  const r = new SR(); r.continuous = continuous; r.interimResults = true; r.lang = 'en-US';
  r.onresult = (e) => {
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const res = e.results[i]; const text = res[0].transcript;
      if (continuous) vc.handle(text, res.isFinal); else if (res.isFinal) submit(text);
    }
  };
  r.onerror = (e) => { if (['not-allowed', 'service-not-allowed'].includes(e.error)) { S.wakeActive = false; S.ptt = false; vc.disable(); toast('Microphone permission was denied.'); renderMicState(); } };
  r.onend = () => {
    if (continuous && S.wakeActive && document.visibilityState === 'visible') setTimeout(() => { if (S.wakeActive) S.recog = startRecognition(true); }, 250);
    else if (!continuous) { S.ptt = false; renderMicState(); }
  };
  try { r.start(); } catch { /* already started */ }
  return r;
}
function onMic() {
  if (!isOn()) return toast('KALI is off.');
  if (!SR) return toast('Speech recognition is not available in this browser.');
  if (S.settings.wake_enabled) {
    if (S.wakeActive) { S.wakeActive = false; vc.disable(); S.recog?.abort(); }
    else { S.wakeActive = true; vc.enable(); S.recog = startRecognition(true); }
  } else if (!S.ptt) { S.ptt = true; S.recog = startRecognition(false); } else { S.recog?.abort(); S.ptt = false; }
  renderMicState();
}
document.addEventListener('visibilitychange', () => {   // the mic is released whenever the app is not on screen
  if (!S.wakeActive) return;
  if (document.visibilityState === 'hidden') S.recog?.abort(); else S.recog = startRecognition(true);
});
function speak(text, force = false) {
  if ((!S.speak && !force) || !text || !('speechSynthesis' in window)) return;
  const synth = window.speechSynthesis; synth.cancel();
  const u = new SpeechSynthesisUtterance(String(text).slice(0, 400)); const v = S.settings.voice;
  const { voice } = pickVoice(synth.getVoices(), { profile: v.profile, voiceName: v.voice_name });
  if (voice) u.voice = voice;
  u.rate = v.rate; u.pitch = v.pitch; u.volume = v.volume;
  u.onstart = () => vc.mute(true); u.onend = u.onerror = () => vc.mute(false);   // the assistant must not wake or command itself
  synth.speak(u);
}

boot().catch((e) => { root.replaceChildren(h('p', { class: 'boot', text: 'KALI could not start: ' + (e?.message || e) })); });

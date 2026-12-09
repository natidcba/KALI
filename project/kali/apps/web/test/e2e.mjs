// Real-browser end-to-end test (Chromium, mobile viewport) against a real control plane + real agents, orchestrated by tests/test_web_e2e.py.
// Headless Chrome has no microphone or speech engine, so SpeechRecognition / speechSynthesis are replaced by scriptable fakes.
// Everything else (WebCrypto signing, IndexedDB key, fetch, service worker, CSP, DOM) is the real browser.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
const sha = (b) => createHash('sha256').update(b).digest('hex');
import { createRequire } from 'node:module';
import readline from 'node:readline';

const { URL_: BASE, CODE1, CODE2, FP1, OUT } = { URL_: process.env.KALI_URL, CODE1: process.env.CODE1, CODE2: process.env.CODE2, FP1: process.env.FP1, OUT: process.env.OUT || '/tmp' };
let pw;
for (const c of ['/home/claude/.npm-global/lib/node_modules/', '/opt/npm-tools/node_modules/', process.cwd() + '/node_modules/']) { try { pw = createRequire(c)('playwright'); break; } catch { /* next */ } }
if (!pw) { console.error('playwright not found'); process.exit(3); }

const rl = readline.createInterface({ input: process.stdin }); const waiters = [];
rl.on('line', (l) => { const w = waiters.shift(); if (w) w(l); });
const rpc = (cmd) => new Promise((res) => { waiters.push((l) => res(l)); process.stdout.write('RPC ' + cmd + '\n'); });
const rpcJson = async (cmd) => JSON.parse(await rpc(cmd));

const FAKE = `(() => {
  window.__spoken = []; const recs = []; window.__recs = recs;
  class FakeSR { constructor() { this.running = false; recs.push(this); }
    start() { this.running = true; } abort() { this.running = false; this.onend && this.onend(); } stop() { this.abort(); }
    emit(text, final) { const res = [{ transcript: text }]; res.isFinal = final; this.onresult && this.onresult({ resultIndex: 0, results: [res] }); } }
  Object.defineProperty(window, 'SpeechRecognition', { value: FakeSR, configurable: true });
  Object.defineProperty(window, 'webkitSpeechRecognition', { value: FakeSR, configurable: true });
  window.__emit = (t, f) => { const live = recs.filter((r) => r.running).pop(); if (!live) throw new Error('no active recognizer'); live.emit(t, f); };
  const V = [['Microsoft David - English (United States)', 'en-US', true], ['Microsoft Zira - English (United States)', 'en-US', true], ['Google UK English Female', 'en-GB', false], ['Google UK English Male', 'en-GB', false]]
    .map(([name, lang, localService]) => ({ name, lang, localService, voiceURI: name, default: false }));
  Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: { getVoices: () => V, cancel() {}, addEventListener() {}, removeEventListener() {},
    speak(u) { window.__spoken.push({ text: u.text, voice: u.voice && u.voice.name, rate: u.rate, pitch: u.pitch, volume: u.volume }); setTimeout(() => { u.onstart && u.onstart(); setTimeout(() => u.onend && u.onend(), 10); }, 0); } } });
  window.SpeechSynthesisUtterance = function (t) { this.text = t; };
})();`;

const browser = await pw.chromium.launch({ headless: true, args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
const ctx = await browser.newContext({ viewport: { width: 393, height: 851 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2, permissions: ['microphone'] });
await ctx.addInitScript(FAKE);
const page = await ctx.newPage(); page.setDefaultTimeout(12000);
const problems = [];
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('console', (m) => { if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) problems.push('console: ' + m.text()); });   // 4xx from blocked commands are expected network logs
page.on('dialog', (d) => d.accept());

const shot = (n) => page.screenshot({ path: `${OUT}/${n}.png` });
const waitMsg = (kind, text, timeout = 12000) => page.waitForFunction(([k, t]) => [...document.querySelectorAll(`#msgs .msg.${k}`)].some((e) => e.textContent.includes(t)), [kind, text], { timeout });
const say = async (t) => { await page.fill('#msginput', t); await page.press('#msginput', 'Enter'); };
const tab = (label) => page.click(`nav button:has-text("${label}")`);
const txt = (sel) => page.locator(sel).first().innerText();
const raw = (sel) => page.locator(sel).first().textContent();   // un-transformed text (innerText applies CSS text-transform)
const cssVar = (n) => page.evaluate((v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim(), n);
const spoken = () => page.evaluate(() => window.__spoken);
const userMsgs = () => page.locator('#msgs .msg.user').count();
const optionFor = (label) => page.evaluate((l) => [...document.querySelectorAll('#pcsel option')].find((o) => o.textContent.includes(l))?.value, label);

async function pair(code, expectFp) {
  await page.fill('#code', code); await page.fill('#devname', 'Pixel Test'); await page.click('#pairgo');
  await page.waitForSelector('#agentfp', { timeout: 20000 });       // (the "waiting for approval" screen can be too brief to catch: the agent approves instantly)
  assert.match(await txt('#phonefp2'), /^([0-9A-F]{4}-){4}[0-9A-F]{4}$/);
  if (expectFp) assert.equal(await txt('#agentfp'), expectFp);       // the fingerprint the PC itself computed
  return page.click('#confirmfp');
}

try {
  // ---------- 1. first run: pairing with mutual fingerprint confirmation ----------
  await page.goto(`${BASE}/app/?code=${CODE1}`);
  await page.waitForSelector('#code'); assert.equal(await page.inputValue('#code'), CODE1);
  await shot('01-pair');
  await pair(CODE1, FP1);
  await page.waitForSelector('#brand');
  assert.equal(await raw('#brand'), 'KALI');
  assert.match(await txt('#status'), /online/);
  await shot('02-home');

  // ---------- 2. the headline feature: one sentence, one action ----------
  await say('open Blinding Lights in Spotify');
  await waitMsg('ok', 'Blinding Lights');
  assert.match(await page.locator('#msgs .msg.ok').last().innerText(), /Opened Spotify at “Blinding Lights”/);
  assert.match(await txt('#status'), /connected/);                    // auto-connected for the command
  assert.deepEqual((await rpcJson('uris')).a1, ['spotify:search:Blinding%20Lights']);
  assert.ok((await spoken()).some((s) => /Spotify/.test(s.text)));    // replied aloud, from the verified result
  await shot('03-chat');

  // ---------- 3. hostile text is data, never markup ----------
  await say('<img src=x onerror="window.__pwned=1"> <script>window.__pwned=2</script>');
  await page.waitForFunction(() => [...document.querySelectorAll('#msgs .msg.user')].some((e) => e.textContent.includes('<img')));
  assert.equal(await page.locator('#msgs img, #msgs script').count(), 0);
  assert.equal(await page.evaluate(() => window.__pwned), undefined);

  // ---------- 4. memory by voice/chat ----------
  await say('remember that my cat is called Luna');
  await waitMsg('assistant', 'Luna');

  // ---------- 5. files ----------
  await tab('Files'); await page.fill('#fq', 'chemistry'); await page.click('#fgo');
  await page.waitForSelector('#fout .card .t'); assert.equal(await txt('#fout .card .t'), 'chemistry notes.pdf');
  assert.match(await txt('#fout'), /Living Room PC/);
  await page.click('#fout .card button'); await page.waitForFunction(() => document.getElementById('toast').textContent.includes('Opened'));
  assert.match((await rpcJson('opened')).a1[0], /chemistry notes\.pdf$/);
  await shot('04-files');
  // --- download a 250 KB multi-chunk file: arrives byte-identical (checksum-verified in the browser)
  await page.fill('#fq', 'quarterly'); await page.click('#fgo'); await page.waitForSelector('#fout .card .t');
  assert.equal(await txt('#fout .card .t'), 'quarterly dataset.bin');
  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('#fout .card button:has-text("Download")')]);
  assert.equal(dl.suggestedFilename(), 'quarterly dataset.bin');
  assert.equal(sha(readFileSync(await dl.path())), process.env.BIG_SHA);
  // --- upload: refused program, declined confirmation, then a real photo
  const PHOTO = Buffer.from(Array.from({ length: 200000 }, (_, i) => (i * 13 + 5) & 255));
  await page.setInputFiles('#upfile', { name: 'setup.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZ') });
  await page.click('#upsend'); await page.waitForFunction(() => document.getElementById('upstatus').textContent.includes("can't be sent"));
  assert.equal(await page.locator('#upconfirm').count(), 0);                       // refused before the owner was even asked
  await page.setInputFiles('#upfile', { name: 'declined.png', mimeType: 'image/png', buffer: PHOTO });
  await page.click('#upsend'); await page.waitForSelector('#upcancel'); await page.click('#upcancel');
  await page.waitForFunction(() => document.getElementById('upstatus').textContent.includes('Cancelled'));
  assert.deepEqual(await rpcJson('inbox'), {});
  await page.setInputFiles('#upfile', { name: 'phone photo.png', mimeType: 'image/png', buffer: PHOTO });
  await page.click('#upsend'); await page.waitForSelector('#upconfirm');
  assert.match(await txt('#upconfirmbox'), /phone photo\.png[\s\S]*KALI Inbox/);
  await shot('04b-upload-confirm');
  await page.click('#upconfirm'); await page.waitForFunction(() => document.getElementById('upstatus').textContent.includes('checksum verified'), null, { timeout: 20000 });
  assert.deepEqual(await rpcJson('inbox'), { 'phone photo.png': sha(PHOTO) });

  // ---------- 6. customise name, colour and voice at any time ----------
  await tab('Setup'); await page.fill('#nameinput', 'Aria'); await page.click('#namesave');
  await page.waitForFunction(() => document.getElementById('brand').textContent === 'Aria');
  await page.click('#sw-violet'); await page.waitForFunction(() => getComputedStyle(document.documentElement).getPropertyValue('--accent-chosen').trim() === '#9B6BFF');
  assert.equal(await cssVar('--accent'), '#9B6BFF');
  await shot('05-setup-violet');
  await page.click('#vp-masculine_deep'); await page.waitForSelector('#vp-masculine_deep[aria-pressed=true]'); await page.click('#voicetest');
  let last = (await spoken()).at(-1);
  assert.match(last.voice, /David/); assert.equal(last.pitch, 0.78); assert.match(last.text, /I'm Aria/);
  assert.match(await txt('#voicenote'), /Microsoft David/);
  await page.click('#vp-feminine_warm'); await page.waitForSelector('#vp-feminine_warm[aria-pressed=true]'); await page.click('#voicetest');
  last = (await spoken()).at(-1);
  assert.match(last.voice, /Zira/); assert.equal(last.pitch, 1.12); assert.ok(last.rate < 1);
  await page.click('#sw-gold'); await page.waitForFunction(() => getComputedStyle(document.documentElement).getPropertyValue('--accent-chosen').trim() === '#D4AF37');
  await page.click('#sw-emerald'); await page.waitForFunction(() => getComputedStyle(document.documentElement).getPropertyValue('--accent-chosen').trim() === '#2ECC8F');
  await page.waitForSelector('#memlist .item'); assert.match(await txt('#memlist'), /Luna/);
  await page.click('#t-wake_enabled'); await page.waitForFunction(() => document.getElementById('toast').textContent.includes('Saved'));
  await page.evaluate(() => document.getElementById('view').scrollTo(0, 400)); await shot('06-setup-voice');

  // ---------- 7. reload: everything persisted server-side; history restored; key survived in IndexedDB ----------
  await page.reload(); await page.waitForSelector('#brand');
  assert.equal(await raw('#brand'), 'Aria');
  assert.equal(await cssVar('--accent-chosen'), '#2ECC8F');
  await page.waitForFunction(() => document.querySelector('#msgs')?.textContent.includes('Earlier conversation restored.'));
  assert.match(await txt('#msgs'), /open Blinding Lights in Spotify/);

  // ---------- 8. hands-free: "Hey Aria" / "Bye Aria" ----------
  assert.match(await txt('#micstate'), /Tap the mic to start listening/);
  await page.click('#mic');
  assert.match(await txt('#micstate'), /waiting for “Hey Aria”/);
  const before = await userMsgs();
  await page.evaluate(() => { window.__emit('open notepad', true); window.__emit('delete everything', true); window.__emit('hey kali', true); });   // asleep: ignored (and old name no longer wakes it)
  await page.waitForTimeout(400); assert.equal(await userMsgs(), before);
  await page.evaluate(() => window.__emit('hey aria', false));
  await page.waitForFunction(() => document.getElementById('micstate').textContent.includes('Awake'));
  await shot('07-awake');
  await page.evaluate(() => window.__emit('open blinding lights in spotify', true));
  await waitMsg('ok', 'blinding lights');
  assert.equal((await rpcJson('uris')).a1.at(-1), 'spotify:search:blinding%20lights');
  await page.evaluate(() => window.__emit('bye aria', false));
  await page.waitForFunction(() => document.getElementById('micstate').textContent.includes('waiting for'));
  const b2 = await userMsgs();
  await page.evaluate(() => window.__emit('open notepad', true)); await page.waitForTimeout(400); assert.equal(await userMsgs(), b2);
  await page.evaluate(() => window.__emit('hey aria open lofi beats on youtube', false));
  await page.evaluate(() => window.__emit('hey aria open lofi beats on youtube', true));      // wake phrase + command in one breath
  await waitMsg('ok', 'lofi beats');
  assert.deepEqual((await rpcJson('urls')).a1.at(-1), 'https://www.youtube.com/results?search_query=lofi%20beats');
  await page.evaluate(() => window.__emit('bye aria', false));
  await page.click('#mic');                                                                    // mic off
  assert.match(await txt('#micstate'), /Hands-free is ready/);

  // ---------- 8b. master power switch ----------
  assert.equal(await page.getAttribute('#power', 'aria-pressed'), 'true');
  const uris0 = (await rpcJson('uris')).a1.length;
  await page.click('#power');
  await page.waitForFunction(() => document.getElementById('power').textContent === 'OFF');
  assert.match(await txt('#status'), /off/);
  assert.equal(await page.locator('#mic').isDisabled(), true); assert.equal(await page.locator('#msginput').isDisabled(), true);
  assert.match(await txt('#micstate'), /KALI is off/);
  assert.equal((await page.evaluate(() => window.__recs.filter((r) => r.running).length)), 0);     // microphone released
  await shot('08b-off');
  assert.equal((await rpcJson('uris')).a1.length, uris0);
  await page.reload(); await page.waitForSelector('#power');                                         // survives a reload: it is server state
  assert.equal(await page.getAttribute('#power', 'aria-pressed'), 'false');
  await page.click('#power'); await page.waitForFunction(() => document.getElementById('power').textContent === 'ON');
  await tab('Chat'); await say('open after power on in spotify'); await waitMsg('ok', 'after power on');

  // ---------- 9. multiple PCs ----------
  await tab('Setup'); await page.click('#addpc'); await pair(CODE2, null);
  await page.waitForSelector('#pcsel');
  assert.equal(await page.locator('#pcsel option').count(), 2);
  await tab('Chat');
  await page.selectOption('#pcsel', await optionFor('Office PC'));
  await say('open radiohead in spotify'); await waitMsg('ok', 'radiohead');
  let u = await rpcJson('uris'); assert.deepEqual(u.a2, ['spotify:search:radiohead']); assert.ok(!u.a1.includes('spotify:search:radiohead'));
  await page.selectOption('#pcsel', await optionFor('Living Room PC'));
  await say('open daft punk in spotify'); await waitMsg('ok', 'daft punk');
  u = await rpcJson('uris'); assert.equal(u.a1.at(-1), 'spotify:search:daft%20punk'); assert.equal(u.a2.length, 1);
  await shot('08-two-pcs');

  // ---------- 10. disconnect / reconnect ----------
  await page.click('#conbtn'); await page.waitForFunction(() => !document.getElementById('status').textContent.includes('connected') || document.getElementById('status').textContent.includes('online'));
  assert.match(await txt('#status'), /online/);
  await say('open jazz in spotify'); await waitMsg('ok', 'jazz'); assert.match(await txt('#status'), /connected/);

  // ---------- 11. an offline PC is never silently queued ----------
  await rpc('stop_agent2');
  await page.selectOption('#pcsel', await optionFor('Office PC'));
  await say('open should-not-happen in spotify'); await waitMsg('error', 'offline');
  assert.ok(!(await rpcJson('uris')).a2.some((x) => x.includes('should-not-happen')));
  await page.selectOption('#pcsel', await optionFor('Living Room PC'));

  // ---------- 12. a changed PC identity blocks commands ----------
  await page.goto(`${BASE}/app/icon.svg`);                      // same origin, but the app is NOT running: nothing can rewrite storage under us
  await page.evaluate(() => { const p = JSON.parse(localStorage.getItem('kali.pinned')); for (const k of Object.keys(p)) p[k].fingerprint = 'AAAA-AAAA-AAAA-AAAA-AAAA'; localStorage.setItem('kali.pinned', JSON.stringify(p)); });
  await page.goto(`${BASE}/app/`); await page.waitForSelector('#pcsel');
  await page.selectOption('#pcsel', await optionFor('Living Room PC'));
  assert.equal(await page.locator('#conbtn').isDisabled(), true);
  const n1 = (await rpcJson('uris')).a1.length;
  await say('open tampered in spotify'); await waitMsg('error', "identity doesn't match");
  assert.equal((await rpcJson('uris')).a1.length, n1);
  await tab('Setup'); assert.match(await txt('#view'), /IDENTITY CHANGED/);
  await page.evaluate(() => { const p = JSON.parse(localStorage.getItem('kali.pinned')); localStorage.setItem('kali.pinned', JSON.stringify(p)); });

  // ---------- 13. platform plumbing: CSP, manifest, icons, service worker, no sideways scroll ----------
  const r = await page.request.get(`${BASE}/app/`); const csp = r.headers()['content-security-policy'];
  assert.match(csp, /script-src 'self'/); assert.doesNotMatch(csp, /unsafe-/);
  for (const f of ['manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'icon-maskable-512.png', 'sw.js']) assert.equal((await page.request.get(`${BASE}/app/${f}`)).status(), 200, f);
  assert.equal((await page.request.get(`${BASE}/app/../../etc/passwd`)).status() === 200, false);
  await page.waitForFunction(() => navigator.serviceWorker.getRegistration('/app/').then((x) => !!x));
  for (const t of ['Chat', 'Files', 'Activity', 'Setup']) { await tab(t); await page.waitForTimeout(150); assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `overflow on ${t}`); }
  await tab('Activity'); await page.waitForSelector('#view .item'); assert.match(await txt('#view'), /command/i);

  assert.deepEqual(problems, [], 'browser reported errors:\n' + problems.join('\n'));
  console.log('E2E-OK');
  await browser.close(); process.exit(0);
} catch (e) {
  console.error('E2E-FAIL', e.stack || e);
  try { await shot('FAIL'); console.error('DOM:', (await page.evaluate(() => document.body.innerText)).slice(0, 1500)); console.error('PROBLEMS:', problems); console.error('UPLOAD:', await page.evaluate(() => JSON.stringify({ status: document.getElementById('upstatus')?.textContent, roots: [...(document.querySelectorAll('#uproot option'))].map((o) => o.textContent) }))); } catch { /* ignore */ }
  await browser.close(); process.exit(1);
}

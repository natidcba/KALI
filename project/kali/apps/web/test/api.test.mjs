import test from 'node:test';
import assert from 'node:assert/strict';
import { KaliApi } from '../public/js/api.js';
import { b64u, canonicalJson, Signer, signEnvelope } from '../public/js/crypto.js';

const AG = 'ag_0123456789abcdef', PH = 'ph_0123456789abcdef';
const seedA = new Uint8Array(32).fill(7), seedP = new Uint8Array(32).fill(9), seedX = new Uint8Array(32).fill(5);

async function setup(handler) {
  const phone = await Signer.fromSeed(seedP), agent = await Signer.fromSeed(seedA), impostor = await Signer.fromSeed(seedX);
  const calls = [];
  const fetchFn = async (url, init) => { calls.push({ url, init }); return handler({ url, init, calls }); };
  const api = new KaliApi({ baseUrl: 'http://kali.test/', deviceId: PH, signer: phone, fetchFn, nowFn: () => 1_700_000_000 });
  return { api, phone, agent, impostor, calls };
}
const json = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
const resultEnv = (signer, cid, extra = {}) => signEnvelope(signer, { v: 1, type: 'command.result', command_id: cid, agent_id: AG, status: 'ok', data: { opened: 'Spotify' }, error: null, ts: 1_700_000_000, ...extra });

test('every request carries the four signature headers and the body hash covers the exact bytes sent', async () => {
  const { api, calls } = await setup(() => json(200, {}));
  await api.request('PUT', '/api/v1/settings', { assistant_name: 'Aria' });
  await api.request('GET', '/api/v1/devices');
  for (const c of calls) for (const h of ['X-Kali-Device', 'X-Kali-Timestamp', 'X-Kali-Nonce', 'X-Kali-Signature']) assert.ok(c.init.headers[h], h);
  assert.equal(calls[0].init.body, '{"assistant_name":"Aria"}');
  assert.equal(calls[1].init.body, undefined);
  assert.notEqual(calls[0].init.headers['X-Kali-Nonce'], calls[1].init.headers['X-Kali-Nonce']);   // fresh nonce each time
  assert.equal(calls[0].url, 'http://kali.test/api/v1/settings');
});

test('clock sync: a phone with a wrong clock still signs with server time', async () => {
  const { api, calls } = await setup(({ url }) => url.endsWith('/health') ? json(200, { server_time: 1_700_000_500 }) : json(200, {}));
  await api.syncClock();
  await api.request('GET', '/api/v1/devices');
  assert.equal(calls.at(-1).init.headers['X-Kali-Timestamp'], '1700000500');
});

test('a result signed by the pinned PC key is accepted', async () => {
  let cid;
  const { api, agent } = await setup(async ({ init }) => {
    if (init.method === 'POST') { cid = JSON.parse(init.body).envelope.payload.command_id; return json(200, { command_id: cid, status: 'completed', result: await resultEnv(agent0, cid) }); }
  });
  const agent0 = await Signer.fromSeed(seedA);
  const r = await api.runTool(AG, agent.publicB64, 'media.open_in_app', { provider: 'spotify', query: 'x' });
  assert.deepEqual([r.ok, r.status, r.data.opened], [true, 'ok', 'Spotify']);
});

test('a result signed by ANY OTHER key (e.g. a malicious relay) is discarded', async () => {
  const { api, agent, impostor } = await setup(async ({ init }) => {
    const cid = JSON.parse(init.body).envelope.payload.command_id;
    return json(200, { command_id: cid, status: 'completed', result: await resultEnv(impostor, cid) });
  });
  const r = await api.runTool(AG, agent.publicB64, 'device.get_status', {});
  assert.deepEqual([r.ok, r.code], [false, 'unverified_result']);
  assert.equal(r.data, undefined);   // the unverified payload never reaches the UI
});

test('a validly signed result for a DIFFERENT command is discarded (no replaying an old answer)', async () => {
  const { api, agent } = await setup(async () => json(200, { status: 'completed', result: await resultEnv(await Signer.fromSeed(seedA), 'c'.repeat(32)) }));
  const r = await api.runTool(AG, agent.publicB64, 'device.get_status', {});
  assert.equal(r.code, 'unverified_result');
});

test('a tampered result body is discarded', async () => {
  const { api, agent } = await setup(async ({ init }) => {
    const cid = JSON.parse(init.body).envelope.payload.command_id;
    const env = await resultEnv(await Signer.fromSeed(seedA), cid);
    env.payload.data.opened = 'Something else';
    return json(200, { status: 'completed', result: env });
  });
  assert.equal((await api.runTool(AG, agent.publicB64, 'device.get_status', {})).code, 'unverified_result');
});

test('pending commands are polled until the verified result arrives', async () => {
  let polls = 0, cid;
  const a0 = await Signer.fromSeed(seedA);
  const { api, agent } = await setup(async ({ init, url }) => {
    if (init.method === 'POST') { cid = JSON.parse(init.body).envelope.payload.command_id; return json(202, { command_id: cid, status: 'pending' }); }
    polls++;
    return polls < 3 ? json(200, { command_id: cid, status: 'sent' }) : json(200, { command_id: cid, status: 'completed', result: await resultEnv(a0, cid) });
  });
  const r = await api.runTool(AG, agent.publicB64, 'files.search', {}, { pollMs: 5 });
  assert.deepEqual([r.ok, polls], [true, 3]);
});

test('server errors and network failures become clear, non-throwing results', async () => {
  const a = await setup(() => json(409, { error: { code: 'agent_offline', message: 'That PC is offline.' } }));
  const r = await a.api.runTool(AG, a.agent.publicB64, 'device.get_status', {});
  assert.deepEqual([r.ok, r.code, r.message], [false, 'agent_offline', 'That PC is offline.']);
  const b = await setup(() => { throw new TypeError('offline'); });
  const n = await b.api.request('GET', '/api/v1/devices');
  assert.deepEqual([n.ok, n.code], [false, 'network_error']);
});

test('pairing proof of possession is sent for the right message', async () => {
  const { api, phone, calls } = await setup(() => json(200, {}));
  await api.redeem('abcd-2345', 'Galaxy', ['device.status']);
  const body = JSON.parse(calls[0].init.body);
  assert.equal(body.public_key, phone.publicB64);
  assert.equal(calls[0].init.headers['X-Kali-Signature'], undefined);    // pairing/complete is unsigned by design: the proof is in the body
  const { verify } = await import('../public/js/crypto.js');
  assert.ok(await verify(phone.publicB64, new TextEncoder().encode(['KALI-PAIR1', 'ABCD2345', 'Galaxy', phone.publicB64].join('\n')), body.pop_sig));
});

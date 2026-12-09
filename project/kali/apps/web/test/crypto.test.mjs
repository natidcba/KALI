import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { b64u, b64uDecode, canonicalJson, fingerprint, openEnvelope, pairingProofMessage, requestSigningString, signEnvelope, Signer, verify, buildCommand } from '../public/js/crypto.js';

const V = JSON.parse(readFileSync(new URL('../../../packages/protocol/examples/signing_vector.json', import.meta.url)));
const enc = new TextEncoder();

test('canonical JSON matches Python byte-for-byte on every shared vector', () => {
  assert.ok(V.canonical_json_cases.length >= 6);
  for (const c of V.canonical_json_cases) assert.equal(canonicalJson(c.obj), c.expected);
});

test('canonical JSON refuses things Python would print differently', () => {
  for (const bad of [1.5, NaN, Infinity, 2 ** 60, undefined, () => 1, { 'é': 1 }]) assert.throws(() => canonicalJson({ x: bad }) && canonicalJson(bad), /signed|ASCII|unsupported/);
  assert.throws(() => canonicalJson({ 'é': 1 }), /ASCII/);
});

test('seeded keys reproduce the Python public keys and fingerprint', async () => {
  const phone = await Signer.fromSeed(b64uDecode(V.phone_seed_b64u));
  assert.equal(phone.publicB64, V.phone_public_key);
  assert.equal(await fingerprint(V.phone_public_key), V.phone_fingerprint);
  const agent = await Signer.fromSeed(b64uDecode(V.agent_seed_b64u));
  assert.equal(agent.publicB64, V.agent_public_key);
});

test('HTTP request signing reproduces the Python signature exactly', async () => {
  const phone = await Signer.fromSeed(b64uDecode(V.phone_seed_b64u));
  const h = V.http_request;
  const s = await requestSigningString(h.method, h.target, h.device_id, h.timestamp, h.nonce, h.body);
  assert.equal(s, h.signing_string);
  assert.equal(await phone.signText(s), h.signature);
});

test('pairing proof-of-possession reproduces the Python signature', async () => {
  const phone = await Signer.fromSeed(b64uDecode(V.phone_seed_b64u));
  const p = V.pairing_proof;
  const msg = pairingProofMessage(p.code_normalized, p.name, V.phone_public_key);
  assert.equal(msg, p.message);
  assert.equal(await phone.signText(msg), p.signature);
});

test('command envelope signing reproduces the Python signature and Python-signed envelopes verify', async () => {
  const phone = await Signer.fromSeed(b64uDecode(V.phone_seed_b64u));
  const e = V.command_envelope;
  assert.equal(canonicalJson(e.payload), e.canonical_payload_json);
  const mine = await signEnvelope(phone, e.payload);
  assert.deepEqual(mine, e.envelope);
  assert.deepEqual(await openEnvelope(V.phone_public_key, e.envelope, 'command.request'), e.payload);
});

test('tampered, mistyped or wrongly-keyed envelopes are rejected', async () => {
  const e = V.command_envelope.envelope;
  const bad = structuredClone(e); bad.payload.args.query = 'something else';
  await assert.rejects(openEnvelope(V.phone_public_key, bad, 'command.request'), /bad signature/);
  await assert.rejects(openEnvelope(V.agent_public_key, e, 'command.request'), /bad signature/);   // wrong key
  await assert.rejects(openEnvelope(V.phone_public_key, e, 'command.result'), /unexpected message type/);
  await assert.rejects(openEnvelope(V.phone_public_key, { payload: {}, sig: 5 }), /malformed/);
  await assert.rejects(openEnvelope(V.phone_public_key, null), /malformed/);
});

test('generated (non-seeded) keys are non-extractable and sign verifiably', async () => {
  const s = await Signer.generate();
  assert.equal(s.privateKey.extractable, false);
  await assert.rejects(crypto.subtle.exportKey('pkcs8', s.privateKey));    // the private key can never leave the key store
  const sig = await s.signText('hello');
  assert.ok(await verify(s.publicB64, enc.encode('hello'), sig));
  assert.ok(!(await verify(s.publicB64, enc.encode('hellp'), sig)));
});

test('base64url is strict', () => {
  assert.equal(b64u(b64uDecode('AAECAwQ')), 'AAECAwQ');
  for (const bad of ['a+b', 'a/b', 'a=b', 'a b', 'é', 5, 'x'.repeat(5000)]) assert.throws(() => b64uDecode(bad));
});

test('built commands carry the fields the server schema requires', async () => {
  const s = await Signer.fromSeed(b64uDecode(V.phone_seed_b64u));
  const env = await buildCommand(s, 'ph_0123456789abcdef', 'ag_0123456789abcdef', 'media.open_in_app', { provider: 'spotify', query: 'Blinding Lights' }, 1700000000.9);
  const p = env.payload;
  assert.match(p.command_id, /^[a-f0-9]{32}$/); assert.match(p.nonce, /^[A-Za-z0-9_-]{16,64}$/);
  assert.equal(p.ts, 1700000000); assert.equal(p.v, 1); assert.equal(p.type, 'command.request');
  assert.deepEqual(Object.keys(p).sort(), ['agent_id', 'args', 'command_id', 'nonce', 'phone_id', 'tool', 'ts', 'type', 'v']);
});

test('a PC result that originally contained floats verifies in the browser (floats never reach the signature)', async () => {
  const env = V.result_envelope;
  const p = await openEnvelope(V.agent_public_key, env, 'command.result');
  assert.deepEqual(p.data, { cpu_percent: '12.5', whole: 3, last_scan_at: '1700000000.123', tiny: '0', nested: [{ p: '99.999' }], name: 'caf\u00e9' });
  const outsideStrings = JSON.stringify(env).replace(/"(?:[^"\\]|\\.)*"/g, '""');             // drop string contents, keep only structure + numbers
  assert.doesNotMatch(outsideStrings, /\d\.\d|\de[+-]?\d/i, 'a float literal is in the signed payload');
});

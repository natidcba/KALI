// KALI protocol crypto for the phone client. Must match packages/protocol/kali_protocol/crypto.py byte-for-byte
// (verified against packages/protocol/examples/signing_vector.json by apps/web/test/*.test.mjs).
const enc = new TextEncoder();

export function b64u(bytes) {
  const a = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let s = '';
  for (const b of a) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function b64uDecode(str) {
  if (typeof str !== 'string' || str.length > 4096 || !/^[A-Za-z0-9_-]*$/.test(str)) throw new Error('invalid base64url');
  const pad = '='.repeat((4 - (str.length % 4)) % 4);
  return Uint8Array.from(atob(str.replace(/-/g, '+').replace(/_/g, '/') + pad), (c) => c.charCodeAt(0));
}

function jsonString(s) {
  // Python json.dumps(ensure_ascii=True): escape " \ and everything outside 0x20..0x7e.
  let out = '"';
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c === 0x22) out += '\\"';
    else if (c === 0x5c) out += '\\\\';
    else if (c === 0x0a) out += '\\n';
    else if (c === 0x0d) out += '\\r';
    else if (c === 0x09) out += '\\t';
    else if (c === 0x08) out += '\\b';
    else if (c === 0x0c) out += '\\f';
    else if (c < 0x20 || c > 0x7e) out += '\\u' + c.toString(16).padStart(4, '0');
    else out += s[i];
  }
  return out + '"';
}

/** Deterministic JSON used for signing. Floats are refused: Python and JS print them differently. */
export function canonicalJson(v) {
  if (v === null) return 'null';
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (typeof v === 'number') {
    if (!Number.isSafeInteger(v)) throw new Error('only safe integers may appear in signed payloads');
    return String(v);
  }
  if (typeof v === 'string') return jsonString(v);
  if (Array.isArray(v)) return '[' + v.map(canonicalJson).join(',') + ']';
  if (typeof v === 'object') {
    const keys = Object.keys(v);
    for (const k of keys) if (!/^[\x20-\x7e]*$/.test(k)) throw new Error('signed payload keys must be ASCII');
    keys.sort();
    return '{' + keys.map((k) => jsonString(k) + ':' + canonicalJson(v[k])).join(',') + '}';
  }
  throw new Error('unsupported value in signed payload');
}

export async function sha256Hex(bytes) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return [...d].map((b) => b.toString(16).padStart(2, '0')).join('');
}

export function randomNonce() {
  return b64u(crypto.getRandomValues(new Uint8Array(16)));  // 22 chars
}

export function randomHex(n = 16) {
  return [...crypto.getRandomValues(new Uint8Array(n))].map((b) => b.toString(16).padStart(2, '0')).join('');
}

/** A signer wraps a (possibly non-extractable) Ed25519 private CryptoKey. */
export class Signer {
  constructor(privateKey, publicB64) { this.privateKey = privateKey; this.publicB64 = publicB64; }

  static async generate() {
    const kp = await crypto.subtle.generateKey({ name: 'Ed25519' }, false, ['sign', 'verify']);  // private key NOT extractable
    const raw = new Uint8Array(await crypto.subtle.exportKey('raw', kp.publicKey));
    return new Signer(kp.privateKey, b64u(raw));
  }

  /** Deterministic key from a 32-byte seed. Test vectors only. */
  static async fromSeed(seed) {
    const pkcs8 = new Uint8Array([0x30, 0x2e, 0x02, 0x01, 0x00, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x04, 0x22, 0x04, 0x20, ...seed]);
    const priv = await crypto.subtle.importKey('pkcs8', pkcs8, { name: 'Ed25519' }, true, ['sign']);
    const jwk = await crypto.subtle.exportKey('jwk', priv);
    return new Signer(priv, jwk.x);  // JWK 'x' is the base64url public key
  }

  async sign(bytes) {
    return b64u(new Uint8Array(await crypto.subtle.sign({ name: 'Ed25519' }, this.privateKey, bytes)));
  }
  async signText(text) { return this.sign(enc.encode(text)); }
}

export async function verify(publicB64, bytes, sigB64) {
  try {
    const key = await crypto.subtle.importKey('raw', b64uDecode(publicB64), { name: 'Ed25519' }, false, ['verify']);
    return await crypto.subtle.verify({ name: 'Ed25519' }, key, b64uDecode(sigB64), bytes);
  } catch { return false; }
}

export async function fingerprint(publicB64) {
  const hex = (await sha256Hex(b64uDecode(publicB64))).slice(0, 20).toUpperCase();
  return hex.match(/.{4}/g).join('-');
}

export async function requestSigningString(method, target, deviceId, ts, nonce, bodyText) {
  const bodyHash = await sha256Hex(enc.encode(bodyText));
  return ['KALI1', method.toUpperCase(), target, deviceId, String(ts), nonce, bodyHash].join('\n');
}

export async function signedHeaders(signer, method, target, deviceId, ts, nonce, bodyText) {
  const s = await requestSigningString(method, target, deviceId, ts, nonce, bodyText);
  return {
    'X-Kali-Device': deviceId, 'X-Kali-Timestamp': String(ts), 'X-Kali-Nonce': nonce, 'X-Kali-Signature': await signer.signText(s),
  };
}

export function pairingProofMessage(codeNorm, name, publicB64) {
  return ['KALI-PAIR1', codeNorm, name, publicB64].join('\n');
}

export function normalizeCode(code) { return String(code).replace(/[\s-]/g, '').toUpperCase(); }

export async function signEnvelope(signer, payload) {
  return { payload, sig: await signer.signText('KALI-ENV1\n' + canonicalJson(payload)) };
}

/** Returns the payload only if the signature is valid; throws otherwise. Never returns unverified data. */
export async function openEnvelope(publicB64, env, expectedType) {
  if (!env || typeof env !== 'object' || !env.payload || typeof env.sig !== 'string') throw new Error('malformed envelope');
  if (!(await verify(publicB64, enc.encode('KALI-ENV1\n' + canonicalJson(env.payload)), env.sig))) throw new Error('bad signature');
  if (expectedType && env.payload.type !== expectedType) throw new Error('unexpected message type');
  return env.payload;
}

export async function buildCommand(signer, phoneId, agentId, tool, args, nowSec) {
  return signEnvelope(signer, {
    v: 1, type: 'command.request', command_id: randomHex(16), agent_id: agentId, phone_id: phoneId, tool, args, ts: Math.floor(nowSec), nonce: randomNonce(),
  });
}

export async function buildConfirm(signer, phoneId, agentId, commandId, confirmationId, nowSec) {
  return signEnvelope(signer, {
    v: 1, type: 'command.confirm', command_id: commandId, confirmation_id: confirmationId, agent_id: agentId, phone_id: phoneId,
    ts: Math.floor(nowSec), nonce: randomNonce(),
  });
}

// ---- non-exportable key persistence (browser only) ----
export class KeyStore {
  constructor(name = 'kali-keys') { this.name = name; }
  _db() {
    return new Promise((res, rej) => {
      const r = indexedDB.open(this.name, 1);
      r.onupgradeneeded = () => r.result.createObjectStore('keys');
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
  }
  async _tx(mode, fn) {
    const db = await this._db();
    return new Promise((res, rej) => {
      const tx = db.transaction('keys', mode);
      const req = fn(tx.objectStore('keys'));
      tx.oncomplete = () => { db.close(); res(req.result); };
      tx.onerror = () => rej(tx.error);
    });
  }
  async load() {
    const rec = await this._tx('readonly', (s) => s.get('phone'));
    return rec ? new Signer(rec.privateKey, rec.publicB64) : null;
  }
  async create() {
    const signer = await Signer.generate();
    await this._tx('readwrite', (s) => s.put({ privateKey: signer.privateKey, publicB64: signer.publicB64 }, 'phone'));
    return signer;
  }
  async clear() { await this._tx('readwrite', (s) => s.clear()); }
}

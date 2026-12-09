// Signed HTTP client for the KALI control plane (no bearer tokens: every request is signed by the phone's device key).
import { buildCommand, buildConfirm, fingerprint, normalizeCode, openEnvelope, pairingProofMessage, randomNonce, signedHeaders } from './crypto.js';

export class KaliApi {
  constructor({ baseUrl = '', deviceId = null, signer = null, fetchFn = (...a) => fetch(...a), nowFn = () => Date.now() / 1000 } = {}) {
    Object.assign(this, { baseUrl: baseUrl.replace(/\/$/, ''), deviceId, signer, fetchFn, nowFn, skew: 0 });
  }
  now() { return Math.floor(this.nowFn() + this.skew); }

  /** Align with the server's clock so a phone with a wrong clock still works (replays remain impossible: nonces). */
  async syncClock() {
    const r = await this._send('GET', '/api/v1/health', undefined, false);
    if (r.ok && Number.isInteger(r.body.server_time)) this.skew = r.body.server_time - this.nowFn();
    return r;
  }

  async _send(method, path, body, signed = true) {
    const bodyText = body === undefined ? '' : JSON.stringify(body);
    const headers = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (signed) Object.assign(headers, await signedHeaders(this.signer, method, path, this.deviceId, this.now(), randomNonce(), bodyText));
    let res;
    try {
      res = await this.fetchFn(this.baseUrl + path, { method, headers, body: method === 'GET' || body === undefined ? undefined : bodyText, cache: 'no-store' });
    } catch (e) {
      return { ok: false, status: 0, body: {}, code: 'network_error', message: 'Cannot reach the KALI server.' };
    }
    let json = {};
    try { json = await res.json(); } catch { /* non-JSON error page */ }
    return { ok: res.ok, status: res.status, body: json, code: json?.error?.code, message: json?.error?.message };
  }
  request(method, path, body) { return this._send(method, path, body, true); }

  // ---- pairing ----
  async redeem(code, name, scopes) {
    const norm = normalizeCode(code);
    const pop = await this.signer.signText(pairingProofMessage(norm, name, this.signer.publicB64));
    return this._send('POST', '/api/v1/pairing/complete', {
      code, name, platform: 'android', public_key: this.signer.publicB64, requested_scopes: scopes, pop_sig: pop,
    }, false);
  }
  getPairing(id) { return this.request('GET', `/api/v1/pairing/${id}`); }
  confirmPairing(id) { return this.request('POST', `/api/v1/pairing/${id}/confirm`, {}); }

  // ---- devices / sessions ----
  devices() { return this.request('GET', '/api/v1/devices'); }
  connect(agentId) { return this.request('POST', `/api/v1/devices/${agentId}/connect`, {}); }
  disconnect(agentId) { return this.request('POST', `/api/v1/devices/${agentId}/disconnect`, {}); }
  forget(agentId) { return this.request('DELETE', `/api/v1/devices/${agentId}`); }

  // ---- commands (phone-signed; results are verified against the agent key pinned at pairing) ----
  async runTool(agentId, agentPub, tool, args, { wait = 10, pollMs = 400, maxMs = 60000 } = {}) {
    const env = await buildCommand(this.signer, this.deviceId, agentId, tool, args, this.now());
    const cid = env.payload.command_id;
    let r = await this.request('POST', `/api/v1/devices/${agentId}/commands?wait=${wait}`, { envelope: env });
    const t0 = Date.now();
    if (r.status === 202) {                                        // still running on the PC: poll until a result (or a terminal state) appears
      while (Date.now() - t0 < maxMs) {
        await new Promise((ok) => setTimeout(ok, pollMs));
        r = await this.request('GET', `/api/v1/commands/${cid}`);
        if (!r.ok || r.body.result) break;                         // error, or the signed result has arrived
        if (!['sent', 'pending'].includes(r.body.status)) break;   // failed/rejected without a result (e.g. PC went offline)
      }
    }
    return this._verified(r, cid, agentPub);
  }
  async confirmTool(agentId, agentPub, commandId, confirmationId, { wait = 30 } = {}) {
    const env = await buildConfirm(this.signer, this.deviceId, agentId, commandId, confirmationId, this.now());
    const r = await this.request('POST', `/api/v1/commands/${commandId}/confirm?wait=${wait}`, { envelope: env });
    return this._verified(r, commandId, agentPub);
  }
  async _verified(r, cid, agentPub) {
    if (!r.ok || !r.body.result) {
      const why = r.body?.error_code;
      return { ok: false, code: r.code || why || 'no_result', commandId: cid,
        message: r.message || (why === 'agent_offline' ? 'The PC went offline before answering.' : why ? `The command did not complete (${why}).` : 'No result received (it may still be running).') };
    }
    try {
      const p = await openEnvelope(agentPub, r.body.result, 'command.result');
      if (p.command_id !== cid) throw new Error('result belongs to a different command');
      return { ok: true, commandId: cid, status: p.status, data: p.data, error: p.error };
    } catch (e) {
      return { ok: false, code: 'unverified_result', message: 'The PC\'s answer failed signature verification and was discarded.', commandId: cid };
    }
  }

  // ---- assistant, settings, memory ----
  chat(agentId, text, conversationId, incognito) { return this.request('POST', '/api/v1/assistant/chat', { agent_id: agentId, text, conversation_id: conversationId || null, incognito: !!incognito }); }
  settings() { return this.request('GET', '/api/v1/settings'); }
  saveSettings(patch) { return this.request('PUT', '/api/v1/settings', patch); }
  memory() { return this.request('GET', '/api/v1/memory'); }
  addMemory(text) { return this.request('POST', '/api/v1/memory', { text }); }
  forgetMemory(id) { return this.request('DELETE', id ? `/api/v1/memory/${id}` : '/api/v1/memory'); }
  conversations() { return this.request('GET', '/api/v1/conversations'); }
  messages(id) { return this.request('GET', `/api/v1/conversations/${id}/messages`); }
  deleteConversations() { return this.request('DELETE', '/api/v1/conversations'); }
  activity() { return this.request('GET', '/api/v1/activity?limit=50'); }
}

export { fingerprint };

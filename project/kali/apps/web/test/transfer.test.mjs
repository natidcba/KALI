import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { downloadFile, fromBase64, toBase64, uploadFile } from '../public/js/transfer.js';

const CH = 98304;
const sha = (b) => createHash('sha256').update(b).digest('hex');
const ok = (data) => ({ ok: true, status: 'ok', data, commandId: 'c1' });

// A tiny in-memory stand-in for the PC's transfer tools (the real ones are tested in Python and in the browser e2e).
function fakePc(files = {}, opts = {}) {
  const uploads = new Map(); const saved = {}; const calls = [];
  const api = {
    async runTool(_a, _p, tool, args) {
      calls.push(tool);
      if (tool === 'files.download_info') { const f = files[args.file_id]; return ok({ name: f.name, size: f.bytes.length, sha256: opts.badHash ? '0'.repeat(64) : sha(f.bytes), chunk_size: CH, chunks: Math.max(1, Math.ceil(f.bytes.length / CH)), version: '1:1', device: { name: 'PC' } }); }
      if (tool === 'files.download_chunk') { const f = files[args.file_id]; if (opts.failAt === args.index) return { ok: true, status: 'error', error: { code: 'file_changed', message: 'The file changed.' } }; return ok({ data: toBase64(f.bytes.subarray(args.index * CH, (args.index + 1) * CH)), last: false }); }
      if (tool === 'files.upload_begin') {
        if (opts.refuseBegin) return { ok: true, status: 'rejected', error: { code: 'type_not_allowed', message: 'Programs can\'t be sent.' } };
        return { ok: true, status: 'confirmation_required', commandId: 'cmd1', data: { confirmation_id: 'cf', summary: { name: args.name, size: args.size, destination: '/x/KALI Inbox' } }, args };
      }
      if (tool === 'files.upload_chunk') { if (opts.failUploadAt === args.index) return { ok: true, status: 'error', error: { message: 'disk full' } }; uploads.get('u1').parts.push(fromBase64(args.data)); return ok({}); }
      if (tool === 'files.upload_finish') { const u = uploads.get('u1'); const all = Buffer.concat(u.parts); saved[u.name] = all; return ok({ saved_as: u.name, size: all.length, sha256: sha(all) }); }
      if (tool === 'files.upload_cancel') { uploads.get('u1').cancelled = true; return ok({ cancelled: true }); }
      throw new Error('unexpected ' + tool);
    },
    async confirmTool() { const begin = calls.at(-1); uploads.set('u1', { name: 'phone.png', parts: [] }); return ok({ upload_id: 'u1', chunks: opts.chunks }); },
  };
  return { api, uploads, saved, calls };
}
const rnd = (n) => { const b = new Uint8Array(n); for (let i = 0; i < n; i++) b[i] = (i * 31 + 7) & 255; return b; };

test('base64 helpers roundtrip every byte value and large buffers', () => {
  const all = Uint8Array.from({ length: 256 }, (_, i) => i);
  assert.deepEqual(fromBase64(toBase64(all)), all);
  const big = rnd(300000); assert.deepEqual(fromBase64(toBase64(big)), big);
  assert.equal(toBase64(new Uint8Array(0)), '');
});

test('download assembles chunks and verifies the checksum', async () => {
  for (const size of [0, 1, CH - 1, CH, CH + 1, CH * 3 + 5]) {
    const bytes = rnd(size); const pc = fakePc({ 1: { name: 'f.bin', bytes } }); const prog = [];
    const r = await downloadFile(pc.api, 'ag', 'pub', 1, (a, b) => prog.push([a, b]));
    assert.deepEqual(r.bytes, bytes, `size ${size}`); assert.equal(r.sha256, sha(bytes));
    assert.deepEqual(prog.at(-1), [Math.max(1, Math.ceil(size / CH)), Math.max(1, Math.ceil(size / CH))]);
  }
});

test('a download that fails its checksum is discarded, not handed to the user', async () => {
  const pc = fakePc({ 1: { name: 'f.bin', bytes: rnd(1000) } }, { badHash: true });
  await assert.rejects(downloadFile(pc.api, 'ag', 'pub', 1), /failed its checksum/);
});

test('a refused or failed chunk surfaces the PC\'s message', async () => {
  const pc = fakePc({ 1: { name: 'f.bin', bytes: rnd(CH * 2) } }, { failAt: 1 });
  await assert.rejects(downloadFile(pc.api, 'ag', 'pub', 1), /The file changed/);
});

test('upload: hashes locally, asks for confirmation with the PC\'s summary, then sends chunks and finishes', async () => {
  const bytes = rnd(CH * 2 + 99); const pc = fakePc({}, { chunks: 3 }); let seen;
  const r = await uploadFile(pc.api, 'ag', 'pub', 7, { name: 'phone.png', size: bytes.length, arrayBuffer: async () => bytes.buffer }, { confirm: async (s) => { seen = s; return true; } });
  assert.deepEqual([seen.name, seen.size, seen.destination], ['phone.png', bytes.length, '/x/KALI Inbox']);
  assert.equal(r.sha256, sha(bytes)); assert.deepEqual(pc.saved['phone.png'], Buffer.from(bytes));
  assert.deepEqual(pc.calls.filter((c) => c === 'files.upload_chunk').length, 3);
});

test('declining the confirmation sends nothing', async () => {
  const bytes = rnd(10); const pc = fakePc({}, { chunks: 1 });
  const r = await uploadFile(pc.api, 'ag', 'pub', 7, { name: 'phone.png', size: 10, arrayBuffer: async () => bytes.buffer }, { confirm: async () => false });
  assert.equal(r.cancelled, true); assert.deepEqual(pc.calls, ['files.upload_begin']);
});

test('a PC-side refusal before confirmation (e.g. a program file) is shown as an error', async () => {
  const pc = fakePc({}, { refuseBegin: true });
  await assert.rejects(uploadFile(pc.api, 'ag', 'pub', 7, { name: 'x.exe', size: 3, arrayBuffer: async () => new Uint8Array(3).buffer }), /Programs can't be sent/);
});

test('a failure mid-upload cancels it so no half-file is left on the PC', async () => {
  const bytes = rnd(CH * 2); const pc = fakePc({}, { chunks: 2, failUploadAt: 1 });
  await assert.rejects(uploadFile(pc.api, 'ag', 'pub', 7, { name: 'phone.png', size: bytes.length, arrayBuffer: async () => bytes.buffer }), /disk full/);
  assert.equal(pc.calls.at(-1), 'files.upload_cancel'); assert.equal(pc.uploads.get('u1').cancelled, true);
});

test('files over 25 MB are refused locally without reading them', async () => {
  const f = { name: 'big.zip', size: 26 * 1024 * 1024, arrayBuffer: async () => { throw new Error('must not read'); } };
  await assert.rejects(uploadFile(fakePc().api, 'ag', 'pub', 7, f), /25 MB/);
});

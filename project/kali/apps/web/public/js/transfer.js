// File transfer between phone and PC. Downloads are verified against the SHA-256 the PC computed; uploads are hashed here first,
// need the PC owner's-visible confirmation, and are verified again by the PC before the file appears.
import { sha256Hex } from './crypto.js';

export const MAX_BYTES = 25 * 1024 * 1024;

export function toBase64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
export function fromBase64(str) { return Uint8Array.from(atob(str), (c) => c.charCodeAt(0)); }

function must(r, what) {
  if (!r.ok) throw new Error(r.message || `${what} failed`);
  if (r.status !== 'ok') throw new Error(r.error?.message || `${what} was refused (${r.error?.code || r.status})`);
  return r.data;
}

export async function downloadFile(api, agentId, agentPub, fileId, onProgress = () => {}) {
  const info = must(await api.runTool(agentId, agentPub, 'files.download_info', { file_id: fileId }), 'Preparing the download');
  const parts = [];
  let got = 0;
  for (let i = 0; i < info.chunks; i++) {
    const c = must(await api.runTool(agentId, agentPub, 'files.download_chunk', { file_id: fileId, version: info.version, index: i }), 'Downloading');
    const bytes = fromBase64(c.data);
    parts.push(bytes); got += bytes.length; onProgress(i + 1, info.chunks);
  }
  const all = new Uint8Array(got);
  let off = 0;
  for (const p of parts) { all.set(p, off); off += p.length; }
  if (got !== info.size || (await sha256Hex(all)) !== info.sha256) throw new Error('The downloaded file failed its checksum and was discarded.');
  return { bytes: all, name: info.name, size: info.size, sha256: info.sha256, device: info.device };
}

/** confirm(summary) -> Promise<boolean>: show the PC-provided summary (name, size, destination) and let the user decide. */
export async function uploadFile(api, agentId, agentPub, rootId, file, { confirm = async () => true, onProgress = () => {} } = {}) {
  if (file.size > MAX_BYTES) throw new Error('Files over 25 MB can\'t be sent.');
  const bytes = new Uint8Array(await file.arrayBuffer());
  const sha = await sha256Hex(bytes);
  let r = await api.runTool(agentId, agentPub, 'files.upload_begin', { root_id: rootId, name: file.name, size: bytes.length, sha256: sha });
  if (r.ok && r.status === 'confirmation_required') {
    if (!(await confirm(r.data.summary))) return { cancelled: true };
    r = await api.confirmTool(agentId, agentPub, r.commandId, r.data.confirmation_id);
  }
  const begun = must(r, 'Starting the upload');
  try {
    for (let i = 0; i < begun.chunks; i++) {
      const chunk = bytes.subarray(i * 98304, (i + 1) * 98304);
      must(await api.runTool(agentId, agentPub, 'files.upload_chunk', { upload_id: begun.upload_id, index: i, data: toBase64(chunk) }), 'Uploading');
      onProgress(i + 1, begun.chunks);
    }
    return { cancelled: false, ...must(await api.runTool(agentId, agentPub, 'files.upload_finish', { upload_id: begun.upload_id }), 'Finishing the upload') };
  } catch (e) {
    await api.runTool(agentId, agentPub, 'files.upload_cancel', { upload_id: begun.upload_id }).catch(() => {});   // never leave a half-sent file behind
    throw e;
  }
}

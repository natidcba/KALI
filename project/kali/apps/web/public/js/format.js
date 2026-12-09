// Turns VERIFIED tool results into human text. Success wording is only ever produced from a signed result with status "ok".
export function describeResult(tool, res) {
  if (!res.ok) return { ok: false, text: res.message || 'That did not work.' };
  if (res.status === 'confirmation_required') return { ok: true, confirm: true, text: 'This needs your confirmation first.' };
  if (res.status !== 'ok') return { ok: false, text: res.error?.message || `The PC declined (${res.error?.code || res.status}).` };
  const d = res.data || {};
  switch (tool) {
    case 'media.open_in_app': return { ok: true, text: `Opened ${d.opened} at “${d.query}”${d.via === 'web' ? ' in your browser' : ''}. Press play there.` };
    case 'files.find_and_open': {
      const alt = (d.alternatives || []).length ? ` Other matches: ${d.alternatives.map((a) => a.name).join(', ')}.` : '';
      return { ok: true, text: `Opened “${d.opened}”${d.device?.name ? ' on ' + d.device.name : ''}.${alt}` };
    }
    case 'files.open': return { ok: true, text: `Opened “${d.opened}”.` };
    case 'files.search': return { ok: true, text: d.count ? `Found ${d.count} file${d.count === 1 ? '' : 's'}${d.device?.name ? ' on ' + d.device.name : ''}.` : 'No matching files in your approved folders.' };
    case 'files.list_roots': return { ok: true, text: d.roots?.length ? `Approved folders: ${d.roots.map((r) => r.path).join('; ')}` : 'No folders are approved yet. Add one on the PC.' };
    case 'device.get_status': {
      const bits = [d.os, d.cpu_percent != null ? `CPU ${Math.round(d.cpu_percent)}%` : null, d.memory ? `memory ${Math.round(d.memory.percent)}%` : null].filter(Boolean);
      return { ok: true, text: `${d.hostname}: ${bits.join(', ')}.` };
    }
    case 'device.open_application': return { ok: true, text: `Started ${d.label}.` };
    case 'device.open_url': return { ok: true, text: `Opened ${d.opened}.` };
    case 'device.list_applications': return { ok: true, text: d.applications?.length ? `Apps I can open: ${d.applications.map((a) => a.label).join(', ')}.` : 'No apps are allowlisted on this PC yet.' };
    case 'files.plan_organization': return { ok: true, text: `Preview ready: ${d.total_moves} file(s) would move. Nothing has changed yet.` };
    case 'files.apply_organization': return { ok: true, text: `Moved ${d.moved} file(s).${d.undo_available ? ' You can undo this.' : ''}` };
    case 'files.undo_organization': return { ok: true, text: `Restored ${d.restored} file(s).` };
    default: return { ok: true, text: `Done: ${tool}.` };
  }
}

export function timeAgo(epochSec, nowSec = Date.now() / 1000) {
  const s = Math.max(0, Math.floor(nowSec - epochSec));
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

// Accent-colour theming: the background stays black; the accent is user-customisable and always kept readable.
export const PRESETS = [
  { id: 'gold', name: 'Gold', hex: '#D4AF37' }, { id: 'ember', name: 'Ember', hex: '#FF6A3D' }, { id: 'emerald', name: 'Emerald', hex: '#2ECC8F' },
  { id: 'violet', name: 'Violet', hex: '#9B6BFF' }, { id: 'ice', name: 'Ice', hex: '#5EC8FF' }, { id: 'rose', name: 'Rose', hex: '#FF5C8A' },
];
export const BG = '#0A0A0A';

export function hexToRgb(hex) {
  const m = /^#([0-9a-fA-F]{6})$/.exec(hex);
  if (!m) throw new Error('bad colour');
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export function rgbToHex([r, g, b]) { return '#' + [r, g, b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('').toUpperCase(); }

function lin(c) { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }
export function luminance(rgb) { return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]); }
export function contrast(a, b) {
  const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

/** Text colour for content ON the accent (buttons): whichever of near-black/white contrasts more (always >= 4.5:1 in practice). */
export function onAccent(hex) {
  const rgb = hexToRgb(hex);
  // pure black (not the UI's near-black): worst case across all colours is 4.58:1, safely above the 4.5:1 AA threshold
  return contrast(rgb, [0, 0, 0]) >= contrast(rgb, [255, 255, 255]) ? '#000000' : '#FFFFFF';
}

/** If the chosen accent is too dark to read on the black UI, lighten it toward white until it reaches 4.5:1 (links/borders/text). */
export function visibleAccent(hex, min = 4.5) {
  let rgb = hexToRgb(hex);
  const bg = hexToRgb(BG);
  // measure on the ROUNDED value that will actually be used, otherwise the final hex can land just under the target
  for (let i = 0; i < 60 && contrast(rgb, bg) < min; i++) rgb = rgb.map((v) => Math.min(255, Math.round(v + (255 - v) * 0.1 + 1)));
  return rgbToHex(rgb);
}

export function themeVars(hex) {
  const vis = visibleAccent(hex);
  const [r, g, b] = hexToRgb(vis);
  return { '--accent': vis, '--accent-rgb': `${r}, ${g}, ${b}`, '--on-accent': onAccent(vis), '--accent-chosen': hex.toUpperCase() };
}

export function applyTheme(hex, root = document.documentElement) {
  for (const [k, v] of Object.entries(themeVars(hex))) root.style.setProperty(k, v);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', BG);
}

import test from 'node:test';
import assert from 'node:assert/strict';
import { BG, contrast, hexToRgb, onAccent, PRESETS, themeVars, visibleAccent } from '../public/js/theme.js';

test('every preset is readable on black and has a readable on-accent text colour', () => {
  for (const p of PRESETS) {
    assert.ok(contrast(hexToRgb(visibleAccent(p.hex)), hexToRgb(BG)) >= 4.5, p.name);
    assert.ok(contrast(hexToRgb(p.hex), hexToRgb(onAccent(p.hex))) >= 4.5, p.name);
  }
});

test('ANY user-chosen colour yields readable button text and a visible accent (5000 random + extremes)', () => {
  const colours = ['#000000', '#FFFFFF', '#0A0A0A', '#111111', '#010101', '#FF0000', '#00FF00', '#0000FF', '#808080', '#767676', '#777777'];
  let seed = 12345;
  const rnd = () => (seed = (seed * 1664525 + 1013904223) >>> 0);
  for (let i = 0; i < 5000; i++) colours.push('#' + (rnd() & 0xffffff).toString(16).padStart(6, '0'));
  for (const c of colours) {
    const v = visibleAccent(c);
    assert.ok(contrast(hexToRgb(v), hexToRgb(BG)) >= 4.5, `visible ${c}`);
    assert.ok(contrast(hexToRgb(v), hexToRgb(onAccent(v))) >= 4.5, `on-accent ${c}`);
  }
});

test('a near-black accent is lightened, a bright one is left alone', () => {
  assert.notEqual(visibleAccent('#111111'), '#111111');
  assert.equal(visibleAccent('#D4AF37'), '#D4AF37');
  assert.equal(themeVars('#d4af37')['--accent-chosen'], '#D4AF37');
});

test('malformed colours are rejected, never injected into CSS', () => {
  for (const bad of ['red', '#12', '#GGGGGG', 'url(x)', '#12345678', '', null]) assert.throws(() => themeVars(bad));
});

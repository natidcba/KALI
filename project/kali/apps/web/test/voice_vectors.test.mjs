import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { matchSleep, matchWake, VoiceController } from '../public/js/voice.js';

const V = JSON.parse(readFileSync(new URL('../../../packages/protocol/examples/voice_vectors.json', import.meta.url)));

test('phrase vectors shared with the Python implementation', () => {
  assert.ok(V.phrases.length > 40);
  for (const c of V.phrases) {
    const r = (c.kind === 'wake' ? matchWake : matchSleep)(c.text, c.name);
    assert.equal(r.matched, c.matched, JSON.stringify(c));
    if (c.matched) assert.equal(r.rest, c.rest, JSON.stringify(c));
  }
});

test('session vectors shared with the Python implementation', () => {
  for (const sess of V.sessions) {
    let t = 0, timers = []; const cmds = [];
    const c = new VoiceController({
      getName: () => sess.assistant_name, onCommand: (x) => cmds.push(x), awakeTimeoutMs: sess.timeout_ms, now: () => t,
      setTimer: (fn, ms) => { timers.push({ fn, at: t + ms, alive: true }); return timers.length - 1; }, clearTimer: (i) => { if (timers[i]) timers[i].alive = false; },
    });
    sess.steps.forEach((st, i) => {
      if (st.op === 'enable') c.enable(); else if (st.op === 'disable') c.disable(); else if (st.op === 'handle') c.handle(st.text, st.final);
      else if (st.op === 'mute') c.mute(st.on);
      else if (st.op === 'advance') { t += st.ms; for (const tm of timers) if (tm.alive && tm.at <= t) { tm.alive = false; tm.fn(); } }
      if ('state' in st) assert.equal(c.state, st.state, `${sess.name} step ${i}`);
      if ('commands' in st) assert.deepEqual(cmds, st.commands, `${sess.name} step ${i}`);
    });
  }
});

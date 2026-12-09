import test from 'node:test';
import assert from 'node:assert/strict';
import { editDistance, matchSleep, matchWake, normalize, pickVoice, VoiceController } from '../public/js/voice.js';

test('wake phrase: "hey kali" in natural variations', () => {
  for (const t of ['hey kali', 'Hey, Kali!', 'HEY KALI', 'hey kali.', 'hay kali', 'hi kali', 'hey callie', 'hey cali', 'hey kallie', 'okay so hey kali open spotify']) {
    assert.ok(matchWake(t, 'KALI').matched, t);
  }
});

test('wake phrase: things that must NOT wake it', () => {
  for (const t of ['kali', 'hello kali', 'hey', 'hey there', 'the kali linux distribution', 'hey california', 'hey kaleidoscope', 'they kali', 'say hey to kali', '', 'bye kali']) {
    assert.ok(!matchWake(t, 'KALI').matched, t);
  }
});

test('wake: returns the rest of the sentence so one breath works', () => {
  assert.equal(matchWake('hey kali open Blinding Lights in Spotify', 'Kali').rest, 'open blinding lights in spotify');
  assert.equal(matchWake('hey kali', 'Kali').rest, '');
});

test('sleep phrase: "bye kali"', () => {
  for (const t of ['bye kali', 'Bye, Kali!', 'goodbye kali', 'good bye kali', 'buy kali', 'bye callie']) assert.ok(matchSleep(t, 'KALI').matched, t);
  for (const t of ['hey kali', 'bye', 'bye bob', 'kali bye', 'say bye to kali']) assert.ok(!matchSleep(t, 'KALI').matched, t);
});

test('custom names drive the wake and sleep phrases', () => {
  assert.ok(matchWake('hey aria', 'Aria').matched);
  assert.ok(matchWake('hey area', 'Aria').matched);                   // names of 4+ letters tolerate one mis-heard letter
  assert.ok(!matchWake('hey arena', 'Aria').matched);
  assert.ok(matchSleep('bye aria', 'Aria').matched);
  assert.ok(!matchWake('hey kali', 'Aria').matched);
  assert.ok(matchWake('hey ava lin', 'Ava Lin').matched);            // multi-word names
  assert.ok(!matchWake('hey ava', 'Ava Lin').matched);
});

test('short names (<=3 letters) require an exact match to avoid false wakes', () => {
  assert.ok(matchWake('hey eva', 'Eva').matched);
  assert.ok(!matchWake('hey ava', 'Eva').matched);
  assert.ok(!matchWake('hey ada', 'Eva').matched);
  assert.ok(matchWake('hey jarvis', 'Jarvis').matched);
  assert.ok(matchWake('hey jarvas', 'Jarvis').matched);               // 1 edit allowed for 4+ letters
  assert.ok(!matchWake('hey jarbas', 'Jarvis').matched);              // 2 edits is too far
});

test('normalize and editDistance behave', () => {
  assert.equal(normalize('  Héy,   KALI!! '), 'hey kali');
  assert.equal(editDistance('kitten', 'sitting'), 3);
  assert.equal(editDistance('', 'abc'), 3);
});

function controller(over = {}) {
  const log = { cmds: [], states: [] };
  let t = 0, timers = [];
  const c = new VoiceController({
    getName: () => over.name || 'Kali', onCommand: (x) => log.cmds.push(x), onState: (s) => log.states.push(s), awakeTimeoutMs: 30000,
    now: () => t, setTimer: (fn, ms) => { timers.push({ fn, at: t + ms }); return timers.length - 1; }, clearTimer: (i) => { if (timers[i]) timers[i] = null; },
  });
  return { c, log, advance: (ms) => { t += ms; for (const tm of timers.splice(0)) { if (tm && tm.at <= t) tm.fn(); else if (tm) timers.push(tm); } }, setT: (x) => { t = x; } };
}

test('state machine: sleeping ignores everything except the wake phrase (nothing is dispatched)', () => {
  const { c, log } = controller();
  c.enable();
  assert.equal(c.state, 'sleeping');
  for (const t of ['open spotify', 'delete everything', 'what time is it', 'kali']) { c.handle(t, true); c.handle(t, false); }
  assert.deepEqual(log.cmds, []);
  assert.equal(c.state, 'sleeping');
});

test('state machine: hey kali -> awake -> command -> bye kali -> sleeping', () => {
  const { c, log } = controller();
  c.enable();
  c.handle('hey kali', false);
  assert.equal(c.state, 'awake');
  c.handle('open blinding lights in spotify', false);       // interim results never dispatch
  assert.deepEqual(log.cmds, []);
  c.handle('open blinding lights in spotify', true);
  assert.deepEqual(log.cmds, ['open blinding lights in spotify']);
  c.handle('bye kali', false);
  assert.equal(c.state, 'sleeping');
  c.handle('open notepad', true);
  assert.deepEqual(log.cmds, ['open blinding lights in spotify']);   // asleep again: ignored
  assert.deepEqual(log.states, ['sleeping', 'awake', 'sleeping']);
});

test('state machine: a final "hey kali" alone, while already awake, is not a command', () => {
  const { c, log } = controller();
  c.enable(); c.handle('hey kali', false); c.handle('hey kali', true);
  assert.deepEqual(log.cmds, []);
  assert.equal(c.state, 'awake');
});

test('state machine: wake phrase and command in one breath', () => {
  const { c, log } = controller();
  c.enable();
  c.handle('hey kali open blinding lights in spotify', false);
  assert.deepEqual(log.cmds, []);                      // wait for the final result
  c.handle('hey kali open blinding lights in spotify', true);
  assert.deepEqual(log.cmds, ['open blinding lights in spotify']);
  assert.equal(c.state, 'awake');
});

test('state machine: idle timeout puts it back to sleep; activity resets the timer', () => {
  const { c, log, advance } = controller();
  c.enable(); c.handle('hey kali', true);
  advance(20000); c.handle('status', true);
  advance(20000);
  assert.equal(c.state, 'awake');                      // 20s since last activity < 30s
  advance(11000);
  assert.equal(c.state, 'sleeping');
  assert.deepEqual(log.cmds, ['status']);
});

test('state machine: engine duplicates ignored; muted while the assistant speaks; off means off', () => {
  const { c, log, setT } = controller();
  c.enable(); c.handle('hey kali', true);
  c.handle('status', true); c.handle('Status.', true);
  assert.equal(log.cmds.length, 1);
  setT(5000); c.handle('status', true);
  assert.equal(log.cmds.length, 2);                    // a genuine repeat later is fine
  c.mute(true); c.handle('open notepad', true);
  assert.equal(log.cmds.length, 2);                    // it can't act on its own voice
  c.mute(false); c.disable();
  c.handle('hey kali', true); c.handle('status', true);
  assert.equal(log.cmds.length, 2);
  assert.equal(c.state, 'off');
});

test('state machine follows a renamed assistant live', () => {
  let name = 'Kali';
  const log = [];
  const c = new VoiceController({ getName: () => name, onCommand: (x) => log.push(x), now: () => 0, setTimer: () => 0, clearTimer: () => {} });
  c.enable(); c.handle('hey aria', true);
  assert.equal(c.state, 'sleeping');
  name = 'Aria'; c.handle('hey aria', true);
  assert.equal(c.state, 'awake');
});

const VOICES = [
  { name: 'Microsoft David - English (United States)', lang: 'en-US', localService: true },
  { name: 'Microsoft Zira - English (United States)', lang: 'en-US', localService: true },
  { name: 'Google UK English Female', lang: 'en-GB', localService: false },
  { name: 'Google UK English Male', lang: 'en-GB', localService: false },
  { name: 'Microsoft Aria Online (Natural) - English (United States)', lang: 'en-US', localService: false },
  { name: 'Hindi voice', lang: 'hi-IN', localService: true },
];

test('voice selection: feminine and masculine profiles pick matching voices', () => {
  const f = pickVoice(VOICES, { profile: 'feminine_warm' });
  assert.ok(f.matched && /Aria|Zira|Female/.test(f.voice.name), f.voice.name);
  assert.ok(/Natural/.test(f.voice.name));                       // higher-quality neural voice preferred
  const m = pickVoice(VOICES, { profile: 'masculine_deep' });
  assert.ok(m.matched && /David|Male/.test(m.voice.name) && !/Female/.test(m.voice.name), m.voice.name);
});

test('voice selection: "Female" is never mistaken for male; explicit choice wins; honest fallback', () => {
  const onlyFemale = VOICES.filter((v) => /Female|Zira/.test(v.name));
  const m = pickVoice(onlyFemale, { profile: 'masculine_deep' });
  assert.equal(m.matched, false);                                // no male voice installed -> says so instead of pretending
  assert.ok(m.voice);
  assert.equal(pickVoice(VOICES, { profile: 'feminine_warm', voiceName: 'google uk english male' }).voice.name, 'Google UK English Male');
  assert.equal(pickVoice([], { profile: 'neutral' }).voice, null);
  assert.equal(pickVoice(VOICES, { profile: 'neutral' }).matched, true);
  assert.equal(pickVoice(VOICES, { profile: 'feminine_warm', lang: 'hi' }).voice.name, 'Hindi voice');
});

test('default timers work when the host is strict about `this` (browsers throw "Illegal invocation" otherwise)', () => {
  const realSet = globalThis.setTimeout, realClear = globalThis.clearTimeout, live = [];
  globalThis.setTimeout = function (fn, ms) { if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation'); const t = realSet(fn, ms); live.push(t); return t; };
  globalThis.clearTimeout = function (t) { if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation'); return realClear(t); };
  try {
    const cmds = [];
    const c = new VoiceController({ getName: () => 'Kali', onCommand: (x) => cmds.push(x) });   // NO injected timers: exercises the real defaults
    c.enable(); c.handle('hey kali', false); c.handle('status', true); c.handle('bye kali', false); c.disable();
    assert.deepEqual(cmds, ['status']);
  } finally { globalThis.setTimeout = realSet; globalThis.clearTimeout = realClear; live.forEach((t) => realClear(t)); }
});

test('"bye <name>" cuts in while the assistant is speaking; nothing else (and never "hey") gets through the mute', () => {
  const { c, log } = controller();
  c.enable(); c.handle('hey kali', true);
  c.mute(true);                                           // assistant is talking
  c.handle('open notepad', true); c.handle('hey kali', true);
  assert.deepEqual(log.cmds, []);
  c.handle('bye kali', false);
  assert.equal(c.state, 'sleeping');
  c.sleep(); c.enable(); c.mute(true);
  c.handle('hey kali open notepad', true);                // asleep + speaking: the assistant's own echo can never wake it
  assert.equal(c.state, 'sleeping'); assert.deepEqual(log.cmds, []);
});

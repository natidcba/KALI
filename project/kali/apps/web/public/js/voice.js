// Voice logic: wake/sleep phrase matching, the wake-word state machine, and text-to-speech voice selection.
// Pure functions + a small controller so everything is unit-testable without a microphone.

export function normalize(s) {
  return String(s).toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^\p{L}\p{N}\s]/gu, ' ').replace(/\bgood bye\b/g, 'goodbye').replace(/\s+/g, ' ').trim();
}

export function editDistance(a, b) {
  const m = a.length, n = b.length;
  const d = Array.from({ length: m + 1 }, (_, i) => [i, ...Array(n).fill(0)]);
  for (let j = 1; j <= n; j++) d[0][j] = j;
  for (let i = 1; i <= m; i++) for (let j = 1; j <= n; j++) {
    d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
  }
  return d[m][n];
}

const WAKE_WORDS = new Set(['hey', 'hay', 'hei', 'hi']);
const SLEEP_WORDS = new Set(['bye', 'by', 'buy', 'goodbye']);
const DEFAULT_ALIASES = { kali: ['callie', 'cali', 'kallie', 'calli', 'kally', 'kalee', 'kaly', 'colly'] };  // typical mishearings of the default name

function tokenMatches(heard, want, aliases) {
  if (heard === want || (aliases || []).includes(heard)) return true;
  return want.length >= 4 && editDistance(heard, want) <= 1;   // names of 3 letters or fewer must match exactly (avoids false wakes)
}

/** Find "<hey|bye> <name>" in a transcript. Returns {matched, rest} where rest is whatever was said after it. */
export function matchPhrase(transcript, words, name) {
  const tokens = normalize(transcript).split(' ').filter(Boolean);
  const nameTokens = normalize(name).split(' ').filter(Boolean);
  if (!nameTokens.length) return { matched: false, rest: '' };
  const aliases = nameTokens.length === 1 ? DEFAULT_ALIASES[nameTokens[0]] : null;
  for (let i = 0; i + nameTokens.length < tokens.length + 0 && i < tokens.length; i++) {
    if (!words.has(tokens[i])) continue;
    const seg = tokens.slice(i + 1, i + 1 + nameTokens.length);
    if (seg.length === nameTokens.length && seg.every((t, k) => tokenMatches(t, nameTokens[k], nameTokens.length === 1 ? aliases : null))) {
      return { matched: true, rest: tokens.slice(i + 1 + nameTokens.length).join(' ') };
    }
  }
  return { matched: false, rest: '' };
}
export const matchWake = (t, name) => matchPhrase(t, WAKE_WORDS, name);
export const matchSleep = (t, name) => matchPhrase(t, SLEEP_WORDS, name);

/**
 * off -> (enable) -> sleeping --"hey <name>"--> awake --"bye <name>" or idle timeout--> sleeping
 * While sleeping only the wake phrase is looked for: everything else is discarded, never stored or sent anywhere.
 */
export class VoiceController {
  constructor({ getName, onCommand, onState, awakeTimeoutMs = 30000, now = () => Date.now(),
    // wrapped, NOT passed as bare references: calling a stored global setTimeout as a method throws "Illegal invocation" in browsers
    setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (id) => clearTimeout(id) }) {
    Object.assign(this, { getName, onCommand, onState, awakeTimeoutMs, now, setTimer, clearTimer });
    this.state = 'off'; this._timer = null; this._last = { text: '', at: 0 }; this._muted = false;
  }
  _set(s) { if (s !== this.state) { this.state = s; this.onState?.(s); } }
  _arm() { this.clearTimer(this._timer); this._timer = this.setTimer(() => this.sleep('timeout'), this.awakeTimeoutMs); }
  enable() { if (this.state === 'off') this._set('sleeping'); }
  disable() { this.clearTimer(this._timer); this._set('off'); }
  sleep() { this.clearTimer(this._timer); if (this.state !== 'off') this._set('sleeping'); }
  mute(on) { this._muted = !!on; }   // true while the assistant itself is speaking, so it can't wake itself up
  /** Call for every recognition result. Only FINAL results ever trigger commands. */
  handle(text, final) {
    if (this.state === 'off' || !text) return;
    const name = this.getName();
    if (this._muted) {   // the assistant is speaking: ignore everything (it must not wake or command itself) EXCEPT "bye <name>", which cuts in
      if (this.state === 'awake' && matchSleep(text, name).matched) this.sleep();
      return;
    }
    if (this.state === 'sleeping') {
      const w = matchWake(text, name);
      if (!w.matched) return;
      this._set('awake'); this._arm();
      if (final && w.rest) this._dispatch(w.rest);       // "hey kali open blinding lights in spotify" in one breath
      return;
    }
    const s = matchSleep(text, name);
    if (s.matched) { this.sleep(); return; }
    if (!final) return;
    // The interim result already woke us; the FINAL result repeats the whole sentence, so drop a leading "hey <name>".
    const w = matchWake(text, name);
    const cmd = w.matched ? w.rest : text;
    if (cmd) this._dispatch(cmd);
    else this._arm();
  }
  _dispatch(text) {
    const t = normalize(text), n = this.now();
    if (!t || (t === this._last.text && n - this._last.at < 1500)) return;   // ignore engine duplicates
    this._last = { text: t, at: n };
    this._arm();
    this.onCommand(text.trim());
  }
}

// ---- text-to-speech voice selection ----
const FEMALE = /\b(female|woman|zira|hazel|susan|samantha|victoria|karen|moira|tessa|fiona|allison|ava|joanna|salli|kendra|kimberly|ivy|emma|amy|jenny|aria|sara|michelle|libby|sonia|natasha|clara|catherine|heather|linda|siri|serena|nicky)\b/i;
const MALE = /\b(male|man|david|mark|guy|daniel|alex|fred|ryan|george|james|richard|ralph|matthew|joey|justin|brian|davis|thomas|oliver|christopher|eric|roger|steffan|liam|arthur|gordon)\b/i;

/** Choose the best installed voice. Returns {voice, matched}; matched=false means the profile's gender couldn't be found. */
export function pickVoice(voices, { profile = 'neutral', voiceName = null, lang = 'en' } = {}) {
  if (!voices || !voices.length) return { voice: null, matched: false };
  if (voiceName) {
    const exact = voices.find((v) => v.name.toLowerCase() === voiceName.toLowerCase());
    if (exact) return { voice: exact, matched: true };
  }
  const inLang = voices.filter((v) => (v.lang || '').toLowerCase().startsWith(lang));
  const pool = inLang.length ? inLang : voices;
  const rank = (v) => (v.localService ? 0 : 1) + (/natural|neural|online/i.test(v.name) ? -2 : 0);   // prefer higher-quality voices
  const sorted = [...pool].sort((a, b) => rank(a) - rank(b));
  if (profile === 'feminine_warm') { const v = sorted.find((x) => FEMALE.test(x.name)); if (v) return { voice: v, matched: true }; }
  if (profile === 'masculine_deep') { const v = sorted.find((x) => MALE.test(x.name) && !FEMALE.test(x.name)); if (v) return { voice: v, matched: true }; }
  return { voice: sorted[0] || voices[0], matched: profile === 'neutral' };
}

export function describeUtteranceSettings(settings) {
  const v = settings.voice;
  return { rate: v.rate, pitch: v.pitch, volume: v.volume };
}

// static/voice.js in Node: a small stand-in for the DOM, enough for voice.js, then its flows, checked.
// tests/test_voice_window.py runs it: node tests/js/voice_window.mjs <folder>, where the folder holds
// voice.mjs and i18n.mjs (copies of static/voice.js and static/i18n.js, the import made relative).
// Prints a line per check, then PASSED or FAILED n.
class ClassList { constructor() { this.s = new Set(); } add(...c) { c.forEach((x) => this.s.add(x)); } remove(c) { this.s.delete(c); }
  toggle(c, on) { if (on === undefined ? !this.s.has(c) : on) this.s.add(c); else this.s.delete(c); return this.s.has(c); } contains(c) { return this.s.has(c); } }
class Node { constructor(tag) { this.tag = tag; this.children = []; this.classList = new ClassList(); this.style = {}; this.dataset = {};
    this.attrs = {}; this.hidden = false; this.textContent = ''; this.value = ''; this.disabled = false; this.listeners = {}; this.open = false; }
  set className(v) { v.split(/\s+/).filter(Boolean).forEach((c) => this.classList.add(c)); }
  append(...n) { this.children.push(...n); } replaceChildren(...n) { this.children = n; } setAttribute(k, v) { this.attrs[k] = v; } getAttribute(k) { return this.attrs[k]; }
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); } focus() { doc.activeElement = this; } setSelectionRange() {}
  setPointerCapture() {} get scrollHeight() { return 40; } showModal() { this.open = true; } close() { this.open = false; (this.listeners.close || []).forEach((f) => f()); } }
const all = [];
const doc = { activeElement: null, documentElement: { lang: 'de', dataset: {} }, listeners: {},
  createElement(tag) { const n = new Node(tag); all.push(n); return n; },
  getElementById(id) { return id === 'views' ? views : null; },
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); },
  querySelectorAll(sel) { return all.filter((n) => n.classList.contains(sel.slice(1))); } };
const views = new Node('div');
doc.body = new Node('body');
globalThis.document = doc;
globalThis.location = { protocol: 'http:', host: '127.0.0.1:47321' };
const sockets = [];
globalThis.WebSocket = class { constructor(url) { this.url = url; this.sent = []; this.readyState = 1; sockets.push(this); }
  send(d) { this.sent.push(JSON.parse(d)); } close() { this.closed = true; } };
globalThis.WebSocket.OPEN = 1;
globalThis.setInterval = () => 0;
const timers = [];
globalThis.setTimeout = (fn) => { timers.push(fn); return timers.length; };
globalThis.clearTimeout = (id) => { if (id) timers[id - 1] = null; };
const runTimers = (n) => { for (let i = 0; i < n; i++) { const k = timers.findIndex(Boolean); if (k < 0) return; const fn = timers[k]; timers[k] = null; fn(); } };
const settle = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); };
globalThis.window = { innerWidth: 1400, innerHeight: 900, listeners: {}, addEventListener(t, f) { (this.listeners[t] ||= []).push(f); } };
doc.hasFocus = () => true;
doc.visibilityState = 'visible';

const folder = new URL(`file://${process.argv[2].replace(/\/?$/, '/')}`);
const { t, setLanguage } = await import(new URL('i18n.mjs', folder));
setLanguage('de');
const V = await import(new URL('voice.mjs', folder));
const toasts = [], apis = [], sent = [];
const tab = { title: { textContent: 'Mein Chat' } };
let active = tab, featureOn = true;
const el = (tag, cls, text) => { const n = doc.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
let sendOk = true;
let sendGate = null;  // a promise sendToChat waits for (a CLI that is busy for a while)
const openTabs = new Set([tab]);
const serverSettings = { voiceOwnSentences: 'Prüfe WMS-1234.' };
V.initVoice({ setting: (k) => serverSettings[k], api: async (m, p, b) => { apis.push([m, p, b]); return { started: false, reason: 'not_built' }; }, toast: (m) => toasts.push(m), el,
  icon: () => doc.createElement('svg'), activeTab: () => active, feature: () => featureOn, tabOpen: (tb) => openTabs.has(tb),
  sendToChat: async (tb, text, opts) => { sent.push([tb, text, opts]); if (sendGate) await sendGate; return sendOk; },
  keyLabel: (k) => k.toUpperCase() });

let failed = 0;
const check = (ok, what) => { if (!ok) failed++; console.log((ok ? 'ok    ' : 'FAIL  ') + what); };
const find = (cls) => all.find((n) => n.classList.contains(cls));
const msg = (m) => sockets.at(-1).onmessage({ data: JSON.stringify(m) });
const state = (over) => msg({ type: 'state', enabled: true, phase: 'idle', source: null, hotkey: 'ctrl+alt+space', mode: 'hold',
  smoothing: true, engine: { installed: true }, bridge: { connected: true, devices: ['Mic'] }, ...over });

V.voiceSwitched();
check(sockets.length === 1 && sockets[0].url === 'ws://127.0.0.1:47321/ws/voice/events', 'connects to the events socket');
const button = V.micButton(tab);
state({ bridge: { connected: false } });
check(button.classList.contains('offline') && button.title === t('voice.bridgeOffline'), 'offline bridge: button says so');
button.onpointerdown({ button: 0, preventDefault() {}, pointerId: 1 });
await settle();
check(apis.length === 1 && apis[0][1] === '/api/voice/bridge', 'pressing without bridge starts it');
check(toasts.at(-1) === t('voice.bridgeNotBuilt'), 'and says it is not built');
check(sockets[0].sent.length === 0, 'no button message sent without a bridge');

state({});
check(!button.classList.contains('offline') && button.title.includes('CTRL+ALT+SPACE'), 'ready: title names the hotkey');
button.onpointerdown({ button: 0, preventDefault() {}, pointerId: 1 });
check(sockets[0].sent.at(-1).type === 'button' && sockets[0].sent.at(-1).state === 'down', 'press sends button down');
state({ phase: 'recording', source: 'button' });
const indicator = find('voice-indicator');
check(!indicator.hidden && find('voice-label').textContent.includes('den Knopf'), 'indicator shows while recording');
check(button.classList.contains('recording'), 'button shows recording');
msg({ type: 'level', db: -35 });
check(find('voice-level').style.width === '50%', 'level meter at -35 dBFS is half');
let stopped = false;
for (const f of doc.listeners.keydown) f({ key: 'Escape', preventDefault() {}, stopPropagation() { stopped = true; } });
check(sockets[0].sent.at(-1).type === 'cancel' && stopped, 'Esc while recording cancels');
button.onpointerup();
check(sockets[0].sent.at(-1).type === 'cancel', 'no up after a cancel let go of the press');

state({ phase: 'processing' });
check(find('voice-label').textContent === t('voice.processing'), 'processing shown');
msg({ type: 'result', id: 5, raw: 'Äh, öffne die die Datei.', text: 'Öffne die die Datei.', language: 'de', seconds: 2, pending: true });
state({ phase: 'idle' });
const preview = find('voice-preview'), area = find('voice-text');
check(!preview.hidden && area.value === 'Öffne die die Datei.', 'preview opens with the text after the rules');
check(find('voice-status').textContent === t('voice.smoothing'), 'says Claude is smoothing');
check(find('voice-target').textContent === 'an Mein Chat', 'names the chat it goes to');
check(indicator.hidden, 'indicator gone when idle');
msg({ type: 'cleaned', id: 5, text: 'Öffne die Datei.' });
check(area.value === 'Öffne die Datei.' && find('voice-status').textContent === t('voice.smoothed'), "Claude's version put in");

msg({ type: 'result', id: 6, raw: 'und speichere', text: 'Und speichere.', language: 'de', seconds: 1, pending: true });
check(area.value === 'Öffne die Datei. Und speichere.', 'a second dictation is added');
area.value = 'Öffne die Datei. Und speichere sie.';
msg({ type: 'cleaned', id: 6, text: 'Und speichere.' });
check(area.value === 'Öffne die Datei. Und speichere sie.' && find('voice-status').textContent === t('voice.smoothedEdited'), 'edited text stays');
msg({ type: 'cleaned', id: 99, text: 'x' });
check(area.value === 'Öffne die Datei. Und speichere sie.', 'unknown id changes nothing');

let prevented = false;
area.onkeydown({ key: 'Enter', shiftKey: false, ctrlKey: true, metaKey: false, isComposing: false, preventDefault() { prevented = true; }, stopPropagation() {} });
await settle();
check(prevented && sent.length === 1 && sent[0][1] === 'Öffne die Datei. Und speichere sie.' && sent[0][2].submit === false, 'Ctrl+Enter inserts without sending');
check(preview.hidden, 'preview closes after delivery');

msg({ type: 'result', id: 7, raw: 'Hallo', text: 'Hallo.', language: 'de', seconds: 1, pending: false });
check(find('voice-status').textContent === '' && area.value === 'Hallo.', 'a fresh preview after the last one closed');
active = null;
find('voice-target'); V.labelVoice();
area.onkeydown({ key: 'Enter', shiftKey: false, ctrlKey: false, metaKey: false, isComposing: false, preventDefault() {}, stopPropagation() {} });
await settle();
check(sent.length === 1 && toasts.at(-1) === t('voice.noChat'), 'no chat open: not sent, said so');
active = tab;
area.onkeydown({ key: 'Escape', preventDefault() {}, stopPropagation() {} });
check(preview.hidden, 'Esc discards the preview');

msg({ type: 'error', code: 'silent', message: 'Nur Stille.' });
check(toasts.at(-1) === 'Nur Stille.', 'errors become toasts');
msg({ type: 'notice', code: 'too_short' });
check(toasts.at(-1) === t('voice.notice.too_short'), 'notices in the language set');


// ---- round 2: tapping, the countdown, sending at once, the microphone menu ----
featureOn = true;
V.voiceSwitched();
const ws2 = () => sockets.at(-1);
const msg2 = (m) => ws2().onmessage({ data: JSON.stringify(m) });
const state2 = (over) => msg2({ type: 'state', enabled: true, phase: 'idle', source: null, hotkey: 'ctrl+alt+space', mode: 'auto',
  send: 'preview', smoothing: false, engine: { installed: true },
  bridge: { connected: true, devices: ['Mikrofon (DGM20 USB Microphone)', 'Mikrofon (NewEye 62)'], device: 'Mikrofon (NewEye 62)' }, ...over });
state2({});
const b2 = V.micButton();
check(b2.title.startsWith(t('voice.buttonAuto', { key: 'CTRL+ALT+SPACE' })) && b2.title.includes('NewEye 62'), 'tap mode: title says so and names the microphone');
state2({ phase: 'recording', source: 'hotkey' });
check(find('voice-label').textContent.includes('Pause') && find('voice-mic').textContent === 'Mikrofon (NewEye 62)', 'recording shows the pause rule and the microphone');
state2({ phase: 'idle' });

// countdown
state2({ send: 'countdown' });
sent.length = 0;
msg2({ type: 'result', id: 20, raw: 'a', text: 'Erster Text.', language: 'de', seconds: 1, pending: false });
check(!find('voice-preview').hidden && find('voice-status').textContent === t('voice.countdown', { n: 3 }), 'countdown starts at 3');
runTimers(2);
check(find('voice-status').textContent === t('voice.countdown', { n: 1 }) && sent.length === 0, 'counts down');
runTimers(1);
await settle();
check(sent.length === 1 && sent[0][1] === 'Erster Text.' && sent[0][2].submit === true && find('voice-preview').hidden, 'sends itself at 0');

msg2({ type: 'result', id: 21, raw: 'b', text: 'Zweiter Text.', language: 'de', seconds: 1, pending: false });
find('voice-text').onkeydown({ key: 'x', preventDefault() {}, stopPropagation() {} });
runTimers(5);
await settle();
check(sent.length === 1 && !find('voice-preview').hidden && find('voice-status').textContent === '', 'typing stops the countdown');
find('voice-text').onkeydown({ key: 'Escape', preventDefault() {}, stopPropagation() {} });

msg2({ type: 'result', id: 22, raw: 'c', text: 'Dritter Text.', language: 'de', seconds: 1, pending: true });
check(find('voice-status').textContent === t('voice.smoothing'), 'with smoothing: no countdown yet');
runTimers(5);
await settle();
check(sent.length === 1, 'nothing sent while Claude smooths');
msg2({ type: 'cleaned', id: 22, text: 'Dritter, geglätteter Text.' });
check(find('voice-status').textContent === t('voice.countdown', { n: 3 }), 'countdown once smoothed');
runTimers(3);
await settle();
check(sent.length === 2 && sent[1][1] === 'Dritter, geglätteter Text.', "sends Claude's version");

// at once
state2({ send: 'direct' });
msg2({ type: 'result', id: 23, raw: 'd', text: 'Sofort.', language: 'de', seconds: 1, pending: false });
await settle();
check(sent.length === 3 && sent[2][1] === 'Sofort.' && sent[2][2].show === false && find('voice-preview').hidden, 'at once: sent, no preview');
check(toasts.at(-1) === t('voice.sentDirect', { text: 'Sofort.' }), 'and says what was sent');
msg2({ type: 'result', id: 24, raw: 'e', text: 'Erst glätten.', language: 'de', seconds: 1, pending: true });
await settle();
check(sent.length === 3 && toasts.at(-1) === t('voice.smoothing'), 'at once with smoothing: waits');
msg2({ type: 'cleaned', id: 24, failed: 'Claude rephrased the text.' });
await settle();
check(sent.length === 4 && sent[3][1] === 'Erst glätten.', 'smoothing failed: the text after the rules goes');
sendOk = false;
msg2({ type: 'result', id: 25, raw: 'f', text: 'Ging nicht.', language: 'de', seconds: 1, pending: false });
await settle();
check(!find('voice-preview').hidden && find('voice-text').value === 'Ging nicht.', 'not sent: the preview keeps it');
sendOk = true;
find('voice-text').onkeydown({ key: 'Escape', preventDefault() {}, stopPropagation() {} });
active = null;
msg2({ type: 'result', id: 26, raw: 'g', text: 'Kein Chat.', language: 'de', seconds: 1, pending: false });
await settle();
check(!find('voice-preview').hidden && sent.length === 5, 'no chat shown: the preview instead');
active = tab;
find('voice-text').onkeydown({ key: 'Escape', preventDefault() {}, stopPropagation() {} });

// the microphone menu
b2.oncontextmenu({ preventDefault() {}, clientX: 100, clientY: 100 });
const menu = find('voice-mics');
const items = menu.children.filter((n) => n.classList.contains('voice-mics-item'));
check(!menu.hidden && items.length === 3 && items[2].classList.contains('on') && items[0].textContent === t('voice.micDefault'), 'right-click lists the microphones, the current one ticked');
await items[1].onclick();
check(apis.at(-1)[0] === 'PUT' && apis.at(-1)[1] === '/api/settings' && apis.at(-1)[2].voiceMicrophone === 'Mikrofon (DGM20 USB Microphone)' && menu.hidden, 'picking one stores it');
b2.oncontextmenu({ preventDefault() {}, clientX: 100, clientY: 100 });
await menu.children.filter((n) => n.classList.contains('voice-mics-item'))[0].onclick();
check(apis.at(-1)[2].voiceMicrophone === null, "Windows' default is stored as none");

// ---- round 3: Enter while Claude smooths waits for its version ----
state2({ send: 'preview' });
sent.length = 0;
msg2({ type: 'result', id: 30, raw: 'x', text: 'Lösche die Datei, nein warte, benenn sie um.', language: 'de', seconds: 2, pending: true });
find('voice-text').onkeydown({ key: 'Enter', shiftKey: false, ctrlKey: false, metaKey: false, isComposing: false, preventDefault() {}, stopPropagation() {} });
await settle();
check(sent.length === 0 && find('voice-status').textContent === t('voice.sendWhenSmoothed'), 'Enter while smoothing: waits, and says so');
msg2({ type: 'cleaned', id: 30, text: 'Benenn die Datei um.' });
await settle();
check(sent.length === 1 && sent[0][1] === 'Benenn die Datei um.', "then sends Claude's version");
msg2({ type: 'result', id: 31, raw: 'y', text: 'Zweiter Text.', language: 'de', seconds: 2, pending: true });
find('voice-text').onkeydown({ key: 'Enter', shiftKey: false, ctrlKey: false, metaKey: false, isComposing: false, preventDefault() {}, stopPropagation() {} });
runTimers(10);
await settle();
check(sent.length === 2 && sent[1][1] === 'Zweiter Text.', 'Claude too slow: the text as it is after the wait');
msg2({ type: 'result', id: 32, raw: 'z', text: 'Dritter Text.', language: 'de', seconds: 2, pending: true });
find('voice-text').value = 'Dritter Text, selbst geändert.';
find('voice-text').oninput();
find('voice-text').onkeydown({ key: 'Enter', shiftKey: false, ctrlKey: false, metaKey: false, isComposing: false, preventDefault() {}, stopPropagation() {} });
await settle();
check(sent.length === 3 && sent[2][1] === 'Dritter Text, selbst geändert.', 'edited: sent at once, as edited');

// ---- calibration dialog ----
state2({ send: 'preview' });
const textOf = (n) => (typeof n === 'string' ? n : [n.textContent, ...(n.children || []).map(textOf)].join(' '));
const buttons = (root) => { const out = []; const walk = (n) => { if (n.tag === 'button') out.push(n); (n.children || []).forEach(walk); }; walk(root); return out; };
const press = async (root, text) => { const b = buttons(root).find((x) => x.textContent === text); if (!b) throw new Error('no button ' + text + ' in ' + buttons(root).map((x) => x.textContent)); await b.onclick({ preventDefault() {} }); await settle(); };
V.openCalibration();
const dlg = all.find((n) => n.classList.contains('voice-calib'));
check(dlg.open && textOf(dlg).includes(t('voice.calib.intro')), 'calibration opens with the intro');
const ownArea = (function find(n) { if (n.tag === 'textarea') return n; for (const c of n.children || []) { const f = find(c); if (f) return f; } return null; })(dlg);
check(ownArea.value === 'Prüfe WMS-1234.', 'own sentences from the setting');
ws2().sent.length = 0;
await press(dlg, t('voice.calib.begin'));
check(apis.at(-1)[2].voiceOwnSentences === 'Prüfe WMS-1234.' && ws2().sent[0].type === 'calib.start' && ws2().sent[0].own[0] === 'Prüfe WMS-1234.'
  && ws2().sent[1].type === 'calib.expect' && ws2().sent[1].index === 0, 'begin: own sentences kept and sent, sentence 1 expected');
const sentences = [{ text: 'Satz eins.', language: 'de', own: false, pause: false }, { text: 'Satz zwei.', language: 'de', own: false, pause: true },
  { text: 'Satz drei.', language: 'de', own: false, pause: false }, { text: 'Prüfe WMS-1234.', language: 'auto', own: true, pause: false }];
msg2({ type: 'calib.state', calib: 7, active: true, sentences, takes: [], expected: 0, model: 'small',
  models: [{ name: 'small', installed: true, size: 190000000 }, { name: 'turbo', installed: false, size: 575000000 }] });
check(textOf(dlg).includes('Satz eins.') && textOf(dlg).includes(t('voice.calib.count', { n: 1, of: 4 })), 'reading: sentence 1 of 4');
msg2({ type: 'calib.take', calib: 7, index: 0, seconds: 2.1, heard: 'Satz eins', pause: 0.2 });
check(textOf(dlg).includes(t('voice.calib.heard', { s: 2.1, text: 'Satz eins' })), 'what was heard shows');
await press(dlg, t('voice.calib.next'));
check(ws2().sent.at(-1).type === 'calib.expect' && ws2().sent.at(-1).index === 1 && textOf(dlg).includes(t('voice.calib.pauseHint')), 'next: sentence 2, with its pause hint');
msg2({ type: 'calib.take', calib: 7, index: 1, seconds: 3.0, heard: 'Satz zwei', pause: 0.8 });
await press(dlg, t('voice.calib.again'));
check(ws2().sent.at(-1).index === 1, 'again: the same sentence once more');
await press(dlg, t('voice.calib.next'));
msg2({ type: 'calib.take', calib: 7, index: 2, seconds: 2.0, heard: null, pause: 0.1 });
check(textOf(dlg).includes(t('voice.calib.kept', { s: 2 })), 'kept, without what was heard (no engine)');
await press(dlg, t('voice.calib.toModels', { n: 3 }));
check(textOf(dlg).includes(t('voice.calib.modelsHint')), 'the models to compare');
await press(dlg, t('voice.calib.download', { mb: 575 }));
check(ws2().sent.at(-1).type === 'calib.download' && ws2().sent.at(-1).model === 'turbo', 'a missing model can be fetched');
msg2({ type: 'calib.download', calib: 7, model: 'turbo', got: 1, size: 4 });
check(textOf(dlg).includes(t('voice.calib.downloading', { p: 25 })), 'its progress shows');
await press(dlg, t('voice.calib.measure'));
check(ws2().sent.at(-1).type === 'calib.analyze' && JSON.stringify(ws2().sent.at(-1).models) === '["small"]', 'measure: with the installed models ticked');
msg2({ type: 'calib.progress', calib: 7, step: 'model:small', done: 2, total: 3 });
msg2({ type: 'calib.report', calib: 6, report: { proposals: [] } });  // an old measuring's, ending late
check(textOf(dlg).includes(t('voice.calib.measuring')), "another calibration's report is not this one's");
check(textOf(dlg).includes(`${t('voice.calib.stepModel', { model: 'small' })}: 2/3`), 'progress shows');
msg2({ type: 'calib.report', calib: 7, report: {
  sentences: [{ index: 0, text: 'Satz eins.', heard: 'Satz eins', errors: 0, language: 'de', expected: 'de' }],
  models: [{ model: 'small', errors: 0.12, per6s: 1.3 }],
  microphone: { noise: -90, speech: -22, clipped: 0, advice: ['good'] },
  pause: { longest: 0.8, current: '2', proposed: '1.2' },
  vocabulary: { tried: ['WMS-1234'], helped: ['WMS-1234'], errors_before: 0.12, errors_after: 0.05 },
  language: { wrong: [], current: 'auto' },
  proposals: [{ key: 'voiceSilence', value: '1.2', ticked: true }, { key: 'voiceVocabulary', value: 'WMS, WMS-1234', add: ['WMS-1234'], ticked: true },
    { key: 'voiceModel', value: 'turbo', ticked: false }] } });
check(textOf(dlg).includes(t('voice.calib.pSilence', { s: '1,2', now: '2' })) && textOf(dlg).includes(t('voice.calib.pVocabulary', { words: 'WMS-1234' }))
  && textOf(dlg).includes(t('voice.calib.mic.good')), 'the report: proposals, microphone');
await press(dlg, t('voice.calib.apply'));
check(JSON.stringify(apis.at(-1)[2]) === JSON.stringify({ voiceSilence: '1.2', voiceVocabulary: 'WMS, WMS-1234' }) && !dlg.open, 'apply: the ticked ones, then closed');
check(ws2().sent.at(-1).type === 'calib.cancel', 'closing ends the calibration (its recordings are dropped)');

// ---- the review of 2026-12-20 ----
state2({ send: 'direct' });
msg2({ type: 'window', id: 3 });
sent.length = 0;
msg2({ type: 'result', id: 40, window: 4, raw: 'a', text: 'Für ein anderes Fenster.', language: 'de', seconds: 1, pending: false });
await settle();
check(sent.length === 0 && find('voice-preview').hidden, "another window's dictation: left alone");
ws2().sent.length = 0;
ws2().onopen();
for (const f of window.listeners.focus) f();
check(ws2().sent.filter((m) => m.type === 'active').length === 2, 'tells the server when it is in front: connected, focused');

// two dictations sent at once, each waiting for Claude: neither is lost, each to its own chat
const other = { title: { textContent: 'Anderer Chat' } };
openTabs.add(other);
msg2({ type: 'result', id: 41, window: 3, raw: 'b', text: 'Erstes.', language: 'de', seconds: 1, pending: true });
active = other;  // the user looks at another chat meanwhile
msg2({ type: 'result', id: 42, window: 3, raw: 'c', text: 'Zweites.', language: 'de', seconds: 1, pending: true });
msg2({ type: 'cleaned', id: 41, text: 'Erstes, geglättet.' });
msg2({ type: 'cleaned', id: 42, text: 'Zweites, geglättet.' });
await settle();
check(sent.length === 2 && sent[0][0] === tab && sent[0][1] === 'Erstes, geglättet.' && sent[1][0] === other
  && sent[1][1] === 'Zweites, geglättet.', 'both sent, each to the chat shown when it was dictated');
active = tab;

// the chat closed while Claude smoothed: the preview, not another chat
msg2({ type: 'result', id: 43, window: 3, raw: 'd', text: 'Zu spät.', language: 'de', seconds: 1, pending: true });
openTabs.delete(tab);
msg2({ type: 'cleaned', id: 43, text: 'Zu spät, geglättet.' });
await settle();
check(sent.length === 2 && !find('voice-preview').hidden && find('voice-text').value === 'Zu spät, geglättet.', 'its chat is gone: the preview');
openTabs.add(tab);
find('voice-text').onkeydown({ key: 'Escape', preventDefault() {}, stopPropagation() {} });

// switched off while one waits: nothing goes later
msg2({ type: 'result', id: 44, window: 3, raw: 'e', text: 'Nicht mehr.', language: 'de', seconds: 1, pending: true });
featureOn = false;
V.voiceSwitched();
runTimers(20);
await settle();
check(sent.length === 2, 'switched off: a waiting dictation is not sent after');
featureOn = true;
V.voiceSwitched();
state2({ send: 'preview' });
msg2({ type: 'window', id: 3 });

// the preview while its text is on the way (the CLI busy): locked; a dictation meanwhile waits
sent.length = 0;
msg2({ type: 'result', id: 45, window: 3, raw: 'f', text: 'Gesendet.', language: 'de', seconds: 1, pending: false });
let release;
sendGate = new Promise((r) => { release = r; });
find('voice-text').onkeydown({ key: 'Enter', shiftKey: false, ctrlKey: false, metaKey: false, isComposing: false, preventDefault() {}, stopPropagation() {} });
await settle();
check(find('voice-text').readOnly === true && find('voice-status').textContent === t('voice.sending'), 'sending: the field is locked');
msg2({ type: 'result', id: 46, window: 3, raw: 'g', text: 'Kam beim Senden.', language: 'de', seconds: 1, pending: false });
check(find('voice-text').value === 'Gesendet.', 'a dictation meanwhile is not added to what is being sent');
sendGate = null;
release();
await settle();
check(sent.length === 1 && sent[0][1] === 'Gesendet.' && !find('voice-preview').hidden && find('voice-text').value === 'Kam beim Senden.',
  'after: the one that came meanwhile in a preview of its own');
find('voice-text').onkeydown({ key: 'Escape', preventDefault() {}, stopPropagation() {} });

// Claude's version of an earlier piece, with a later one after it
msg2({ type: 'result', id: 47, window: 3, raw: 'h', text: 'Eins äh.', language: 'de', seconds: 1, pending: true });
msg2({ type: 'result', id: 48, window: 3, raw: 'i', text: 'Zwei.', language: 'de', seconds: 1, pending: true });
msg2({ type: 'cleaned', id: 47, text: 'Eins.' });
check(find('voice-text').value === 'Eins. Zwei.' && find('voice-status').textContent === t('voice.smoothing'), 'put in where it stands; still smoothing the second');
msg2({ type: 'cleaned', id: 48, text: 'Zwei, geglättet.' });
check(find('voice-text').value === 'Eins. Zwei, geglättet.', 'then the second');
find('voice-text').onkeydown({ key: 'Escape', preventDefault() {}, stopPropagation() {} });

// thrown away, but shown
msg2({ type: 'notice', code: 'nothing_heard', raw: 'Untertitel im Auftrag des ZDF', window: 3 });
check(toasts.at(-1) === t('voice.notice.nothing_heardHeard', { text: 'Untertitel im Auftrag des ZDF' }), 'noise dropped: what was heard is shown');
msg2({ type: 'notice', code: 'only_fillers', raw: 'Äh.', window: 3 });
check(toasts.at(-1) === t('voice.notice.only_fillersHeard', { text: 'Äh.' }), 'only fillers: shown too');

// the own sentences fit the setting
V.openCalibration();
const area3 = (function find(n) { if (n.tag === 'textarea') return n; for (const c of n.children || []) { const f = find(c); if (f) return f; } return null; })(dlg);
area3.value = Array.from({ length: 20 }, (_, i) => `${i} ${'x'.repeat(190)}`).join('\n');
ws2().sent.length = 0;
await press(dlg, t('voice.calib.begin'));
const own = ws2().sent.find((m) => m.type === 'calib.start').own;
check(own.join('\n').length <= 2000 && own.length === 10, 'own sentences: as many as the setting holds');
msg2({ type: 'calib.state', calib: 9, active: false });
check(textOf(dlg).includes(t('voice.calib.intro')) || dlg.open, "another calibration's end changes nothing here");
msg2({ type: 'calib.state', calib: 8, active: true, sentences, takes: [], expected: 0, model: 'small', models: [] });
msg2({ type: 'calib.state', calib: 8, active: false });
check(toasts.at(-1) === t('voice.calib.ended') && textOf(dlg).includes(t('voice.calib.intro')), 'ended at the server: said, back to the start');
dlg.close();

featureOn = false;
V.voiceSwitched();
check(ws2().closed, 'switched off: socket closed');
console.log(failed ? `FAILED ${failed}` : 'PASSED');
process.exit(failed ? 1 : 0);

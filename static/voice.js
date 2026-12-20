// Voice input in the window (the server's side is clida/voice): the core's events over
// /ws/voice/events, the microphone button of each chat (as the hotkey: tapped, held or toggled;
// right-click picks the microphone), the indicator while recording, and what follows a dictation:
// the preview, where the text is checked and edited, the same sending itself after a countdown, or
// sending at once (the setting voiceSend). Recording itself is the host bridge's (bridge/windows).
//
// app.js lends what it has (initVoice): api, toast, el, icon, activeTab, tabOpen, sendToChat,
// feature, keyLabel. It calls voiceSwitched() when the feature changes, micButton(tab) for each
// chat's header, labelVoice() after a language switch.
//
// The server knows this window by a number (its first event, "window"): a dictation is for the
// window whose button began it, or, from the hotkey, the one in front last ("active"); another
// window leaves it alone. A dictation sent at once goes to the chat shown when it was dictated.

import { t } from '/static/i18n.js';

let lent = null;
const voice = {
  state: null,  // the core's last state event (null: no connection)
  window: null,  // this window's number at the server
  socket: null,
  retry: 0,
  pressed: false,  // this window's button is held
  since: 0,  // when the recording began (for the timer)
  preview: null,  // { raw: [..], pieces: [{ id, text }], pending: Set of ids Claude still smooths }
  countdown: null,  // { left, timer } while the preview sends itself
  direct: new Map(),  // id -> { text, tab, timer }: sent at once, once Claude has smoothed it
  sending: false,  // the preview's text is on its way: the field is locked
  held: [],  // results that came while it was: they open a preview after
  staleTold: false,
  ui: null,
};
const COUNTDOWN = 3;  // seconds
const SMOOTH_WAIT = 5000;  // ms Enter waits for Claude's version before sending the text as it is
const DIRECT_WAIT = 40000;  // ms to wait for Claude's smoothing before sending without it

export function initVoice(deps) {
  lent = deps;
  build();
  document.addEventListener('keydown', escape, true);
  window.addEventListener('focus', active);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') active(); });
  setInterval(tick, 250);
}

// This window is in front: a dictation from the hotkey is for it.
function active() {
  if (document.hasFocus?.() !== false) send({ type: 'active' });
}

export const voiceState = () => voice.state;

// The feature was switched (or loaded): connect or let go.
export function voiceSwitched() {
  if (lent.feature('voice')) connect();
  else {
    voice.socket?.close();
    voice.socket = null;
    voice.state = null;
    for (const item of voice.direct.values()) clearTimeout(item.timer);
    voice.direct.clear();  // switched off: nothing is sent later
    voice.held = [];
    closePreview();
    paint();
  }
}

// ---- the events socket ---------------------------------------------------------------------

function connect() {
  if (voice.socket || !lent.feature('voice')) return;
  const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/voice/events`);
  voice.socket = socket;
  socket.onopen = () => {
    voice.retry = 0;
    active();
  };
  socket.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    handle(msg);
  };
  socket.onclose = () => {
    if (voice.socket !== socket) return;  // let go of on purpose
    voice.socket = null;
    voice.state = null;
    voice.window = null;
    voice.pressed = false;
    paint();
    if (lent.feature('voice')) setTimeout(connect, Math.min(10000, 500 * 2 ** voice.retry++));
  };
}

function send(msg) {
  if (voice.socket?.readyState === WebSocket.OPEN) voice.socket.send(JSON.stringify(msg));
}

// An event for another window (its button began the dictation): not this one's business.
const forOther = (msg) => msg.window != null && voice.window != null && msg.window !== voice.window;

function handle(msg) {
  switch (msg.type) {
    case 'window':
      voice.window = msg.id;
      break;
    case 'state': {
      const was = voice.state?.phase;
      voice.state = msg;
      if (msg.phase === 'recording' && was !== 'recording') voice.since = Date.now();
      paint();
      break;
    }
    case 'level':
      meter(msg.db);
      break;
    case 'result':
      if (!forOther(msg)) result(msg);
      break;
    case 'cleaned':
      if (voice.direct.has(msg.id)) sendDirect(msg.id, msg.text);
      else cleaned(msg);
      break;
    case 'error':
      lent.toast(msg.message);
      break;
    case 'notice':
      if (forOther(msg)) break;
      // Thrown away as noise or only fillers: what was heard is shown, nothing is lost unseen.
      lent.toast(msg.raw ? t(`voice.notice.${msg.code}Heard`, { text: short(msg.raw) }) : t(`voice.notice.${msg.code}`));
      break;
    case 'calib.state':
    case 'calib.take':
    case 'calib.progress':
    case 'calib.report':
    case 'calib.error':
    case 'calib.download':
      calibEvent(msg);
      break;
  }
}

// ---- the button ----------------------------------------------------------------------------

export function micButton() {
  const button = lent.el('button', 'icon-btn mic-btn f-voice');
  button.append(lent.icon('mic'));
  button.oncontextmenu = (ev) => {
    ev.preventDefault();
    micMenu(ev.clientX, ev.clientY);
  };
  button.onpointerdown = (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();  // no focus taken from the terminal
    button.setPointerCapture(ev.pointerId);
    press('down');
  };
  button.onpointerup = () => press('up');
  button.onpointercancel = () => press('up');
  button.onkeydown = (ev) => {
    if ((ev.key === ' ' || ev.key === 'Enter') && !ev.repeat) {
      ev.preventDefault();
      press('down');
    }
  };
  button.onkeyup = (ev) => {
    if (ev.key === ' ' || ev.key === 'Enter') {
      ev.preventDefault();
      press('up');
    }
  };
  paintButton(button);
  return button;
}

function press(state) {
  if (state === 'up') {
    if (voice.pressed) send({ type: 'button', state: 'up' });
    voice.pressed = false;
    return;
  }
  const s = voice.state;
  if (!s) {
    lent.toast(t('voice.offline'));
    return;
  }
  if (!s.bridge.connected) {
    startBridge();
    return;
  }
  if (!s.engine?.installed) {
    lent.toast(t('voice.engineMissing'));
    return;
  }
  if (s.engine?.stale && !voice.staleTold) {
    voice.staleTold = true;
    lent.toast(t('voice.engineStale'));  // it still works; once a connection
  }
  voice.pressed = true;
  send({ type: 'button', state: 'down' });
}

async function startBridge() {
  try {
    const answer = await lent.api('POST', '/api/voice/bridge');
    const said = { started: 'voice.bridgeStarting', recently: 'voice.bridgeStarting', not_built: 'voice.bridgeNotBuilt',
      off: 'voice.noBridge', error: 'voice.bridgeFailed' }[answer.started ? 'started' : answer.reason];
    if (said) lent.toast(t(said));
  } catch (e) {
    lent.toast(e.message);
  }
}

// Esc while recording drops the recording.
function escape(ev) {
  const phase = voice.state?.phase;
  if (ev.key !== 'Escape' || !(phase === 'recording' || phase === 'stopping')) return;
  ev.preventDefault();
  ev.stopPropagation();
  send({ type: 'cancel' });
  voice.pressed = false;
}

// ---- painting ------------------------------------------------------------------------------

function hotkeyLabel() {
  const key = voice.state?.hotkey;
  return key ? lent.keyLabel(key.replace(/\bwin\b/, 'cmd')) : '';
}

function buttonTitle() {
  const s = voice.state;
  if (!s) return t('voice.offline');
  if (!s.bridge.connected) return t('voice.bridgeOffline');
  if (!s.engine?.installed) return t('voice.engineMissing');
  const how = { toggle: 'voice.buttonToggle', hold: 'voice.buttonHold' }[s.mode] || 'voice.buttonAuto';
  return `${t(how, { key: hotkeyLabel() })}\n${t('voice.micUsed', { mic: micName() })}`;
}

const micName = () => voice.state?.bridge?.device || t('voice.micDefault');

function paintButton(button) {
  const s = voice.state;
  const phase = s?.phase || 'idle';
  button.classList.toggle('recording', phase === 'recording' || phase === 'stopping');
  button.classList.toggle('busy', phase === 'processing');
  button.classList.toggle('offline', !s?.bridge.connected || !s?.engine?.installed);
  button.title = buttonTitle();
  button.setAttribute('aria-label', button.title);
  button.setAttribute('aria-pressed', String(phase === 'recording'));
}

function paint() {
  for (const button of document.querySelectorAll('.mic-btn')) paintButton(button);
  const phase = voice.state?.phase || 'idle';
  const ui = voice.ui;
  ui.indicator.hidden = !['recording', 'stopping', 'processing'].includes(phase);
  ui.indicator.dataset.phase = phase;
  if (phase === 'recording') {
    const how = { toggle: 'voice.recordingToggle', hold: 'voice.recordingHold' }[voice.state.mode] || 'voice.recordingAuto';
    ui.label.textContent = t(how, { key: voice.state.source === 'button' ? t('voice.theButton') : hotkeyLabel() });
    ui.mic.textContent = micName();
  } else if (phase === 'stopping' || phase === 'processing') {
    ui.label.textContent = t('voice.processing');
    meter(-120);
  }
  ui.cancel.hidden = phase !== 'recording' && phase !== 'stopping';
  tick();
}

function meter(db) {
  const share = Math.max(0, Math.min(1, (db + 60) / 50));  // -60 dBFS empty, -10 full
  voice.ui.level.style.width = `${Math.round(share * 100)}%`;
}

function tick() {
  const ui = voice.ui;
  if (!ui) return;
  if (voice.state?.phase === 'recording') {
    const seconds = Math.floor((Date.now() - voice.since) / 1000);
    ui.time.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  } else ui.time.textContent = '';
  if (voice.preview) target();
}

export function labelVoice() {
  if (!voice.ui) return;
  const ui = voice.ui;
  ui.cancel.title = t('voice.cancel');
  ui.heading.textContent = t('voice.preview');
  ui.send.textContent = t('voice.send');
  ui.insert.textContent = t('voice.insert');
  ui.discard.textContent = t('voice.discard');
  ui.more.title = t('voice.more');
  ui.rawSummary.textContent = t('voice.original');
  ui.keys.textContent = t('voice.keys');
  paint();
  if (voice.preview) status();
}

// ---- the indicator and the preview, built once ---------------------------------------------

function build() {
  const { el, icon } = lent;
  const indicator = el('div', 'voice-indicator');
  indicator.hidden = true;
  indicator.setAttribute('role', 'status');
  const dot = el('span', 'voice-dot');
  const label = el('span', 'voice-label');
  const bar = el('span', 'voice-meter');
  const level = el('span', 'voice-level');
  bar.append(level);
  const time = el('span', 'voice-time');
  const mic = el('span', 'voice-mic');
  const cancel = el('button', 'icon-btn voice-cancel');
  cancel.append(icon('x'));
  cancel.onclick = () => send({ type: 'cancel' });
  indicator.append(dot, label, bar, time, mic, cancel);

  const preview = el('section', 'voice-preview');
  preview.hidden = true;
  preview.addEventListener('pointerdown', stopCountdown, true);  // a click: the user takes over
  preview.setAttribute('aria-labelledby', 'voice-preview-title');
  const head = el('header', 'voice-preview-head');
  const heading = el('h2', '');
  heading.id = 'voice-preview-title';
  const where = el('span', 'voice-target');
  const state = el('span', 'voice-status');
  head.append(heading, where, state);
  const area = el('textarea', 'voice-text');
  area.rows = 3;
  area.spellcheck = true;
  area.oninput = () => {
    grow(area);
    if (voice.preview) voice.preview.touched = true;  // edited: Claude's version no longer replaces it
    cancelWaiting();
  };
  area.onkeydown = previewKeys;
  const raw = el('details', 'voice-raw');
  const rawSummary = el('summary', '');
  const rawText = el('p', '');
  raw.append(rawSummary, rawText);
  const foot = el('footer', 'voice-preview-foot');
  const more = micButton();
  more.classList.add('voice-more');
  const keys = el('span', 'voice-keys');
  const discard = el('button', 'btn');
  discard.onclick = closePreview;
  const insert = el('button', 'btn');
  insert.onclick = () => deliver(false);
  const sendButton = el('button', 'btn primary');
  sendButton.onclick = () => deliver(true);
  foot.append(more, keys, discard, insert, sendButton);
  preview.append(head, area, raw, foot);

  const views = document.getElementById('views');
  views.append(indicator, preview);
  const mics = el('div', 'voice-mics');
  mics.hidden = true;
  mics.setAttribute('role', 'menu');
  document.addEventListener('pointerdown', (ev) => { if (!mics.hidden && !mics.contains(ev.target)) mics.hidden = true; }, true);
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && !mics.hidden) mics.hidden = true; }, true);

  document.body.append(mics);
  voice.ui = { indicator, label, level, time, mic, cancel, preview, heading, where, state, area, raw, rawSummary, rawText,
    more, keys, discard, insert, send: sendButton, mics };
  labelVoice();
}

function grow(area) {
  area.style.height = 'auto';
  area.style.height = `${Math.min(area.scrollHeight + 2, 320)}px`;
}

const short = (text) => (text.length > 80 ? `${text.slice(0, 79)}…` : text);

// A result, as the setting says: sent at once (once Claude smoothed it, when it does), or the preview,
// which with the countdown sends itself. Without a chat to send to, always the preview. Each dictation
// sent at once waits on its own and goes to the chat shown when it came: a second one meanwhile, or
// another chat shown by then, changes nothing.
function result(msg) {
  const how = voice.state?.send || 'preview';
  const previewOpen = voice.preview && !voice.ui.preview.hidden;
  const tab = lent.activeTab();
  if (how === 'direct' && tab && !previewOpen && !voice.sending) {
    const item = { text: msg.text, raw: msg.raw, tab, timer: null };
    voice.direct.set(msg.id, item);
    if (!msg.pending) {
      sendDirect(msg.id, msg.text);
      return;
    }
    item.timer = setTimeout(() => sendDirect(msg.id, null), DIRECT_WAIT);
    lent.toast(t('voice.smoothing'));
    return;
  }
  openPreview(msg);
  if (how === 'countdown' && !msg.pending) startCountdown();
}

// smoothed: Claude's version (null: none came, or none to trust: the text as it is).
async function sendDirect(id, smoothed) {
  const item = voice.direct.get(id);
  if (!item) return;
  clearTimeout(item.timer);
  voice.direct.delete(id);
  const text = smoothed || item.text;
  if (lent.tabOpen(item.tab) && (await lent.sendToChat(item.tab, text, { submit: true, show: false }))) {
    lent.toast(t('voice.sentDirect', { text: short(text) }));
    return;
  }
  openPreview({ id, raw: item.raw || text, text, pending: false });  // not sent (the chat closed, busy): nothing is lost
}

function startCountdown() {
  stopCountdown();
  const c = { left: COUNTDOWN, timer: null };
  voice.countdown = c;
  const step = () => {
    if (voice.countdown !== c) return;
    if (c.left <= 0) {
      voice.countdown = null;
      status();
      deliver(true);
      return;
    }
    status();
    c.timer = setTimeout(() => {
      c.left -= 1;
      step();
    }, 1000);
  };
  step();
}

function stopCountdown() {
  if (!voice.countdown) return;
  clearTimeout(voice.countdown.timer);
  voice.countdown = null;
  status();
}

// The microphones the bridge reports, to pick one (right-click on the button).
function micMenu(x, y) {
  const { el } = lent;
  const menu = voice.ui.mics;
  const devices = voice.state?.bridge?.devices || [];
  const current = voice.state?.bridge?.device || '';
  menu.replaceChildren(el('div', 'voice-mics-head', t('voice.micMenu')));
  if (!voice.state?.bridge?.connected) menu.append(el('div', 'voice-mics-none', t('voice.bridgeOffline')));
  for (const [value, name] of [['', t('voice.micDefault')], ...devices.map((d) => [d, d])]) {
    if (!voice.state?.bridge?.connected) break;
    const item = el('button', `voice-mics-item${value === current ? ' on' : ''}`, name);
    item.setAttribute('role', 'menuitemradio');
    item.setAttribute('aria-checked', String(value === current));
    item.onclick = async () => {
      menu.hidden = true;
      try {
        await lent.api('PUT', '/api/settings', { voiceMicrophone: value || null });
        lent.toast(t('voice.micChosen', { mic: name }));
      } catch (e) {
        lent.toast(e.message);
      }
    };
    menu.append(item);
  }
  menu.hidden = false;
  const box = menu.getBoundingClientRect ? menu.getBoundingClientRect() : { width: 0, height: 0 };
  menu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - box.width - 8))}px`;
  menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - box.height - 8))}px`;
}

// A result: the preview opens with its text; one open already gets it added (dictated in parts).
// While the preview's text is being sent, a result waits and opens a preview of its own after.
function openPreview(result) {
  if (voice.sending) {
    voice.held.push(result);
    return;
  }
  const ui = voice.ui;
  const open = voice.preview && !ui.preview.hidden;
  if (open) {
    const sep = ui.area.value && !/\s$/.test(ui.area.value) ? ' ' : '';
    ui.area.value += sep + result.text;
    voice.preview.raw.push(result.raw);
    voice.preview.pieces.push({ id: result.id, text: result.text });
  } else {
    ui.area.value = result.text;
    voice.preview = { raw: [result.raw], pieces: [{ id: result.id, text: result.text }], pending: new Set() };
  }
  if (result.pending) voice.preview.pending.add(result.id);
  voice.preview.note = null;
  ui.rawText.textContent = voice.preview.raw.join(' ');
  ui.preview.hidden = false;
  grow(ui.area);
  status();
  target();
  ui.area.focus();
  ui.area.setSelectionRange(ui.area.value.length, ui.area.value.length);
}

// Claude's version of a piece: put in for the piece's text when that still ends the field, as it
// came; once edited over, the user's text stands and the preview says so.
// A piece still as it came (not edited) is found where it stands, not only at the end: a later
// piece may follow it.
function cleaned(msg) {
  const held = voice.held.find((r) => r.id === msg.id);
  if (held) {  // came while the preview was being sent: it opens with Claude's version
    if (msg.text) held.text = msg.text;
    held.pending = false;
    return;
  }
  const preview = voice.preview;
  if (!preview) return;
  const piece = preview.pieces.find((p) => p.id === msg.id);
  if (!piece) return;
  const smoothedNow = preview.pending.delete(msg.id);
  const area = voice.ui.area;
  const at = pieceAt(preview, piece, area.value);
  if (msg.failed) preview.note = t('voice.smoothFailed', { why: msg.failed });
  else if (at >= 0 && !voice.sending) {
    area.value = area.value.slice(0, at) + msg.text + area.value.slice(at + piece.text.length);
    piece.text = msg.text;
    preview.note = t('voice.smoothed');
    grow(area);
  } else preview.note = t('voice.smoothedEdited');
  status();
  if (smoothedNow && !preview.pending.size && voice.waiting) {
    sendWaiting();  // Enter was pressed while Claude smoothed
    return;
  }
  if (smoothedNow && !preview.pending.size && voice.state?.send === 'countdown' && !voice.countdown && !preview.touched) {
    startCountdown();
  }
}

// Where a piece's text stands in the field, if as it came: after the pieces before it.
function pieceAt(preview, piece, value) {
  let from = 0;
  for (const p of preview.pieces) {
    const at = value.indexOf(p.text, from);
    if (at < 0) return -1;
    if (p === piece) return at;
    from = at + p.text.length;
  }
  return -1;
}

function status() {
  const preview = voice.preview;
  const counting = voice.countdown && t('voice.countdown', { n: voice.countdown.left });
  voice.ui.state.textContent = voice.sending ? t('voice.sending') : voice.waiting ? t('voice.sendWhenSmoothed')
    : preview?.pending?.size ? t('voice.smoothing') : counting || preview?.note || '';
}

// Which chat the text goes to: the one shown now.
function target() {
  const tab = lent.activeTab();
  const name = tab?.title?.textContent || '';
  voice.ui.where.textContent = tab ? t('voice.to', { chat: name }) : t('voice.noChat');
  voice.ui.send.disabled = voice.ui.insert.disabled = !tab;
}

function previewKeys(ev) {
  ev.stopPropagation();  // text, not the window's shortcuts
  if (ev.key !== 'Enter' && ev.key !== 'Escape') stopCountdown();  // typing: the user takes over
  if (ev.key === 'Escape') {
    ev.preventDefault();
    closePreview();
  } else if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) {
    ev.preventDefault();
    deliver(!(ev.ctrlKey || ev.metaKey));
  }
}

// Sent while Claude still smooths it (and the text was not edited): Claude's version goes, as soon as
// it is there, or after SMOOTH_WAIT the text as it is.
function deliver(submit) {
  const preview = voice.preview;
  if (voice.sending) return;
  if (preview?.pending?.size && !preview.touched && lent.activeTab()) {
    cancelWaiting();
    voice.waiting = { submit, timer: setTimeout(() => sendWaiting(), SMOOTH_WAIT) };
    status();
    return;
  }
  return deliverNow(submit);
}

function sendWaiting() {
  const waiting = voice.waiting;
  if (!waiting) return;
  clearTimeout(waiting.timer);
  voice.waiting = null;
  deliverNow(waiting.submit);
}

function cancelWaiting() {
  if (!voice.waiting) return;
  clearTimeout(voice.waiting.timer);
  voice.waiting = null;
  status();
}

// The field is locked while the text is on its way (the CLI may be busy for a while): what was sent
// is what was shown, and a dictation that comes meanwhile waits for its own preview.
async function deliverNow(submit) {
  const text = voice.ui.area.value.trim();
  if (!text) {
    closePreview();
    return;
  }
  const tab = lent.activeTab();
  if (!tab) {
    lent.toast(t('voice.noChat'));
    return;
  }
  const button = submit ? voice.ui.send : voice.ui.insert;
  voice.sending = true;
  voice.ui.area.readOnly = true;
  status();
  let sent = false;
  try {
    sent = await lent.sendToChat(tab, text, { submit, show: true, button });
  } finally {
    voice.sending = false;
    voice.ui.area.readOnly = false;
  }
  if (sent) closePreview();
  else status();
  const held = voice.held;
  voice.held = [];
  for (const result of held) openPreview(result);
}

function closePreview() {
  stopCountdown();
  cancelWaiting();
  voice.preview = null;
  if (!voice.ui) return;
  voice.ui.preview.hidden = true;
  voice.ui.area.value = '';
  voice.ui.raw.open = false;
}


// ---- calibration (clida/voice/calibrate.py) -------------------------------------------------
// The user reads sentences CLIDA knows; CLIDA measures the microphone, the pauses, the words whisper
// gets wrong, the language and each installed model, and proposes settings to tick. Steps: own
// sentences, reading one by one, the models to compare, the measuring, the report.

// id: the server's number for this window's calibration (from its first calib.state); events of
// another one (an old measuring that ends late) are not this one's.
const calib = { dialog: null, id: null, state: null, index: 0, takes: {}, report: null, step: 'intro', progress: null, downloads: {} };
const OWN_MAX = 2000;  // characters of the setting voiceOwnSentences

export function openCalibration() {
  const s = voice.state;
  if (!s?.bridge?.connected) return lent.toast(t('voice.bridgeOffline'));
  if (!s.engine?.installed) return lent.toast(t('voice.engineMissing'));
  if (!calib.dialog) buildCalibration();
  Object.assign(calib, { id: null, state: null, index: 0, takes: {}, report: null, step: 'intro', progress: null, downloads: {} });
  renderCalibration();
  calib.dialog.showModal();
}

function buildCalibration() {
  const dialog = lent.el('dialog', 'dialog settings voice-calib');
  dialog.addEventListener('close', () => send({ type: 'calib.cancel' }));
  document.body.append(dialog);
  calib.dialog = dialog;
}

function calibEvent(msg) {
  if (!calib.dialog?.open) return;
  if (msg.type === 'calib.state' && msg.active && calib.step === 'starting' && calib.id == null) calib.id = msg.calib;
  if (msg.calib !== calib.id) return;
  if (msg.type === 'calib.state') {
    if (!msg.active) {  // ended at the server: left alone too long, or voice switched off
      lent.toast(t('voice.calib.ended'));
      Object.assign(calib, { id: null, state: null, takes: {}, step: 'intro' });
      renderCalibration();
      return;
    }
    calib.state = msg;
    if (calib.step === 'starting') calib.step = 'read';
  } else if (msg.type === 'calib.take') {
    calib.takes[msg.index] = msg;
  } else if (msg.type === 'calib.progress') {
    calib.progress = msg;
  } else if (msg.type === 'calib.report') {
    calib.report = msg.report;
    calib.step = 'report';
  } else if (msg.type === 'calib.error') {
    lent.toast(msg.code === 'nothing' ? t('voice.calib.nothing') : msg.code === 'busy' ? t('voice.calib.busy')
      : `${t('voice.calib.failed')} ${msg.message || ''}`);
    if (calib.step === 'measuring') calib.step = 'models';
  } else if (msg.type === 'calib.download') {
    calib.downloads[msg.model] = msg.got >= msg.size ? 'done' : Math.round((msg.got / msg.size) * 100);
  }
  renderCalibration();
}

function renderCalibration() {
  const { el } = lent;
  const d = calib.dialog;
  const head = el('h2', '', t('voice.calib.title'));
  const body = el('div', 'voice-calib-body');
  const foot = el('div', 'dialog-actions');
  const button = (text, primary, onclick) => {
    const b = el('button', primary ? 'btn primary' : 'btn', text);
    b.onclick = onclick;
    foot.append(b);
    return b;
  };
  const close = () => d.close();

  if (calib.step === 'intro' || calib.step === 'starting') {
    body.append(el('p', 'settings-hint', t('voice.calib.intro')));
    const label = el('label', '', t('voice.calib.own'));
    const area = el('textarea', 'settings-area');
    area.rows = 4;
    area.placeholder = t('voice.calib.ownPlaceholder');
    area.value = lent.setting('voiceOwnSentences') || '';
    area.onkeydown = (ev) => ev.stopPropagation();
    body.append(label, area);
    button(t('cancel'), false, close);
    button(t('voice.calib.begin'), true, async () => {
      const own = [];
      for (const line of area.value.split('\n').map((l) => l.trim().slice(0, 200)).filter(Boolean).slice(0, 20)) {
        if ([...own, line].join('\n').length > OWN_MAX) break;  // as much as the setting holds
        own.push(line);
      }
      try {
        await lent.api('PUT', '/api/settings', { voiceOwnSentences: own.join('\n') || null });
      } catch { /* the sentences still go along; only not kept for next time */ }
      calib.step = 'starting';
      calib.id = null;
      send({ type: 'calib.start', own });
      send({ type: 'calib.expect', index: 0 });
    });
  } else if (calib.step === 'read' && calib.state) {
    const sentences = calib.state.sentences;
    const i = calib.index;
    const sentence = sentences[i];
    body.append(el('p', 'voice-calib-count', t('voice.calib.count', { n: i + 1, of: sentences.length })));
    body.append(el('p', 'voice-calib-sentence', sentence.text));
    if (sentence.pause) body.append(el('p', 'settings-hint', t('voice.calib.pauseHint')));
    const how = el('div', 'voice-calib-how');
    const mic = micButton();
    how.append(mic, el('span', 'settings-hint', t('voice.calib.how', { key: hotkeyLabel() })));
    body.append(how);
    const take = calib.takes[i];
    if (take) {
      body.append(el('p', 'voice-calib-heard', take.heard == null ? t('voice.calib.kept', { s: take.seconds })
        : t('voice.calib.heard', { s: take.seconds, text: take.heard || '…' })));
    }
    button(t('cancel'), false, close);
    if (i > 0) button(t('voice.calib.back'), false, () => go(i - 1));
    if (take) button(t('voice.calib.again'), false, () => go(i));
    const done = Object.keys(calib.takes).length;
    if (i < sentences.length - 1) button(take ? t('voice.calib.next') : t('voice.calib.skip'), !!take, () => go(i + 1));
    if (done >= 3) button(t('voice.calib.toModels', { n: done }), i === sentences.length - 1, () => { calib.step = 'models'; renderCalibration(); });
  } else if (calib.step === 'models') {
    body.append(el('p', 'settings-hint', t('voice.calib.modelsHint')));
    const current = calib.state?.model;
    const boxes = [];
    for (const m of calib.state?.models || []) {
      const row = el('label', 'voice-calib-model');
      const box = el('input');
      box.type = 'checkbox';
      box.value = m.name;
      box.checked = m.installed;
      box.disabled = !m.installed || m.name === current;
      if (m.name === current) box.checked = true;
      row.append(box, ` ${t(`voice.model.${m.name}`)}`);
      if (m.name === current) row.append(el('span', 'settings-badge', t('voice.calib.inUse')));
      if (!m.installed) {
        const state = calib.downloads[m.name];
        if (state === undefined) {
          const get = el('button', 'btn', t('voice.calib.download', { mb: Math.round(m.size / 1e6) }));
          get.onclick = (ev) => {
            ev.preventDefault();
            calib.downloads[m.name] = 0;
            send({ type: 'calib.download', model: m.name });
            renderCalibration();
          };
          row.append(' ', get);
        } else if (state !== 'done') {
          row.append(el('span', 'settings-hint', ` ${t('voice.calib.downloading', { p: state })}`));
        }
      }
      boxes.push(box);
      body.append(row);
    }
    button(t('voice.calib.back'), false, () => { calib.step = 'read'; renderCalibration(); });
    button(t('voice.calib.measure'), true, () => {
      calib.step = 'measuring';
      calib.progress = null;
      send({ type: 'calib.analyze', models: boxes.filter((b) => b.checked).map((b) => b.value) });
      renderCalibration();
    });
  } else if (calib.step === 'measuring') {
    const p = calib.progress;
    const what = !p ? '' : p.step === 'vocabulary' ? t('voice.calib.stepVocabulary')
      : t('voice.calib.stepModel', { model: p.step.split(':')[1] });
    body.append(el('p', '', t('voice.calib.measuring')));
    if (p) body.append(el('p', 'settings-hint', `${what}: ${p.done}/${p.total}`));
    button(t('cancel'), false, close);
  } else if (calib.step === 'report' && calib.report) {
    renderReport(body, button, close);
  }
  d.replaceChildren(head, body, foot);
}

function go(index) {
  calib.index = index;
  send({ type: 'calib.expect', index });
  renderCalibration();
}

function renderReport(body, button, close) {
  const { el } = lent;
  const r = calib.report;
  const pct = (x) => `${Math.round(x * 1000) / 10} %`;
  const section = (title) => {
    const s = el('section', 'voice-calib-section');
    s.append(el('h3', '', title));
    body.append(s);
    return s;
  };
  const ticks = [];
  const proposals = section(t('voice.calib.proposals'));
  if (!r.proposals.length) proposals.append(el('p', 'settings-hint', t('voice.calib.noProposals')));
  for (const p of r.proposals) {
    const row = el('label', 'voice-calib-proposal');
    const box = el('input');
    box.type = 'checkbox';
    box.checked = p.ticked;
    ticks.push([box, p]);
    const text = p.key === 'voiceVocabulary' ? t('voice.calib.pVocabulary', { words: p.add.join(', ') })
      : p.key === 'voiceSilence' ? t('voice.calib.pSilence', { s: p.value.replace('.', ','), now: r.pause.current.replace('.', ',') })
        : p.key === 'voiceModel' ? t('voice.calib.pModel', { model: p.value })
          : t('voice.calib.pLanguage');
    row.append(box, ` ${text}`);
    proposals.append(row);
  }

  const mic = section(t('voice.calib.microphone'));
  mic.append(el('p', '', t('voice.calib.levels', { noise: r.microphone.noise, speech: r.microphone.speech })));
  for (const code of r.microphone.advice || []) mic.append(el('p', 'settings-hint', t(`voice.calib.mic.${code}`)));

  const pause = section(t('voice.calib.pause'));
  pause.append(el('p', '', t('voice.calib.pauseFound', { s: String(r.pause.longest).replace('.', ',') })));
  if (r.pause.beyond) pause.append(el('p', 'settings-hint', t('voice.calib.pauseBeyond')));

  const words = section(t('voice.calib.words'));
  words.append(el('p', '', r.vocabulary.tried.length
    ? t('voice.calib.wordsTried', { tried: r.vocabulary.tried.join(', '), helped: r.vocabulary.helped.join(', ') || '–',
      before: pct(r.vocabulary.errors_before), after: pct(r.vocabulary.errors_after) })
    : t('voice.calib.wordsNone')));

  const models = section(t('voice.calib.models'));
  const table = el('table', 'voice-calib-table');
  const headRow = el('tr');
  for (const h of [t('settings.voiceModel'), t('voice.calib.errors'), t('voice.calib.per6s')]) headRow.append(el('th', '', h));
  table.append(headRow);
  for (const m of r.models) {
    const row = el('tr');
    row.append(el('td', '', m.model), el('td', '', pct(m.errors)), el('td', '', `${String(m.per6s).replace('.', ',')} s`));
    table.append(row);
  }
  models.append(table);
  if (r.language.wrong.length) models.append(el('p', 'settings-hint', t('voice.calib.languageWrong', { n: r.language.wrong.length })));

  const heard = section(t('voice.calib.sentences'));
  for (const s of r.sentences) {
    const item = el('div', `voice-calib-pair${s.errors ? ' wrong' : ''}`);
    item.append(el('div', '', s.text), el('div', 'settings-hint', s.heard || '…'));
    heard.append(item);
  }

  button(t('close'), false, close);
  button(t('voice.calib.apply'), true, async () => {
    const changes = {};
    for (const [box, p] of ticks) if (box.checked) changes[p.key] = p.value;
    if (Object.keys(changes).length) {
      try {
        await lent.api('PUT', '/api/settings', changes);
        lent.toast(t('voice.calib.applied'));
      } catch (e) {
        lent.toast(e.message);
        return;
      }
    }
    close();
  });
}

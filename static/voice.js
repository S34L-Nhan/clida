// Voice input in the window (the server's side is clida/voice): the core's events over
// /ws/voice/events, the microphone button of each chat (as the hotkey: tapped, held or toggled;
// right-click picks the microphone), the indicator while recording, and what follows a dictation:
// the preview, where the text is checked and edited, the same sending itself after a countdown, or
// sending at once (the setting voiceSend). Recording itself is the host bridge's (bridge/windows).
//
// app.js lends what it has (initVoice): api, toast, el, icon, activeTab, sendToChat, feature,
// keyLabel. It calls voiceSwitched() when the feature changes, micButton(tab) for each chat's
// header, labelVoice() after a language switch.

import { t } from '/static/i18n.js';

let lent = null;
const voice = {
  state: null,  // the core's last state event (null: no connection)
  socket: null,
  retry: 0,
  pressed: false,  // this window's button is held
  since: 0,  // when the recording began (for the timer)
  preview: null,  // { id, raw: [..], pieces: [{ id, text }], pending }
  countdown: null,  // { left, timer } while the preview sends itself
  direct: null,  // { id, text, timer }: sent at once, once Claude has smoothed it
  ui: null,
};
const COUNTDOWN = 3;  // seconds
const SMOOTH_WAIT = 5000;  // ms Enter waits for Claude's version before sending the text as it is
const DIRECT_WAIT = 40000;  // ms to wait for Claude's smoothing before sending without it

export function initVoice(deps) {
  lent = deps;
  build();
  document.addEventListener('keydown', escape, true);
  setInterval(tick, 250);
}

export const voiceState = () => voice.state;

// The feature was switched (or loaded): connect or let go.
export function voiceSwitched() {
  if (lent.feature('voice')) connect();
  else {
    voice.socket?.close();
    voice.socket = null;
    voice.state = null;
    closePreview();
    paint();
  }
}

// ---- the events socket ---------------------------------------------------------------------

function connect() {
  if (voice.socket || !lent.feature('voice')) return;
  const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/voice/events`);
  voice.socket = socket;
  socket.onopen = () => { voice.retry = 0; };
  socket.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    handle(msg);
  };
  socket.onclose = () => {
    if (voice.socket !== socket) return;  // let go of on purpose
    voice.socket = null;
    voice.state = null;
    voice.pressed = false;
    paint();
    if (lent.feature('voice')) setTimeout(connect, Math.min(10000, 500 * 2 ** voice.retry++));
  };
}

function send(msg) {
  if (voice.socket?.readyState === WebSocket.OPEN) voice.socket.send(JSON.stringify(msg));
}

function handle(msg) {
  switch (msg.type) {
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
      result(msg);
      break;
    case 'cleaned':
      if (voice.direct?.id === msg.id) sendDirect(msg.text || voice.direct.text);
      else cleaned(msg);
      break;
    case 'error':
      lent.toast(msg.message);
      break;
    case 'notice':
      lent.toast(t(`voice.notice.${msg.code}`));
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

// A result, as the setting says: sent at once (once Claude smoothed it, when it does), or the preview,
// which with the countdown sends itself. Without a chat to send to, always the preview.
function result(msg) {
  const how = voice.state?.send || 'preview';
  const previewOpen = voice.preview && !voice.ui.preview.hidden;
  if (how === 'direct' && lent.activeTab() && !previewOpen) {
    clearTimeout(voice.direct?.timer);
    if (!msg.pending) {
      voice.direct = { id: msg.id, text: msg.text };
      sendDirect(msg.text);
      return;
    }
    voice.direct = { id: msg.id, text: msg.text, timer: setTimeout(() => sendDirect(msg.text), DIRECT_WAIT) };
    lent.toast(t('voice.smoothing'));
    return;
  }
  openPreview(msg);
  if (how === 'countdown' && !msg.pending) startCountdown();
}

async function sendDirect(text) {
  const direct = voice.direct;
  if (!direct) return;
  clearTimeout(direct.timer);
  voice.direct = null;
  const tab = lent.activeTab();
  if (tab && (await lent.sendToChat(tab, text, { submit: true, show: false }))) {
    lent.toast(t('voice.sentDirect', { text: text.length > 80 ? `${text.slice(0, 79)}…` : text }));
    return;
  }
  openPreview({ id: direct.id, raw: text, text, pending: false });  // not sent: nothing is lost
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
function openPreview(result) {
  const ui = voice.ui;
  const open = voice.preview && !ui.preview.hidden;
  if (open) {
    const sep = ui.area.value && !/\s$/.test(ui.area.value) ? ' ' : '';
    ui.area.value += sep + result.text;
    voice.preview.raw.push(result.raw);
    voice.preview.pieces.push({ id: result.id, text: result.text });
  } else {
    ui.area.value = result.text;
    voice.preview = { raw: [result.raw], pieces: [{ id: result.id, text: result.text }] };
  }
  voice.preview.pending = result.pending ? result.id : null;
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
function cleaned(msg) {
  const preview = voice.preview;
  if (!preview) return;
  const piece = preview.pieces.find((p) => p.id === msg.id);
  if (!piece) return;
  const smoothedNow = preview.pending === msg.id;
  if (smoothedNow) preview.pending = null;
  const area = voice.ui.area;
  if (msg.failed) preview.note = t('voice.smoothFailed', { why: msg.failed });
  else if (area.value.endsWith(piece.text)) {
    area.value = area.value.slice(0, area.value.length - piece.text.length) + msg.text;
    piece.text = msg.text;
    preview.note = t('voice.smoothed');
    grow(area);
  } else preview.note = t('voice.smoothedEdited');
  status();
  if (smoothedNow && voice.waiting) {
    sendWaiting();  // Enter was pressed while Claude smoothed
    return;
  }
  if (smoothedNow && voice.state?.send === 'countdown' && !voice.countdown && !preview.touched) startCountdown();
}

function status() {
  const preview = voice.preview;
  const counting = voice.countdown && t('voice.countdown', { n: voice.countdown.left });
  voice.ui.state.textContent = voice.waiting ? t('voice.sendWhenSmoothed')
    : preview?.pending ? t('voice.smoothing') : counting || preview?.note || '';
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
  if (preview?.pending && !preview.touched && lent.activeTab()) {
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
  if (await lent.sendToChat(tab, text, { submit, show: true, button })) closePreview();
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

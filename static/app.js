import { Terminal } from '/vendor/xterm.mjs';
import { FitAddon } from '/vendor/addon-fit.mjs';
import { WebLinksAddon } from '/vendor/addon-web-links.mjs';
import { marked } from '/vendor/marked.esm.js';
import DOMPurify from '/vendor/purify.es.mjs';
import hljs from '/vendor/highlight.mjs';
import { htmlToMarkdown } from '/static/paste.js';
import { LANGUAGES, language, locale, setLanguage, t } from '/static/i18n.js';
import { initVoice, labelVoice, micButton, openCalibration, voiceState, voiceSwitched } from '/static/voice.js';

const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};

const ICONS = {
  panel: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/></svg>',
  add: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5.5v13M5.5 12h13"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/></svg>',
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  folderPlus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10.5v5M9.5 13h5"/></svg>',
  wand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20l9.5-9.5"/><path d="M16 3.5l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1z"/><path d="M20 13.5v3M18.5 15h3"/><path d="M8.5 3.5v3M7 5h3"/></svg>',
  chevronRight: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>',
  chevronLeft: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>',
  home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 11l8-6.5 8 6.5"/><path d="M6 9.5V20h12V9.5"/><rect x="9.5" y="13" width="5" height="4.5" rx="0.6"/></svg>',
  chevronDown: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
  archive: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8M10 12h4"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>',
  restore: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12a8 8 0 1 0 2.3-5.7"/><path d="M4 5v5h5"/></svg>',
  pencil: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/></svg>',
  note: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h14v10l-6 6H5z"/><path d="M13 20v-6h6"/><path d="M8.5 9h7M8.5 12.5h4"/></svg>',
  memory: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 3h6v3H9zM9 11h6M9 15h4"/></svg>',
  paperclip: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5l-8.6 8.6a5 5 0 0 1-7.1-7.1l8.6-8.6a3.3 3.3 0 0 1 4.7 4.7l-8.6 8.6a1.7 1.7 0 0 1-2.4-2.4l7.9-7.9"/></svg>',
  refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/></svg>',
  copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M10.1 5.0L10.7 2.5L13.3 2.5L13.9 5.0L15.6 5.8L17.8 4.3L19.7 6.2L18.2 8.4L19.0 10.1L21.5 10.7L21.5 13.3L19.0 13.9L18.2 15.6L19.7 17.8L17.8 19.7L15.6 18.2L13.9 19.0L13.3 21.5L10.7 21.5L10.1 19.0L8.4 18.2L6.2 19.7L4.3 17.8L5.8 15.6L5.0 13.9L2.5 13.3L2.5 10.7L5.0 10.1L5.8 8.4L4.3 6.2L6.2 4.3L8.4 5.8z"/><circle cx="12" cy="12" r="3"/></svg>',
  branch: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10M18 9c0 5-7 4-11.4 8.6"/></svg>',
  file: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/></svg>',
  tree: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3.5" width="6" height="5" rx="1"/><rect x="13" y="10" width="7" height="4.5" rx="1"/><rect x="13" y="16" width="7" height="4.5" rx="1"/><path d="M7 8.5v10h6M7 12.3h6"/></svg>',
  list: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1" fill="currentColor"/><circle cx="4.5" cy="12" r="1" fill="currentColor"/><circle cx="4.5" cy="18" r="1" fill="currentColor"/></svg>',
  comment: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 5h16v11H10l-5 4v-4H4z"/></svg>',
  fork: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="5" r="2"/><circle cx="18" cy="5" r="2"/><circle cx="12" cy="19" r="2"/><path d="M6 7v1.5a3 3 0 0 0 3 3h6a3 3 0 0 0 3-3V7M12 11.5V17"/></svg>',
  width: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 4v16M20 4v16M8 12h8M10.5 9.5L8 12l2.5 2.5M13.5 9.5L16 12l-2.5 2.5"/></svg>',
};
const icon = (name) => {
  const span = el('span');
  span.innerHTML = ICONS[name];
  return span.firstChild;
};

// On a Mac the app shortcuts use Cmd, and Ctrl+C / Ctrl+V belong to the CLI (interrupt, image paste).
const MAC = /Mac|iPhone|iPad/.test(navigator.userAgentData?.platform || navigator.platform || '');
const MONO = '"Cascadia Mono", "Cascadia Code", Consolas, "SF Mono", Menlo, Monaco, "DejaVu Sans Mono", monospace';
const HISTORY_WINDOW = 400;
// Text width slider 0..100: 0 = narrowest, 50 = the classic 800px column, 100 = full width.
const HISTORY_WIDTH = { min: 480, normal: 800, start: 50 };
const DAY = 864e5;
const DATE_FORMATS = {};

// Date formats of the current language, made once per language.
function dates() {
  DATE_FORMATS[locale()] ||= {
    month: new Intl.DateTimeFormat(locale(), { month: 'long', year: 'numeric' }),
    short: new Intl.DateTimeFormat(locale(), { day: 'numeric', month: 'short' }),
    clock: new Intl.DateTimeFormat(locale(), { hour: '2-digit', minute: '2-digit' }),
    day: new Intl.DateTimeFormat(locale(), { day: 'numeric', month: 'short', year: 'numeric' }),
    long: new Intl.DateTimeFormat(locale(), { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }),
    weekday: new Intl.DateTimeFormat(locale(), { weekday: 'short' }),
  };
  return DATE_FORMATS[locale()];
}

const money = (usd) => new Intl.NumberFormat(locale(), { style: 'currency', currency: 'USD', maximumFractionDigits: usd < 1 ? 3 : 2 }).format(usd);
const count = (n) => new Intl.NumberFormat(locale(), { notation: 'compact', maximumFractionDigits: 1 }).format(n);

const quote = (text) => t('quoted', { text });

// t() for a text with elements in it: each {placeholder} named in nodes is put in as that node.
function textWith(key, nodes) {
  const used = new Set();
  return t(key).split(/(\{\w+\})/).filter(Boolean).map((part) => {
    const node = /^\{\w+\}$/.test(part) && nodes[part.slice(1, -1)];
    if (!node) return part;
    if (used.has(node)) return node.cloneNode(true);  // a node stands in one place only
    used.add(node);
    return node;
  });
}

const state = {
  sessions: [],
  byId: new Map(),
  terminals: new Map(),   // terminal id -> status row
  bySession: new Map(),   // session id -> running terminal row
  external: new Map(),    // session id -> CLI running outside CLIDA
  lastStatus: new Map(),  // terminal id -> previous status, to notice "finished"
  attention: new Set(),   // terminal ids that finished or need input while unseen
  hits: { query: '', map: new Map() },  // chats whose messages match the search (see searchMessages)
  hitsSeq: 0,
  statusSeq: 0,     // the server's number of the status shown (see newerStatus)
  statusBoot: null,
  notices: new Map(),     // terminal id -> its system notification, closed once the tab is seen
  tabs: [],
  active: null,
  home: '',
  renaming: false,
  folders: [],
  dragging: null,   // session id while a chat is dragged
  menu: null,       // open context menu
  sessionsSeq: 0,   // numbers sidebar loads, so a late answer cannot undo a newer state
  tabPress: null,   // pressed or dragged tab (see tabPointerDown)
  tabSettle: null,  // a dropped tab still gliding into its slot
  attachTarget: null, // tab whose paperclip opened the file picker
  answer: null,     // resolves the question in the ask dialog
  online: true,
};

const store = {
  get(key, fallback) {
    try {
      const value = localStorage.getItem('desk.' + key);
      return value == null ? fallback : JSON.parse(value);
    } catch { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem('desk.' + key, JSON.stringify(value)); } catch { /* storage unavailable */ }
  },
  remove(key) {
    try { localStorage.removeItem('desk.' + key); } catch { /* storage unavailable */ }
  },
};

DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A') {
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noopener noreferrer');
  }
});
// Transcripts can quote anything (web pages, tool output), so no styles or form controls either.
// SANITIZE_NAMED_PROPS prefixes id and name, so an id="toast" in a message cannot hijack the app's own.
const PURIFY = {
  FORBID_TAGS: ['style', 'form', 'input', 'button', 'textarea', 'select'], FORBID_ATTR: ['style'],
  SANITIZE_NAMED_PROPS: true,
};
const markdown = (text) => DOMPurify.sanitize(marked.parse(text), PURIFY);
hljs.registerAliases(['mysql', 'mariadb', 'pgsql', 'postgres', 'postgresql', 'sqlite', 'tsql', 'plsql'], { languageName: 'sql' });

function renderMarkdown(node, text) {
  node.innerHTML = markdown(text);
  for (const pre of node.querySelectorAll('pre')) enhanceCodeBlock(pre);
}

function enhanceCodeBlock(pre) {
  const code = pre.querySelector('code');
  if (!code) return;
  const lang = [...code.classList].find((c) => c.startsWith('language-'))?.slice('language-'.length) || '';
  if (lang && hljs.getLanguage(lang)) hljs.highlightElement(code);
  const box = el('div', 'codeblock');
  const bar = el('div', 'codeblock-bar');
  const copy = el('button', 'codeblock-copy');
  copy.type = 'button';
  copy.title = t('copy.title');
  copy.append(icon('copy'), el('span', '', t('copy')));
  copy.onclick = () => copyText(code.textContent.replace(/\n$/, ''), copy);
  bar.append(el('span', 'codeblock-lang', lang || 'code'), copy);
  pre.replaceWith(box);
  box.append(bar, pre);
}

// True if the text got there: without the window's focus a browser refuses both ways.
async function writeClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = el('textarea');
    area.value = text;
    document.body.append(area);
    area.select();
    const done = document.execCommand('copy');
    area.remove();
    return done;
  }
}

async function copyText(text, button) {
  await writeClipboard(text);
  button.replaceChildren(icon('check'), el('span', '', t('copied')));
  button.classList.add('done');
  clearTimeout(button.resetTimer);
  button.resetTimer = setTimeout(() => {
    button.replaceChildren(icon('copy'), el('span', '', t('copy')));
    button.classList.remove('done');
  }, 1500);
}

function historyWidthCss(value) {
  const { min, normal } = HISTORY_WIDTH;
  if (value <= 50) return `${Math.round(min + (normal - min) * value / 50)}px`;
  return `calc(${normal}px + (100% - ${normal}px) * ${((value - 50) / 50).toFixed(3)})`;
}

function setHistoryWidth(value) {
  document.documentElement.style.setProperty('--history-width', historyWidthCss(value));
  store.set('historyWidth', value);
  for (const tab of state.tabs) tab.widthRange.value = String(value);
}

// A 404 for an unknown route: the server runs older code than this page. Servers from before the
// language setting send only this German text.
const staleServer = (status, data) => status === 404 && (data?.code === 'no_route' || data?.error === 'Nicht gefunden');

// This window, for the server: an open window reloads by itself after a restart, so `clida restart`
// opens a new one only when none is open. Closing the window says so (see wire).
const WINDOW_ID = [...crypto.getRandomValues(new Uint8Array(8))].map((b) => b.toString(16).padStart(2, '0')).join('');

// timeout (ms): give up on an answer that does not come, as WSL's localhost relay can hang.
// signal: to call a request off that is no longer needed.
async function api(method, path, body, { timeout = 0, signal = null } = {}) {
  const res = await fetch(path, {
    method,
    headers: { 'X-Clida-Window': WINDOW_ID, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
    signal: signal || (timeout && AbortSignal.timeout ? AbortSignal.timeout(timeout) : undefined),  // Chrome 103+
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const off = data?.code === 'feature_off';
    // The window thought it on: its switches are stale. Several refusals at once load them once.
    if (off && Date.now() - (state.settingsTried || 0) > 2000) reloadSettings();
    const err = new Error(staleServer(res.status, data) ? t('restartNeeded')
      : off && data.feature ? t('feat.refused', { name: t(`feat.${data.feature}`) }) : data?.error || `HTTP ${res.status}`);
    err.status = res.status;
    err.code = data?.code;
    throw err;
  }
  return data;
}

let toastTimer;
function toast(message) {
  const box = $('#toast');
  box.textContent = message;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 5000);
}

// ---- data ---------------------------------------------------------------------------------

function applyStatus(data) {
  if (data.boot) {
    state.boot ||= data.boot;
    if (data.boot !== state.boot) reloadSafely();
  }
  // Settings changed in another window, or not loaded yet (a failed load tries again after 20 s).
  if (data.settings != null && data.settings !== state.settingsRevision && state.claimed
      && Date.now() - (state.settingsTried || 0) > (state.settingsRevision == null ? 20000 : 0)) reloadSettings();
  state.terminals = new Map(data.terminals.map((row) => [row.id, row]));
  state.bySession = new Map(data.terminals.filter((row) => row.status !== 'exited').map((row) => [row.session_id, row]));
  state.external = new Map(data.external.map((e) => [e.session_id, e]));
  for (const tab of state.tabs) {
    const row = state.terminals.get(tab.id);
    if (row) tab.sid = row.session_id;  // follows /clear and /resume inside the CLI
  }
  let finished = false;
  for (const row of data.terminals) {
    const prev = state.lastStatus.get(row.id);
    if (prev && prev !== row.status) {
      const done = row.status === 'waiting' || row.status === 'exited' || (prev === 'busy' && row.status === 'idle');
      if (done && (state.active !== row.id || document.hidden)) state.attention.add(row.id);
      if (done) {
        finished = true;
        notify(row);
      }
    }
    state.lastStatus.set(row.id, row.status);
  }
  return finished;
}

// Whether a status answer is newer than the one shown. Both loads bring one, and an answer that
// overtook a later one on the way must not undo it (and raise a notification a second time), so
// the server numbers them as it takes them. A server from before the numbers, or started anew,
// starts the count again.
function newerStatus(data) {
  if (data.seq == null || data.boot !== state.statusBoot) {
    state.statusBoot = data.boot;
    state.statusSeq = data.seq ?? 0;
    return true;
  }
  if (data.seq <= state.statusSeq) return false;
  state.statusSeq = data.seq;
  return true;
}

async function refreshStatus() {
  let finished = false;
  const asked = Date.now();
  try {
    const data = await api('GET', '/api/status', null, { timeout: 8000 });  // the clock waits for it
    setOnline(true);
    if (!newerStatus(data)) return;  // a newer answer is shown already
    finished = applyStatus(data);
  } catch (e) {
    setOnline(false, e.status);
    return;
  }
  for (const tab of [...state.tabs]) {
    // An answer older than the tab's terminal cannot know it yet.
    if (tab.id !== tab.sid && !state.terminals.has(tab.id) && tab.since < asked) historyTab(tab);
  }
  paint();
  if (finished) {
    refreshSessions();
    afterTurn();
  }
}

// A session finished a turn (or waits, or ended): what shows its work loads again.
function afterTurn() {
  const tab = activeTab();
  if (tab && tab.view === 'history' && tab.loaded) loadHistory(tab, { quiet: true });
  for (const other of state.tabs) if (other !== tab && other.loaded) other.stale = true;  // reload when shown
  for (const other of state.tabs) loadChanges(other);  // the header and the switch show its counts
  for (const other of state.tabs) loadWhere(other);  // a commit, a new branch, EnterWorktree
  for (const other of state.tabs) loadMemory(other);  // Claude may have brought its working state up to date
}

// The tab's terminal is gone (server restart, or forgotten after it ended): it shows the chat's
// history from now on, under the chat's id. If another tab shows that chat already, it closes.
function historyTab(tab) {
  disposeTerminal(tab);
  if (findTab(tab.sid)) {
    closeTab(tab);
    return;
  }
  state.attention.delete(tab.id);
  if (state.active === tab.id) state.active = tab.sid;
  tab.id = tab.sid;
  tab.view = 'history';
  saveTabs();
  loadHistory(tab);
}

async function refreshSessions() {
  const seq = ++state.sessionsSeq;
  let data;
  try {
    data = await api('GET', '/api/sessions');
    setOnline(true);
  } catch (e) {
    setOnline(false, e.status);
    return;
  }
  if (seq !== state.sessionsSeq) return;  // a newer load or a local change came in meanwhile
  if (state.byId.size && !state.sortingChats) tellSorted(data.sessions);
  state.home = data.home;
  state.sessions = data.sessions;
  state.byId = new Map(data.sessions.map((s) => [s.id, s]));
  state.folders = data.folders || [];
  state.costToday = data.cost_today ?? null;
  // This load may be the first to see a turn end.
  const finished = newerStatus(data) && applyStatus(data);
  if (!state.renaming && !state.dragging) renderSidebar();
  paint();
  if (finished) afterTurn();
  if (homeShown() && feature('startPage')) loadJournal({ quiet: true });  // today goes on
}

// Change sidebar data on the server. Loads that are still on the way carry the old state,
// so they are dropped, and a fresh list follows once the change is saved.
async function change(method, path, body) {
  state.sessionsSeq += 1;
  const result = await api(method, path, body);
  refreshSessions();
  return result;
}

// Reload the page: after a server restart, perhaps with new code, so the page matches it, and by
// F5. What is being written is settled first: open notes are saved, a rename keeps the old name,
// and an open new chat dialog starts nothing (the reload just drops it). Nothing that goes wrong
// while settling keeps the page from reloading.
async function reloadSafely() {
  if (state.reloading) return;
  state.reloading = true;
  await settleWriting().catch(() => {});
  location.reload();
}

// Before the page goes: open notes are saved, a rename keeps the old name, and an open new chat
// dialog starts nothing (it goes with the page).
async function settleWriting() {
  for (const input of document.querySelectorAll('.rename-input')) {
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  }
  const notes = [...document.querySelectorAll('#views .note-editor')];
  await Promise.all(notes.map((editor) => Promise.resolve(editor.flush?.()).catch(() => {})));
}

// ---- one window ---------------------------------------------------------------------------
// CLIDA runs in one window per browser. `clida` brings an open window to the front instead of
// opening another; a second page that comes up anyway (a link from `clida url`, the address typed
// into a tab) finds the first one on this channel and steps aside. "Use it here" turns that round.

const peers = 'BroadcastChannel' in window ? new BroadcastChannel('clida') : null;

// True when no other CLIDA page answers: this window is the one.
function claimWindow() {
  if (!peers) return Promise.resolve(true);
  return new Promise((resolve) => {
    const heard = (ev) => {
      if (ev.data?.type !== 'here') return;
      clearTimeout(timer);
      peers.removeEventListener('message', heard);
      resolve(false);
    };
    const timer = setTimeout(() => {
      peers.removeEventListener('message', heard);
      resolve(true);
    }, 250);
    peers.addEventListener('message', heard);
    peers.postMessage({ type: 'hello' });
  });
}

peers?.addEventListener('message', (ev) => {
  if (!state.claimed) return;
  if (ev.data?.type === 'hello') {
    peers.postMessage({ type: 'here' });
    window.focus();  // may or may not raise the window; the browser decides
  } else if (ev.data?.type === 'take-over') {
    giveWay();
  }
});

// Another page took over: settle what is being written, then close. A browser keeps a tab open
// that the user opened by hand; reloaded, it finds the new one and shows the notice instead.
async function giveWay() {
  state.claimed = false;
  await settleWriting();
  window.close();
  await new Promise((resolve) => setTimeout(resolve, 1000));  // the taker claims first, or both would
  location.reload();
}

function stepAside() {
  window.close();  // a window that `clida` opened closes; a tab opened by hand stays
  const here = el('button', 'btn primary', t('single.useHere'));
  here.onclick = () => {
    peers.postMessage({ type: 'take-over' });
    location.reload();
  };
  const notice = el('div', 'single-notice');
  notice.append(el('h1', '', t('single.elsewhere')), el('p', '', t('single.hint')), here);
  document.body.replaceChildren(notice);
}

function setOnline(online, status) {
  state.online = online;
  const banner = $('#banner');
  banner.hidden = online;
  if (online) return;
  // 403: the server runs but no longer knows this window (new token), so a reload cannot help.
  banner.replaceChildren(...textWith(status === 403 ? 'banner.expired' : 'banner.offline', { cmd: el('code', '', 'clida') }));
}

const tabSession = (tab) => state.terminals.get(tab.id)?.session_id || tab.sid;
const titleOf = (sid) => state.byId.get(sid)?.title || t('chat.new');
const activeTab = () => state.tabs.find((tab) => tab.id === state.active) || null;
const findTab = (id) => state.tabs.find((tab) => tab.id === id) || null;

function statusFor(sid) {
  const term = state.bySession.get(sid);
  if (term) return { cls: term.status, label: t(`status.${term.status}`), attention: state.attention.has(term.id) };
  const ext = state.external.get(sid);
  if (ext) {
    const label = t('status.external', { status: t(`status.${ext.status}`) });
    return { cls: `external ${ext.status === 'busy' ? 'busy' : ''}`, label, attention: false };
  }
  return { cls: '', label: '', attention: false };
}

// ---- sidebar ------------------------------------------------------------------------------

function groupLabel(mtime) {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const time = mtime * 1000;
  if (time >= today) return t('group.today');
  if (time >= today - DAY) return t('group.yesterday');
  if (time >= today - 6 * DAY) return t('group.week');
  if (time >= today - 29 * DAY) return t('group.month');
  return dates().month.format(new Date(time));
}

function timeLabel(mtime) {
  const d = new Date(mtime * 1000);
  return d.toDateString() === new Date().toDateString() ? dates().clock.format(d) : dates().short.format(d);
}

function matchesSearch(s, query) {
  return !query || [s.title, s.cwd_label, s.first_prompt, s.last_prompt].some((v) => v && v.toLowerCase().includes(query))
    || !!hitFor(s.id, query);
}

const searchQuery = () => $('#search').value.trim().toLowerCase();
// The chat's best matching message for this search, once the server has answered for it. While
// the answer for a longer query is on its way, the shorter one's stand in: chats found only by
// their messages would otherwise blink out with every key.
const hitFor = (sid, query) => (searchAdvanced && query && state.hits.query && query.startsWith(state.hits.query)
  ? state.hits.map.get(sid) : null) || null;

// The standard search filters by title, folder and first and last prompt, in the window. The
// advanced one also looks through what was said, on the server.
let searchAdvanced = store.get('searchAdvanced', false);

function applySearchMode() {
  $('#search-advanced').checked = searchAdvanced;
  $('#search').placeholder = t(searchAdvanced ? 'search.placeholderAdvanced' : 'search.placeholder');
}

function setSearchAdvanced(on) {
  searchAdvanced = on;
  store.set('searchAdvanced', on);
  applySearchMode();
  if (!on) {  // back to titles only: nothing of the message search stays on its way or on show
    clearTimeout(searchTimer);
    state.searchAbort?.abort();
    state.searchIndexing = null;
  }
  renderSidebar();
  paintSidebar();
  if (on) searchMessages();
}

// ---- searching what was said ----------------------------------------------------------------
// From three characters on, the search also looks through every chat's messages on the server
// (clida/search.py). A chat found there shows the passage, and a click opens it at that message.

const SEARCH_MIN = 3;
let searchTimer = 0;

function searchMessages() {
  clearTimeout(searchTimer);
  if (!searchAdvanced) return;
  const query = searchQuery();
  if (query.length < SEARCH_MIN) return;  // the server looks text up from three characters on
  searchTimer = setTimeout(async () => {
    const seq = ++state.hitsSeq;
    // The one before goes: the browser keeps only six requests to the server open at a time.
    state.searchAbort?.abort();
    const abort = state.searchAbort = new AbortController();
    let data;
    try {
      data = await api('GET', `/api/search?q=${encodeURIComponent(query)}`, null, { signal: abort.signal });
    } catch {
      return;  // called off, or a server from before the search: titles only
    }
    if (seq !== state.hitsSeq || searchQuery() !== query) return;  // typed on meanwhile
    state.searchIndexing = data.indexing ? query : null;
    if (data.indexing) {
      // The first advanced search reads every chat once; asked again shortly, titles shown meanwhile.
      searchTimer = setTimeout(searchMessages, 1500);
      if (!state.renaming && !state.dragging) renderSidebar();
      return;
    }
    state.hits = { query, map: new Map(Object.entries(data.hits)) };
    if (!state.renaming && !state.dragging) {
      renderSidebar();
      paintSidebar();
    }
  }, 250);
}

function hitLine(hit) {
  const line = el('div', 'item-hit');
  // In front: the two lines may cut the end off.
  if (hit.count > 1) line.append(el('span', 'item-hit-count', t('search.count', { n: hit.count })));
  let at = 0;
  for (const [from, to] of hit.marks) {
    line.append(hit.text.slice(at, from), el('mark', '', hit.text.slice(from, to)));
    at = to;
  }
  line.append(hit.text.slice(at));
  return line;
}

// The found message: in view, briefly lit, the search text marked (CSS Custom Highlight API).
function revealMessage(tab) {
  const uid = tab.jumpTo;
  if (!uid) return;
  tab.jumpTo = null;
  const index = tab.items.findIndex((item) => item.uid === uid);
  if (index < 0) {
    toast(t(tab.truncated ? 'search.tooEarly' : 'search.notShown'));  // the history sends the latest entries only
    return;
  }
  if (!tab.showAll && index < tab.items.length - HISTORY_WINDOW) {
    tab.showAll = true;
    renderHistory(tab);
  }
  const node = tab.histInner.querySelector(`.msg-wrap[data-uid="${CSS.escape(uid)}"]`);
  if (!node) return;
  node.scrollIntoView({ block: 'center' });
  for (const lit of tab.histInner.querySelectorAll('.msg-wrap.found')) lit.classList.remove('found');
  void node.offsetWidth;  // restart the animation
  node.classList.add('found');
  node.addEventListener('animationend', () => node.classList.remove('found'), { once: true });
  markQuery(node, tab.jumpQuery || '');
}

// The whole search text, as the server matched it, not each word on its own.
function markQuery(node, query) {
  if (!window.Highlight || !CSS.highlights) return;
  const words = query.length >= SEARCH_MIN ? [query] : [];
  const ranges = [];
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  for (let text = walker.nextNode(); text; text = walker.nextNode()) {
    const low = text.data.toLowerCase();
    if (low.length !== text.data.length) continue;  // lowercasing moved the places (İ)
    for (const word of words) {
      for (let i = low.indexOf(word); i >= 0; i = low.indexOf(word, i + word.length)) {
        const range = new Range();
        range.setStart(text, i);
        range.setEnd(text, i + word.length);
        ranges.push(range);
      }
    }
  }
  CSS.highlights.set('clida-found', new Highlight(...ranges));
}

function renderSidebar() {
  const list = $('#session-list');
  const query = searchQuery();
  const collapsedFolders = store.get('collapsedFolders', {});
  const byFolder = new Map(state.folders.map((f) => [f.id, []]));
  const loose = [];
  const archived = [];
  for (const s of state.sessions) {
    if (!matchesSearch(s, query)) continue;
    if (s.archived) archived.push(s);
    else if (byFolder.has(s.folder)) byFolder.get(s.folder).push(s);
    else loose.push(s);
  }
  const nodes = [];
  for (const folder of state.folders) {
    const chats = byFolder.get(folder.id);
    if (query && !chats.length) continue;
    nodes.push(folderNode(folder, chats, query ? true : !collapsedFolders[folder.id]));
  }
  let group = null;
  for (const s of loose) {
    const label = groupLabel(s.mtime);
    if (label !== group) {
      nodes.push(el('div', 'group-label', label));
      group = label;
    }
    nodes.push(sessionItem(s));
  }
  if (archived.length) nodes.push(archiveNode(archived, query ? true : store.get('archiveOpen', false)));
  $('#sort-chats').hidden = !state.folders.length || !state.sessions.some((s) => !s.archived && !byFolder.has(s.folder));
  if (query && searchAdvanced && state.searchIndexing === query) nodes.unshift(el('div', 'list-note', t('search.indexing')));
  if (!nodes.length) nodes.push(el('div', 'list-empty', t(query ? 'list.noMatches' : 'list.empty')));
  const focused = document.activeElement?.closest('#session-list .item, #session-list .folder-head, #session-list .archive-head');
  const focusKey = focused && (focused.dataset.id || focused.dataset.folder || 'archive');
  list.replaceChildren(...nodes);
  if (focusKey) focusSidebar(focusKey);
}

// Put keyboard focus back on a sidebar entry (chat id, folder id or 'archive') after a rebuild.
function focusSidebar(key) {
  const list = $('#session-list');
  const node = key === 'archive'
    ? list.querySelector('.archive-head')
    : list.querySelector(`.item[data-id="${key}"], .folder-head[data-folder="${key}"]`);
  node?.focus();
}

function sessionItem(s) {
  const item = el('div', 'item');
  item.dataset.id = s.id;
  item.title = [s.note && t('note.tooltip', { note: s.note }), s.first_prompt?.slice(0, 300), s.sorted && sortedWhy(s.sorted)]
    .filter(Boolean).join('\n\n');
  const text = el('div', 'item-text');
  const title = el('div', 'item-title', s.title);
  const hit = hitFor(s.id, searchQuery());
  const where = s.worktree ? `${s.worktree.repo} · ${s.worktree.branch}` : s.cwd_label;
  const meta = el('div', 'item-meta', [where, timeLabel(s.mtime)].filter(Boolean).join(' · '));
  if (s.worktree) {
    const mark = el('span', 'branch-mark');
    mark.append(icon('branch'));
    meta.prepend(mark);
  }
  if (s.note) {
    const mark = el('span', 'note-mark');
    mark.append(icon('note'));
    meta.prepend(mark);
  }
  if (s.ghost) {
    item.classList.add('ghost');
    meta.prepend(el('span', 'item-tag', t('ghost.tag')));
  }
  text.append(title, meta);
  if (hit) text.append(hitLine(hit));
  const rename = el('button', 'icon-btn');
  rename.title = t('rename');
  rename.append(icon('pencil'));
  rename.onclick = (ev) => { ev.stopPropagation(); startRename(title, s.id); };
  title.ondblclick = (ev) => { ev.stopPropagation(); startRename(title, s.id); };
  // Found in its messages: opened at that message.
  const open = () => openSession(s.id, hit ? { at: hit.uid, query: searchQuery() } : {});
  item.onclick = open;
  item.tabIndex = 0;
  item.setAttribute('role', 'button');
  item.onkeydown = (ev) => onItemKey(ev, item, open, () => startRename(title, s.id));
  if (!s.archived) {
    item.draggable = true;
    item.ondragstart = (ev) => startDrag(ev, s.id);
    item.ondragend = endDrag;
  }
  item.append(el('span', 'dot'), text, rename);
  return item;
}

function folderNode(folder, chats, open) {
  const box = el('div', 'folder');
  const head = el('div', 'folder-head');
  head.dataset.folder = folder.id;
  head.tabIndex = 0;
  head.setAttribute('role', 'button');
  head.setAttribute('aria-expanded', String(open));
  head.append(icon(open ? 'chevronDown' : 'chevronRight'), icon('folder'),
    el('span', 'folder-name', folder.name), el('span', 'folder-count', String(chats.length)));
  head.onclick = () => toggleFolder(folder.id);
  head.onkeydown = (ev) => onItemKey(ev, head, () => toggleFolder(folder.id), () => renameFolder(folder.id));
  box.append(head);
  if (open) {
    const body = el('div', 'folder-body');
    body.append(...(chats.length ? chats.map(sessionItem) : [el('div', 'folder-empty', t('folder.dropHere'))]));
    box.append(body);
  }
  dropZone(box, folder.id);
  return box;
}

function archiveNode(chats, open) {
  const box = el('div', 'archive');
  const head = el('div', 'archive-head');
  head.tabIndex = 0;
  head.setAttribute('role', 'button');
  head.setAttribute('aria-expanded', String(open));
  head.append(icon(open ? 'chevronDown' : 'chevronRight'), icon('archive'),
    el('span', 'folder-name', t('archive.title')), el('span', 'folder-count', String(chats.length)));
  const toggle = () => {
    store.set('archiveOpen', !open);
    renderSidebar();
    paintSidebar();
  };
  head.onclick = toggle;
  head.onkeydown = (ev) => onItemKey(ev, head, toggle, () => {});
  box.append(head);
  if (open) {
    const body = el('div', 'folder-body');
    body.append(...chats.map(sessionItem));
    box.append(body);
  }
  return box;
}

function toggleFolder(folderId) {
  const collapsed = store.get('collapsedFolders', {});
  if (collapsed[folderId]) delete collapsed[folderId];
  else collapsed[folderId] = true;
  store.set('collapsedFolders', collapsed);
  renderSidebar();
  paintSidebar();
}

// Enter/Space opens, F2 renames - only when the entry itself has focus, not its rename field.
function onItemKey(ev, node, open, rename) {
  if (ev.target !== node) return;
  if (ev.key === 'Enter' || ev.key === ' ') open();
  else if (ev.key === 'F2') rename();
  else return;
  ev.preventDefault();
}

function paintSidebar() {
  const current = activeTab() ? tabSession(activeTab()) : null;
  for (const item of document.querySelectorAll('#session-list .item')) {
    const sid = item.dataset.id;
    const st = statusFor(sid);
    const dot = item.querySelector('.dot');
    dot.className = `dot ${st.cls} ${st.attention ? 'attention' : ''}`;
    dot.title = st.label;
    item.classList.toggle('active', sid === current);
    item.classList.toggle('attention', st.attention);
  }
}

// Swap target's text for an input. Enter or leaving the field saves, Escape cancels.
// focusKey: the sidebar entry that gets keyboard focus back afterwards (see focusSidebar).
// maxLength: the server's limit, so the field never shows more than will be stored.
function inlineEdit(target, initial, save, { focusKey = null, maxLength = 200 } = {}) {
  if (target.querySelector('input')) return;
  const original = target.textContent;
  const input = el('input', 'rename-input');
  input.autocomplete = 'off';  // no autofill suggestions from what was typed into other fields
  input.maxLength = maxLength;
  input.value = initial;
  target.replaceChildren(input);
  input.focus();
  input.select();
  state.renaming = true;
  let done = false;
  const finish = async (commit) => {
    if (done) return;
    done = true;
    const value = input.value.trim();
    const refocus = document.activeElement === input;  // false when the user clicked elsewhere
    target.textContent = commit && value ? value : original;
    if (commit && value && value !== initial) {
      try {
        await save(value);
      } catch (e) {
        target.textContent = original;
        toast(e.message);
      }
    }
    state.renaming = false;
    renderSidebar();
    paint();
    if (refocus && focusKey) focusSidebar(focusKey);
  };
  input.onkeydown = (ev) => {
    ev.stopPropagation();
    if (ev.key === 'Enter') finish(true);
    else if (ev.key === 'Escape') finish(false);
  };
  input.onblur = () => finish(true);
  input.onclick = (ev) => ev.stopPropagation();
  input.ondblclick = (ev) => ev.stopPropagation();
}

function startRename(target, sid) {
  const inSidebar = !!target.closest('#session-list');
  inlineEdit(target, titleOf(sid), async (value) => {
    await change('PUT', `/api/sessions/${sid}/title`, { title: value });
    const s = state.byId.get(sid);
    if (s) s.title = value;
  }, { focusKey: inSidebar ? sid : null, maxLength: 200 });
}

// ---- folders, archive, delete -------------------------------------------------------------

async function newFolder() {
  if (state.addingFolder) return;  // a second click while the first folder is on its way
  state.addingFolder = true;
  let folder;
  try {
    folder = await change('POST', '/api/folders', { name: t('folder.new') });
  } catch (e) {
    toast(e.message);
    return;
  } finally {
    state.addingFolder = false;
  }
  $('#search').value = '';  // a search would hide the new, still empty folder
  if (!state.folders.some((f) => f.id === folder.id)) state.folders.push(folder);
  renderSidebar();
  paintSidebar();
  renameFolder(folder.id);
}

// Look folders up by id at every step: a sidebar reload replaces the objects in state.folders,
// and a name written into an old object would never show up.
function renameFolder(folderId) {
  const folder = state.folders.find((f) => f.id === folderId);
  const name = $(`#session-list .folder-head[data-folder="${folderId}"] .folder-name`);
  if (!folder || !name) return;
  name.scrollIntoView({ block: 'nearest' });
  inlineEdit(name, folder.name, async (value) => {
    await change('PUT', `/api/folders/${folderId}`, { name: value });
    const current = state.folders.find((f) => f.id === folderId);
    if (current) current.name = value;
  }, { focusKey: folderId, maxLength: 80 });
}

async function deleteFolder(folder) {
  try {
    await change('DELETE', `/api/folders/${folder.id}`);
  } catch (e) {
    toast(e.message);
  }
}

async function moveToFolder(sid, folderId) {
  const s = state.byId.get(sid);
  if (!s || (s.folder || null) === folderId) return;
  try {
    await change('PUT', `/api/sessions/${sid}/folder`, { folder: folderId });
  } catch (e) {
    toast(e.message);
    return;
  }
  const current = state.byId.get(sid);
  if (current) current.folder = folderId;
  if (folderId) expandFolder(folderId);
  renderSidebar();
  paintSidebar();
}

// Open a folder that just got a chat, so the chat does not seem to vanish.
function expandFolder(folderId) {
  const collapsed = store.get('collapsedFolders', {});
  delete collapsed[folderId];
  store.set('collapsedFolders', collapsed);
}

// The sidebar's button: the chats in no folder go where a rule or Claude places them (sorting.py);
// what fits nowhere stays. Claude may take a while, so the button pulses until then.
async function sortChats() {
  if (state.sortingChats) return;
  state.sortingChats = true;
  const button = $('#sort-chats');
  button.classList.add('sorting');
  button.disabled = true;
  toast(t('sort.running'));
  let result;
  try {
    result = await change('POST', '/api/folders/sort');
    // Before the sidebar load change() started comes back, so tellSorted does not name them again.
    for (const m of result.moved) {
      const s = state.byId.get(m.id);
      if (s) s.folder = m.folder;
    }
  } catch (e) {
    toast(e.message);
    return;
  } finally {
    state.sortingChats = false;
    button.classList.remove('sorting');
    button.disabled = false;
  }
  for (const folder of new Set(result.moved.map((m) => m.folder))) expandFolder(folder);
  const said = [t('sort.done', { n: result.moved.length, left: result.left })];
  if (result.error) said.push(t('sort.failed', { error: result.error }));
  toast(said.join(' '));
}

// After a sidebar load: a chat that automatic sorting put into a folder since the last one is
// named, and its folder opened, so it does not just vanish from the list.
function tellSorted(sessions) {
  const moved = sessions.filter((s) => s.sorted && s.folder && state.byId.has(s.id) && !state.byId.get(s.id).folder);
  if (!moved.length) return;
  for (const s of moved) expandFolder(s.folder);
  const folderName = (id) => state.folders.find((f) => f.id === id)?.name || '';
  toast(moved.length === 1 ? t('sort.moved', { title: moved[0].title, folder: folderName(moved[0].folder) })
    : t('sort.movedMany', { n: moved.length }));
}

// Why sorting put a chat into its folder, for its tooltip.
function sortedWhy(sorted) {
  if (sorted.by !== 'rule' || !sorted.reason) return t('sort.byClaude');
  const [kind, ...rest] = sorted.reason.split(':');
  return t(`sort.by.${kind}`, { name: rest.join(':') });
}

async function setArchived(sid, archived) {
  try {
    await change('PUT', `/api/sessions/${sid}/archived`, { archived });
  } catch (e) {
    toast(e.message);
    return;
  }
  const s = state.byId.get(sid);
  if (s) s.archived = archived;
  renderSidebar();
  paintSidebar();
}

// A yes/no question in CLIDA's own dialog; the browser's confirm() would head it "localhost says".
// text is a string or a list of strings and nodes. Resolves true for yes; Cancel and Esc are no.
function ask({ title, text, yes, danger = false }) {
  const dialog = $('#ask-dialog');
  if (dialog.open) return Promise.resolve(false);  // one question at a time
  $('#ask-title').textContent = title;
  $('#ask-text').replaceChildren(...[].concat(text));
  $('#ask-yes').textContent = yes;
  $('#ask-yes').className = `btn ${danger ? 'danger-solid' : 'primary'}`;
  dialog.showModal();
  $('#ask-cancel').focus();
  return new Promise((resolve) => { state.answer = resolve; });
}

// The buttons answer directly: the dialog's close event comes later and could already find the
// next question open.
function answer(yes) {
  const resolve = state.answer;
  state.answer = null;
  $('#ask-dialog').close();
  resolve?.(yes);
}

async function deleteChat(sid) {
  const name = el('strong', '', quote(titleOf(sid)));
  const text = textWith('delete.text', { name });
  if (!(await ask({ title: t('delete.title'), text, yes: t('delete'), danger: true }))) return;
  try {
    await change('DELETE', `/api/sessions/${sid}`);
  } catch (e) {
    if (e.code !== 'worktree') {
      toast(e.message);
      return;
    }
    // The chat holds a worktree alone: removing that first (from its bar) is the clean way.
    const keep = [e.message, ' ', t('delete.keepWorktree')];
    if (!(await ask({ title: t('delete.worktreeTitle'), text: keep, yes: t('delete.keepYes'), danger: true }))) return;
    try {
      await change('DELETE', `/api/sessions/${sid}?keep_worktree=1`);
    } catch (again) {
      toast(again.message);
      return;
    }
  }
  for (const tab of [...state.tabs]) {
    const row = state.terminals.get(tab.id);
    if (tabSession(tab) === sid && (!row || row.status === 'exited')) closeTab(tab);
  }
}

// ---- drag and drop ------------------------------------------------------------------------

function startDrag(ev, sid) {
  state.dragging = sid;
  ev.dataTransfer.setData('application/x-clida-session', sid);
  ev.dataTransfer.effectAllowed = 'move';
  closeMenu();
}

function endDrag() {
  state.dragging = null;
  for (const node of document.querySelectorAll('.drop-target')) node.classList.remove('drop-target');
}

// node accepts dragged chats: into a folder, or with folderId null back into the main list.
function dropZone(node, folderId) {
  node.addEventListener('dragover', (ev) => {
    if (!state.dragging) return;
    ev.stopPropagation();
    if ((state.byId.get(state.dragging)?.folder || null) === folderId) return;  // already there
    ev.preventDefault();
    ev.dataTransfer.dropEffect = 'move';
    for (const other of document.querySelectorAll('.drop-target')) if (other !== node) other.classList.remove('drop-target');
    node.classList.add('drop-target');
  });
  node.addEventListener('dragleave', (ev) => {
    if (!node.contains(ev.relatedTarget)) node.classList.remove('drop-target');
  });
  node.addEventListener('drop', (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    const sid = state.dragging;
    endDrag();
    if (sid) moveToFolder(sid, folderId);
  });
}

// ---- context menu -------------------------------------------------------------------------

function chatMenu(sid, ev, anchor) {
  const s = state.byId.get(sid);
  if (!s) return;
  showMenu(ev, anchor, [
    s.archived
      ? { label: t('restore'), icon: 'restore', action: () => setArchived(sid, false) }
      : { label: t('archive'), icon: 'archive', action: () => setArchived(sid, true) },
    { label: t('delete'), icon: 'trash', danger: true, action: () => deleteChat(sid) },
  ]);
}

function folderMenu(folderId, ev, anchor) {
  const folder = state.folders.find((f) => f.id === folderId);
  if (!folder) return;
  showMenu(ev, anchor, [
    { label: t('rename'), icon: 'pencil', action: () => renameFolder(folder.id) },
    { label: t('folder.delete'), icon: 'trash', danger: true, action: () => deleteFolder(folder) },
  ]);
}

function showMenu(ev, anchor, entries) {
  closeMenu();
  const menu = el('div', 'ctx-menu');
  menu.setAttribute('role', 'menu');
  for (const entry of entries) {
    const button = el('button', entry.danger ? 'ctx-item danger' : 'ctx-item');
    button.type = 'button';
    button.setAttribute('role', 'menuitem');
    button.append(icon(entry.icon), el('span', '', entry.label));
    button.onclick = () => {
      closeMenu();
      entry.action();
    };
    menu.append(button);
  }
  menu.onkeydown = (e) => {
    const items = [...menu.querySelectorAll('button')];
    const at = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') items[(at + 1) % items.length].focus();
    else if (e.key === 'ArrowUp') items[(at - 1 + items.length) % items.length].focus();
    else if (e.key === 'Escape' || e.key === 'Tab') {
      closeMenu();
      anchor.focus();
    } else return;
    e.preventDefault();
  };
  document.body.append(menu);
  // Opened by keyboard (menu key, Shift+F10) there is no pointer position, so use the entry's.
  const box = anchor.getBoundingClientRect();
  const x = ev.clientX || box.left + 24;
  const y = ev.clientY || box.bottom;
  const { width, height } = menu.getBoundingClientRect();
  menu.style.left = `${Math.max(4, Math.min(x, innerWidth - width - 4))}px`;
  menu.style.top = `${Math.max(4, Math.min(y, innerHeight - height - 4))}px`;
  anchor.classList.add('menu-open');
  state.menu = { menu, anchor };
  menu.querySelector('button').focus();
}

function closeMenu() {
  if (!state.menu) return;
  state.menu.menu.remove();
  state.menu.anchor.classList.remove('menu-open');
  state.menu = null;
}

function setCollapsed(collapsed) {
  $('#app').classList.toggle('collapsed', collapsed);
  $('.sidebar').inert = collapsed;  // 0 px wide, but Tab would still walk through its entries
  store.set('collapsed', collapsed);
}

// ---- tabs ---------------------------------------------------------------------------------

function saveTabs() {
  store.set('tabs', state.tabs.map((tab) => ({ id: tab.id, sid: tab.sid, view: tab.view })));
  store.set('active', state.active);
}

// Open a chat: in the tab of its running terminal, else in the tab that shows it already, else in a
// new history tab. A terminal tab's id is the terminal's, a history tab's id is the chat's.
// at: a message to show, in the history (a search hit); query: the text to mark in it.
function openSession(sid, { at = null, query = '' } = {}) {
  const term = state.bySession.get(sid);
  const shown = term ? findTab(term.id) : state.tabs.find((tab) => tabSession(tab) === sid);
  const tab = shown || addTab(term ? term.id : sid, term && !at ? 'terminal' : 'history', sid);
  if (at) {
    tab.jumpTo = at;
    tab.jumpQuery = query;
    if (tab.view !== 'history') {
      tab.view = 'history';
      tab.refresh.title = t('history.reload');
    }
  }
  activate(tab.id);
  // A history already loaded is not loaded again by showing it; the jump needs the latest one.
  if (at && tab.loaded && !tab.stale) loadHistory(tab, { quiet: true });
}

function addTab(id, view, sid = id) {
  const tab = { id, sid, since: Date.now(), view, term: null, fit: null, ws: null, loaded: false, stale: false,
    showAll: false, items: [], notes: { session: null, messages: [] }, changes: null };
  buildView(tab);
  state.tabs.push(tab);
  saveTabs();
  loadNotes(tab);
  loadMemory(tab);
  loadChanges(tab);  // the header shows the branch, the switch the number of changed files
  loadWhere(tab);  // the bar under the header: branch, uncommitted files
  return tab;
}

function buildView(tab) {
  const root = el('section', 'view');
  const head = el('header', 'view-head');
  const titleBox = el('div', 'view-titlebox');
  const title = el('h1', 'view-title');
  title.onclick = () => startRename(title, tabSession(tab));
  const meta = el('div', 'view-meta');
  titleBox.append(title, meta);

  const widthCtl = el('label', 'width-ctl');
  const widthRange = el('input');
  widthRange.type = 'range';
  widthRange.min = '0';
  widthRange.max = '100';
  widthRange.value = String(store.get('historyWidth', HISTORY_WIDTH.start));
  widthRange.oninput = () => setHistoryWidth(Number(widthRange.value));
  widthRange.ondblclick = () => setHistoryWidth(HISTORY_WIDTH.start);
  widthCtl.append(icon('width'), widthRange);

  const seg = el('div', 'seg');
  const histBtn = el('button');
  const termBtn = el('button');
  const changesBtn = el('button');
  histBtn.onclick = () => setView(tab, 'history');
  termBtn.onclick = () => setView(tab, 'terminal');
  changesBtn.onclick = () => setView(tab, 'changes');
  seg.append(histBtn, termBtn, changesBtn);

  const actions = el('div', 'view-actions');
  const refresh = el('button', 'icon-btn');
  refresh.append(icon('refresh'));
  refresh.onclick = () => (tab.view === 'changes' ? loadChanges(tab) : loadHistory(tab));
  const attach = el('button', 'icon-btn');
  attach.append(icon('paperclip'));
  attach.onclick = () => {
    state.attachTarget = tab;
    $('#attach-input').click();
  };
  const noteBtn = el('button', 'icon-btn');
  noteBtn.append(icon('note'));
  noteBtn.onclick = () => editSessionNote(tab);
  const resume = el('button', 'btn primary');
  resume.onclick = () => resumeTab(tab);
  const stop = el('button', 'btn danger');
  stop.onclick = () => stopTab(tab);
  const moveBtn = el('button', 'icon-btn f-worktrees');
  moveBtn.append(icon('branch'));
  moveBtn.onclick = () => openMoveDialog(tab);
  const micBtn = micButton();  // voice input, held to talk (static/voice.js)
  actions.append(refresh, noteBtn, attach, micBtn, moveBtn, resume, stop);
  head.append(titleBox, widthCtl, seg, actions);

  const body = el('div', 'view-body');
  const hist = el('div', 'history');
  const histInner = el('div', 'history-inner');
  hist.append(histInner);
  const changesPane = el('div', 'changes');
  const changesInner = el('div', 'changes-inner');
  changesPane.append(changesInner);
  const termWrap = el('div', 'term-wrap');
  const termHost = el('div', 'term-host');
  const overlay = el('div', 'term-overlay');
  overlay.hidden = true;
  termWrap.append(termHost, overlay);
  // The note on the session while it is written over the terminal (see editSessionNote).
  const noteFloat = el('div', 'note-float');
  noteFloat.hidden = true;
  body.append(hist, changesPane, termWrap, noteFloat);
  const worktreeBar = el('div', 'worktree-bar');
  worktreeBar.hidden = true;
  const ctxBar = el('div', 'ctx-bar');
  ctxBar.hidden = true;
  const sessionNote = el('div', 'session-note');
  sessionNote.hidden = true;
  const memoryBar = el('div', 'memory-bar');
  memoryBar.hidden = true;
  root.append(head, worktreeBar, ctxBar, sessionNote, memoryBar, body);
  $('#views').append(root);
  Object.assign(tab, { root, title, meta, widthCtl, widthRange, histBtn, termBtn, changesBtn, refresh, attach, noteBtn,
    moveBtn, resume, stop, worktreeBar, ctxBar, sessionNote, noteFloat, memoryBar, hist, histInner, changesPane, changesInner, termWrap, termHost, overlay });
  labelView(tab);
}

// The view's fixed texts, set again after a language switch.
function labelView(tab) {
  tab.title.title = t('view.clickToRename');
  tab.widthCtl.title = t('width.title');
  tab.widthRange.setAttribute('aria-label', t('width'));
  tab.histBtn.textContent = t('view.history');
  tab.termBtn.textContent = t('view.terminal');
  tab.refresh.title = t(tab.view === 'changes' ? 'changes.reload' : 'history.reload');
  tab.attach.title = t('attach.title');
  tab.noteBtn.title = t('note.session');
  tab.moveBtn.title = t('worktree.move');
  tab.resume.textContent = t('resume');
  tab.stop.textContent = t('stop');
  if (!tab.overlay.hidden && tab.overlayText) showOverlay(tab, ...tab.overlayText);
}

function activate(id) {
  const tab = findTab(id);
  if (!tab) return;
  state.active = id;
  if (!document.hidden) state.attention.delete(id);
  closeNotice(id);
  for (const other of state.tabs) other.root.classList.toggle('active', other === tab);
  saveTabs();
  paint();
  showView(tab);
  loadWhere(tab);
}

function showView(tab) {
  const live = state.terminals.has(tab.id);
  if (tab.view === 'terminal' && live) {
    ensureTerminal(tab);
    requestAnimationFrame(() => {
      fitTab(tab);
      tab.term?.focus();
    });
  } else if (tab.view === 'changes') {
    loadChanges(tab);  // full: the diffs come only now
  } else if (!tab.loaded || tab.stale) {
    loadHistory(tab, { quiet: tab.loaded });
  }
}

function setView(tab, view) {
  tab.view = view;
  saveTabs();
  paint();
  if (view === 'history' && tab.loaded) loadHistory(tab, { quiet: true });
  tab.refresh.title = t(view === 'changes' ? 'changes.reload' : 'history.reload');
  showView(tab);
}

function closeTab(tab) {
  const index = state.tabs.indexOf(tab);
  if (index < 0) return;
  disposeTerminal(tab);
  tab.root.remove();
  state.tabs.splice(index, 1);
  state.attention.delete(tab.id);
  const row = state.terminals.get(tab.id);
  if (row && row.status === 'exited') api('DELETE', `/api/terminals/${tab.id}`).catch(() => {});
  if (state.active === tab.id) {
    const next = state.tabs[Math.min(index, state.tabs.length - 1)];
    state.active = null;
    if (next) activate(next.id);
  }
  saveTabs();
  paint();
}

function cycleTab(step) {
  if (!state.tabs.length) return;
  const index = state.tabs.findIndex((tab) => tab.id === state.active);
  const next = state.tabs[(index + step + state.tabs.length) % state.tabs.length];
  activate(next.id);
}

function renderTabs() {
  if (state.renaming && document.activeElement?.closest('#tabs')) return;
  // A rebuild would pull the pressed, dragged or gliding tab away; only the active mark changes.
  if (state.tabPress || state.tabSettle) {
    syncTabClasses();
    return;
  }
  // Polling repaints every 2 s; rebuilding unchanged tabs would only throw away focus and hover.
  const signature = language() + JSON.stringify(state.tabs.map((tab) => {
    const sid = tabSession(tab);
    return [tab.id, sid, titleOf(sid), state.terminals.get(tab.id)?.status, statusFor(sid).cls,
      state.attention.has(tab.id), tab.id === state.active, state.byId.get(sid)?.note];
  }));
  if (signature === state.tabsSignature) return;
  state.tabsSignature = signature;
  const focusedTab = document.activeElement?.closest('#tabs .tab');
  const focusId = focusedTab?.dataset.id;
  const focusClose = !!focusedTab && document.activeElement !== focusedTab;
  const nodes = state.tabs.map((tab) => {
    const sid = tabSession(tab);
    const st = statusFor(sid);
    const row = state.terminals.get(tab.id);
    const node = el('div', 'tab');
    node.classList.toggle('active', tab.id === state.active);
    node.classList.toggle('attention', state.attention.has(tab.id));
    node.setAttribute('role', 'tab');
    node.setAttribute('aria-selected', String(tab.id === state.active));
    node.dataset.id = tab.id;
    node.tabIndex = 0;
    const note = state.byId.get(sid)?.note;
    node.title = titleOf(sid) + (st.label ? ` – ${st.label}` : '') + (note ? `\n${t('note.tooltip', { note })}` : '');
    const dot = el('span', `dot ${row ? row.status : st.cls} ${state.attention.has(tab.id) ? 'attention' : ''}`);
    const label = el('span', 'tab-label', titleOf(sid));
    label.ondblclick = (ev) => { ev.stopPropagation(); startRename(label, sid); };
    const close = el('button', 'icon-btn');
    close.title = t(row && row.status !== 'exited' ? 'tab.closeRunning' : 'tab.close');
    close.append(icon('x'));
    close.onclick = (ev) => { ev.stopPropagation(); closeTab(tab); };
    node.onclick = () => activate(tab.id);
    node.onauxclick = (ev) => { if (ev.button === 1) closeTab(tab); };
    node.onkeydown = (ev) => onItemKey(ev, node, () => activate(tab.id), () => startRename(label, sid));
    node.onpointerdown = (ev) => tabPointerDown(ev, tab, node);
    node.append(dot, label, close);
    return node;
  });
  $('#tabs').replaceChildren(...nodes);
  const again = focusId && $(`#tabs .tab[data-id="${focusId}"]`);
  if (again) (focusClose ? again.querySelector('.icon-btn') : again).focus();
}

// ---- tab order: drag tabs like in Chrome -------------------------------------------------
// Pressing a tab activates it, the pressed tab follows the pointer, the others slide aside, and on
// release it glides into its new slot. Meanwhile the 2 s repaint leaves the tab nodes alone.

const TAB_DRAG_START = 4;  // px of movement before a press becomes a drag (a click stays a click)
const TAB_SLIDE_MS = 150;

function tabPointerDown(ev, tab, node) {
  if (ev.button !== 0 || ev.target.closest('button, input')) return;
  settleTabs();  // a tab still gliding stops in its slot, so this press sees the real layout
  state.tabPress = { id: tab.id, node, startX: ev.clientX, pointerId: ev.pointerId, dragging: false };
  if (state.active !== tab.id) activate(tab.id);
}

function syncTabClasses() {
  for (const node of document.querySelectorAll('#tabs .tab')) {
    const on = node.dataset.id === state.active;
    node.classList.toggle('active', on);
    node.setAttribute('aria-selected', String(on));
  }
}

// End the glide of a dropped tab at once. The DOM is already in the new order, so nothing is rebuilt
// here: a press that comes in meanwhile keeps the node it grabbed.
function settleTabs() {
  const settle = state.tabSettle;
  if (!settle) return;
  clearTimeout(settle.timer);
  for (const node of settle.nodes) {
    node.classList.remove('sliding', 'landing');
    node.style.transform = '';
  }
  state.tabSettle = null;
}

function startTabDrag(press) {
  const slots = [...document.querySelectorAll('#tabs .tab')].map((node) => {
    const box = node.getBoundingClientRect();
    return { node, left: box.left, width: box.width };
  });
  press.from = slots.findIndex((slot) => slot.node === press.node);
  press.slot = slots[press.from];
  press.others = slots.filter((slot) => slot.node !== press.node);
  press.step = press.slot.width + (parseFloat(getComputedStyle($('#tabs')).columnGap) || 0);
  const last = slots[slots.length - 1];
  press.minDx = slots[0].left - press.slot.left;
  press.maxDx = last.left + last.width - (press.slot.left + press.slot.width);
  press.target = press.from;
  press.dragging = true;
  try { press.node.setPointerCapture(press.pointerId); } catch { /* pointer already gone */ }
  $('#tabs').classList.add('dragging');  // no hover effects on the tabs that slide by
  press.node.classList.add('lifted');
  for (const other of press.others) other.node.classList.add('sliding');
}

function tabPointerMove(ev) {
  const press = state.tabPress;
  if (!press || ev.pointerId !== press.pointerId) return;
  const dx = ev.clientX - press.startX;
  if (!press.dragging) {
    if (Math.abs(dx) < TAB_DRAG_START) return;
    startTabDrag(press);
  }
  const offset = Math.max(press.minDx, Math.min(press.maxDx, dx));
  press.node.style.transform = `translateX(${offset}px)`;
  // A neighbour makes room once the leading edge passes its middle: the left edge for tabs on
  // the left, the right edge for tabs on the right. Middles alone fail for tabs of other widths.
  const left = press.slot.left + offset;
  const right = left + press.slot.width;
  press.target = press.others.filter((other, i) => {
    const middle = other.left + other.width / 2;
    return i < press.from ? left >= middle : right > middle;
  }).length;
  press.others.forEach((other, i) => {
    let shift = 0;
    if (press.target > press.from && i >= press.from && i < press.target) shift = -press.step;
    if (press.target < press.from && i >= press.target && i < press.from) shift = press.step;
    other.node.style.transform = shift ? `translateX(${shift}px)` : '';
  });
}

function tabPointerUp(ev) {
  const press = state.tabPress;
  if (!press || ev.pointerId !== press.pointerId) return;
  if (!press.dragging) {
    state.tabPress = null;
    return;
  }
  // Every tab glides from where it is on screen right now - the dropped one from the pointer,
  // the others from wherever their slide had got to - into its new slot (FLIP).
  const nodes = [press.node, ...press.others.map((other) => other.node)];
  const onScreen = nodes.map((node) => node.getBoundingClientRect().left);
  $('#tabs').classList.remove('dragging');
  state.tabs.splice(press.target, 0, state.tabs.splice(press.from, 1)[0]);
  $('#tabs').insertBefore(press.node, press.others[press.target]?.node || null);
  press.node.classList.replace('lifted', 'landing');
  for (const node of nodes) {
    node.classList.remove('sliding');
    node.style.transform = '';
  }
  const slots = nodes.map((node) => node.getBoundingClientRect().left);
  nodes.forEach((node, i) => { node.style.transform = `translateX(${onScreen[i] - slots[i]}px)`; });
  press.node.getBoundingClientRect();  // apply these start positions before the transition begins
  for (const node of nodes) {
    node.classList.add('sliding');
    node.style.transform = '';
  }
  state.tabPress = null;
  saveTabs();
  const timer = setTimeout(() => {
    settleTabs();
    renderTabs();
  }, TAB_SLIDE_MS + 20);
  state.tabSettle = { nodes, timer };
}

function paintView(tab) {
  const sid = tabSession(tab);
  const row = state.terminals.get(tab.id);
  const session = state.byId.get(sid);
  const ext = state.external.get(sid);
  const live = row && row.status !== 'exited';
  const showTerm = tab.view === 'terminal' && !!row;
  const showChanges = tab.view === 'changes';
  if (!tab.title.querySelector('input')) tab.title.textContent = titleOf(sid);
  const parts = [session?.cwd_label || row?.cwd || ''];
  if (row) parts.push(t(`status.${row.status}`));
  else if (ext) parts.push(t('status.elsewhere'));
  const branch = tab.changesCounts?.git?.branch;
  if (branch) parts.push(t('view.branch', { branch }));
  const usage = session?.usage;
  if (usage?.cost) parts.push(`≈ ${money(usage.cost)}`);
  tab.meta.textContent = parts.filter(Boolean).join(' · ');
  tab.meta.title = usage ? t('usage.tooltip', {
    cost: money(usage.cost), input: count(usage.tokens.input_tokens), write: count(usage.tokens.cache_creation_input_tokens),
    read: count(usage.tokens.cache_read_input_tokens), output: count(usage.tokens.output_tokens),
  }) : '';
  const files = tab.changesCounts?.files.length || 0;
  tab.changesBtn.textContent = files ? `${t('view.changes')} · ${files}` : t('view.changes');
  tab.histBtn.classList.toggle('on', !showTerm && !showChanges);
  tab.termBtn.classList.toggle('on', showTerm);
  tab.changesBtn.classList.toggle('on', showChanges);
  tab.termBtn.disabled = !row;
  tab.termBtn.title = row ? '' : t('view.resumeFirst');
  tab.resume.hidden = live || !!session?.ghost;  // only its prompts are left: nothing to resume
  tab.stop.hidden = !live;
  tab.refresh.hidden = showTerm;
  tab.attach.hidden = !(showTerm && live);
  // Running in a repository without a worktree of its own: it can still get one.
  tab.moveBtn.hidden = !(live && tab.changesCounts?.git && !tab.changesCounts.worktree);
  tab.widthCtl.hidden = showTerm || showChanges;
  tab.hist.hidden = showTerm || showChanges;
  tab.changesPane.hidden = !showChanges;
  tab.termWrap.hidden = !showTerm;
  tab.root.classList.toggle('term-shown', showTerm);  // the working state floats over it (app.css)
  // A tab opened before any answer knew its terminal: attach it once the row is there.
  if (showTerm && row.status !== 'exited' && !tab.term && tab.id === state.active) ensureTerminal(tab);
  renderWorktreeBar(tab);
  renderContextBar(tab);
}

function paint() {
  renderTabs();
  paintSidebar();
  for (const tab of state.tabs) paintView(tab);
  // The start page whenever no tab is shown; loaded each time it comes up.
  const home = !activeTab();
  const coming = home && $('#home').hidden;
  $('#home').hidden = !home;
  if (coming && feature('startPage')) loadJournal();
  const today = $('#cost-today');
  today.hidden = !state.costToday;
  if (state.costToday) {
    today.textContent = t('usage.today', { cost: money(state.costToday) });
    today.title = t('usage.todayHint');
  }
  const waiting = state.attention.size;
  document.title = waiting ? `(${waiting}) CLIDA` : 'CLIDA';
}

// ---- system notifications -----------------------------------------------------------------
// While CLIDA is not in front, a session that waits for an answer (or, by the setting, one that is
// done) says so with a system notification. A click on it brings the window up on that chat.

let notifyLevel = store.get('notifications', 'all');

const notifySupported = () => 'Notification' in window;

function applyNotifications(level) {
  notifyLevel = level;
  store.set('notifications', level);
  if (level === 'off') state.notifyRequest?.cancel();
  askNotifyPermission();
}

// Browsers ask for the permission only on a click or key press, so the question waits for one. A
// question dismissed without an answer is asked again on a later click, three times at most.
function askNotifyPermission() {
  if (notifyLevel === 'off' || !notifySupported() || Notification.permission !== 'default' || state.notifyAsking) return;
  if ((state.notifyAsked || 0) >= 3) return;
  state.notifyAsking = true;
  const cancel = () => {
    window.removeEventListener('pointerdown', request, true);
    window.removeEventListener('keydown', request, true);
    state.notifyRequest = null;
    state.notifyAsking = false;
  };
  const request = () => {
    cancel();
    if (notifyLevel === 'off') return;
    state.notifyAsking = true;
    state.notifyAsked = (state.notifyAsked || 0) + 1;
    Notification.requestPermission().catch(() => {}).finally(() => {
      state.notifyAsking = false;
      // Its hint says whether they are allowed now; the focus stays on the setting.
      if ($('#settings-dialog').open && !document.activeElement?.matches('.settings-area')) renderSettings();
      askNotifyPermission();  // dismissed: still "default"
    });
  };
  state.notifyRequest = { cancel };
  window.addEventListener('pointerdown', request, true);
  window.addEventListener('keydown', request, true);
}

function notify(row) {
  if (notifyLevel === 'off' || !notifySupported() || Notification.permission !== 'granted') return;
  // Only by the CLI's own report: without it, "done" is merely quiet output, as a long tool run is.
  if (!row.reported && row.status !== 'exited') return;
  if (document.hasFocus() && !document.hidden) return;  // in front, the tab and its dot say it already
  const waiting = row.status === 'waiting';
  if (!waiting && notifyLevel !== 'all') return;
  const body = t(waiting ? 'notify.waitingBody' : row.status === 'exited' ? 'notify.exitedBody' : 'notify.doneBody');
  try {
    // One per terminal: the tag replaces an older notice of the same session.
    const notice = new Notification(titleOf(row.session_id), { body, tag: row.id, renotify: true, icon: '/static/icon-1024.png' });
    notice.onclick = () => {
      window.focus();
      notice.close();
      if (findTab(row.id)) activate(row.id);
      else openSession(row.session_id);
    };
    notice.onclose = () => { if (state.notices.get(row.id) === notice) state.notices.delete(row.id); };
    state.notices.set(row.id, notice);
  } catch { /* a browser that allows notifications only from a service worker */ }
}

function closeNotice(id) {
  state.notices.get(id)?.close();
  state.notices.delete(id);
}

// The status poll's clock (see tick.js); the page's own timer where there are no workers.
function everyTwoSeconds(fn) {
  let fallback = null;
  const useTimer = () => { fallback ||= setInterval(fn, 2000); };
  try {
    const worker = new Worker('/static/tick.js');
    worker.onmessage = fn;
    worker.onerror = () => {  // a server from before tick.js
      worker.terminate();
      useTimer();
    };
  } catch {
    useTimer();
  }
}

// ---- the chat's own worktree --------------------------------------------------------------
// A chat started in a git worktree of its own works on its own branch, in a folder next to the
// repository (see clida/worktrees.py). The bar under the header says where that branch stands,
// and merges it into the branch the chat started from, or removes worktree and branch.

function renderWorktreeBar(tab) {
  const wt = tab.changesCounts?.worktree || null;
  const signature = JSON.stringify([language(), wt, !!tab.worktreeBusy]);
  if (signature === tab.worktreeSignature) return;  // painted every 2 s: keep focus and hover
  tab.worktreeSignature = signature;
  const bar = tab.worktreeBar;
  // The button's role, also while the bar itself holds the focus (its button disabled meanwhile).
  const focused = bar.contains(document.activeElement) ? (document.activeElement.dataset.role || tab.worktreeFocus) : null;
  tab.worktreeFocus = focused;
  bar.hidden = !wt;
  if (!wt) {
    bar.replaceChildren();
    return;
  }
  const where = el('span', 'worktree-where');
  where.append(icon('branch'), ...textWith(wt.base ? 'worktree.from' : 'worktree.detached',
    { branch: el('strong', '', wt.branch), base: el('strong', '', wt.base || '') }));
  where.title = wt.path;
  const facts = [];
  if (!wt.exists) facts.push(t('worktree.gone'));
  else {
    if (wt.entered === false) facts.push(t('worktree.notEntered'));
    if (wt.ahead) facts.push(t('worktree.ahead', { n: wt.ahead }));
    else if (wt.ahead === 0 && !wt.dirty) facts.push(t('worktree.noCommits'));
    if (wt.dirty) facts.push(t('worktree.dirty', { n: wt.dirty }));
    if (wt.behind) facts.push(t('worktree.behind', { n: wt.behind, base: wt.base }));
    if (wt.base_missing) facts.push(t('worktree.baseMissing', { base: wt.base }));
    if (wt.head !== null && wt.head !== undefined) facts.push(wt.head ? t('worktree.otherBranch', { head: wt.head }) : t('worktree.detachedHead'));
  }
  const info = el('span', 'worktree-facts', facts.join(' · '));
  const actions = el('span', 'worktree-actions');
  // Into a local base only: a remote one (origin/development) and a ticket's branch go by merge request.
  if (wt.exists && wt.base && wt.base_local !== false) {
    const merge = el('button', 'btn', t('worktree.merge', { base: wt.base }));
    merge.dataset.role = 'merge';
    merge.title = t('worktree.mergeHint');
    merge.disabled = !!tab.worktreeBusy;
    merge.onclick = () => mergeWorktree(tab);
    actions.append(merge);
  }
  const remove = el('button', 'btn danger', t('worktree.remove'));
  remove.dataset.role = 'remove';
  remove.disabled = !!tab.worktreeBusy;
  remove.onclick = () => removeWorktree(tab);
  actions.append(remove);
  bar.replaceChildren(where, info, actions);
  // A rebuilt button keeps the keyboard focus (back from its question, or busy and done);
  // while it is disabled the bar holds it.
  if (focused) {
    const again = bar.querySelector(`[data-role="${focused}"]`);
    if (again && !again.disabled) again.focus();
    else {
      bar.tabIndex = -1;
      bar.focus();
    }
  }
}

async function worktreeAction(tab, method, path) {
  tab.worktreeBusy = true;
  renderWorktreeBar(tab);
  try {
    return await change(method, `/api/sessions/${tabSession(tab)}/${path}`);
  } finally {
    tab.worktreeBusy = false;
    await loadChanges(tab);  // paints the bar again, with where the branch stands now
  }
}

async function mergeWorktree(tab) {
  const wt = tab.changesCounts?.worktree;
  if (!wt) return;
  const text = textWith('worktree.mergeText', { branch: el('strong', '', wt.branch), base: el('strong', '', wt.base) });
  if (!(await ask({ title: t('worktree.mergeTitle'), text, yes: t('worktree.merge', { base: wt.base }) }))) return;
  try {
    const done = await worktreeAction(tab, 'POST', 'worktree/merge');
    toast(t('worktree.merged', { branch: wt.branch, base: done.into }));
  } catch (e) {
    toast(e.message);
  }
}

async function removeWorktree(tab) {
  // Asked anew: commits or edits made from a shell since the last load must be in the question.
  await loadChanges(tab);
  const wt = tab.changesCounts?.worktree;
  if (!wt) return;
  const keeps = wt.own_branch === false;  // a branch there was already: only the folder goes
  const text = [...textWith(keeps ? 'worktree.removeTextKeep' : 'worktree.removeText',
    { branch: el('strong', '', wt.branch), path: el('code', '', wt.path) })];
  if (wt.dirty) text.push(' ', t('worktree.removeDirty', { n: wt.dirty }));
  else if (wt.registered === false) text.push(' ', t('worktree.removeUnregistered'));
  // Commits no other branch has, whatever the base: deleting the branch loses them.
  if (wt.unmerged) text.push(' ', t('worktree.removeUnmerged', { n: wt.unmerged }));
  else if (wt.unmerged == null) text.push(' ', t('worktree.removeUnknown'));
  if (!(await ask({ title: t('worktree.removeTitle'), text, yes: t('worktree.remove'), danger: true }))) return;
  try {
    await worktreeAction(tab, 'DELETE', 'worktree');
    toast(t(keeps ? 'worktree.removedKeep' : 'worktree.removed', { branch: wt.branch }));
  } catch (e) {
    toast(e.message);
  }
}

// A chat that runs in its repository gets a worktree of its own later, once the ticket and its
// branch are there: the server makes it and asks the chat's CLI to go in (EnterWorktree), which
// takes the chat's history along.
function openMoveDialog(tab) {
  const dialog = $('#move-dialog');
  if (dialog.open) return;
  const choice = branchChoice('move');
  state.moveTarget = tab;
  $('#move-error').textContent = '';
  resetBranchChoice(choice);
  loadBranches(choice, state.byId.get(tabSession(tab))?.cwd || state.terminals.get(tab.id)?.cwd || '');
  dialog.showModal();
  (choice.existing.checked ? choice.branch : choice.base).focus();
}

async function submitMove(ev) {
  ev.preventDefault();
  const tab = state.moveTarget;
  const choice = branchChoice('move');
  const chosen = chosenBranch(choice, $('#move-error'));
  const submit = $('#move-form [type="submit"]');
  if (!chosen || !tab || submit.disabled) return;
  submit.disabled = true;
  try {
    const made = await change('POST', `/api/sessions/${tabSession(tab)}/worktree`, chosen);
    store.set('newWorktreeMode', choice.existing.checked ? 'existing' : 'new');
    $('#move-dialog').close();
    toast(t('worktree.moving', { branch: made.branch }));
    await loadChanges(tab);  // the bar, which says when the CLI is in
  } catch (e) {
    $('#move-error').textContent = e.message;
  } finally {
    submit.disabled = false;
  }
}

// ---- history ------------------------------------------------------------------------------

async function loadHistory(tab, { quiet = false } = {}) {
  const sid = tabSession(tab);
  const box = tab.hist;
  // A background refresh would pull a note being written out from under the cursor; catch up later.
  if (quiet && tab.histInner.querySelector('.note-editor')) {
    tab.stale = true;
    revealMessage(tab);  // a jump asked for now, in what is shown, not later on its own
    return;
  }
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 120;
  if (!quiet) tab.histInner.replaceChildren(el('div', 'loading', t('history.loading')));
  let data;
  try {
    [data] = await Promise.all([api('GET', `/api/sessions/${sid}/messages`), loadNotes(tab, { render: false }), loadMemory(tab)]);
  } catch (e) {
    tab.histInner.replaceChildren(el('div', 'empty-note', e.message));
    tab.jumpTo = null;
    return;
  }
  tab.items = data.items;
  tab.truncated = data.truncated;
  tab.loaded = true;
  tab.stale = false;
  if (quiet && historySignature(tab) === tab.shownSignature) {  // nothing new: leave it be
    revealMessage(tab);
    return;
  }
  renderHistory(tab, { keepPlace: quiet && !atBottom });
  if (!quiet || atBottom) box.scrollTop = box.scrollHeight;
  revealMessage(tab);
}

const historySignature = (tab) => JSON.stringify([language(), tab.showAll, tab.truncated, tab.items, tab.notes]);

// Where the reader is: the first message in view, and the steps and tools they unfolded.
function historyPlace(tab) {
  const top = tab.hist.getBoundingClientRect().top;
  const anchor = [...tab.histInner.querySelectorAll(':scope > [data-index]')].find((node) => node.getBoundingClientRect().bottom > top);
  return {
    open: new Set([...tab.histInner.querySelectorAll('details[open][data-key]')].map((node) => node.dataset.key)),
    index: anchor?.dataset.index,
    offset: anchor ? anchor.getBoundingClientRect().top - top : 0,
  };
}

function restorePlace(tab, place, scroll) {
  for (const node of tab.histInner.querySelectorAll('details[data-key]')) {
    if (!place.open.has(node.dataset.key)) continue;
    node.open = true;
    node.fill?.();  // now, not in the later toggle event, so the scroll below sees the final height
  }
  const anchor = scroll && place.index !== undefined && tab.histInner.querySelector(`:scope > [data-index="${place.index}"]`);
  if (anchor) tab.hist.scrollTop += anchor.getBoundingClientRect().top - tab.hist.getBoundingClientRect().top - place.offset;
}

// keepPlace: the first message in view stays where it is, even when older ones drop out of the window.
function renderHistory(tab, { keepPlace = false } = {}) {
  const place = historyPlace(tab);
  const items = tab.items;
  const start = tab.showAll ? 0 : Math.max(0, items.length - HISTORY_WINDOW);
  const nodes = [];
  if (start > 0) {
    const more = el('button', 'btn more', t('history.more', { n: start }));
    more.onclick = () => {
      const fromBottom = tab.hist.scrollHeight - tab.hist.scrollTop;
      tab.showAll = true;
      renderHistory(tab);
      tab.hist.scrollTop = tab.hist.scrollHeight - fromBottom;
    };
    nodes.push(more);
  } else if (tab.truncated) {
    nodes.push(el('div', 'note', t('history.truncated')));
  }
  if (!items.length) {
    const live = state.terminals.has(tab.id);
    nodes.push(el('div', 'empty-note', t(live ? 'history.emptyLive' : 'history.empty')));
  }
  // Claude's last answer, if nothing was said after it: a form under it answers its questions.
  let last = items.length - 1;
  while (last >= 0 && (items[last].k === 'tool' || items[last].k === 'thinking')) last--;
  const asking = last >= start && items[last].k === 'assistant' && items[last].uid ? last : -1;
  let steps = null;
  for (let i = start; i < items.length; i++) {
    const item = items[i];
    if (item.k === 'tool' || item.k === 'thinking') {
      if (!steps) {
        steps = stepsGroup(i);
        nodes.push(steps.root);
      }
      steps.add(item, i);
      continue;
    }
    steps = null;
    const [node, ...cards] = withNotes(tab, item);
    node.dataset.index = String(i);
    nodes.push(node, ...cards);
    if (i === asking) {
      const form = answerForm(tab, item);
      if (form) nodes.push(form);
    }
  }
  // Notes whose message is no longer in the transcript still deserve a place.
  const shown = new Set(items.map((item) => item.uid));
  const orphans = tab.notes.messages.filter((note) => !shown.has(note.anchor));
  if (orphans.length && items.length) {
    nodes.push(el('div', 'divider', t('note.orphans')));
    for (const note of orphans) nodes.push(noteCard(tab, note, true));
  }
  // Open note editors keep their unsaved text: they go back next to their message or note.
  const editors = [...tab.histInner.querySelectorAll('.note-editor')];
  const focused = editors.some((editor) => editor.contains(document.activeElement)) ? document.activeElement : null;
  tab.histInner.replaceChildren(...nodes);
  for (const editor of editors) {
    const { note, anchor } = editor.dataset;
    const spot = note
      ? tab.histInner.querySelector(`.note-card[data-note="${CSS.escape(note)}"]`)
      : tab.histInner.querySelector(`.msg-wrap[data-uid="${CSS.escape(anchor)}"]`);
    if (note) spot?.replaceWith(editor);  // no card: the note was deleted
    else spot?.after(editor);
  }
  focused?.focus({ preventScroll: true });
  restorePlace(tab, place, keepPlace);
  tab.shownSignature = historySignature(tab);
}

// ---- working state ------------------------------------------------------------------------
// Claude's own notes on where the work stands: a file CLIDA names in the system prompt of each CLI
// it starts and puts into every compaction's summary (clida/memory.py). Unlike the notes below,
// Claude writes and reads it; here it is only shown, folded to one line unless opened.

async function loadMemory(tab) {
  try {
    tab.memory = await api('GET', `/api/sessions/${tabSession(tab)}/memory`);
  } catch {
    return;  // a server from before the working state: no bar
  }
  renderMemory(tab);
}

// Its first line of text, without the Markdown around it: what the folded bar shows.
const memoryPreview = (text) => text.split('\n').map((line) => line.replace(/^[\s#>*+-]+|\*\*|`/g, '').trim()).find(Boolean) || '';

function renderMemory(tab) {
  const bar = tab.memoryBar;
  const data = tab.memory;
  const text = data?.text?.trim();
  if (!text) {
    bar.hidden = true;
    bar.replaceChildren();
    tab.memoryShown = null;
    return;
  }
  const open = store.get('memoryOpen', false);
  const shown = JSON.stringify([language(), open, data.text, data.mtime, data.handover]);
  if (shown === tab.memoryShown) return;  // unchanged: it keeps where it is scrolled to
  tab.memoryShown = shown;
  bar.hidden = false;
  bar.classList.toggle('open', open);
  const head = el('button', 'memory-head');
  head.type = 'button';
  // How it went into the last compaction (the hook's own report, see Desk._handover).
  const handover = data.handover;
  const lost = handover && handover.status !== 'ok';
  head.title = [t('memory.tooltip', { path: data.path }),
    handover?.status === 'ok' ? t('memory.handover', { time: timeLabel(handover.at) }) : '',
    lost ? t(`memory.handover.${handover.status}`, { time: timeLabel(handover.at), error: handover.error || '' }) : ''].filter(Boolean).join('\n');
  head.setAttribute('aria-expanded', String(open));
  head.append(icon(open ? 'chevronDown' : 'chevronRight'), icon('memory'), el('span', 'memory-title', t('memory.title')));
  if (lost) head.append(el('span', 'memory-warn', t('memory.notHandedOver')));
  if (!open) head.append(el('span', 'memory-preview', memoryPreview(text)));
  head.append(el('span', 'memory-meta', t('memory.updated', { time: timeLabel(data.mtime) })));
  head.onclick = () => {
    store.set('memoryOpen', !open);
    for (const other of state.tabs) renderMemory(other);  // one choice for every chat
  };
  bar.replaceChildren(head);
  if (open) {
    const body = el('div', 'md memory-body');
    renderMarkdown(body, data.truncated ? `${data.text}\n\n…` : data.text);
    bar.append(body);
  }
}

// ---- notes --------------------------------------------------------------------------------
// Private notes on a session and on single messages. They live in CLIDA's own store and are never
// typed into a terminal or written to a transcript, so neither the CLI nor the model sees them.

const NOTE_MAX = 2000;

async function loadNotes(tab, { render = true } = {}) {
  try {
    tab.notes = await api('GET', `/api/sessions/${tabSession(tab)}/notes`);
  } catch {
    return;  // no notes, or the server predates them: the view simply shows none
  }
  if (!tab.sessionNote.querySelector('.note-editor')) renderSessionNote(tab);  // keep a note being written
  if (render && tab.loaded) rerenderHistory(tab);
}

// Re-render the history without losing the reader's place in it.
function rerenderHistory(tab) {
  renderHistory(tab, { keepPlace: true });
}

// Paste rendered chat output as markdown instead of flat text (see paste.js).
function pasteAsMarkdown(ev) {
  const html = ev.clipboardData?.getData('text/html');
  const markdown = html && htmlToMarkdown(html);
  if (!markdown) return;
  ev.preventDefault();
  const area = ev.target;
  area.setRangeText(markdown, area.selectionStart, area.selectionEnd, 'end');
  area.dispatchEvent(new Event('input', { bubbles: true }));
}

// flush(text): save the text as it stands, without touching the page; used before a reload
// (see reloadSafely). It skips empty text, so a cleared editor never deletes a stored note.
function noteEditor({ initial = '', onSave, onCancel, onDelete, flush }) {
  const box = el('div', 'note-editor');
  const area = el('textarea');
  box.flush = () => {
    const text = area.value.trim();
    return flush && text && text !== initial.trim() ? flush(text) : null;
  };
  area.maxLength = NOTE_MAX;
  area.value = initial;
  area.rows = initial ? 6 : 4;
  area.placeholder = t('note.placeholder');
  area.addEventListener('paste', pasteAsMarkdown);
  const actions = el('div', 'note-actions');
  actions.append(el('span', 'note-hint', t('note.keys', { mod: MAC ? '⌘' : t('key.ctrl') })));
  if (onDelete) {
    const del = el('button', 'btn danger', t('delete'));
    del.onclick = onDelete;
    actions.append(del);
  }
  const cancel = el('button', 'btn', t('cancel'));
  const save = el('button', 'btn primary', t('save'));
  cancel.onclick = onCancel;
  save.onclick = () => onSave(area.value.trim());
  actions.append(cancel, save);
  area.onkeydown = (ev) => {
    ev.stopPropagation();
    if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) {
      ev.preventDefault();
      onSave(area.value.trim());
    } else if (ev.key === 'Escape') {
      ev.preventDefault();
      onCancel();
    }
  };
  box.append(area, actions);
  requestAnimationFrame(() => area.focus());
  return box;
}

function renderSessionNote(tab) {
  const bar = tab.sessionNote;
  const note = tab.notes.session;
  bar.hidden = !note;
  if (!note) {
    bar.replaceChildren();  // also the editor that just closed, or the note button would find it
    return;
  }
  const body = el('div', 'md');
  renderMarkdown(body, note.body);
  bar.replaceChildren(icon('note'), body);
  bar.title = t('note.clickToEdit');
  bar.onclick = (ev) => { if (!ev.target.closest('a, button')) editSessionNote(tab); };
}

function editSessionNote(tab) {
  const bar = tab.sessionNote;
  if (bar.querySelector('.note-editor') || tab.noteFloat.querySelector('.note-editor')) return;
  const close = () => {
    const floated = !tab.noteFloat.hidden;
    tab.noteFloat.hidden = true;
    tab.noteFloat.replaceChildren();
    renderSessionNote(tab);
    if (floated) tab.term?.focus();  // back to where the user was typing
  };
  const save = async (body) => {
    try {
      const res = await change('PUT', `/api/sessions/${tabSession(tab)}/notes/session`, { body });
      tab.notes.session = res.session;
    } catch (e) {
      toast(e.message);
      return;
    }
    close();
  };
  const editor = noteEditor({
    initial: tab.notes.session?.body || '',
    onSave: save,
    onCancel: close,
    onDelete: tab.notes.session ? () => save('') : null,
    flush: (body) => api('PUT', `/api/sessions/${tabSession(tab)}/notes/session`, { body }),
  });
  // Over the terminal it floats, as the working state does: a bar that grows would take rows from
  // the terminal, and the CLI would draw its whole screen anew as it opens and again as it closes.
  if (tab.root.classList.contains('term-shown')) {
    tab.noteFloat.replaceChildren(editor);
    tab.noteFloat.hidden = false;
    return;
  }
  bar.onclick = null;
  bar.hidden = false;
  bar.title = '';
  bar.replaceChildren(editor);
}

// A user or assistant message, with its buttons (fork from here, restore the files, add a note)
// and the notes anchored to it.
function withNotes(tab, item) {
  const node = renderItem(item, tab);
  if (item.k === 'assistant') enhanceAnswerBlocks(tab, node);
  if (!item.uid || (item.k !== 'user' && item.k !== 'assistant')) return [node];
  const wrap = el('div', `msg-wrap ${item.k}`);
  wrap.dataset.uid = item.uid;
  const add = el('button', 'icon-btn');
  add.title = t('note.message');
  add.append(icon('note'));
  add.onclick = () => {
    if (wrap.nextElementSibling?.classList.contains('note-editor')) return;
    const editor = noteEditor({
      onSave: async (body) => {
        if (!body) {
          editor.remove();
          return;
        }
        try {
          const note = await change('POST', `/api/sessions/${tabSession(tab)}/notes`, {
            anchor: item.uid, role: item.k, preview: item.text.slice(0, 300), body,
          });
          tab.notes.messages.push(note);
        } catch (e) {
          toast(e.message);
          return;
        }
        editor.remove();  // done; other open editors stay
        rerenderHistory(tab);
      },
      onCancel: () => editor.remove(),
      flush: (body) => api('POST', `/api/sessions/${tabSession(tab)}/notes`, {
        anchor: item.uid, role: item.k, preview: item.text.slice(0, 300), body,
      }),
    });
    editor.dataset.anchor = item.uid;
    wrap.after(editor);
  };
  const tools = el('div', 'msg-tools');
  const fork = el('button', 'icon-btn f-fork');
  fork.title = t(item.k === 'user' ? 'fork.beforeHint' : 'fork.afterHint');
  fork.append(icon('fork'));
  fork.onclick = () => forkAt(tab, item);
  tools.append(fork);
  if (item.k === 'user') {
    const rewind = el('button', 'icon-btn f-restoreFiles');
    rewind.title = t('rewind.hint');
    rewind.append(icon('restore'));
    rewind.onclick = () => rewindTo(tab, item);
    tools.append(rewind);
  }
  tools.append(add);
  wrap.append(node, tools);
  const cards = tab.notes.messages.filter((note) => note.anchor === item.uid).map((note) => noteCard(tab, note));
  return [wrap, ...cards];
}

function noteCard(tab, note, withPreview = false) {
  const card = el('div', 'note-card');
  card.dataset.note = note.id;
  const head = el('div', 'note-head');
  head.append(icon('note'), el('span', '', t('note')), el('span', 'note-time', timeLabel(note.updated)));
  const edit = el('button', 'icon-btn');
  edit.title = t('edit');
  edit.append(icon('pencil'));
  head.append(edit);
  const body = el('div', 'md note-body');
  renderMarkdown(body, note.body);
  if (withPreview && note.preview) card.append(el('div', 'note-preview', quote(note.preview)));
  card.append(head, body);
  const remove = async () => {
    if (!(await ask({ title: t('note.deleteTitle'), text: t('note.deleteText'), yes: t('delete'), danger: true }))) return;
    try {
      await change('DELETE', `/api/sessions/${tabSession(tab)}/notes/${note.id}`);
    } catch (e) {
      toast(e.message);
      return;
    }
    tab.notes.messages = tab.notes.messages.filter((n) => n.id !== note.id);
    rerenderHistory(tab);
  };
  edit.onclick = () => {
    const editor = noteEditor({
      initial: note.body,
      onSave: async (text) => {
        if (!text) {
          remove();
          return;
        }
        try {
          Object.assign(note, await change('PUT', `/api/sessions/${tabSession(tab)}/notes/${note.id}`, { body: text }));
        } catch (e) {
          toast(e.message);
          return;
        }
        editor.remove();
        rerenderHistory(tab);
      },
      onCancel: () => {
        editor.remove();
        rerenderHistory(tab);
      },
      onDelete: remove,
      flush: (text) => api('PUT', `/api/sessions/${tabSession(tab)}/notes/${note.id}`, { body: text }),
    });
    editor.dataset.note = note.id;
    card.replaceWith(editor);
  };
  return card;
}

// Where the context was compacted: how (by hand or by the CLI), from how many tokens to how many,
// and the summary that replaced the conversation, folded. The summary is loaded when first opened
// (it can be long, and most stay shut) and kept in the tab, so a re-render shows it at once.
function compaction(item, tab) {
  const { trigger, pre, post } = item.compact;
  const parts = [item.text];
  if (trigger === 'auto' || trigger === 'manual') parts.push(t(`compact.trigger.${trigger}`));
  if (pre && post) parts.push(`${count(pre)} → ${count(post)}`);
  if (!item.summary_id || !tab) return el('div', 'divider', parts.join(' · '));
  parts.push(t('compact.summary'));
  const box = el('details', 'compaction');
  box.dataset.key = `c${item.summary_id}`;
  box.append(el('summary', 'divider', parts.join(' · ')));
  box.fill = () => {  // on first open; also called directly when a re-render opens it again
    if (box.dataset.filled) return;
    box.dataset.filled = '1';
    const body = box.querySelector('.compaction-body') || box.appendChild(el('div', 'md compaction-body'));
    tab.summaries ??= new Map();
    const known = tab.summaries.get(item.summary_id);
    if (known !== undefined) {
      renderMarkdown(body, known);
      return;
    }
    body.replaceChildren(el('div', 'loading', t('compact.loading')));
    api('GET', `/api/sessions/${tabSession(tab)}/summaries/${item.summary_id}`).then(({ text }) => {
      tab.summaries.set(item.summary_id, text);
      renderMarkdown(body, text);
    }, (e) => {
      body.replaceChildren(el('div', 'empty-note', e.message));
      delete box.dataset.filled;  // opened again, it tries again
    });
  };
  box.addEventListener('toggle', () => { if (box.open) box.fill(); });
  return box;
}

function renderItem(item, tab = null) {
  switch (item.k) {
    case 'user': {
      const node = el('div', 'msg user');
      node.append(el('div', 'bubble', item.text));
      return node;
    }
    case 'assistant': {
      const node = el('div', 'msg assistant md');
      renderMarkdown(node, item.text);
      return node;
    }
    case 'command': {
      const node = el('div', 'msg command');
      node.append(el('code', '', item.text));
      return node;
    }
    case 'output':
      return el('pre', 'cmd-output', item.text);
    case 'divider':
      return item.compact ? compaction(item, tab) : el('div', 'divider', item.text);
    default:
      return el('div', 'note', item.text || '');
  }
}

// index: the first item's place in the history, a key that stays the same across re-renders.
function stepsGroup(index) {
  const root = el('details', 'steps');
  root.dataset.index = String(index);
  root.dataset.key = `s${index}`;
  const summary = el('summary');
  const body = el('div', 'steps-body');
  root.append(summary, body);
  const names = [];
  let tools = 0;
  let errors = 0;
  let thoughts = 0;
  return {
    root,
    add(item, i) {
      body.append(renderStep(item, i));
      if (item.k === 'tool') {
        tools += 1;
        if (!names.includes(item.name)) names.push(item.name);
        if (item.error) errors += 1;
      } else {
        thoughts += 1;
      }
      const label = tools
        ? `${t('steps', { n: tools })} · ${names.slice(0, 4).join(', ')}${names.length > 4 ? ' …' : ''}`
        : t('thinking');
      summary.replaceChildren(el('span', '', label));
      if (errors) summary.append(el('span', 'badge', t('errors', { n: errors })));
    },
  };
}

function renderStep(item, index) {
  if (item.k === 'thinking') {
    const node = el('div', 'thinking md');
    renderMarkdown(node, item.text);
    return node;
  }
  const node = el('details', 'tool');
  node.dataset.key = `t${index}`;
  const summary = el('summary');
  summary.append(el('span', 'tool-name', item.name), el('span', 'tool-sum', item.summary));
  if (item.error) summary.append(el('span', 'badge', t('error')));
  node.append(summary);
  node.fill = () => {  // on first open; also called directly when a re-render opens it again
    if (node.dataset.filled) return;
    node.dataset.filled = '1';
    if (item.input && item.input !== item.summary) node.append(toolInput(item));
    if (item.result) node.append(el('pre', '', item.result));
  };
  node.addEventListener('toggle', () => { if (node.open) node.fill(); });
  return node;
}

function toolInput(item) {
  if (item.name !== 'Edit') return el('pre', '', item.input);
  const pre = el('pre', 'diff');
  for (const line of item.input.split('\n')) {
    const cls = line.startsWith('- ') ? 'diff-del' : line.startsWith('+ ') ? 'diff-add' : '';
    pre.append(el('span', cls, line + '\n'));
  }
  return pre;
}

// ---- back to a message -------------------------------------------------------------------
// Fork: a new chat with the conversation up to a message (from a prompt: up to just before it,
// and the prompt is typed in again to be changed). Restore: the files Claude changed with its
// edit tools from a prompt on go back to how they were before it, from the CLI's checkpoints.
// Together they are the CLI's /rewind, without losing the chat as it was.

const EDIT_TOOLS = ['Edit', 'MultiEdit', 'Write', 'NotebookEdit'];

async function forkAt(tab, item) {
  const before = item.k === 'user';
  if (!(await ask({ title: t('fork.title'), text: t(before ? 'fork.textUser' : 'fork.textAssistant'), yes: t('fork.yes') }))) return;
  let started;
  try {
    started = await change('POST', `/api/sessions/${tabSession(tab)}/fork`, { anchor: item.uid, role: item.k });
    await refreshSessions();  // its title and terminal, before its tab opens
  } catch (e) {
    toast(e.message);
    return;
  }
  if (!findTab(started.id)) addTab(started.id, 'terminal', started.session_id);
  activate(started.id);
  if (before) typeWhenReady(started.id, item.text);
}

const TYPED_MAX = 8000;  // longer prompts go to the clipboard: typing them in would take too long (as in app.py)

// Type a prompt into a session that is starting, unsent, once its CLI says it is ready. If it
// never does, the text goes to the clipboard instead.
async function typeWhenReady(terminalId, text) {
  for (let waited = 0; text.length <= TYPED_MAX && waited < 30000; waited += 500) {
    await sleep(500);
    await refreshStatus();
    const row = state.terminals.get(terminalId);
    if (!row || row.status === 'exited') break;
    if (row.status === 'idle' && row.reported) {
      try {
        await api('POST', `/api/terminals/${terminalId}/prompt`, { text, submit: false });
        return;
      } catch {
        break;
      }
    }
  }
  if (!(await writeClipboard(text))) toast(t('fork.notCopied'));
  else toast(t(text.length > TYPED_MAX ? 'fork.copiedLong' : 'fork.copied'));
}

async function rewindTo(tab, item) {
  const sid = tabSession(tab);
  if (state.bySession.has(sid) || state.external.has(sid)) {
    toast(t('rewind.stopFirst'));
    return;
  }
  // The files changed from this prompt on, as the history shows them: what the question names.
  const cwd = state.byId.get(sid)?.cwd;
  // By uid: a reload with nothing new keeps the drawn messages but brings new item objects.
  const from = tab.items.findIndex((other) => other.uid === item.uid);
  if (from < 0) {
    toast(t('search.notShown'));
    return;
  }
  const files = [...new Set(tab.items.slice(from)
    .filter((step) => step.k === 'tool' && EDIT_TOOLS.includes(step.name) && step.summary && !step.error)
    .map((step) => (cwd && step.summary.startsWith(`${cwd}/`) ? step.summary.slice(cwd.length + 1) : step.summary)))];
  if (!files.length) {
    toast(t('rewind.none'));
    return;
  }
  const list = el('span', 'ask-files');
  for (const file of files.slice(0, 8)) list.append(el('code', '', file), el('br'));
  if (files.length > 8) list.append(t('rewind.more', { n: files.length - 8 }));
  const text = [t('rewind.text'), list];
  if (!(await ask({ title: t('rewind.title'), text, yes: t('rewind.yes'), danger: true }))) return;
  try {
    await api('POST', `/api/sessions/${sid}/rewind-files`, { anchor: item.uid, role: item.k });
  } catch (e) {
    toast(e.message);
    return;
  }
  toast(t('rewind.done'));
  loadChanges(tab);
}

// ---- changes ------------------------------------------------------------------------------
// What the chat changed, laid out like a GitLab merge request: the changed files on the left (as
// a tree or a list, with a search), their diffs on the right. Click a line number to comment on a
// line, Shift+click to take a range. "Send to Claude" types all comments into this chat's own
// session as one prompt, resuming it first if it is not running.

const DIFF_COLLAPSE_ROWS = 800;  // a diff with more rows starts collapsed
const SCROLL_ANCHORING = CSS.supports('overflow-anchor', 'auto');
// A step's line height and its extra height (heading, margins, padding), measured once.
let stepPx = null;
function stepSizes() {
  if (!stepPx) {
    const probe = el('div', 'mr-file');
    probe.style.cssText = 'position:absolute;visibility:hidden;left:-9999px;width:600px';
    const measure = (lines) => {
      const step = stepBlock({ tool: 'Edit', ts: null, lines: Array(lines).fill('x'), replaced: false });
      probe.replaceChildren(step);
      return step.getBoundingClientRect().height;
    };
    document.body.append(probe);
    const one = measure(1);
    const eleven = measure(11);
    probe.remove();
    stepPx = { line: (eleven - one) / 10 || 15, extra: one - (eleven - one) / 10 || 40 };
  }
  return stepPx;
}

// The height of one diff row as the stylesheet draws it, measured once.
let diffRowPx = 0;
function rowHeight() {
  if (!diffRowPx) {
    const probe = el('div', 'net-diff');
    probe.style.cssText = 'position:absolute;visibility:hidden;left:-9999px';
    const row = el('div', 'dl');
    row.append(el('span', 'code', 'x'));
    probe.append(row);
    document.body.append(probe);
    diffRowPx = row.getBoundingClientRect().height || 19;
    probe.remove();
  }
  return diffRowPx;
}
const PROMPT_CODE_LINES = 60;    // code lines quoted per comment in the prompt

// Without the diffs unless the view is shown: the other tabs only need the counts, and showing
// the view loads them in full (showView).
async function loadChanges(tab) {
  if (state.byId.get(tabSession(tab))?.ghost) return;  // only its prompts are left: no changes to show
  const seq = tab.changesSeq = (tab.changesSeq || 0) + 1;
  const brief = tab.view !== 'changes';
  let data;
  try {
    data = await api('GET', `/api/sessions/${tabSession(tab)}/changes${brief ? '?brief=1' : ''}`);
  } catch (e) {
    if (seq !== tab.changesSeq) return;
    if (!brief) tab.changesInner.replaceChildren(el('div', 'empty-note', e.message));
    if (e.status === 404 && tab.changesCounts) {  // the chat is gone (a worktree-only one, removed): no stale bar
      tab.changesCounts = null;
      paintView(tab);
    }
    return;
  }
  if (seq !== tab.changesSeq) return;  // a newer load went out meanwhile
  // The header and the switch take the latest counts from either kind of load; the view is only
  // ever drawn from a full one, which has the diffs and where each file stands in git.
  tab.changesCounts = data;
  if (!brief) {
    tab.changes = data;
    const signature = JSON.stringify([language(), data]);
    // A comment being written stays: the view catches up once it is saved or dropped.
    if (tab.changesInner.querySelector('.cform') || tab.mrDragging) tab.changesStale ||= signature !== tab.changesSignature;
    else if (signature !== tab.changesSignature) renderChanges(tab);  // unchanged: keep scroll and open files
    tab.changesSignature = signature;
  }
  paintView(tab);
}

const reviewKey = (tab) => `review.${tabSession(tab)}`;
const reviewOf = (tab) => (tab.review ||= store.get(reviewKey(tab), []));
const saveReview = (tab) => store.set(reviewKey(tab), tab.review);

function renderChanges(tab) {
  tab.changesStale = false;
  const { files } = tab.changes;
  // The commit box is kept over redraws, with what is typed in it; moving it drops the focus.
  const typing = tab.commitBox?.contains(document.activeElement) ? document.activeElement : null;
  const caret = typing && 'selectionStart' in typing ? [typing.selectionStart, typing.selectionEnd] : null;
  // A ticked file that is committed meanwhile (by Claude, say), or gone from the list, is unticked.
  const pickable = new Set(files.filter(committable).map((f) => f.path));
  tab.picked = new Set([...(tab.picked || [])].filter((path) => pickable.has(path)));
  // Back to the same file and place after the redraw: the diffs above have only estimated
  // heights until drawn, so the same scroll offset could be in another file.
  const keep = { anchor: viewAnchor(tab), main: tab.mrMain?.scrollTop || 0, side: tab.mrList?.scrollTop || 0 };
  tab.mrObserver?.disconnect();
  tab.collapsed ||= new Set(files.filter((f) => (f.net?.length || 0) > DIFF_COLLAPSE_ROWS).map((f) => f.path));
  const layout = el('div', 'mr');
  const side = el('aside', 'mr-files');
  const column = el('div', 'mr-col');  // the review bar stays on top, the diffs scroll under it
  const main = el('div', 'mr-main');
  tab.mrMain = main;
  // Comment boxes sit in rows as wide as the longest code line; they take the width in view.
  tab.mrResize?.disconnect();
  tab.mrResize = new ResizeObserver(() => main.style.setProperty('--mr-width', `${main.clientWidth}px`));
  tab.mrResize.observe(main);

  const head = el('div', 'mr-files-head');
  const title = el('div', 'mr-files-title');
  title.append(el('strong', '', t('changes.filesTitle')), el('span', 'count-badge', String(files.length)));
  const modes = el('div', 'mr-modes');
  for (const mode of ['list', 'tree']) {
    const button = el('button', `icon-btn${(store.get('changesTree', true) ? 'tree' : 'list') === mode ? ' on' : ''}`);
    button.title = t(`changes.${mode}`);
    button.append(icon(mode === 'tree' ? 'tree' : 'list'));
    button.onclick = () => {
      store.set('changesTree', mode === 'tree');
      // The diffs take the list's order too, but not over a comment being written: they follow
      // once it is saved or dropped, as after a refresh.
      if (tab.changesInner.querySelector('.cform')) {
        for (const other of modes.children) other.classList.toggle('on', other === button);
        tab.changesStale = true;
        renderFileList(tab);
      } else {
        renderChanges(tab);
      }
    };
    modes.append(button);
  }
  head.append(title, modes);
  const search = el('label', 'search mr-search');
  const query = el('input');
  query.type = 'search';
  query.placeholder = t('changes.search');
  query.value = tab.fileQuery || '';
  query.autocomplete = 'off';
  query.spellcheck = false;
  query.oninput = () => {
    tab.fileQuery = query.value;
    renderFileList(tab);
  };
  const glass = el('span');
  glass.append(icon('search'));
  search.append(glass, query);
  tab.mrQuery = query;
  const list = el('div', 'mr-tree');
  tab.mrList = list;
  side.append(head, search, list, commitBox(tab));

  main.append(changesTop(tab));
  tab.mrReview = el('div', 'mr-review');
  renderReviewBar(tab);
  if (!files.length) main.append(el('div', 'empty-note', t('changes.none')));
  // Diffs are drawn when they come near the screen: a chat can change hundreds of files.
  tab.mrObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) if (entry.isIntersecting) entry.target.fill?.();
  }, { root: main, rootMargin: '600px 0px' });
  tab.mrBlocks = new Map();
  // In the order of the file list: repository by repository, files outside any last, and in each
  // the tree's order (folders before the files next to them) or, as a list, by path.
  const byPath = pathCompare();
  const ordered = [...files].sort((a, b) => (!a.repo) - (!b.repo) || (a.repo?.top || '').localeCompare(b.repo?.top || '')
    || byPath(groupPath(a), groupPath(b)));
  for (const file of ordered) {
    const block = fileBlock(tab, file);
    tab.mrBlocks.set(file.path, block);
    main.append(block);
    tab.mrObserver.observe(block);
  }
  column.append(tab.mrReview, main);
  layout.append(side, column);
  tab.changesInner.replaceChildren(layout);
  renderFileList(tab);
  renderCommitBox(tab);
  if (typing) {
    typing.focus({ preventScroll: true });
    if (caret) typing.setSelectionRange(...caret);
  }
  const anchored = keep.anchor && tab.mrBlocks.get(keep.anchor.path);
  if (anchored) {
    anchored.fill();
    main.scrollTop = anchored.offsetTop - main.offsetTop + keep.anchor.offset;
  } else {
    main.scrollTop = keep.main;
  }
  list.scrollTop = keep.side;
}

// The file at the top of the view and how far into it the view is.
function viewAnchor(tab) {
  if (!tab.mrMain || !tab.mrBlocks || !tab.mrMain.scrollTop) return null;
  const top = tab.mrMain.getBoundingClientRect().top;
  for (const [path, block] of tab.mrBlocks) {
    const rect = block.getBoundingClientRect();
    if (rect.bottom > top) return { path, offset: top - rect.top };
  }
  return null;
}

function changesTop(tab) {
  const { files, git, commits = [] } = tab.changes;
  const top = el('div', 'mr-top');
  const line = el('div', 'changes-sum');
  if (git) {
    const where = el('span', 'changes-branch');
    where.append(icon('branch'), git.branch || t('changes.detached'));
    line.append(where, el('span', 'muted', t('changes.dirty', { n: git.dirty })));
  }
  for (const status of ['added', 'modified', 'deleted']) {
    const n = files.filter((f) => f.status === status).length;
    if (n) line.append(el('span', `status-text ${status}`, t(`changes.n.${status}`, { n })));
  }
  const added = files.reduce((n, f) => n + (f.added || 0), 0);
  const removed = files.reduce((n, f) => n + (f.removed || 0), 0);
  if (added || removed) line.append(el('span', 'diff-add', `+${added}`), el('span', 'diff-del', `−${removed}`));
  // Will it be committed? Counted by where each file stands in git now.
  const pending = files.filter((f) => ['staged', 'unstaged', 'partly', 'untracked'].includes(f.state)).length;
  const kinds = [['committed', files.filter((f) => f.state === 'committed').length], ['pending', pending],
    ['ignored', files.filter((f) => f.state === 'ignored').length], ['outside', files.filter((f) => !f.repo).length]];
  for (const [kind, n] of kinds) if (n) line.append(el('span', `git-count ${kind}`, t(`git.n.${kind}`, { n })));
  const hint = el('span', 'mr-hint', 'ⓘ');
  hint.title = t('changes.hint');
  line.append(hint);
  top.append(line);
  if (commits.length) top.append(commitList(tab, commits));
  return top;
}

// ---- file list: tree or list, filtered by the search -------------------------------------

// A search like GitLab's: *.vue or src/**/x.js as a pattern, anything else as part of the path.
function fileMatcher(query) {
  const q = query.trim().toLowerCase();
  if (!q) return () => true;
  if (!/[*?]/.test(q)) return (path) => path.toLowerCase().includes(q);
  const pattern = q.split('**').map((part) => part.split('*').map((s) => s.split('?')
    .map((x) => x.replace(/[.+^${}()|[\]\\]/g, '\\$&')).join('[^/]')).join('[^/]*')).join('.*');
  const re = new RegExp(`(^|/)${pattern}$`);
  return (path) => re.test(path.toLowerCase());
}

// A file's path in its group: inside its repository, or as labelled outside of one.
const groupPath = (file) => (file.repo ? file.rel : file.label);

// One group per repository (with its branch), and one for files outside any: what can be
// committed where, and what never will be.
function renderFileList(tab) {
  const match = fileMatcher(tab.fileQuery || '');
  const files = tab.changes.files.filter((f) => match(groupPath(f)) || match(f.label));
  const list = tab.mrList;
  if (!files.length) {
    list.replaceChildren(el('div', 'mr-none', t(tab.changes.files.length ? 'changes.noMatch' : 'changes.none')));
    return;
  }
  const groups = new Map();
  for (const file of files) {
    const key = file.repo ? file.repo.top : '';
    if (!groups.has(key)) groups.set(key, { repo: file.repo, files: [] });
    groups.get(key).files.push(file);
  }
  const rows = [];
  const byPath = pathCompare();
  tab.pickBoxes = new Map();  // path -> its box, and each repository's box with its files
  tab.groupPicks = [];
  tab.canPick = tab.changes.files.some(committable);  // rows keep a box's room then, aligned
  for (const [key, group] of [...groups].sort(([a], [b]) => (!a) - (!b) || a.localeCompare(b))) {
    const head = el('div', `mr-group${group.repo ? '' : ' outside'}`);
    if (group.repo) {
      const pickable = group.files.filter(committable);
      if (pickable.length) head.append(groupPick(tab, pickable));
      head.append(icon('branch'), el('strong', '', group.repo.name), el('span', 'muted', group.repo.branch || t('changes.detached')));
      head.title = group.repo.top;
      const push = tab.changes.push?.[key];
      if (push?.unpushed) {
        const ahead = el('span', 'push-badge', `↑${push.unpushed}`);
        ahead.title = t('commit.unpushed', { n: push.unpushed, target: push.target, fresh: push.new });
        head.append(ahead);
      }
    } else {
      head.append(el('strong', '', t('git.outside')));
      head.title = t('git.outsideHint');
    }
    rows.push(head);
    rows.push(...(store.get('changesTree', true) ? treeRows(tab, group.files)
      : [...group.files].sort((a, b) => byPath(groupPath(a), groupPath(b))).map((file) => fileRow(tab, file, groupPath(file), 0))));
  }
  list.replaceChildren(...rows);
  syncPicks(tab);
}

// The order of the file list, which the diffs follow: the tree's, or by path as a list.
const pathCompare = () => (store.get('changesTree', true) ? treeCompare : (a, b) => a.localeCompare(b));

// The tree's order for two paths: by folder, a folder before the files beside it.
function treeCompare(a, b) {
  const x = a.split('/');
  const y = b.split('/');
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    if (x[i] === y[i]) continue;
    const xFile = i === x.length - 1;
    const yFile = i === y.length - 1;
    return xFile !== yFile ? (xFile ? 1 : -1) : x[i].localeCompare(y[i]);
  }
  return x.length - y.length;
}

// Folders with a single folder in them and no files are one row, as in GitLab: group/project.
function treeRows(tab, files) {
  const root = { dirs: new Map(), files: [] };
  for (const file of files) {
    const parts = groupPath(file).split('/');
    let node = root;
    for (const part of parts.slice(0, -1)) {
      if (!node.dirs.has(part)) node.dirs.set(part, { dirs: new Map(), files: [] });
      node = node.dirs.get(part);
    }
    node.files.push(file);
  }
  const rows = [];
  const walk = (node, depth) => {
    for (let [name, dir] of [...node.dirs].sort(([a], [b]) => a.localeCompare(b))) {
      while (dir.dirs.size === 1 && !dir.files.length) {
        const [[inner, next]] = dir.dirs;
        name = `${name}/${inner}`;
        dir = next;
      }
      const row = el('div', 'mr-row dir');
      row.style.setProperty('--depth', depth);
      row.append(icon('folder'), el('span', 'mr-dirname', name));
      rows.push(row);
      walk(dir, depth + 1);
    }
    for (const file of node.files.sort((a, b) => groupPath(a).localeCompare(groupPath(b)))) {
      rows.push(fileRow(tab, file, groupPath(file).split('/').pop(), depth));
    }
  };
  walk(root, 0);
  return rows;
}

function fileRow(tab, file, name, depth) {
  const row = el('div', `mr-row file ${file.status}`);
  row.style.setProperty('--depth', depth);
  row.title = file.path;
  row.tabIndex = 0;
  if (tab.canPick) row.append(pickBox(tab, file));
  row.append(icon('file'), middleEllipsis(name));
  if (file.added != null && (file.added || file.removed)) {
    row.append(el('span', 'diff-add', `+${file.added}`), el('span', 'diff-del', `-${file.removed}`));
  }
  row.append(gitMark(file), statusIcon(file.status));
  const go = () => {
    const block = tab.mrBlocks.get(file.path);
    if (!block) return;
    if (tab.collapsed.delete(file.path)) block.setCollapsed(false);
    tab.mrMain.scrollTop = block.offsetTop - tab.mrMain.offsetTop;
    block.fill();  // it is in view now; not left to the observer's next round
  };
  row.onclick = go;
  row.onkeydown = (ev) => { if (ev.key === 'Enter') go(); };
  return row;
}

// Long names keep their end in view: "DeliveryQuant…tyHelper.php", as in GitLab.
function middleEllipsis(name) {
  const box = el('span', 'mid');
  const cut = name.length > 16 ? name.length - 12 : name.length;
  box.append(el('span', 'mid-a', name.slice(0, cut)), el('span', 'mid-b', name.slice(cut)));
  return box;
}

// Where a file stands in git, for "will it be committed?": a small mark in the file list ...
const GIT_MARKS = { committed: '✓', staged: '+', partly: '±', unstaged: '●', untracked: '?', ignored: '⊘', unknown: '…' };

function gitState(file) {
  return file.repo ? file.state : 'outside';
}

function gitText(file) {
  const state = gitState(file);
  return state === 'committed' && file.commit
    ? t('git.committedIn', { sha: file.commit.sha.slice(0, 7) })
    : t(`git.${state}`);
}

function gitMark(file) {
  const state = gitState(file);
  const mark = el('span', `git-mark ${state}`, GIT_MARKS[state] || '');
  mark.title = [gitText(file), file.commit?.subject].filter(Boolean).join(' · ');
  return mark;
}

// ... and in words above its diff.
function gitChip(file) {
  const state = gitState(file);
  const chip = el('span', `git-chip ${state}`, gitText(file));
  chip.title = state === 'outside' ? t('git.outsideHint') : [file.repo.name, file.commit?.subject].filter(Boolean).join(' · ');
  return chip;
}

const STATUS_ICONS = {
  added: '<path d="M12 8.5v7M8.5 12h7"/>',
  modified: '<circle cx="12" cy="12" r="2.2" fill="currentColor" stroke="none"/>',
  deleted: '<path d="M8.5 12h7"/>',
};

function statusIcon(status) {
  const box = el('span', `status-icon ${status}`);
  box.title = t(`changes.status.${status}`);
  const inner = STATUS_ICONS[status === 'gone' ? 'deleted' : status] || '';
  box.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="4" y="4" width="16" height="16" rx="3"/>${inner}</svg>`;
  return box;
}

// The commits made while the chat ran, newest first, like the commits tab of a merge request.
function commitList(tab, commits) {
  const box = el('details', 'change-commits');
  box.open = !!tab.commitsOpen;
  box.addEventListener('toggle', () => { tab.commitsOpen = box.open; });
  box.append(el('summary', '', t('changes.commits', { n: commits.length })));
  const repos = new Set(commits.map((c) => c.repo)).size;
  for (const commit of commits) {
    const row = el('div', 'commit');
    const when = new Date(commit.time * 1000);
    row.append(el('code', 'commit-sha', commit.sha.slice(0, 7)), el('span', 'commit-subject', commit.subject),
      el('span', 'commit-when', [repos > 1 && commit.repo, timeLabel(commit.time)].filter(Boolean).join(' · ')));
    row.title = `${commit.sha} · ${when.toLocaleString(locale())}`;
    box.append(row);
  }
  return box;
}

// ---- committing the ticked files, and pushing ---------------------------------------------
// Tick files in the list, write a message, commit: the server commits them as they are on disk,
// in each repository they are in, and pushes the branch there if asked (see clida/commits.py).
// Other staged files stay staged and out of it. Pushing alone takes the commits made before.
// A push into a remote's default branch (development, main) is asked first: a chat moved into its
// worktree later leaves its first changes in the repository, on that branch.

const committable = (file) => !!file.repo && ['staged', 'unstaged', 'partly', 'untracked'].includes(file.state);

const commitDraftKey = (tab) => `commitMessage.${tabSession(tab)}`;

function pickBox(tab, file) {
  if (!committable(file)) return el('span', 'pick-slot f-commitPush');
  const box = el('input', 'pick f-commitPush');
  box.type = 'checkbox';
  box.title = t('commit.pick');
  box.onclick = (ev) => ev.stopPropagation();  // ticks it, without jumping to the diff
  box.onkeydown = (ev) => ev.stopPropagation();  // Enter on the row jumps there, not on its box
  box.onchange = () => {
    if (box.checked) tab.picked.add(file.path);
    else tab.picked.delete(file.path);
    syncPicks(tab);
    renderCommitBox(tab);
  };
  tab.pickBoxes.set(file.path, box);
  return box;
}

// Ticks the files of the repository that the search shows, or unticks them.
function groupPick(tab, files) {
  const box = el('input', 'pick f-commitPush');
  box.type = 'checkbox';
  box.title = t('commit.pickAll');
  box.onchange = () => {
    for (const file of files) {
      if (box.checked) tab.picked.add(file.path);
      else tab.picked.delete(file.path);
    }
    syncPicks(tab);
    renderCommitBox(tab);
  };
  tab.groupPicks.push({ box, files });
  return box;
}

function syncPicks(tab) {
  for (const [path, box] of tab.pickBoxes || []) box.checked = tab.picked.has(path);
  for (const { box, files } of tab.groupPicks || []) {
    const n = files.filter((f) => tab.picked.has(f.path)).length;
    box.checked = n === files.length;
    box.indeterminate = n > 0 && n < files.length;
  }
}

// Made once per tab and moved into each redraw of the view, so a message being written stays.
function commitBox(tab) {
  if (tab.commitBox) return tab.commitBox;
  const box = el('div', 'commit-box f-commitPush');
  const area = el('textarea');
  area.rows = 3;
  area.value = store.get(commitDraftKey(tab), '');
  area.oninput = () => {
    // Kept over a reload; nothing stored for a chat without a draft.
    if (area.value) store.set(commitDraftKey(tab), area.value);
    else store.remove(commitDraftKey(tab));
    renderCommitBox(tab);
  };
  area.onkeydown = (ev) => {
    if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) {
      ev.preventDefault();
      commitPicked(tab, false);
    }
  };
  const info = el('div', 'commit-info');
  const error = el('div', 'commit-error');
  const commit = el('button', 'btn');
  commit.onclick = () => commitPicked(tab, false);
  const both = el('button', 'btn primary');
  both.onclick = () => commitPicked(tab, true);
  const actions = el('div', 'commit-actions');
  actions.append(commit, both);
  const pushes = el('div', 'commit-pushes');
  box.append(area, info, error, actions, pushes);
  box.parts = { area, info, error, commit, both, pushes };
  tab.commitBox = box;
  return box;
}

function renderCommitBox(tab) {
  const box = tab.commitBox;
  if (!box || !tab.changes) return;
  const { area, info, error, commit, both, pushes } = box.parts;
  const pickable = tab.changes.files.filter(committable);
  const picked = pickable.filter((f) => tab.picked.has(f.path));
  const repos = new Set(picked.map((f) => f.repo.top)).size;
  const unpushed = Object.entries(tab.changes.push || {}).filter(([, push]) => push?.unpushed);
  const busy = tab.commitBusy;
  box.hidden = !pickable.length && !unpushed.length && !area.value && !tab.commitError;
  area.placeholder = t('commit.placeholder');
  const hint = el('span', 'mr-hint', 'ⓘ');
  hint.title = t('commit.hint');
  info.replaceChildren(el('span', '', picked.length ? t('commit.picked', { n: picked.length, repos }) : t('commit.pickHint')), hint);
  error.hidden = !tab.commitError;
  error.textContent = tab.commitError || '';
  const ready = picked.length && area.value.trim() && !busy;
  commit.textContent = t(busy === 'commit' ? 'commit.committing' : 'commit.commit');
  both.textContent = t(busy === 'both' ? 'commit.committingPush' : 'commit.commitPush');
  commit.disabled = both.disabled = !ready;
  const several = Object.keys(tab.changes.push || {}).length > 1;
  pushes.replaceChildren(...unpushed.map(([top, push]) => {
    const row = el('div', 'commit-push');
    const what = el('span', '', (several ? `${top.split('/').pop()}: ` : '')
      + t('commit.unpushed', { n: push.unpushed, target: push.target, fresh: push.new }));
    what.title = top;
    const go = el('button', 'btn', t(busy === top ? 'commit.pushing' : 'commit.push'));
    go.disabled = !!busy;
    go.onclick = () => pushRepo(tab, top);
    row.append(what, go);
    return row;
  }));
}

// Where a push of these repositories would go into the remote's default branch: "origin/development".
const defaultTargets = (tab, tops) => tops.map((top) => tab.changes.push?.[top]).filter((push) => push?.default)
  .map((push) => push.target);

const askDefault = (targets) => ask({ title: t('commit.defaultTitle'),
  text: t('commit.defaultText', { targets: targets.join(', '), n: targets.length }), yes: t('commit.defaultYes'), danger: true });

async function commitPicked(tab, push) {
  const { area } = tab.commitBox.parts;
  const message = area.value.trim();
  const files = tab.changes.files.filter((f) => committable(f) && tab.picked.has(f.path));
  if (!message || !files.length || tab.commitBusy) return;
  const tops = [...new Set(files.map((f) => f.repo.top))];
  const targets = push ? defaultTargets(tab, tops) : [];
  // Asked only when there is something to ask: otherwise busy at once, against a second click.
  if (targets.length && (!(await askDefault(targets)) || tab.commitBusy)) return;
  tab.commitBusy = push ? 'both' : 'commit';
  tab.commitError = '';
  renderCommitBox(tab);
  try {
    const { repos } = await api('POST', `/api/sessions/${tabSession(tab)}/commit`,
      { paths: files.map((f) => f.path), message, push, allow_default: tops });
    const several = repos.length > 1;
    const done = [];
    const errors = [];
    for (const repo of repos) {
      const name = several ? `${repo.repo}: ` : '';
      if (repo.error) {
        errors.push(name + repo.error);
        continue;
      }
      // Committed: its files are no longer ticked, the others stay for another try.
      for (const file of files) if (file.repo.top === repo.top) tab.picked.delete(file.path);
      done.push(t('commit.done', { sha: repo.commit.sha.slice(0, 7), repo: several ? repo.repo : '' }));
      if (repo.pushed) done.push(t('commit.pushed', { target: repo.pushed }));
      if (repo.push_error) errors.push(`${name}${t('commit.pushFailed')}\n${repo.push_error}`);
    }
    if (repos.every((repo) => repo.commit)) {
      area.value = '';
      store.remove(commitDraftKey(tab));
    }
    tab.commitError = errors.join('\n\n');
    if (done.length) toast(done.join(' · '));
  } catch (e) {
    tab.commitError = e.message;
  } finally {
    tab.commitBusy = null;
    await loadChanges(tab);  // where the files stand in git now, and what is left to push
    renderCommitBox(tab);
    syncPicks(tab);
  }
}

async function pushRepo(tab, top) {
  if (tab.commitBusy) return;
  const targets = defaultTargets(tab, [top]);
  if (targets.length && (!(await askDefault(targets)) || tab.commitBusy)) return;
  tab.commitBusy = top;
  tab.commitError = '';
  renderCommitBox(tab);
  try {
    const done = await api('POST', `/api/sessions/${tabSession(tab)}/push`, { repo: top, allow_default: true });
    toast(t('commit.pushed', { target: done.target }));
  } catch (e) {
    tab.commitError = e.message;
  } finally {
    tab.commitBusy = null;
    await loadChanges(tab);
    renderCommitBox(tab);
  }
}

// ---- diffs --------------------------------------------------------------------------------

function fileBlock(tab, file) {
  const block = el('section', `mr-file ${file.status}`);
  const head = el('header', 'mr-file-head');
  const toggle = el('button', 'icon-btn');
  const path = el('span', 'mr-file-path');
  const slash = file.label.lastIndexOf('/');
  path.append(el('span', 'muted', file.label.slice(0, slash + 1)), el('strong', '', file.label.slice(slash + 1)));
  path.title = file.path;
  head.append(toggle, statusIcon(file.status), path);
  if (file.status === 'gone' || file.status === 'unchanged') head.append(el('span', `status-text ${file.status}`, t(`changes.status.${file.status}`)));
  if (file.source === 'git') {
    const via = el('span', 'change-via', t('changes.viaShell'));
    via.title = t('changes.viaShellHint');
    head.append(via);
  }
  head.append(gitChip(file));
  if (file.added != null && (file.added || file.removed)) {
    head.append(el('span', 'diff-add', `+${file.added}`), el('span', 'diff-del', `−${file.removed}`));
  }
  const body = el('div', 'mr-file-body');
  // Until drawn, a body holds about its height (rows × row height): without it all the empty
  // blocks would fit on screen at once and the observer would draw every one of them.
  const steps = !file.net?.length && !file.known ? file.steps : [];
  const height = (file.net?.length || 0) * rowHeight()
    + steps.reduce((sum, step) => sum + step.lines.length * stepSizes().line + stepSizes().extra, 0);
  body.style.minHeight = `${Math.max(height, 40)}px`;
  block.append(head, body);
  const showCollapsed = (collapsed) => {
    block.classList.toggle('collapsed', collapsed);
    toggle.replaceChildren(icon(collapsed ? 'chevronRight' : 'chevronDown'));
    toggle.title = t(collapsed ? 'changes.expand' : 'changes.collapse');
  };
  block.setCollapsed = (collapsed) => {
    showCollapsed(collapsed);
    if (!collapsed) block.fill();  // opened by hand or by a jump: drawn now, it is in view
  };
  head.onclick = (ev) => {
    if (ev.target.closest('a')) return;
    const collapsed = !block.classList.contains('collapsed');
    if (collapsed) tab.collapsed.add(file.path); else tab.collapsed.delete(file.path);
    block.setCollapsed(collapsed);
  };
  block.fill = () => {
    if (block.dataset.filled || block.classList.contains('collapsed')) return;
    block.dataset.filled = '1';
    // Drawn above the view, the browser keeps the view in place (scroll anchoring); Safari has
    // none, so there the view moves along by as much as the diff grew.
    const main = tab.mrMain;
    // Only a diff wholly above the view: inside one that reaches into it, the reader is in it.
    const above = !SCROLL_ANCHORING && main && block.getBoundingClientRect().bottom <= main.getBoundingClientRect().top + 1;
    const before = block.offsetHeight;
    fillFile(tab, file, body);
    body.style.minHeight = '';
    if (above) main.scrollTop += block.offsetHeight - before;
  };
  showCollapsed(tab.collapsed.has(file.path));  // the diff itself waits for the observer
  return block;
}

function fillFile(tab, file, body) {
  const note = file.note ? t(`changes.note.${file.note}`)
    : !file.known ? t('changes.note.unknown')
      : file.status === 'gone' ? t('changes.note.gone')
        : file.status === 'unchanged' ? t('changes.note.unchanged')
          : !file.net?.length ? t('changes.note.empty') : '';
  const parts = [];
  if (note) parts.push(el('p', 'change-note', note));
  if (file.net?.length) parts.push(diffTable(tab, file));
  else if (!file.known && file.steps.length) parts.push(...file.steps.map(stepBlock));
  body.replaceChildren(...parts);
}

// What one Edit or Write call did; shown only for a file whose state before the chat is not known.
function stepBlock(step) {
  const box = el('div', 'mr-step');
  const when = step.ts ? dates().clock.format(new Date(step.ts)) : '';
  box.append(el('div', 'hunk-head', [step.tool, step.replaced && t('changes.replaced'), when].filter(Boolean).join(' · ')));
  const pre = el('pre', 'diff');
  for (const line of step.lines) {
    const cls = line.startsWith('+') ? 'diff-add' : line.startsWith('-') ? 'diff-del' : line === '⋯' ? 'diff-gap' : '';
    pre.append(el('span', cls, line + '\n'));
  }
  box.append(pre);
  return box;
}

// A row's place for a comment: its line in the new file, or in the old one for a removed line.
const rowAnchor = (row) => (row[2] != null ? { side: 'new', line: row[2] } : { side: 'old', line: row[1] });
const findRow = (rows, anchor) => rows.findIndex((row) => row[0] !== '@'
  && (anchor.side === 'new' ? row[2] === anchor.line : row[2] == null && row[1] === anchor.line));

// The diff with old and new line numbers. Click a number to comment, Shift+click for a range.
function diffTable(tab, file) {
  const rows = file.net;
  const box = el('div', 'net-diff');
  const table = el('div', 'net-rows');
  const digits = String(Math.max(...rows.map((r) => Math.max(r[1] || 0, r[2] || 0)))).length;
  table.style.setProperty('--lnw', `${digits + 1}ch`);
  const nodes = rows.map(([kind, oldNo, newNo, text], i) => {
    const cls = { '+': 'add', '-': 'del', '@': 'hunk' }[kind] || '';
    const row = el('div', `dl ${cls}`);
    if (kind === '@') {
      row.append(el('span', 'code hunk-text', text));
      return row;
    }
    const gutter = el('span', 'ln-pair');
    gutter.append(el('span', 'ln', oldNo ?? ''), el('span', 'ln', newNo ?? ''));
    const add = el('button', 'cbtn');
    add.title = t('review.addHint');
    add.append(icon('comment'));
    gutter.append(add);
    gutter.onpointerdown = (ev) => {
      if (ev.button !== 0) return;
      ev.preventDefault();  // no text selection
      if (ev.shiftKey) selectRows(tab, file, i, true);
      else dragRows(tab, file, i, gutter, ev.pointerId);
    };
    // The mouse's own default (focus to the clicked button) would take the focus from the new box.
    gutter.onmousedown = (ev) => ev.preventDefault();
    row.append(gutter, el('span', 'sign', kind === ' ' ? '' : kind), el('span', 'code', text));
    return row;
  });
  table.append(...nodes);
  // Saved comments under their last line; those whose lines left the diff on top.
  const lost = [];
  for (const comment of reviewOf(tab).filter((c) => c.path === file.path)) {
    const at = findRow(rows, comment.to);
    if (at < 0) lost.push(comment);
    else nodes[at].after(commentCard(tab, file, comment));
  }
  if (lost.length) table.prepend(...lost.map((c) => commentCard(tab, file, c, true)));
  box.append(table);
  file.nodes = nodes;
  return box;
}

// Shift+click: from the line clicked before to this one.
function selectRows(tab, file, index, extend) {
  const prev = tab.mrSelection;
  const start = extend && prev && prev.path === file.path ? prev.start : index;
  selectRange(tab, file, start, index);
}

// Press on a line number and drag over the lines, as in GitLab: the range follows the pointer
// and the comment box opens on release. Near the top or bottom edge the diffs scroll along.
function dragRows(tab, file, start, handle, pointerId) {
  closeCommentForm(tab);
  // Captured: the release arrives even outside the window, so a drag never stays stuck.
  try { handle.setPointerCapture(pointerId); } catch { /* the pointer is already gone */ }
  const main = tab.mrMain;
  let end = start;
  let lastY = null;
  const mark = () => markRows(file, Math.min(start, end), Math.max(start, end));
  const follow = (y) => {
    const row = document.elementFromPoint(main.getBoundingClientRect().left + 30, y)?.closest('.dl');
    const index = row ? file.nodes.indexOf(row) : -1;
    if (index >= 0 && index !== end) {
      end = index;
      mark();
    }
  };
  // While held near an edge, the view keeps scrolling even without moving the pointer.
  const edge = () => {
    if (!tab.mrDragging) return;
    const box = main.getBoundingClientRect();
    if (lastY !== null && (lastY < box.top + 40 || lastY > box.bottom - 40)) {
      main.scrollTop += lastY < box.top + 40 ? -18 : 18;
      follow(Math.min(Math.max(lastY, box.top + 2), box.bottom - 2));
    }
    requestAnimationFrame(edge);
  };
  const move = (ev) => {
    lastY = ev.clientY;
    follow(ev.clientY);
  };
  const up = (ev) => {
    if (!tab.mrDragging) return;
    tab.mrDragging = false;
    document.body.classList.remove('mr-dragging');
    for (const [type, fn] of events) handle.removeEventListener(type, fn);
    if (ev.type === 'pointerup') selectRange(tab, file, start, end);
    else markRows(file, -1, -1);  // cancelled (the capture got lost): no comment box
    if (tab.changesStale) renderChanges(tab);  // a refresh that came during the drag
  };
  const events = [['pointermove', move], ['pointerup', up], ['pointercancel', up], ['lostpointercapture', up]];
  tab.mrDragging = true;
  document.body.classList.add('mr-dragging');  // no text selection on the way
  mark();
  for (const [type, fn] of events) handle.addEventListener(type, fn);
  requestAnimationFrame(edge);
}

function markRows(file, from, to) {
  file.nodes.forEach((node, i) => node.classList.toggle('sel', i >= from && i <= to && file.net[i][0] !== '@'));
}

// Lines from..to (either order) selected, with the comment box under the last of them.
function selectRange(tab, file, start, end) {
  const from = Math.min(start, end);
  const to = Math.max(start, end);
  closeCommentForm(tab);
  tab.mrSelection = { path: file.path, start, from, to };
  markRows(file, from, to);
  const rows = file.net;
  const ends = [rows.slice(from, to + 1).find((r) => r[0] !== '@'), [...rows.slice(from, to + 1)].reverse().find((r) => r[0] !== '@')];
  if (!ends[0]) return;
  const form = commentForm(tab, '', (text) => {
    reviewOf(tab).push({ id: crypto.randomUUID(), path: file.path, label: file.label, from: rowAnchor(ends[0]),
      to: rowAnchor(ends[1]), text, code: codeLines(rows, from, to) });
    saveReview(tab);
    afterReviewChange(tab, file);
  });
  file.nodes[to].after(form);
  const area = form.querySelector('textarea');
  area.focus();
  requestAnimationFrame(() => { if (area.isConnected) area.focus(); });  // after the click's own handling
}

function codeLines(rows, from, to) {
  return rows.slice(from, to + 1).filter((r) => r[0] !== '@').map((r) => `${r[0] === ' ' ? ' ' : r[0]}${r[3]}`);
}

function commentForm(tab, initial, onSave, onCancel = null) {
  const form = el('div', 'cform');
  const area = el('textarea');
  area.value = initial;
  area.rows = 3;
  area.placeholder = t('review.placeholder');
  const actions = el('div', 'cform-actions');
  const cancel = el('button', 'btn', t('cancel'));
  const save = el('button', 'btn primary', t('review.add'));
  const done = (text) => {
    closeCommentForm(tab);
    if (text) onSave(text);
    else if (tab.changesStale) renderChanges(tab);
    else onCancel?.();
  };
  cancel.onclick = () => done('');
  save.onclick = () => done(area.value.trim());
  area.onkeydown = (ev) => {
    if (ev.key === 'Escape') { ev.preventDefault(); done(''); }
    if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); done(area.value.trim()); }
  };
  actions.append(cancel, save);
  form.append(area, actions);
  return form;
}

function closeCommentForm(tab) {
  for (const form of tab.changesInner.querySelectorAll('.cform')) form.remove();
  for (const node of tab.changesInner.querySelectorAll('.dl.sel')) node.classList.remove('sel');
  tab.mrSelection = null;
}

const rangeText = (comment) => {
  const old = comment.from.side === 'old' && comment.to.side === 'old';
  const from = comment.from.line;
  const to = comment.to.line;
  // Removed line 12 and added line 12 (a replaced line) are two rows: "line 12 (before and after)".
  if (from === to && comment.from.side !== comment.to.side) return t('review.lineBoth', { line: from });
  return t('review.lines', { from, to, same: from === to }) + (old ? t('review.oldSide') : '');
};

function commentCard(tab, file, comment, lost = false) {
  const card = el('div', 'ccard');
  const head = el('div', 'ccard-head');
  head.append(icon('comment'), el('span', '', rangeText(comment)));
  const edit = el('button', 'icon-btn');
  edit.title = t('edit');
  edit.append(icon('pencil'));
  const remove = el('button', 'icon-btn');
  remove.title = t('delete');
  remove.append(icon('trash'));
  head.append(edit, remove);
  card.append(head);
  if (lost) card.append(el('div', 'ccard-lost', t('review.lost')));
  card.append(el('div', 'ccard-text', comment.text));
  remove.onclick = () => {
    tab.review = reviewOf(tab).filter((c) => c.id !== comment.id);
    saveReview(tab);
    afterReviewChange(tab, file);
  };
  edit.onclick = () => {
    closeCommentForm(tab);
    const form = commentForm(tab, comment.text, (text) => {
      comment.text = text;
      saveReview(tab);
      afterReviewChange(tab, file);
    }, () => afterReviewChange(tab, file));  // cancelled: the card comes back as it was
    card.replaceWith(form);
    form.querySelector('textarea').focus();
  };
  return card;
}

function afterReviewChange(tab, file) {
  if (tab.changesStale) {
    renderChanges(tab);
    return;
  }
  const block = tab.mrBlocks.get(file.path);
  if (block) fillFile(tab, file, block.querySelector('.mr-file-body'));
  renderReviewBar(tab);
}

// ---- sending the comments to Claude -------------------------------------------------------

function renderReviewBar(tab) {
  const comments = reviewOf(tab);
  const bar = tab.mrReview;
  bar.hidden = !comments.length;
  if (!comments.length) return;
  const send = el('button', 'btn primary', t(tab.mrSending ? 'review.sending' : 'review.send'));
  send.disabled = !!tab.mrSending;
  send.onclick = () => sendReview(tab);
  const discard = el('button', 'btn', t('review.discard'));
  discard.onclick = async () => {
    if (!(await ask({ title: t('review.discardTitle'), text: t('review.discardText', { n: comments.length }), yes: t('review.discard'), danger: true }))) return;
    tab.review = [];
    saveReview(tab);
    renderChanges(tab);
  };
  bar.replaceChildren(el('span', 'mr-review-count', t('review.count', { n: comments.length })), discard, send);
}

function reviewPrompt(tab) {
  const files = new Map(tab.changes.files.map((f) => [f.path, f]));
  const parts = [t('review.intro'), ''];
  reviewOf(tab).forEach((comment, n) => {
    const file = files.get(comment.path);
    const rows = file?.net || [];
    const from = findRow(rows, comment.from);
    const to = findRow(rows, comment.to);
    const code = (from >= 0 && to >= from ? codeLines(rows, from, to) : comment.code).slice(0, PROMPT_CODE_LINES);
    // A path the CLI can open: relative to the chat's folder, else the full one.
    const where = /^[~/]/.test(comment.label) ? comment.path : comment.label;
    parts.push(`${n + 1}. ${where}, ${rangeText(comment)}:`, '```diff', ...code, '```', comment.text, '');
  });
  return parts.join('\n').trim();
}

const sleep = (ms) => new Promise((done) => { setTimeout(done, ms); });

// Into this chat's own session: the running terminal, or the chat resumed (claude --resume, the
// same conversation) once the CLI is ready for input.
async function sendReview(tab) {
  const sid = tabSession(tab);
  // A comment being written is not in the prompt: sending now would drop it without a word.
  const draft = [...tab.changesInner.querySelectorAll('.cform textarea')].find((area) => area.value.trim());
  if (draft) {
    toast(t('review.unsaved'));
    draft.focus();
    return;
  }
  if (state.external.has(sid) && !state.bySession.has(sid)) {
    toast(t('review.external'));
    return;
  }
  tab.mrSending = true;
  renderReviewBar(tab);
  try {
    const text = reviewPrompt(tab);
    const row = await readyRow(tab, { notReady: 'review.notReady', noReport: 'review.noReport' });
    await api('POST', `/api/terminals/${row.id}/prompt`, { text });
    tab.review = [];
    saveReview(tab);
    // The sent comments' cards go now (one edited before the next load would be lost); the view
    // is drawn afresh when shown again.
    closeCommentForm(tab);  // an edit of a sent comment would go nowhere
    for (const card of tab.changesInner.querySelectorAll('.ccard')) card.remove();
    tab.changesSignature = null;
    setView(tab, 'terminal');
  } catch (e) {
    toast(e.message);
  } finally {
    tab.mrSending = false;
    if (tab.mrReview) renderReviewBar(tab);
  }
}

// F puts the cursor in the file search, as in GitLab, unless something else takes the key.
function changesKey(ev) {
  const tab = activeTab();
  if (!keyMatches(ev, appKeys.fileSearch) || !tab || tab.view !== 'changes' || !tab.mrQuery) return;
  if (ev.target.closest?.('input, textarea, select, [contenteditable], .xterm')) return;
  ev.preventDefault();
  tab.mrQuery.focus();
  tab.mrQuery.select();
}

// ---- attachments --------------------------------------------------------------------------
// A browser never tells where a dropped or picked file lives on disk. So these files are copied
// into the session's upload folder (one of the CLI's working directories, so Claude reads them
// without asking) and that path is pasted, just as a terminal pastes a dragged file's path. Ctrl+V needs none of this: on an empty paste
// the CLI reads the clipboard itself, original paths included. A dropped folder is not copied:
// the server finds it by name and contents (see clida/locate.py), and its real path is pasted.

const UPLOAD_LIMIT = 50 * 1024 * 1024;

function liveTerminalTab() {
  const tab = activeTab();
  const row = tab && state.terminals.get(tab.id);
  return tab && tab.term && tab.view === 'terminal' && row && row.status !== 'exited' ? tab : null;
}

const hasFiles = (ev) => [...(ev.dataTransfer?.types || [])].includes('Files');

// folders: directory entries from a drop (see droppedFiles).
async function attachFiles(tab, files, folders = []) {
  const list = [...files];
  if (!list.length && !folders.length) return;
  if (!tab) {
    toast(t('attach.noSession'));
    return;
  }
  if (list.length) toast(list.length === 1 ? t('attach.one', { name: quote(list[0].name) }) : t('attach.many', { n: list.length }));
  else toast(folders.length === 1 ? t('attach.locating', { name: quote(folders[0].name) }) : t('attach.locatingMany', { n: folders.length }));
  const paths = [];
  for (const file of list) {
    if (file.size > UPLOAD_LIMIT) {
      toast(t('attach.tooLarge', { name: quote(file.name) }));
      continue;
    }
    try {
      const res = await fetch(`/api/terminals/${tab.id}/upload?name=${encodeURIComponent(file.name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: file,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(staleServer(res.status, data) ? t('restartNeeded') : data.error || `HTTP ${res.status}`);
      paths.push(data.path);
    } catch (e) {
      toast(t('attach.failed', { name: quote(file.name), error: e.message }));
      return;
    }
  }
  let missing = false;
  for (const folder of folders) {
    try {
      paths.push((await api('POST', '/api/locate-folder', { name: folder.name, entries: await folderNames(folder) })).path);
    } catch (e) {
      toast(e.message);  // the others still come through
      missing = true;
    }
  }
  if (!paths.length) return;
  if (!missing) $('#toast').hidden = true;
  // A second drop into the same, unsent input needs a space, or its path runs on from the first.
  tab.term.paste((tab.attachedSinceEnter ? ' ' : '') + paths.map(pastedPath).join(' '));  // a bracketed paste, so the CLI turns image paths into [Image #n]
  tab.attachedSinceEnter = true;
  tab.term.focus();
}

// A path with spaces in quotes, as a terminal pastes a dragged one; the CLI splits pasted paths at spaces.
const pastedPath = (path) => (/[\s"'\\]/.test(path) ? `"${path.replace(/(["\\$`])/g, '\\$1')}"` : path);

// The names in a dropped folder, so the server can tell it from other folders of the same name.
async function folderNames(folder) {
  const reader = folder.createReader();
  const names = [];
  for (;;) {  // readEntries gives at most 100 at a time
    const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject)).catch(() => []);
    if (!batch.length || names.length >= 1000) break;
    names.push(...batch.map((entry) => entry.name));
  }
  return names.slice(0, 1000);
}

// What was dropped: files, and folders as directory entries. Read during the drop event: after it,
// the browser no longer hands them out.
function droppedFiles(ev) {
  const files = [];
  const folders = [];
  for (const item of ev.dataTransfer.items) {
    if (item.kind !== 'file') continue;
    const entry = item.webkitGetAsEntry?.();
    if (entry?.isDirectory) {
      folders.push(entry);
      continue;
    }
    const file = item.getAsFile();
    if (file) files.push(file);
  }
  return { files, folders };
}

function showDropHint(on) {
  const hint = $('#drop-hint');
  hint.hidden = !on;
  if (on) hint.textContent = t(liveTerminalTab() ? 'attach.drop' : 'attach.dropNoSession');
}

// ---- terminals ----------------------------------------------------------------------------

function ensureTerminal(tab) {
  if (tab.term) {
    if (!tab.ws) connect(tab);
    return;
  }
  const term = new Terminal({
    fontFamily: MONO,
    fontSize: 14,
    lineHeight: 1.15,
    cursorBlink: true,
    scrollback: 10000,
    theme: terminalTheme(),
    allowProposedApi: true,
    linkHandler: { activate: (ev, uri) => openTerminalLink(uri) },
  });
  const fit = new FitAddon();
  term.loadAddon(fit);
  term.loadAddon(new WebLinksAddon((ev, uri) => openExternal(uri)));
  term.open(tab.termHost);
  term.attachCustomKeyEventHandler((ev) => terminalKey(tab, ev));
  term.onData((data) => {
    if (data.includes('\r')) tab.attachedSinceEnter = false;  // sent: the next drop starts a new input
    send(tab, { t: 'i', d: data });
  });
  // The CLI draws its screen anew for each size it gets: while a resize runs over several
  // frames (the sidebar sliding, a window dragged), it gets only the size that stays.
  term.onResize(({ cols, rows }) => {
    clearTimeout(tab.sizeTimer);
    tab.sizeTimer = setTimeout(() => send(tab, { t: 'r', c: cols, r: rows }), SIZE_SETTLE_MS);
  });
  tab.term = term;
  tab.fit = fit;
  // Fitted to its own box, not the window's: a bar above it (the working state opened, a note, the
  // branch and ticket bar arriving) takes rows from it while the window stays as it is.
  tab.termResize = new ResizeObserver(() => {
    cancelAnimationFrame(tab.fitFrame);
    tab.fitFrame = requestAnimationFrame(() => fitTab(tab));
  });
  tab.termResize.observe(tab.termHost);
  connect(tab);
}

// A link printed with its own text (OSC 8): the text need not match the address, so show it first.
// Without this handler xterm asks with the browser's confirm().
async function openTerminalLink(uri) {
  if (!/^https?:/i.test(uri)) return;
  if (await ask({ title: t('link.title'), text: el('code', '', uri), yes: t('link.open') })) openExternal(uri);
}

// Links go to the system's default browser through the server: opened from this page, they would
// land in the browser that runs the app window (Edge, say), whatever the default is.
async function openExternal(url) {
  try {
    await api('POST', '/api/open-url', { url });
  } catch (e) {
    if (e.status === 404) window.open(url, '_blank', 'noopener');  // a server from before this: open here
    else toast(e.message);
  }
}

function connect(tab) {
  if (tab.ws && tab.ws.readyState <= WebSocket.OPEN) return;
  const ws = new WebSocket(`ws://${location.host}/ws/terminals/${tab.id}`);
  ws.binaryType = 'arraybuffer';
  tab.ws = ws;
  tab.exited = false;
  ws.onopen = () => {
    tab.retries = 0;
    tab.term.reset();
    tab.overlay.hidden = true;
    fitTab(tab);
    redrawCli(tab);
  };
  ws.onmessage = (ev) => {
    if (typeof ev.data !== 'string') {
      tab.term.write(new Uint8Array(ev.data));
      return;
    }
    const msg = JSON.parse(ev.data);
    if (msg.t === 'exit') {
      tab.exited = true;
      // 129 = the CLI's answer to our SIGHUP from "Stop", not an error.
      const clean = msg.code === 0 || msg.code === 129;
      showOverlay(tab, clean ? 'terminal.ended' : 'terminal.endedCode', { code: msg.code });
      refreshStatus();
    }
  };
  ws.onclose = () => {
    if (tab.ws !== ws) return;
    tab.ws = null;
    if (tab.exited || !state.tabs.includes(tab) || !tab.term) return;
    showOverlay(tab, 'terminal.reconnecting');
    tab.retries = (tab.retries || 0) + 1;
    setTimeout(() => {
      if (tab.term && state.tabs.includes(tab) && state.terminals.has(tab.id)) connect(tab);
    }, Math.min(5000, 300 * 2 ** tab.retries));
  };
}

function showOverlay(tab, key, params = {}) {
  tab.overlayText = [key, params];
  const resume = el('button', 'btn primary', t('resume'));
  resume.onclick = () => resumeTab(tab);
  tab.overlay.replaceChildren(el('span', '', t(key, params)));
  if (tab.exited) tab.overlay.append(resume);
  tab.overlay.hidden = false;
}

function disposeTerminal(tab) {
  if (tab.ws) {
    const ws = tab.ws;
    tab.ws = null;
    ws.close();
  }
  if (tab.term) {
    tab.term.dispose();
    tab.term = null;
    tab.fit = null;
    tab.termResize?.disconnect();
    tab.termResize = null;
    clearTimeout(tab.sizeTimer);
  }
  tab.overlay.hidden = true;
}

function send(tab, msg) {
  if (tab.ws && tab.ws.readyState === WebSocket.OPEN) tab.ws.send(JSON.stringify(msg));
}

// What a tab gets on (re)connecting is the last output the server kept (see SCROLLBACK_BYTES), cut
// anywhere, and the CLI goes on drawing only what changes: what it drew before the cut (the status
// line, the prompt box) would stay blank, or show only the characters that changed since. A size
// change makes it draw everything again, and the size it has already sends it no signal: so one
// row less, then the real size. Sent after the replay, and the CLI's new drawing comes after it.
const REDRAW_NUDGE_MS = 120;  // apart, so the CLI sees two sizes and not only the last one
const SIZE_SETTLE_MS = 100;  // a new size of the terminal goes to the CLI once it held this long

function redrawCli(tab) {
  const { cols, rows } = tab.term;
  if (rows > 1) send(tab, { t: 'r', c: cols, r: rows - 1 });
  setTimeout(() => {
    if (tab.term) send(tab, { t: 'r', c: tab.term.cols, r: tab.term.rows });
  }, rows > 1 ? REDRAW_NUDGE_MS : 0);
}

function fitTab(tab) {
  if (!tab || !tab.term || tab.termWrap.hidden || !tab.root.classList.contains('active')) return;
  try { tab.fit.fit(); } catch { /* not laid out yet */ }
}

function terminalKey(tab, ev) {
  const key = ev.key.toLowerCase();
  // The CLI reads ESC+CR (meta-enter) as "new line" rather than "send".
  if (keyMatches(ev, appKeys.terminalNewline)) {
    if (ev.type === 'keydown') send(tab, { t: 'i', d: '\x1b\r' });
    return false;
  }
  // On a Mac, Cmd+C / Cmd+V copy and paste natively, and Ctrl+C / Ctrl+V go to the CLI.
  if (MAC) return true;
  if (ev.ctrlKey && !ev.altKey && key === 'c' && (ev.shiftKey || tab.term.hasSelection())) {
    if (ev.type === 'keydown' && tab.term.hasSelection()) {
      navigator.clipboard?.writeText(tab.term.getSelection()).catch(() => {});
      tab.term.clearSelection();
    }
    return false;
  }
  // Leave Ctrl+V to the browser so the paste event reaches xterm (bracketed paste included).
  if (ev.ctrlKey && !ev.altKey && key === 'v') return false;
  return true;
}

async function resumeTab(tab, force = false) {
  const sid = tabSession(tab);
  try {
    const started = await api('POST', '/api/terminals', { resume: sid, force });
    disposeTerminal(tab);
    if (started.id !== tab.id) {
      const other = findTab(started.id);
      if (other && other !== tab) closeTab(other);
      if (state.terminals.get(tab.id)?.status === 'exited') api('DELETE', `/api/terminals/${tab.id}`).catch(() => {});
      state.attention.delete(tab.id);
      if (state.active === tab.id) state.active = started.id;
      tab.id = started.id;
    }
    tab.sid = started.session_id;
    tab.since = Date.now();
    tab.exited = false;
    tab.view = 'terminal';
    await refreshStatus();
    activate(tab.id);
  } catch (e) {
    if (e.status === 409 && !force) {
      const text = t('resume.anywayText', { error: e.message });
      if (await ask({ title: t('resume.anywayTitle'), text, yes: t('resume') })) return resumeTab(tab, true);
      return;
    }
    toast(e.message);
  }
}

async function stopTab(tab) {
  if (!(await ask({ title: t('stop.title'), text: t('stop.text'), yes: t('stop') }))) return;
  try {
    await api('DELETE', `/api/terminals/${tab.id}`);
  } catch (e) {
    toast(e.message);
  }
  setTimeout(refreshStatus, 400);
}

// ---- new chat dialog ----------------------------------------------------------------------

async function openNewDialog() {
  const dialog = $('#new-dialog');
  if (dialog.open) return;
  const cwdInput = $('#new-cwd');
  $('#new-error').textContent = '';
  $('#new-title').value = '';
  cwdInput.value = store.get('lastCwd', state.home || '~');
  const none = el('option', '', t('new.noFolder'));
  none.value = '';
  $('#new-folder').replaceChildren(none, ...state.folders.map((folder) => {
    const option = el('option', '', folder.name);
    option.value = folder.id;
    return option;
  }));
  $('#new-folder-row').hidden = !state.folders.length;
  $('#new-worktree').checked = store.get('newWorktree', false);
  resetBranchChoice(branchChoice('new'));
  loadNewBranches();
  dialog.showModal();
  cwdInput.focus();
  cwdInput.select();
  try {
    const { cwds } = await api('GET', '/api/cwds');
    cwdInput.pickGroups = [{ label: 'cwd.recent', names: cwds }];
    cwdInput.dispatchEvent(new Event('choices'));  // a list opened before they came
    $('#cwd-chips').replaceChildren(...cwds.slice(0, 6).map((cwd) => {
      const chip = el('button', 'chip', cwd.startsWith(state.home) ? '~' + cwd.slice(state.home.length) : cwd);
      chip.type = 'button';
      chip.title = cwd;
      chip.onclick = () => { cwdInput.value = cwd; $('#new-title').focus(); loadNewBranches(); };
      return chip;
    }));
  } catch { /* suggestions are optional */ }
}

// A worktree takes a new branch from a base, or a branch there is already (a ticket's). The new
// chat dialog and the move dialog each have this choice, its parts named <prefix>-…. The
// suggestions are the branches of the chat's repository, asked again for another folder; the base
// starts as the one the server proposes for that repository.
function branchChoice(prefix) {
  return {
    box: $(`#${prefix}-worktree-box`), fresh: $(`#${prefix}-wt-new`), existing: $(`#${prefix}-wt-existing`),
    base: $(`#${prefix}-base`), branch: $(`#${prefix}-branch`),
    fetch: $(`#${prefix}-fetch`), fetchState: $(`#${prefix}-fetch-state`),
  };
}

function resetBranchChoice(choice) {
  const existing = store.get('newWorktreeMode', 'new') === 'existing';
  choice.existing.checked = existing;
  choice.fresh.checked = !existing;
  choice.branch.value = '';
  choice.fetchState.textContent = '';
  delete choice.box.dataset.cwd;
  showWorktreeMode(choice);
}

async function loadBranches(choice, cwd) {
  if (cwd === choice.box.dataset.cwd) return;
  choice.box.dataset.cwd = cwd;
  let found = { default: null, local: [], remote: [], checked_out: [] };
  try {
    found = await api('GET', `/api/branches?cwd=${encodeURIComponent(cwd)}`);
  } catch { /* suggestions are optional */ }
  if (choice.box.dataset.cwd !== cwd) return;  // another folder was chosen meanwhile
  showBranches(choice, found);
  choice.base.value = found.default || '';
}

function showBranches(choice, found) {
  const busy = new Set(found.checked_out);
  const local = new Set(found.local);
  // A branch only a remote has (origin/x) is taken as x: the server makes a local one tracking it.
  const remoteOnly = new Set(found.remote.map((name) => name.slice(name.indexOf('/') + 1)).filter((name) => !local.has(name)));
  choice.base.pickGroups = [{ label: 'branches.local', names: found.local }, { label: 'branches.remote', names: found.remote }];
  choice.branch.pickGroups = [{ label: 'branches.local', names: found.local.filter((name) => !busy.has(name)) },
    { label: 'branches.remoteOnly', names: [...remoteOnly] },
    // Shown, not offered: typing the ticket's number should say why its branch is not there.
    { label: 'branches.busy', names: found.local.filter((name) => busy.has(name)), busy: true }];
  redrawBranches(choice);
}

// An open branch list draws again: new branches, or a fetch that starts or ends.
function redrawBranches(choice) {
  for (const input of [choice.base, choice.branch]) input.dispatchEvent(new Event('choices'));
}

// git fetch on request: a branch made on the remote after the last fetch (the ticket's, in GitLab)
// is in no list before. A request while one runs gets that one's answer: true once the branches
// are there, false if it failed (said in error).
function fetchBranches(choice, cwd, error) {
  if (!choice.fetching) {
    choice.fetching = fetchOnce(choice, cwd, error).finally(() => {
      choice.fetching = null;
      choice.fetch.disabled = false;
      choice.fetch.classList.remove('fetching');
      redrawBranches(choice);
    });
    choice.fetch.disabled = true;
    choice.fetch.classList.add('fetching');
    redrawBranches(choice);
  }
  return choice.fetching;
}

// A base the user typed stays; for another folder the proposed one comes.
async function fetchOnce(choice, cwd, error) {
  const other = cwd !== choice.box.dataset.cwd;
  choice.box.dataset.cwd = cwd;
  choice.fetchState.textContent = t('branches.fetching');
  error.textContent = '';
  try {
    const found = await api('POST', '/api/branches/fetch', { cwd });
    if (choice.box.dataset.cwd !== cwd) return false;
    showBranches(choice, found);
    if (other || !choice.base.value) choice.base.value = found.default || '';
    choice.fetchState.textContent = t('branches.fetched', { time: dates().clock.format(new Date()) });
    return true;
  } catch (e) {
    choice.fetchState.textContent = '';
    error.textContent = e.message;
    return false;
  }
}

// Fields with suggestions get a list of their own instead of the browser's <datalist>, which shows
// them unstyled in the system's look and filtered by the prefilled value: the chat's folder (the
// recent ones) and the worktree's branches (over a thousand in a big repository, local and remote
// apart). The list opens on a click, on typing or on ↓, filters by what was typed, and shows the
// first PICK_GROUP_MAX of each group. It lives in the dialog (the top layer) and is placed fixed
// under the field, as the dialog would cut it off or scroll.
//
// The field carries what it offers: pickGroups ([{ label, names, busy }], busy ones shown but not
// offered) and, for a row at the end, pickAction ({ run, running, label, runningLabel }, run
// answering true once done). none names the text for nothing that matches; without it the list
// closes then, as for a folder being typed that nobody worked in yet.
const PICK_GROUP_MAX = 30;

function listPicker(input, { none } = {}) {
  const dialog = input.closest('dialog');
  const list = el('div', 'pick-list');
  list.id = `${input.id}-list`;
  list.setAttribute('role', 'listbox');
  list.hidden = true;
  dialog.append(list);
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-controls', list.id);
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-expanded', 'false');
  let typed = false;  // the prefilled value is no filter: the list shows everything until one types
  let options = [];
  let active = -1;

  const close = () => {
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
  };
  const pick = (value) => {
    input.value = value;
    close();
    input.dispatchEvent(new Event('change'));  // as a typed value would on leaving the field
  };
  const mark = (at) => {
    options[active]?.classList.remove('active');
    active = at;
    const option = options[active];
    if (!option) return input.removeAttribute('aria-activedescendant');
    option.classList.add('active');
    option.scrollIntoView({ block: 'nearest' });
    input.setAttribute('aria-activedescendant', option.id);
  };
  const place = () => {
    const box = input.getBoundingClientRect();
    // Not over the dialog's buttons, else a click on "Start" lands in the list.
    const floor = Math.min(innerHeight, dialog.querySelector('.dialog-actions')?.getBoundingClientRect().top ?? innerHeight);
    const below = floor - box.bottom - 12;
    const up = below < 160 && box.top > below;
    list.style.left = `${box.left}px`;
    list.style.width = `${box.width}px`;
    list.style.maxHeight = `${Math.min(280, up ? box.top - 12 : below)}px`;
    list.style.top = up ? '' : `${box.bottom + 4}px`;
    list.style.bottom = up ? `${innerHeight - box.top + 4}px` : '';
  };
  // Whether there is anything to show.
  const render = () => {
    const query = typed ? input.value.trim().toLowerCase() : '';
    const rows = [];
    options = [];
    active = -1;
    for (const group of input.pickGroups || []) {
      const names = query ? group.names.filter((name) => name.toLowerCase().includes(query)) : group.names;
      if (!names.length) continue;
      rows.push(el('div', 'pick-group', t(group.label)));
      let shown = names.slice(0, PICK_GROUP_MAX);
      // The field's value is listed even past the first ones, so the list opens on it.
      if (!query && names.includes(input.value) && !shown.includes(input.value)) shown = [input.value, ...shown.slice(0, -1)];
      for (const name of shown) {
        const option = el('div', group.busy ? 'pick-option busy' : name === input.value ? 'pick-option current' : 'pick-option', name);
        option.title = name;
        option.setAttribute('role', 'option');
        if (group.busy) option.setAttribute('aria-disabled', 'true');
        else {
          option.id = `${list.id}-${options.length}`;
          options.push(option);
        }
        rows.push(option);
      }
      if (names.length > PICK_GROUP_MAX) rows.push(el('div', 'pick-note', t('pick.more', { n: names.length - PICK_GROUP_MAX })));
    }
    if (!rows.length && none) rows.push(el('div', 'pick-note', t(none)));
    const action = input.pickAction;
    if (action) {
      const running = action.running();
      const row = el('div', running ? 'pick-action running' : 'pick-action');
      row.append(icon('refresh'), el('span', '', t(running ? action.runningLabel : action.label)));
      rows.push(row);
    }
    list.replaceChildren(...rows);
    return rows.length > 0;
  };
  const open = () => {
    if (input.disabled || !render()) return close();
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    place();
    list.scrollTop = 0;
    // The value in the field, if listed: in view and the place ↓ and ↑ go on from.
    const current = options.findIndex((option) => option.classList.contains('current'));
    if (current >= 0) mark(current);
  };

  list.addEventListener('mousedown', (ev) => {
    ev.preventDefault();  // the field keeps the focus, also on the scrollbar
    if (ev.target.closest('.pick-action')) {
      // Failed: closed, so the dialog's error under it shows. Done: drawn again by the event.
      input.pickAction.run().then((ok) => ok || close());
      return;
    }
    const option = ev.target.closest('.pick-option:not(.busy)');
    if (option) pick(option.textContent);
  });
  input.addEventListener('mousedown', () => {
    if (!list.hidden) return close();
    typed = false;
    open();
  });
  input.addEventListener('input', () => {
    typed = true;
    open();
  });
  input.addEventListener('blur', close);
  // New choices, or an action that starts or ends: drawn again, with what was typed.
  input.addEventListener('choices', () => {
    if (list.hidden) return;
    if (!render()) return close();
    place();
  });
  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      if (list.hidden) {
        typed = false;
        open();
      } else if (options.length) {
        const step = ev.key === 'ArrowDown' ? 1 : -1;
        mark(active < 0 ? (step > 0 ? 0 : options.length - 1) : (active + step + options.length) % options.length);
      }
    } else if (ev.key === 'Enter' && !list.hidden && active >= 0) {
      pick(options[active].textContent);  // not the form's submit
    } else if (ev.key === 'Escape' && !list.hidden) {
      close();  // not the dialog
    } else return;
    ev.preventDefault();
  });
  dialog.addEventListener('scroll', () => list.hidden || place());
  addEventListener('resize', close);
}

function showWorktreeMode(choice) {
  choice.base.disabled = choice.existing.checked;
  choice.branch.disabled = !choice.existing.checked;
}

// What the server is to make: { branch } or { base } (empty: where the repository stands), or null
// with the error said when the branch is missing.
function chosenBranch(choice, error) {
  if (!choice.existing.checked) return { base: choice.base.value.trim() };
  const branch = choice.branch.value.trim();
  if (branch) return { branch };
  error.textContent = t('new.branchMissing');
  choice.branch.focus();
  return null;
}

function loadNewBranches() {
  const choice = branchChoice('new');
  choice.box.hidden = !$('#new-worktree').checked || !feature('worktrees');
  if (!choice.box.hidden) loadBranches(choice, $('#new-cwd').value.trim());
}

async function submitNewChat(ev) {
  ev.preventDefault();
  const cwd = $('#new-cwd').value.trim();
  const title = $('#new-title').value.trim();
  const folder = $('#new-folder').value || null;
  const worktree = $('#new-worktree').checked && feature('worktrees');  // ticked before they were switched off
  const choice = branchChoice('new');
  const chosen = worktree ? chosenBranch(choice, $('#new-error')) : {};
  if (!chosen) return;
  const submit = $('#new-form [type="submit"]');
  if (submit.disabled) return;
  submit.disabled = true;  // also stops Enter: a form does not submit through a disabled button
  try {
    const started = await api('POST', '/api/terminals', { cwd, title, folder, worktree, ...chosen });
    // The folder asked for, not the worktree's: the next chat starts from the repository again.
    store.set('lastCwd', worktree ? cwd : started.cwd);
    if (feature('worktrees')) store.set('newWorktree', worktree);  // kept for when they are on again
    if (worktree) store.set('newWorktreeMode', choice.existing.checked ? 'existing' : 'new');
    if (worktree && !started.worktree) toast(t('worktree.notMade'));  // a server older than this page
    $('#new-dialog').close();
    if (folder) expandFolder(folder);
    await refreshSessions();
    if (!findTab(started.id)) addTab(started.id, 'terminal', started.session_id);
    activate(started.id);
  } catch (e) {
    $('#new-error').textContent = e.message;
  } finally {
    submit.disabled = false;
  }
}

// ---- settings -----------------------------------------------------------------------------
// What the settings dialog offers. A new customization is one entry here, its texts in i18n.js
// and its allowed values in SCHEMA in clida/settings.py, which checks everything it stores.
// value() is what this window uses right now, apply() switches it.

// Compaction: the window the CLIs CLIDA starts compact at on their own, and what a summary is to
// keep (null: CLIDA's own instructions, state.settingsDefaults has them; "": none). The server
// applies them.
let autoCompact = 'auto';
let compactInstructions = null;
const AUTO_COMPACT = ['auto', '100000', '150000', '200000', '300000', '500000', '1000000'];
const defaultInstructions = () => state.settingsDefaults?.compactInstructions || '';

// Voice input's settings, as the server holds them (null: the default).
const voiceSettings = { voiceHotkey: null, voiceMode: 'auto', voiceSilence: '1.2', voiceSend: 'preview',
  voiceLanguage: 'auto', voiceModel: 'small', voiceMicrophone: null, voiceDevWords: 'on', voiceVocabulary: null };
const voiceItem = (key, rest) => ({ key, label: `settings.${key}`, hint: `settings.${key}Hint`,
  value: () => voiceSettings[key], apply: (value) => { voiceSettings[key] = value; }, ...rest });

const SETTINGS = [
  {
    section: 'settings.general',
    items: [
      { key: 'language', label: 'settings.language', hint: 'settings.languageHint',
        choices: () => Object.entries(LANGUAGES), value: language, apply: applyLanguage },
      { key: 'notifications', label: 'settings.notifications', hint: 'settings.notificationsHint', note: notifyNote,
        choices: () => ['all', 'waiting', 'off'].map((level) => [level, t(`notify.${level}`)]),
        value: () => notifyLevel, apply: applyNotifications },
    ],
  },
  {
    section: 'settings.compaction',
    items: [
      { key: 'autoCompact', label: 'settings.autoCompact', hint: 'settings.autoCompactHint',
        hintNodes: () => ({ cmd: el('code', '', '/autocompact') }),
        choices: () => AUTO_COMPACT.map((value) => [value, value === 'auto' ? t('autoCompact.auto')
          : t('autoCompact.tokens', { n: count(Number(value)) })]),
        value: () => autoCompact, apply: (value) => { autoCompact = value; } },
      { key: 'compactInstructions', kind: 'text', max: 4000, label: 'settings.compactInstructions',
        hint: 'settings.compactInstructionsHint',
        value: () => compactInstructions ?? defaultInstructions(),
        // The default text stays unset, so it follows the language; an emptied field means none.
        stored: (text) => (text.trim() === defaultInstructions().trim() ? null : text.trim()),
        apply: (value) => { compactInstructions = value; } },
    ],
  },
  {
    // Voice input (static/voice.js; the server applies them, see clida/voice). Shown while it is on.
    section: 'settings.voice',
    cls: 'f-voice',
    items: [
      voiceItem('voiceHotkey', { kind: 'hotkey', value: () => voiceSettings.voiceHotkey ?? 'ctrl+alt+space' }),
      voiceItem('voiceMode', { choices: () => ['auto', 'hold', 'toggle'].map((mode) => [mode, t(`voice.mode.${mode}`)]) }),
      voiceItem('voiceSilence', { choices: () => ['0.8', '1.2', '2', '3'].map((s) => [s, t('voice.silence', { s: s.replace('.', language() === 'de' ? ',' : '.') })]),
        note: () => (voiceSettings.voiceMode === 'auto' ? null : t('voice.silenceOnlyAuto')) }),
      voiceItem('voiceSend', { choices: () => ['preview', 'countdown', 'direct'].map((how) => [how, t(`voice.sendHow.${how}`)]) }),
      voiceItem('voiceLanguage', { choices: () => ['auto', 'de', 'en'].map((lang) => [lang, t(`voice.lang.${lang}`)]) }),
      voiceItem('voiceModel', {
        choices: () => ['small', 'medium', 'turbo'].map((model) => [model, t(`voice.model.${model}`)]),
        note: () => (voiceState() && voiceState().engine && !voiceState().engine.installed
          ? t('voice.installNote', { model: voiceSettings.voiceModel }) : null),
      }),
      voiceItem('voiceMicrophone', {
        choices: () => {
          const devices = voiceState()?.bridge?.devices || [];
          const chosen = voiceSettings.voiceMicrophone;
          return [['', t('voice.micDefault')], ...[...devices, ...(chosen && !devices.includes(chosen) ? [chosen] : [])]
            .map((name) => [name, name])];
        },
        value: () => voiceSettings.voiceMicrophone ?? '',
      }),
      { key: 'voiceCalibrate', kind: 'action', label: 'settings.voiceCalibrate', hint: 'settings.voiceCalibrateHint',
        button: 'voice.calib.open', run: () => { $('#settings-dialog').close(); openCalibration(); } },
      voiceItem('voiceDevWords', { choices: () => [['on', t('feat.on')], ['off', t('feat.off')]] }),
      voiceItem('voiceVocabulary', { kind: 'text', max: 500, value: () => voiceSettings.voiceVocabulary ?? '',
        stored: (text) => text.trim() || null }),
    ],
  },
  {
    section: 'settings.appearance',
    items: [
      { key: 'theme', label: 'settings.theme', hint: 'settings.themeHint', hintNodes: () => ({ cmd: el('code', '', '/theme (Auto (match terminal))') }),
        choices: () => [['system', t('theme.system')], ['light', t('theme.light')], ['dark', t('theme.dark')], ...THEMES],
        value: () => theme, apply: applyTheme },
      { key: 'diffColors', label: 'settings.diffColors', hint: 'settings.diffColorsHint',
        choices: () => ['subtle', 'normal', 'strong', 'vivid'].map((level) => [level, t(`diffColors.${level}`)]),
        value: () => diffColors, apply: applyDiffColors },
    ],
  },
];

// Features, switched on and off in the settings' features tab. Which there are, their defaults,
// groups, what each requires and which are experimental is the server's table (FEATURES in
// clida/settings.py, sent with GET /api/settings); the server also refuses a feature's routes while
// it is off. Off puts the name into data-off on <html> (the server puts it there as it sends the
// page, see paintFeatures), and app.css hides the elements of class f-<name>; what would load data
// on its own asks feature() first.
let featureTable = [];  // as the server sent it
const features = {};  // name -> 'on' | 'off', as stored
const lastOff = new Set((document.documentElement.dataset.off || '').split(' ').filter(Boolean));
// Works: switched on, and so is what it requires. Until the settings are loaded: as the page came.
function feature(name) {
  if (!(name in features)) return !lastOff.has(name);
  const requires = featureTable.find((f) => f.key === name)?.requires;
  return features[name] === 'on' && (!requires || feature(requires));
}

// The same items as long as the table is the same: they carry a save on its way (pending, latest).
let featureGroupsOf = { table: null, groups: [] };
function featureGroups() {
  if (featureGroupsOf.table === featureTable) return featureGroupsOf.groups;
  const groups = [];
  for (const f of featureTable) {
    let group = groups.find((g) => g.id === f.group);
    if (!group) {
      groups.push(group = { id: f.group, section: `feat.${f.group}`, items: [] });
      const members = group.items;
      group.summary = () => t('settings.onCount', { on: members.filter((item) => item.value() === 'on').length, n: members.length });
    }
    group.items.push({
      key: f.key, label: `feat.${f.key}`, hint: `feat.${f.key}Hint`, experimental: f.experimental,
      // A feature that does nothing without another says so while that one is off; it can still be set.
      note: f.requires ? () => (feature(f.requires) ? null : t('feat.needs', { name: t(`feat.${f.requires}`) })) : null,
      // Without the archive a chat the CLI cleans up is gone for good: asked first.
      confirm: f.key === 'keepChats' ? (value) => value === 'off' && {
        title: t('feat.keepChatsOffTitle'), text: t('feat.keepChatsOffText'), yes: t('feat.switchOff'), danger: true } : null,
      choices: () => [['on', t('feat.on')], ['off', t('feat.off')]],
      value: () => features[f.key], apply: (value) => applyFeature(f.key, value),
    });
  }
  featureGroupsOf = { table: featureTable, groups };
  return groups;
}

const settingItems = () => [...SETTINGS, ...featureGroups()].flatMap((group) => group.items);

// data-off on <html>: the features that do not work now, also those of a switched-off one they
// require. The server puts it on the page as it sends it; without the table (not loaded yet) it
// stays as it came.
function paintFeatures() {
  if (!featureTable.length) return;
  document.documentElement.dataset.off = featureTable.map((f) => f.key).filter((name) => !feature(name)).join(' ');
}

function applyFeature(key, value) {
  const was = features[key];
  features[key] = value;
  paintFeatures();
  if (key === 'voice') voiceSwitched();  // also on the first load: connects its events
  if (was === undefined || was === value) return;  // the first load: nothing is drawn from it yet
  // What is drawn from data loaded only while on: the chats' bars, the start page, the hint to keep chats.
  for (const tab of state.tabs) renderContextBar(tab);
  if (key === 'startPage' && feature('startPage') && homeShown()) loadJournal();
  if (key === 'keepChats') {
    if (value === 'on') checkRetention();
    else $('#retention').hidden = true;
  }
}

// Why notifications cannot show, if they cannot: the setting alone does not make them appear.
function notifyNote() {
  if (notifyLevel === 'off') return null;
  if (!notifySupported()) return t('notify.unsupported');
  if (Notification.permission === 'denied') return t('notify.denied');
  if (Notification.permission === 'default') return t((state.notifyAsked || 0) >= 3 ? 'notify.notAsked' : 'notify.ask');
  return null;
}

// How strongly the changes view tints added and removed lines (data-diffs on <html>, see app.css).
let diffColors = store.get('diffColors', 'normal');
function applyDiffColors(level) {
  diffColors = level;
  store.set('diffColors', level);
  document.documentElement.dataset.diffs = level;
}
applyDiffColors(diffColors);

// The color schemes beyond CLIDA's own light and dark, by their usual names (see themes.css).
const THEMES = [
  ['solarized-light', 'Solarized Light'], ['solarized-dark', 'Solarized Dark'],
  ['catppuccin-latte', 'Catppuccin Latte'], ['catppuccin-mocha', 'Catppuccin Mocha'],
  ['nord', 'Nord'], ['dracula', 'Dracula'], ['gruvbox-dark', 'Gruvbox Dark'], ['tokyo-night', 'Tokyo Night'],
];
let theme = store.get('theme', 'system');  // theme.js has already put it on the page

function applyTheme(name) {
  theme = name;
  store.set('theme', name);
  window.clidaTheme(name);  // fires "clida-theme", which recolors the terminals
}

const ANSI_COLORS = ['black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white'];

// Light or dark: each theme in themes.css says which, as its color-scheme.
const colorMode = () => (getComputedStyle(document.documentElement).colorScheme.includes('dark') ? 'dark' : 'light');

// xterm needs real colors, not CSS variables: take the theme's from the page. Light themes bring
// their own 16 ANSI colors (xterm's defaults are made for a dark background); dark ones keep those.
function terminalTheme() {
  const css = getComputedStyle(document.documentElement);
  const color = (name) => css.getPropertyValue(name).trim();
  const theme = {
    background: color('--term-bg'), foreground: color('--term-fg'), cursor: color('--term-cursor'),
    cursorAccent: color('--term-bg'), selectionBackground: color('--term-selection'),
  };
  for (const name of ANSI_COLORS) {
    const bright = `bright${name[0].toUpperCase()}${name.slice(1)}`;
    if (color(`--term-${name}`)) theme[name] = color(`--term-${name}`);
    if (color(`--term-bright-${name}`)) theme[bright] = color(`--term-bright-${name}`);
  }
  return theme;
}

// Take over what the server has stored. Until it answers, the window uses what it remembers. Loaded
// again when the status brings another revision of them: another window changed them, or this
// load failed (see applyStatus).
async function loadSettings() {
  state.settingsTried = Date.now();
  let data;
  try {
    data = await api('GET', '/api/settings');
  } catch {
    return;  // the status tries again (a server from before the settings: the window keeps what it remembers)
  }
  takeSettings(data);
}

// render false: the caller draws the dialog itself (a save, see storeSetting).
function takeSettings({ settings, defaults, features: table, revision, notices }, { render = true } = {}) {
  if (defaults) state.settingsDefaults = defaults;
  if (table && JSON.stringify(table) !== JSON.stringify(featureTable)) featureTable = table;
  // Only with the switches known: an answer without them must not stop the status from loading them.
  if (revision != null && featureTable.length) state.settingsRevision = revision;
  state.serverSettings = { ...state.serverSettings, ...settings };
  for (const item of settingItems()) {
    if (item.pending) continue;  // its own save is on the way and brings it
    if (settings[item.key] !== undefined && settings[item.key] !== item.value()) item.apply(settings[item.key]);
  }
  paintFeatures();
  showNotices(notices || []);
  if (render && $('#settings-dialog').open && !document.activeElement?.matches('.settings-area')) renderSettings();
}

// Notes the server has for the user once: GitLab off by default now, for who is signed in with glab
// and never chose (see Desk.get_settings). Gone once answered, or once the feature was chosen.
function showNotices(notices) {
  const box = $('#feature-notice');
  const show = notices.includes('gitlabOff') && !store.get('noticeGitlabOff', false) && !feature('gitlab');
  box.hidden = !show;
  if (!show || box.childElementCount) return;
  const enable = el('button', 'btn primary', t('notice.enable'));
  enable.onclick = async () => {
    try {
      takeSettings(await api('PUT', '/api/settings', { gitlab: 'on' }));
      box.hidden = true;
    } catch (e) {
      toast(e.message);
    }
  };
  const ok = el('button', 'btn', t('notice.ok'));
  ok.onclick = () => {
    store.set('noticeGitlabOff', true);
    box.hidden = true;
  };
  box.replaceChildren(el('p', '', t('notice.gitlabOff')), enable, ok);
}

async function reloadSettings() {
  if (state.loadingSettings) return;
  state.loadingSettings = true;
  try {
    await loadSettings();
  } finally {
    state.loadingSettings = false;
  }
}

// The server makes the default texts in the language set; after a switch they are the other's.
async function refreshSettingDefaults() {
  try {
    ({ defaults: state.settingsDefaults } = await api('GET', '/api/settings'));
  } catch {
    return;
  }
  if ($('#settings-dialog').open && !document.activeElement?.matches('.settings-area')) renderSettings();
}

function openSettings() {
  $('#settings-error').textContent = '';
  $('#settings-search').value = '';
  renderSettings();
  $('#settings-dialog').showModal();
  showSettingsTab(store.get('settingsTab', 'general'));
  $('#settings-search').focus();  // typing finds a setting at once
}

// Drawn anew with the focus where it was: a save of one setting must not take it from the next.
function renderSettings() {
  const focused = document.activeElement?.id;
  const head = document.activeElement?.matches('.fold-head') && document.activeElement.parentElement.dataset.fold;
  renderSettingGroups($('#settings-body'), SETTINGS);
  renderSettingGroups($('#features-body'), featureGroups());
  // The server did not send them (yet): said so, instead of an empty tab; the status tries again.
  if (!featureTable.length) $('#features-body').replaceChildren(el('p', 'settings-hint', t('feat.unavailable')));
  if (focused?.startsWith('setting-')) $(`#${CSS.escape(focused)}`)?.focus();
  if (head) $(`#settings-dialog .fold[data-fold="${CSS.escape(head)}"] > .fold-head`)?.focus();
  afterSettingsRender();
}

function renderSettingGroups(body, groups) {
  body.replaceChildren(...groups.map((group) => {
    const section = el('div', 'fold-body');
    let warned = false;
    for (const item of group.items) {
      const text = el('div', 'settings-text');
      const label = el('label', '', t(item.label));
      label.htmlFor = `setting-${item.key}`;
      if (item.experimental) label.append(' ', el('span', 'settings-badge', t('feat.experimental')));
      text.append(label);
      if (item.hint) {
        const hint = el('p', 'settings-hint');
        hint.append(...textWith(item.hint, item.hintNodes?.() || {}));  // {placeholders} become those nodes
        text.append(hint);
      }
      const note = item.note?.();
      if (note) {
        text.append(el('p', 'settings-hint settings-warn', note));
        warned = true;
      }
      if (item.kind === 'text') {
        section.append(textSetting(item, text));
        continue;
      }
      if (item.kind === 'hotkey') {
        section.append(hotkeySetting(item, text));
        continue;
      }
      if (item.kind === 'action') {
        const run = el('button', 'btn', t(item.button));
        run.onclick = item.run;
        const row = el('div', 'settings-row');
        row.append(text, run);
        section.append(row);
        continue;
      }
      const select = el('select');
      select.id = `setting-${item.key}`;
      for (const [value, name] of item.choices()) {
        const option = el('option', '', name);
        option.value = value;
        select.append(option);
      }
      select.value = item.pending ? item.latest : item.value();  // a choice on its way stays shown
      select.onchange = async () => {
        const question = item.confirm?.(select.value);
        if (question && !(await ask(question))) {
          select.value = item.pending ? item.latest : item.value();
          return;
        }
        saveSetting(item, select);
      };
      const row = el('div', 'settings-row');
      row.append(text, select);
      section.append(row);
    }
    return foldSection(group.section, t(group.section), section,
      { cls: group.cls, summary: (group.summary || valuesSummary)(group), warned });
  }));
}

// ---- modules that open and close (settings) --------------------------------------------
// Each section of a settings tab is a module (<details>). Which are open is kept per module, over
// redraws and restarts; at first all are closed. Closed, the head still says what is set (summary)
// and whether a note waits inside (!).
const foldsOpen = new Set(store.get('settingsOpen', []));

// open: as the caller wants it now (a filter showing its hits), not as kept.
function foldSection(id, title, body, { cls = '', summary = '', warned = false, open = null } = {}) {
  const details = el('details', `fold ${cls}`.trim());
  details.dataset.fold = id;
  details.open = open ?? foldsOpen.has(id);
  const head = el('summary', 'fold-head');
  head.append(icon('chevronRight'), el('h3', '', title));
  if (warned) {
    const mark = el('span', 'fold-warn', '!');
    mark.title = t('settings.foldWarn');
    head.append(mark);
  }
  const said = el('span', 'fold-summary', summary);
  said.title = summary;
  head.append(said);
  head.onclick = () => keepFold(id, !details.open);  // the user's own click: kept
  details.ontoggle = updateFoldAll;
  details.append(head, body);
  return details;
}

function keepFold(id, open) {
  if (open) foldsOpen.add(id);
  else foldsOpen.delete(id);
  store.set('settingsOpen', [...foldsOpen]);
}

// What a closed module says it holds: what its choices and key combinations are set to.
function valuesSummary(group) {
  return group.items.map((item) => {
    if (item.kind === 'hotkey') return keyLabel(String(item.value()).replace(/\bwin\b/, 'cmd'));
    if (item.kind || !item.choices) return null;
    const value = String(item.pending ? item.latest : item.value());
    return item.choices().find(([choice]) => String(choice) === value)?.[1];
  }).filter(Boolean).join(' · ');
}

// The modules of the tab shown (not those of another tab, nor one hidden with its feature).
const shownFolds = () => [...document.querySelectorAll('#settings-dialog .fold')].filter((fold) => fold.getClientRects().length);

function updateFoldAll() {
  const button = $('#settings-fold-all');
  const folds = shownFolds();
  button.hidden = folds.length < 2;
  button.textContent = t(folds.length && folds.every((fold) => fold.open) ? 'settings.collapseAll' : 'settings.expandAll');
}

function foldAll() {
  const folds = shownFolds();
  const open = !folds.every((fold) => fold.open);
  for (const fold of folds) {
    fold.open = open;
    keepFold(fold.dataset.fold, open);
  }
  updateFoldAll();
}

// ---- the settings' bar, search and pages -------------------------------------------------
// On the left the four areas (pages); the one shown lists its categories, which are the modules of
// its page, and a click on one scrolls there. The search above them looks through every page at
// once: the pages stand one under the other then, with only the settings that match, their modules
// open; the bar lists the categories with hits. The page scrolls on its own, under the dialog's
// head, so its close button stays in reach.
const SETTINGS_PAGES = { general: 'settings.tabGeneral', features: 'settings.tabFeatures', keys: 'settings.tabKeys',
  connectors: 'settings.tabConnectors' };
const settingsQuery = () => ($('#settings-search')?.value || '').trim().toLowerCase();
let settingsHits = new Set();  // the modules with hits, while searching
let settingsJump = null;  // the module to scroll to once its page is drawn (keys and connectors load first)
let settingsMarked = null;  // the category last clicked: marked while it is in view, even where the page cannot scroll to it

// A module or category of a feature that is off (class f-<name>): hidden, so no hit either.
const featureHidden = (cls) => (cls || '').split(/\s+/).some((name) => name.startsWith('f-') && !feature(name.slice(2)));

const kbTitle = (group) => (group === 'app' ? t('kb.app') : `${t('kb.cli')} · ${t(`kb.ctx.${group}`)}`);

function settingsCategories(page) {
  if (page === 'general') return SETTINGS.map((group) => ({ id: group.section, title: t(group.section), cls: group.cls }));
  if (page === 'features') return featureGroups().map((group) => ({ id: group.section, title: t(group.section) }));
  if (page === 'keys') return ['app', ...KB_CONTEXTS].map((group) => ({ id: `kb.${group}`, title: kbTitle(group) }));
  return CONNECTOR_KINDS.map((kind) => ({ id: `conn.${kind}`, title: t(`conn.${kind}`) }));
}

function renderSettingsNav() {
  const searching = !!settingsQuery();
  const shown = store.get('settingsTab', 'general');
  $('.settings-nav').setAttribute('aria-label', t('settings.navLabel'));
  for (const sub of document.querySelectorAll('[data-nav-sub]')) {
    const page = sub.dataset.navSub;
    const categories = settingsCategories(page)
      .filter((category) => !featureHidden(category.cls) && (!searching || settingsHits.has(category.id)));
    sub.hidden = searching ? !categories.length : page !== shown;
    $(`[data-settings-tab="${page}"]`).hidden = searching && !categories.length;
    sub.replaceChildren(...categories.map((category) => {
      const button = el('button', `settings-nav-item ${category.cls || ''}`.trim(), category.title);
      button.type = 'button';
      button.title = category.title;
      button.dataset.navFold = category.id;
      button.onclick = () => jumpToFold(page, category.id);
      return button;
    }));
  }
  markSettingsNav();
}

// The category the page is scrolled to: marked in the bar.
function markSettingsNav() {
  const pages = $('#settings-pages');
  const folds = shownFolds();
  let current = folds[0];
  for (const fold of folds) if (fold.offsetTop <= pages.scrollTop + 24) current = fold;
  const scrolls = pages.scrollHeight > pages.clientHeight + 4;
  if (scrolls && pages.scrollTop + pages.clientHeight >= pages.scrollHeight - 4) current = folds[folds.length - 1];  // the end: the last one, however short
  const marked = folds.find((fold) => fold.dataset.fold === settingsMarked);
  if (marked && marked.offsetTop >= pages.scrollTop - 4 && marked.offsetTop < pages.scrollTop + pages.clientHeight - 30) current = marked;
  for (const button of document.querySelectorAll('.settings-nav-item')) {
    button.classList.toggle('on', !!current && button.dataset.navFold === current.dataset.fold);
  }
}

function jumpToFold(page, id) {
  if (!settingsQuery() && store.get('settingsTab', 'general') !== page) showSettingsTab(page);
  settingsJump = id;
  scrollToJump();
}

function scrollToJump() {
  if (!settingsJump) return;
  const fold = $(`#settings-pages .fold[data-fold="${CSS.escape(settingsJump)}"]`);
  if (!fold?.getClientRects().length) return;  // not drawn yet: its page's next drawing comes back here
  settingsJump = null;
  settingsMarked = fold.dataset.fold;
  if (!fold.open) {
    fold.open = true;
    keepFold(fold.dataset.fold, true);
  }
  $('#settings-pages').scrollTo({ top: fold.offsetTop - 4, behavior: 'smooth' });
  fold.querySelector('.fold-head').focus({ preventScroll: true });
  fold.classList.remove('fold-flash');
  void fold.offsetWidth;  // the flash again, also on a second click
  fold.classList.add('fold-flash');
  markSettingsNav();
}

// What a row is found by: its name, hint and choices, a shortcut's keys, a connector's name.
const SEARCH_ROWS = '.settings-row, .kb-row:not(.kb-columns), .conn-row';
function searchText(row) {
  const parts = [...row.querySelectorAll('.settings-text, option, .kb-what, .kb-keys, .conn-what')].map((node) => node.textContent);
  const hotkey = row.querySelector('.settings-hotkey');
  if (hotkey) parts.push(hotkey.value);
  return parts.join(' ').toLowerCase();
}

// Which page shows, or while searching what matches. Called after each drawing of a page: that
// draws the modules anew.
function layoutSettings() {
  const query = settingsQuery();
  const words = query.split(/\s+/).filter(Boolean);
  const dialog = $('#settings-dialog');
  const searching = words.length > 0;
  const was = dialog.classList.contains('searching');
  dialog.classList.toggle('searching', searching);
  const shown = store.get('settingsTab', 'general');
  const matches = (text) => words.every((word) => text.includes(word));
  settingsHits = new Set();
  let found = false;
  for (const page of document.querySelectorAll('.settings-page')) {
    const body = page.querySelector(':scope > div');
    page.hidden = body.hidden = !searching && page.dataset.page !== shown;
    if (!searching) {
      if (was) for (const fold of page.querySelectorAll('.fold')) fold.open = foldsOpen.has(fold.dataset.fold);
      continue;
    }
    let pageHit = false;
    for (const fold of page.querySelectorAll('.fold')) {
      if (featureHidden(fold.className)) continue;
      const titleHit = matches(fold.querySelector('.fold-head h3').textContent.toLowerCase());
      let rows = 0;
      for (const row of fold.querySelectorAll(SEARCH_ROWS)) {
        const hit = titleHit || matches(searchText(row));
        row.classList.toggle('search-miss', !hit);
        rows += hit;
      }
      const hit = titleHit || rows > 0;
      fold.classList.toggle('search-miss', !hit);
      if (hit) {
        fold.open = true;  // shown, not kept
        settingsHits.add(fold.dataset.fold);
        pageHit = true;
      }
    }
    page.classList.toggle('search-miss', !pageHit);
    found ||= pageHit;
  }
  $('#settings-no-hits').hidden = !searching || found;
  $('#settings-page-title').textContent = searching ? t('settings.searchResults') : t(SETTINGS_PAGES[shown]);
  // Changed shortcuts are saved with the shortcuts' own buttons, also from the search.
  const keyButtons = searching ? kbChanged() : shown === 'keys';
  $('#keys-actions').hidden = !keyButtons;
  $('#settings-actions').hidden = keyButtons;
  renderSettingsNav();
  updateFoldAll();
  if (searching) {
    // Pages that have not loaded yet: loaded now, and searched as they come (their drawing calls back).
    if (!state.kb) openKeysTab();
    if (!state.conn) openConnectorsTab();
  }
}

function afterSettingsRender() {
  if (!$('#settings-dialog').open) return;
  layoutSettings();
  scrollToJump();
}

// A setting of free text: the field under its label, saved when it loses the focus; "Standard"
// puts the default back (unset on the server).
function textSetting(item, text) {
  const area = el('textarea', 'settings-area');
  area.id = `setting-${item.key}`;
  area.maxLength = item.max;
  area.rows = 7;
  area.value = item.value();
  area.onkeydown = (ev) => ev.stopPropagation();  // text, not shortcuts
  area.onchange = () => saveSetting(item, { value: item.stored(area.value) });
  const reset = el('button', 'btn', t('settings.reset'));
  reset.onclick = () => saveSetting(item, { value: null });
  const head = el('div', 'settings-row-head');
  head.append(text, reset);
  const row = el('div', 'settings-row settings-row-text');
  row.append(head, area);
  return row;
}

// A setting that is a key combination: focus the field and press it; "Standard" puts the default
// back. Only keys a host bridge can register (clida/voice/protocol.py checks again).
function hotkeySetting(item, text) {
  const input = el('input', 'settings-hotkey');
  input.id = `setting-${item.key}`;
  input.readOnly = true;
  const show = () => { input.value = keyLabel(String(item.value()).replace(/\bwin\b/, 'cmd')); };
  show();
  input.onfocus = () => {
    input.value = '';
    input.placeholder = t('voice.pressKeys');
  };
  input.onblur = show;
  input.onkeydown = (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    if (ev.key === 'Escape' || ev.key === 'Tab') {
      input.blur();
      return;
    }
    const combo = hotkeyOf(ev);
    if (!combo) return;  // a modifier alone, so far
    input.blur();
    saveSetting(item, { value: combo });
  };
  const reset = el('button', 'btn', t('settings.reset'));
  reset.onclick = () => saveSetting(item, { value: null });
  const controls = el('div', 'settings-hotkey-box');
  controls.append(input, reset);
  const row = el('div', 'settings-row');
  row.append(text, controls);
  return row;
}

// Pause is none: Windows reports it pressed and let go at once, so it cannot be held.
const HOTKEY_NAMED = { Space: 'space', Insert: 'insert', Delete: 'delete', Home: 'home', End: 'end', PageUp: 'pageup',
  PageDown: 'pagedown', ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', ScrollLock: 'scrolllock' };
// A key event as a hotkey ("ctrl+alt+space"); null for a key a bridge cannot register, or a
// modifier alone. A letter is the one on the key (ev.key), as the bridge registers it: on a German
// keyboard Z is where an American one has Y. Only when the key gives no plain letter (Ctrl+Alt is
// AltGr there: Q gives @) is it the key's place.
function hotkeyOf(ev) {
  const code = ev.code || '';
  const letter = /^[a-z]$/i.test(ev.key || '') ? ev.key.toLowerCase() : null;
  const key = /^Key[A-Z]$/.test(code) ? letter || code.slice(3).toLowerCase()
    : /^Digit[0-9]$/.test(code) ? code.slice(5)
      : /^F([1-9]|1[0-9]|2[0-4])$/.test(code) ? code.toLowerCase() : HOTKEY_NAMED[code];
  if (!key) return null;
  return [ev.ctrlKey && 'ctrl', ev.altKey && 'alt', ev.shiftKey && 'shift', ev.metaKey && 'win', key].filter(Boolean).join('+');
}

// One save at a time, in order: arrow keys in a select fire a change per step, and answers that
// overtook each other would leave the window and the server on different choices.
let settingsSaving = Promise.resolve();
function saveSetting(item, select) {
  const value = select.value;
  item.latest = value;
  item.pending = (item.pending || 0) + 1;
  settingsSaving = settingsSaving.then(() => storeSetting(item, value)).finally(() => { item.pending -= 1; });
  return settingsSaving;
}

async function storeSetting(item, value) {
  let answer;
  try {
    answer = await api('PUT', '/api/settings', { [item.key]: value });
  } catch (e) {
    const select = $(`#setting-${item.key}`);
    if (select && item.latest === value) select.value = item.value() ?? '';
    // A setting the server did not list is one it does not know yet: it runs older code.
    const known = !state.serverSettings || item.key in state.serverSettings;
    $('#settings-error').textContent = known ? e.message : t('restartNeeded');
    return;
  }
  $('#settings-error').textContent = '';
  item.apply(value);
  if (answer?.settings) takeSettings(answer, { render: false });  // the server's own view, the other settings too
  if (item.latest !== value) return;
  if (item.kind === 'text') {
    // Not drawn anew: that would take the focus from where the click that saved it went.
    const area = $(`#setting-${item.key}`);
    if (area && document.activeElement !== area) area.value = item.value();
    return;
  }
  // Texts may have changed (language), and notes of features that need this one; not over text
  // being written in the instructions' field, which saves when it is left.
  if (!document.activeElement?.matches('.settings-area')) renderSettings();
}

// Switch the interface language. Texts the server makes (titles like "New chat", errors, dividers
// in the history) come along with the reloads started here.
function applyLanguage(lang) {
  setLanguage(lang);
  store.set('language', language());
  translatePage();
  labelVoice();
  refreshSettingDefaults();
  for (const tab of state.tabs) {
    labelView(tab);
    if (!tab.sessionNote.querySelector('.note-editor')) renderSessionNote(tab);
    renderMemory(tab);
    if (tab.loaded) loadHistory(tab, { quiet: true });
  }
  if (!state.renaming) renderSidebar();
  paint();
  if (homeShown()) renderHome();
  refreshSessions();
}

// ---- keyboard shortcuts -------------------------------------------------------------------
// One notation for CLIDA's own shortcuts and the CLI's (see clida/keybindings.py): modifiers
// ctrl, alt, shift, cmd (mod: Cmd on a Mac, Ctrl elsewhere), then the key, joined by "+"; a
// chord is keystrokes separated by a space ("ctrl+x ctrl+e"). CLIDA's are matched here; the
// CLI's go to ~/.claude/keybindings.json, which every running CLI reads again when it changes.

const APP_KEYS = {
  newChat: 'mod+shift+o',
  toggleSidebar: 'mod+shift+b',
  searchChats: 'mod+shift+f',
  prevTab: MAC ? 'mod+alt+left' : 'ctrl+pageup',
  nextTab: MAC ? 'mod+alt+right' : 'ctrl+pagedown',
  fileSearch: 'f',
  terminalNewline: 'shift+enter',
};
// The ones that act everywhere, even in the terminal: they need a modifier or an F key.
const APP_GLOBAL = ['newChat', 'toggleSidebar', 'searchChats', 'prevTab', 'nextTab', 'terminalNewline'];
let appKeys = { ...APP_KEYS };  // with the user's own (see loadKeys)

const KEY_NAMES = {
  ' ': 'space', Escape: 'escape', Enter: 'enter', Tab: 'tab', Backspace: 'backspace', Delete: 'delete', Insert: 'insert',
  ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', PageUp: 'pageup', PageDown: 'pagedown',
  Home: 'home', End: 'end',
};
const MODIFIER_ORDER = ['ctrl', 'alt', 'shift', 'cmd'];
// Keys that never reach the CLI: the terminal sends Enter, Tab, Escape or Backspace for them, a
// signal, or the browser keeps them for itself.
const CLI_RESERVED = ['ctrl+c', 'ctrl+d', 'ctrl+m', 'ctrl+[', 'ctrl+i', 'ctrl+h', 'ctrl+\\'];
const BROWSER_KEYS = ['ctrl+w', 'ctrl+n', 'ctrl+t'];

// The keystroke of a keydown, or null for a modifier alone. Letters by their label, as the
// browser matches its own shortcuts (a German Z is not a Y); by their place only where the label
// is no letter (Alt on a Mac makes other characters of them).
function eventKey(ev) {
  if (['Control', 'Shift', 'Alt', 'Meta', 'AltGraph', 'CapsLock', 'Dead', 'Unidentified'].includes(ev.key)) return null;
  let key = KEY_NAMES[ev.key] || (/^F([1-9]|1[0-2])$/.test(ev.key) ? ev.key.toLowerCase() : null);
  if (!key) {
    const place = /^(?:Key([A-Z])|Digit(\d))$/.exec(ev.code);
    if (/^[a-z0-9]$/i.test(ev.key)) key = ev.key.toLowerCase();
    else if (place) key = (place[1] || place[2]).toLowerCase();
    else if (ev.key.length === 1) key = ev.key.toLowerCase();
  }
  if (!key) return null;
  return [ev.ctrlKey && 'ctrl', ev.altKey && 'alt', ev.shiftKey && 'shift', ev.metaKey && 'cmd', key].filter(Boolean).join('+');
}

// A shortcut in one form, to compare: mod as this platform's key, meta as alt (one key in a
// terminal), the modifiers in one order.
function normalKey(text) {
  return String(text || '').split(' ').map((stroke) => {
    const parts = stroke.split('+');
    const key = parts.pop();
    const mods = new Set(parts.map((m) => (m === 'mod' ? (MAC ? 'cmd' : 'ctrl') : m === 'meta' ? 'alt' : m)));
    return [...MODIFIER_ORDER.filter((m) => mods.has(m)), key].join('+');
  }).join(' ');
}

const keyMatches = (ev, binding) => !!binding && eventKey(ev) === normalKey(binding);

// A shortcut as the keyboard of this platform names it: Strg+Umschalt+O, ⌘⇧O.
function keyLabel(text) {
  const names = {
    ctrl: MAC ? '⌃' : t('key.ctrl'), alt: MAC ? '⌥' : 'Alt', shift: MAC ? '⇧' : t('key.shift'), cmd: MAC ? '⌘' : 'Win',
    escape: 'Esc', enter: MAC ? '↩' : 'Enter', tab: MAC ? '⇥' : 'Tab', space: t('key.space'),
    backspace: MAC ? '⌫' : t('key.backspace'), delete: MAC ? '⌦' : t('key.delete'), insert: t('key.insert'),
    up: '↑', down: '↓', left: '←', right: '→', pageup: t('key.pageUp'), pagedown: t('key.pageDown'),
    home: t('key.home'), end: t('key.end'),
  };
  return normalKey(text).split(' ').map((stroke) => stroke.split('+')
    .map((part) => names[part] || part.toUpperCase()).join(MAC ? '' : '+')).join(' ');
}

// An app shortcut's label, for titles and the start page.
const appKey = (action) => keyLabel(appKeys[action]);

async function loadKeys() {
  try {
    const data = await api('GET', '/api/keybindings');
    appKeys = { ...APP_KEYS, ...data.app };
  } catch { /* a server from before the shortcuts page: the defaults */ }
}

// ---- the shortcuts page of the settings ---------------------------------------------------
// Like a game's: each action, its keys now, new keys (press them), back to the default. Nothing
// takes effect before "Save", and closing with changes left asks first.

const KB_CONTEXTS = ['Global', 'Chat', 'Autocomplete', 'Transcript', 'Task'];

const kbChanged = () => !!state.kb && (Object.keys(state.kb.app).length + Object.keys(state.kb.cli).length > 0);
const sameKeys = (a, b) => a.map(normalKey).sort().join('|') === b.map(normalKey).sort().join('|');

// Every row: scope app or cli, its keys saved, its default, and the change not saved yet.
function kbRows() {
  const { saved, app, cli } = state.kb;
  const rows = Object.keys(APP_KEYS).map((id) => {
    const current = [saved.app[id] || APP_KEYS[id]];
    const defaults = [APP_KEYS[id]];
    const pending = id in app ? (app[id] === null ? defaults : [app[id]]) : null;
    return { scope: 'app', id, group: 'app', label: t(`kb.app.${id}`), current, defaults, pending, locked: false };
  });
  for (const row of saved.cli) {
    const pending = row.action in cli ? (cli[row.action] === null ? row.defaults : cli[row.action]) : null;
    rows.push({ scope: 'cli', id: row.action, group: row.context, label: t(`kb.cli.${row.action}`), current: row.keys,
      defaults: row.defaults, pending, locked: row.locked || !!saved.cli_error });
  }
  for (const row of rows) row.keys = row.pending || row.current;
  return rows;
}

// What is wrong with a row's keys: a key twice in its group (no saving then), or a CLI key that
// never gets to the CLI.
function kbProblems(rows) {
  const problems = new Map();
  const add = (row, kind, text) => { if (!problems.has(row.id)) problems.set(row.id, { kind, text }); };
  const owners = new Map();
  for (const row of rows) {
    for (const key of row.keys) {
      const slot = `${row.group}|${normalKey(key)}`;
      if (owners.has(slot)) {
        const other = owners.get(slot);
        add(row, 'conflict', t('kb.conflict', { other: other.label }));
        add(other, 'conflict', t('kb.conflict', { other: row.label }));
      } else owners.set(slot, row);
    }
  }
  const taken = new Map(rows.filter((r) => r.scope === 'app' && APP_GLOBAL.includes(r.id)).map((r) => [normalKey(r.keys[0]), r]));
  for (const row of rows.filter((r) => r.scope === 'cli' && !r.locked)) {
    for (const key of row.keys) {
      const app = taken.get(normalKey(key));
      if (app) add(row, 'warn', t('kb.intercepted', { action: app.label }));
      else if (BROWSER_KEYS.includes(normalKey(key))) add(row, 'warn', t('kb.browserKey'));
    }
  }
  return problems;
}

async function openKeysTab() {
  state.kb ||= { saved: null, app: {}, cli: {}, capturing: null, notice: null };
  renderKeys();
  try {
    state.kb.saved = await api('GET', '/api/keybindings');
  } catch (e) {
    $('#settings-error').textContent = e.status === 404 ? t('restartNeeded') : e.message;
    return;
  }
  renderKeys();
}

function renderKeys(focusId = null) {
  const kb = state.kb;
  const body = $('#keys-body');
  if (!kb?.saved) {
    body.replaceChildren(el('p', 'settings-hint', t('kb.loading')));
    return;
  }
  const keep = $('#settings-pages').scrollTop;
  const rows = kbRows();
  const problems = kbProblems(rows);
  const head = el('div', 'kb-head');
  head.append(el('p', 'settings-hint', t('kb.hint', { file: kb.saved.cli_file })));
  if (kb.saved.cli_error) head.append(el('p', 'settings-hint settings-warn', t('kb.cliError', { file: kb.saved.cli_file, error: kb.saved.cli_error })));
  const columns = el('div', 'kb-row kb-columns');
  columns.append(el('span', '', t('kb.what')), el('span', '', t('kb.current')), el('span', '', t('kb.new')), el('span'));
  head.append(columns);
  const sections = [];
  for (const group of ['app', ...KB_CONTEXTS]) {
    const members = rows.filter((row) => row.group === group);
    if (!members.length) continue;
    const section = el('div', 'fold-body');
    section.append(...members.map((row) => kbRow(row, problems.get(row.id))));
    const changed = members.filter((row) => row.pending).length;
    const summary = [t('kb.countN', { n: members.length }), changed ? t('kb.changedN', { n: changed }) : ''].filter(Boolean).join(' · ');
    sections.push(foldSection(`kb.${group}`, kbTitle(group), section,
      { cls: 'kb-section', summary, warned: members.some((row) => problems.has(row.id)) }));
  }
  body.replaceChildren(head, ...sections);
  $('#settings-pages').scrollTop = keep;
  afterSettingsRender();
  const blocked = [...problems.values()].some((p) => p.kind === 'conflict');
  $('#keys-save').disabled = !kbChanged() || blocked || !!kb.capturing;
  $('#keys-discard').disabled = !kbChanged();
  if (focusId) body.querySelector(`.kb-row[data-id="${CSS.escape(focusId)}"] .kb-change`)?.focus();
}

function kbRow(row, problem) {
  const kb = state.kb;
  const node = el('div', `kb-row${row.pending ? ' pending' : ''}${problem ? ` ${problem.kind}` : ''}`);
  node.dataset.id = row.id;
  const what = el('div', 'kb-what');
  what.append(el('span', '', row.label), el('span', 'kb-id', row.scope === 'cli' ? row.id : ''));
  const chips = (keys) => {
    const box = el('span', 'kb-keys');
    box.append(...keys.map((key) => el('kbd', '', keyLabel(key))));
    return box;
  };
  const now = chips(row.current);
  const next = el('div', 'kb-new');
  if (row.locked) {
    next.append(el('span', 'muted', t('kb.fixed')));
  } else {
    if (row.pending) next.append(chips(row.pending));
    const capturing = kb.capturing?.id === row.id;
    const change = el('button', `btn kb-change${capturing ? ' capturing' : ''}`, t(capturing ? 'kb.press' : 'kb.change'));
    change.type = 'button';
    change.onclick = () => {
      kb.capturing = capturing ? null : { scope: row.scope, id: row.id };
      kb.notice = null;
      renderKeys(row.id);
    };
    next.append(change);
  }
  const reset = el('button', 'icon-btn kb-reset');
  reset.type = 'button';
  reset.title = t('kb.reset', { keys: row.defaults.map(keyLabel).join(', ') });
  reset.append(icon('restore'));
  reset.disabled = sameKeys(row.keys, row.defaults);
  reset.hidden = row.locked;
  reset.onclick = () => {
    kbSet(row, sameKeys(row.current, row.defaults) ? undefined : null);
    renderKeys(row.id);
  };
  node.append(what, now, next, reset);
  const message = kb.notice?.id === row.id ? { kind: 'conflict', text: kb.notice.text } : problem;
  if (message) node.append(el('div', `kb-msg ${message.kind}`, message.text));
  return node;
}

// The change not saved yet: keys, null for the default, undefined for none.
function kbSet(row, value) {
  const store = row.scope === 'app' ? state.kb.app : state.kb.cli;
  if (value === undefined) delete store[row.id];
  else store[row.id] = value;
}

// A key pressed while a row waits for one: Esc gives up, a modifier alone waits on.
function captureKey(ev) {
  const kb = state.kb;
  if (!kb?.capturing || !$('#settings-dialog').open) return false;
  ev.preventDefault();
  ev.stopImmediatePropagation();
  if (ev.type !== 'keydown') return true;
  const { scope, id } = kb.capturing;
  if (ev.key === 'Escape' && !ev.ctrlKey && !ev.altKey && !ev.shiftKey && !ev.metaKey) {
    kb.capturing = null;
    renderKeys(id);
    return true;
  }
  const key = eventKey(ev);
  if (!key) return true;
  const row = kbRows().find((r) => r.scope === scope && r.id === id);
  const mods = key.split('+').slice(0, -1);
  let refused = null;
  if (scope === 'app' && APP_GLOBAL.includes(id) && !mods.some((m) => m !== 'shift') && !/^f\d+$/.test(key.split('+').pop())) {
    refused = t('kb.needsModifier');
  } else if (scope === 'cli' && mods.includes('cmd')) {
    refused = t('kb.noCmd');
  } else if (scope === 'cli' && CLI_RESERVED.includes(normalKey(key))) {
    refused = t('kb.reserved', { key: keyLabel(key) });
  }
  kb.capturing = null;
  if (refused) {
    kb.notice = { id, text: refused };
  } else {
    kb.notice = null;
    const keys = [key];
    if (sameKeys(keys, row.current)) kbSet(row, undefined);
    else if (sameKeys(keys, row.defaults)) kbSet(row, null);
    else kbSet(row, scope === 'app' ? key : keys);
  }
  renderKeys(id);
  return true;
}

function resetAllKeys() {
  for (const row of kbRows()) {
    if (row.locked) continue;
    kbSet(row, sameKeys(row.current, row.defaults) ? undefined : null);
  }
  state.kb.capturing = null;
  renderKeys();
}

function discardKeys() {
  Object.assign(state.kb, { app: {}, cli: {}, capturing: null, notice: null });
  renderKeys();
}

async function saveKeys() {
  const kb = state.kb;
  try {
    kb.saved = await api('PUT', '/api/keybindings', { app: kb.app, cli: kb.cli });
  } catch (e) {
    $('#settings-error').textContent = e.status === 404 ? t('restartNeeded') : e.message;
    return;
  }
  $('#settings-error').textContent = '';
  Object.assign(kb, { app: {}, cli: {}, capturing: null, notice: null });
  appKeys = { ...APP_KEYS, ...kb.saved.app };
  translatePage();  // titles and the start page name the new keys
  renderKeys();
  toast(t('kb.saved'));
}

// ---- the connectors page of the settings --------------------------------------------------
// The accesses Claude reaches other services with (clida/connectors.py), with what each may do,
// renewed or revoked from here. Each kind loads on its own: the MCP servers' health check takes
// a few seconds.

const CONNECTOR_KINDS = ['gitlab', 'github', 'mcp'];

function openConnectorsTab() {
  state.conn ||= { seq: {}, busy: new Map(), errors: {}, tokens: {}, signin: new Set() };
  state.conn.errors = {};
  state.conn.signin.clear();
  for (const kind of CONNECTOR_KINDS) loadConnectors(kind);
}

async function loadConnectors(kind) {
  const conn = state.conn;
  const seq = (conn.seq[kind] || 0) + 1;
  conn.seq[kind] = seq;
  conn[kind] = { ...conn[kind], loading: true };
  renderConnectors();
  let next;
  try {
    next = { data: await api('GET', `/api/connectors/${kind}`) };
  } catch (e) {
    next = { error: e.message };
  }
  if (conn.seq[kind] !== seq) return;  // a newer load is under way
  conn[kind] = next;
  renderConnectors();
}

function renderConnectors() {
  const conn = state.conn;
  const body = $('#connectors-body');
  if (!conn || body.hidden) return;
  // What is typed into a token field survives the redraw, and so does the focus there.
  const focused = body.contains(document.activeElement) && document.activeElement.id;
  const head = el('div', 'conn-head');
  const refresh = el('button', 'btn', t('conn.refresh'));
  refresh.type = 'button';
  refresh.onclick = openConnectorsTab;
  const hint = el('div', 'settings-text');
  hint.append(el('p', 'settings-hint', t('conn.hint')), el('p', 'settings-hint settings-warn conn-off-hint', t('conn.offHint')));
  head.append(hint, refresh);
  body.replaceChildren(head, ...CONNECTOR_KINDS.map(connSection));
  if (focused) $(`#${CSS.escape(focused)}`)?.focus();
  afterSettingsRender();
}

function connSection(kind) {
  const section = el('div', 'fold-body');
  const { data, error, loading } = state.conn[kind] || {};
  const fold = (summary = '', warned = false) => foldSection(`conn.${kind}`, t(`conn.${kind}`), section,
    { cls: `conn-section${loading ? ' loading' : ''}`, summary, warned });
  if (!data) {
    if (error) section.append(el('p', 'settings-hint settings-warn', error));
    else if (loading) section.append(el('p', 'settings-hint', t(kind === 'mcp' ? 'conn.loadingMcp' : 'conn.loading')));
    return fold(loading ? t('conn.loading') : '', !!error);
  }
  if (kind === 'gitlab') {
    if (!data.available) section.append(el('p', 'settings-hint', t('conn.noGlab')));
    else section.append(...data.accounts.map(gitlabRow));
  } else if (kind === 'github') {
    if (!data.available) {
      section.append(el('p', 'settings-hint', t('conn.noGcm')));
      return fold();
    }
    section.append(...data.accounts.map(githubRow));
    if (!data.accounts.length) {
      const row = connRow('github', '', t('conn.noGithubAccount'));
      row.actions.append(connButton(t('conn.signIn'), () => connAction('github', 'renew', '', {},
        { wait: 'conn.waitGithub', done: () => t('conn.githubSignedIn') }), 'f-connectors'));
      section.append(row.node);
    }
    const link = el('a', '', t('conn.githubApps'));
    link.href = data.apps_url;
    link.onclick = (ev) => { ev.preventDefault(); openExternal(data.apps_url); };
    const hint = el('p', 'settings-hint conn-foot');
    hint.append(...textWith('conn.githubHint', { link }));
    section.append(hint);
  } else {
    const order = { connected: 0, failed: 1, auth: 2 };
    const servers = [...data.servers].sort((a, b) => (order[a.state] ?? 3) - (order[b.state] ?? 3));
    if (!servers.length) section.append(el('p', 'settings-hint', t('conn.noMcp')));
    section.append(...servers.map((server) => mcpRow(server, data.manage_url)));
    section.append(el('p', 'settings-hint conn-foot', t('conn.mcpHint')));
    const troubled = servers.filter((server) => server.state === 'failed' || server.state === 'auth').length;
    return fold([t('conn.serversN', { n: servers.length }), troubled ? t('conn.troubledN', { n: troubled }) : ''].filter(Boolean).join(' · '),
      troubled > 0);
  }
  return fold(data.available ? t('conn.accountsN', { n: data.accounts.length }) : '');
}

// One access: what it is and may do on the left, its buttons on the right, a message below.
function connRow(kind, id, title, dot = null) {
  const node = el('div', 'conn-row');
  const what = el('div', 'conn-what');
  const name = el('div', 'conn-title');
  if (dot) name.append(el('span', `conn-dot ${dot}`));
  name.append(el('span', '', title));
  what.append(name);
  const actions = el('div', 'conn-actions');
  node.append(what, actions);
  const key = `${kind}:${id}`;
  const busy = state.conn.busy.get(key);
  const message = busy ? { cls: 'wait', text: t(busy) } : state.conn.errors[key] && { cls: 'error', text: state.conn.errors[key] };
  if (message) node.append(el('div', `conn-msg ${message.cls}`, message.text));
  if (busy) node.classList.add('busy');
  return { node, what, actions };
}

function connButton(label, onclick, cls = '') {
  const button = el('button', `btn ${cls}`.trim(), label);
  button.type = 'button';
  button.onclick = onclick;
  return button;
}

function connMeta(parts, cls = '') {
  return el('div', `conn-meta ${cls}`.trim(), parts.filter(Boolean).join(' · '));
}

function connScopes(scopes) {
  const box = el('div', 'conn-scopes');
  box.append(...(scopes || []).map((scope) => el('code', '', scope)));
  return box;
}

const fullDate = (iso) => dates().day.format(new Date(iso.length === 10 ? `${iso}T00:00:00` : iso));

// When a token runs out, and whether that is soon (a month) or past.
function expiry(iso) {
  if (!iso) return { text: t('conn.noExpiry'), cls: '' };
  const day = iso.slice(0, 10);  // GitLab gives a date, GitHub a date and time
  const days = Math.ceil((new Date(`${day}T00:00:00`) - new Date()) / DAY);
  if (days <= 0) return { text: t('conn.expired', { date: fullDate(day) }), cls: 'bad' };
  if (days <= 30) return { text: `${t('conn.expires', { date: fullDate(day) })} (${t('conn.expiresSoon', { n: days })})`, cls: 'warn' };
  return { text: t('conn.expires', { date: fullDate(day) }), cls: '' };
}

function gitlabRow(account) {
  const { host, token } = account;
  const row = connRow('gitlab', host, host, account.invalid ? 'failed' : account.signed_in ? 'connected' : null);
  const tokenName = token ? t('conn.token', { name: token.name }) : null;
  if (!account.signed_in) {
    row.what.append(connMeta([t('conn.signedOut')]));
  } else if (token) {
    const ends = expiry(token.expires_at);
    row.what.append(connMeta([account.user && t('conn.as', { user: account.user }), tokenName]),
      connMeta([ends.text], ends.cls),
      connMeta([token.last_used_at && t('conn.lastUsed', { date: fullDate(token.last_used_at) })]),
      connScopes(token.scopes));
  } else {
    row.what.append(connMeta([account.user && t('conn.as', { user: account.user }), !account.error && t('conn.oauth')]));
  }
  if (account.error) row.what.append(connMeta([account.invalid ? t('conn.invalid') : account.error], 'bad'));
  const strong = (text) => el('strong', '', text);
  if (token && !account.invalid) {
    row.actions.append(
      connButton(t('conn.renew'), () => connAction('gitlab', 'renew', host, { host }, {
        confirm: { title: t('conn.renewTitle'), text: textWith('conn.renewText', { token: strong(tokenName), host: strong(host) }), yes: t('conn.renew') },
        done: (r) => t('conn.renewed', { date: fullDate(r.expires_at) }),
      }), 'f-connectors'),
      connButton(t('conn.revoke'), () => connAction('gitlab', 'revoke', host, { host }, {
        confirm: { title: t('conn.revokeTitle'), text: textWith('conn.revokeText', { token: strong(tokenName), host: strong(host) }), yes: t('conn.revoke'), danger: true },
        done: (r) => t(r.was_valid ? 'conn.revoked' : 'conn.removed'),
      }), 'danger'));
  } else if (account.signed_in) {  // an OAuth sign-in, or a token GitLab no longer takes
    row.actions.append(connButton(t(account.invalid ? 'conn.remove' : 'conn.signOut'), () => connAction('gitlab', 'revoke', host,
      { host, local: !account.invalid }, {
        confirm: { title: t('conn.removeTitle'), text: textWith('conn.removeText', { host: strong(host) }), yes: t('conn.remove'), danger: true },
        done: () => t('conn.removed'),
      }), 'danger'));
  }
  if (!account.signed_in || account.invalid) {
    // The form for a new token opens on demand: glab lists gitlab.com even if it is never used.
    const open = state.conn.signin.has(host) || state.conn.tokens[host];
    if (open) row.what.append(gitlabSignin(account));
    else row.actions.prepend(connButton(t(account.invalid ? 'conn.newTokenStore' : 'conn.signIn'), () => {
      state.conn.signin.add(host);
      renderConnectors();
      $(`#${CSS.escape(`conn-token-${host}`)}`)?.focus();
    }, 'primary f-connectors'));
  }
  return row.node;
}

// A token made on GitLab's page, pasted here.
function gitlabSignin(account) {
  const { host } = account;
  const form = el('div', 'conn-signin');
  const create = connButton(t('conn.newToken'), () => openExternal(account.new_token_url));
  const input = el('input');
  input.type = 'password';
  input.id = `conn-token-${host}`;
  input.placeholder = t('conn.tokenPlaceholder');
  input.autocomplete = 'off';
  input.spellcheck = false;
  input.value = state.conn.tokens[host] || '';
  input.oninput = () => { state.conn.tokens[host] = input.value; };
  const save = connButton(t('conn.store'), () => {
    const token = input.value.trim();
    if (!token) return input.focus();
    connAction('gitlab', 'signin', host, { host, token }, {
      done: (r) => {
        delete state.conn.tokens[host];
        state.conn.signin.delete(host);
        return t('conn.signedIn', { user: r.user });
      },
    });
  }, 'primary');
  input.onkeydown = (ev) => { if (ev.key === 'Enter') save.click(); };
  form.append(create, input, save);
  const box = el('div', 'f-connectors');
  box.append(form, el('p', 'settings-hint', t('conn.newTokenHint')));
  return box;
}

function githubRow(account) {
  const { user } = account;
  const row = connRow('github', user, account.login || user, account.error ? 'failed' : 'connected');
  const ends = account.expires_at ? expiry(account.expires_at) : null;
  row.what.append(connMeta([account.app === 'gcm' ? t('conn.gcmApp') : null, ends?.text], ends?.cls));
  if (account.scopes) row.what.append(connScopes(account.scopes));
  if (account.error) row.what.append(connMeta([account.invalid ? t('conn.invalid') : account.error], 'bad'));
  row.actions.append(
    connButton(t('conn.signInAgain'), () => connAction('github', 'renew', user, { user },
      { wait: 'conn.waitGithub', done: () => t('conn.githubSignedIn') }), 'f-connectors'),
    connButton(t('conn.signOut'), () => connAction('github', 'revoke', user, { user }, {
      confirm: { title: t('conn.githubSignOutTitle'), text: textWith('conn.githubSignOutText', { user: el('strong', '', user) }), yes: t('conn.signOut'), danger: true },
      done: () => t('conn.githubSignedOut'),
    }), 'danger'));
  return row.node;
}

function mcpRow(server, manageUrl) {
  const { name, kind, state: status } = server;
  const label = name.replace(/^claude\.ai /, '');
  const row = connRow('mcp', name, label, status);
  const said = t(`conn.state.${status}`);
  row.what.append(connMeta([t(`conn.kind.${kind}`), said.startsWith('conn.') ? server.status : said],
    status === 'failed' ? 'bad' : status === 'auth' ? 'warn' : ''));
  row.what.append(el('div', 'conn-target', server.target));
  // A program on this machine has nothing to sign in to; a server from a project's .mcp.json that
  // waits for approval gets it in that project's CLI first.
  if (kind === 'local' || status === 'pending') return row.node;
  const connected = status === 'connected';
  const signin = kind === 'claudeai' ? t(connected ? 'conn.reconnect' : 'conn.connect') : t(connected ? 'conn.signInAgain' : 'conn.signIn');
  row.actions.append(connButton(signin, () => connAction('mcp', 'renew', name, { name }, {
    wait: 'conn.waitBrowser',
    done: (r) => t(r.claudeai ? 'conn.claudeaiOpened' : 'conn.mcpSignedIn', { name: label }),
  }), connected ? 'f-connectors' : 'primary f-connectors'));
  if (kind === 'claudeai') {
    if (connected) row.actions.append(connButton(t('conn.disconnect'), () => openExternal(manageUrl)));
  } else {
    row.actions.append(connButton(t('conn.signOut'), () => connAction('mcp', 'revoke', name, { name }, {
      confirm: { title: t('conn.mcpSignOutTitle'), text: textWith('conn.mcpSignOutText', { name: el('strong', '', label) }), yes: t('conn.signOut'), danger: true },
      done: () => t('conn.mcpSignedOut', { name: label }),
    }), 'danger'));
  }
  return row.node;
}

// A change of one access: ask first if it takes something away, keep its row busy meanwhile
// (a sign-in waits for the user in another window), then say what happened and look again.
async function connAction(kind, action, id, body, { confirm = null, wait = 'conn.working', done }) {
  const conn = state.conn;
  const key = `${kind}:${id}`;
  if (conn.busy.has(key)) return;
  if (confirm && !(await ask(confirm))) return;
  conn.busy.set(key, wait);
  delete conn.errors[key];
  renderConnectors();
  try {
    toast(done(await api('POST', `/api/connectors/${kind}/${action}`, body)));
  } catch (e) {
    conn.errors[key] = e.message;
  } finally {
    conn.busy.delete(key);
  }
  if (kind === 'mcp' && action === 'renew' && !conn.errors[key] && id.startsWith('claude.ai ')) {
    renderConnectors();  // claude.ai connects it once the user agrees there: "Check again" then shows it
    return;
  }
  loadConnectors(kind);
}

// The settings dialog closes only with nothing left unsaved, or once the user lets it go.
async function closeSettings() {
  if (kbChanged()) {
    if (!(await ask({ title: t('kb.unsavedTitle'), text: t('kb.unsavedText'), yes: t('kb.discard'), danger: true }))) return;
    discardKeys();
  }
  if (state.kb) state.kb.capturing = null;
  $('#settings-dialog').close();
}

function showSettingsTab(name) {
  store.set('settingsTab', name);
  $('#settings-search').value = '';  // an area chosen: the search is over
  for (const button of document.querySelectorAll('[data-settings-tab]')) {
    const on = button.dataset.settingsTab === name;
    button.classList.toggle('on', on);
    button.setAttribute('aria-selected', String(on));
  }
  $('#settings-error').textContent = '';
  layoutSettings();
  $('#settings-pages').scrollTop = 0;
  if (name === 'keys') openKeysTab();
  if (name === 'connectors') openConnectorsTab();
}

// ---- sending into a chat ------------------------------------------------------------------
// Answer forms, code block buttons and the merge requests page type prompts into a chat's own
// session: the running terminal, or the chat resumed first (claude --resume), once its CLI says
// it is ready. submit false only types the text in, for the user to finish and send.

// texts: what to say when the CLI is not ready or does not report (the review's mention its comments).
async function readyRow(tab, texts = { notReady: 'send.notReady', noReport: 'send.noReport' }) {
  const sid = tabSession(tab);
  if (state.external.has(sid) && !state.bySession.has(sid)) throw new Error(t('review.external'));
  if (!state.bySession.has(sid)) await resumeTab(tab);
  let row = state.bySession.get(sid);
  let unreported = 0;  // polls in a row that found the CLI quiet but without its own report
  for (let waited = 0; row && !(row.status === 'idle' && row.reported) && waited < 60000; waited += 500) {
    if (row.status === 'exited') break;
    // A CLI that never reports gets the explanation after a few seconds, not a minute; one that
    // reports late (a resumed one, a session file being rewritten) gets those seconds.
    unreported = row.status === 'idle' && !row.reported ? unreported + 1 : 0;
    if (unreported >= 20) break;  // 10 s
    await sleep(500);
    await refreshStatus();
    row = state.bySession.get(sid);
  }
  // Without the CLI's own report, "idle" only means quiet output, as a permission prompt is.
  if (row && row.status === 'idle' && !row.reported) throw new Error(t(texts.noReport));
  if (!row || row.status !== 'idle') throw new Error(t(texts.notReady));
  return row;
}

// One send at a time per chat: a second click while the first waits for the CLI would type the
// prompt in twice (both see the CLI idle, which reports "busy" only a moment after it gets the text).
// button: the one clicked, disabled meanwhile.
async function sendToChat(tab, text, { submit = true, show = !submit, button = null } = {}) {
  if (state.byId.get(tabSession(tab))?.ghost) {
    toast(t('ghost.noResume'));
    return false;
  }
  if (tab.sending) return false;
  tab.sending = true;
  if (button) button.disabled = true;
  const view = tab.view;  // resuming shows the terminal; a prompt sent in the background keeps the view
  const back = () => { if (!show && tab.view !== view && state.tabs.includes(tab)) setView(tab, view); };
  try {
    const row = await readyRow(tab);
    await api('POST', `/api/terminals/${row.id}/prompt`, { text, submit });
  } catch (e) {
    back();
    toast(e.message);
    return false;
  } finally {
    tab.sending = false;
    if (button) button.disabled = false;
  }
  if (show) setView(tab, 'terminal');
  else {
    back();
    toast(t('sent'));
  }
  return true;
}

// ---- the context bar: where the chat stands, what it is about ------------------------------
// Under the header of every chat: its folder's repository, branch and uncommitted files (the
// CLI's own report of where it works, so also after EnterWorktree), the tickets, merge requests
// and Sentry issues it names (from its transcript, see transcripts.refs_of), with each merge
// request's state on GitLab.

const CHIP_TICKETS = 3;
const CHIP_MRS = 2;
const CHIP_SENTRY = 1;
const MR_TTL = 60000;

async function loadWhere(tab) {
  const sid = tabSession(tab);
  if (state.byId.get(sid)?.ghost) {
    tab.where = null;
    return;
  }
  try {
    const where = await api('GET', `/api/sessions/${sid}/where`);
    if (tabSession(tab) !== sid) return;
    tab.where = where;
  } catch {
    tab.where = null;  // a server from before the bar, or the chat is gone: no bar
  }
  renderContextBar(tab);
}

function mrState(url) {
  state.mrStates ||= new Map();
  const known = state.mrStates.get(url);
  if (known && (known.loading || Date.now() - known.at < MR_TTL)) return known.data;
  state.mrStates.set(url, { ...known, loading: true });
  api('GET', `/api/mr?url=${encodeURIComponent(url)}`)
    .then((data) => state.mrStates.set(url, { data, at: Date.now() }))
    .catch((e) => state.mrStates.set(url, { data: { error: e.message }, at: Date.now() }))
    .finally(() => { for (const tab of state.tabs) renderContextBar(tab); });
  return known?.data || null;
}

const mrIid = (url) => url.match(/merge_requests\/(\d+)/)?.[1] || '?';

// What a merge request's chip says about it: open, approved, merged; pipeline; conflicts; behind.
function mrFacts(mr) {
  if (!mr) return { cls: 'is-loading', marks: '', title: t('ctx.mrLoading') };
  if (mr.error) return { cls: 'is-error', marks: '!', title: mr.error };
  if (mr.foreign) return { cls: '', marks: '', title: mr.url };
  const marks = [];
  const lines = [mr.title, t(`mr.state.${mr.state}`) + (mr.draft ? ` · ${t('mr.draft')}` : '')];
  if (mr.state === 'merged') marks.push('✓✓');
  else if (mr.approved) marks.push('✓');
  if (mr.approved_by?.length) lines.push(t('mr.approvedBy', { names: mr.approved_by.join(', ') }));
  if (mr.pipeline) {
    marks.push(mr.pipeline === 'success' ? '●' : mr.pipeline === 'failed' ? '✗' : '◌');
    lines.push(t('mr.pipeline', { status: mr.pipeline }));
  }
  if (mr.conflicts) {
    marks.push('⚠');
    lines.push(t('mr.conflicts'));
  }
  if (mr.behind) {
    marks.push(`↓${mr.behind}`);
    lines.push(t('mr.behind', { n: mr.behind, target: mr.target }));
  }
  if (mr.threads_resolved === false) lines.push(t('mr.threadsOpen'));
  const cls = mr.state === 'merged' ? 'is-merged' : mr.state === 'closed' ? 'is-closed'
    : mr.conflicts || mr.pipeline === 'failed' ? 'is-bad' : mr.approved ? 'is-good' : 'is-open';
  return { cls, marks: marks.join(' '), title: lines.filter(Boolean).join('\n') };
}

function refChip(label, url, { cls = '', marks = '', title = '' } = {}) {
  const chip = el('button', `ref-chip ${cls}`);
  chip.type = 'button';
  chip.append(el('span', '', label));
  if (marks) chip.append(el('span', 'ref-marks', marks));
  chip.title = title || url;
  chip.onclick = () => openExternal(url);
  return chip;
}

function ticketChip(tab, ticket, url) {
  const chip = refChip(ticket, url, { cls: 'is-ticket' });
  chip.oncontextmenu = (ev) => {
    ev.preventDefault();
    ev.stopPropagation();  // the page's own handler would close the menu again
    showMenu(ev, chip, [
      { icon: 'pencil', label: t('ctx.useAsTitle'), action: () => change('PUT', `/api/sessions/${tabSession(tab)}/title`, { title: ticket }).catch((e) => toast(e.message)) },
      { icon: 'copy', label: t('ctx.copyKey'), action: () => writeClipboard(ticket) },
    ]);
  };
  return chip;
}

function renderContextBar(tab) {
  const sid = tabSession(tab);
  const session = state.byId.get(sid);
  // Chips switched off: none. Without GitLab, a merge request's chip is a plain link: nobody asks glab.
  const refs = (feature('refChips') && session?.refs) || { tickets: [], mrs: [], sentry: [] };
  const where = tab.where;
  const mrs = refs.mrs.slice(0, CHIP_MRS).map((url) => [url, feature('gitlab') ? mrState(url) : { foreign: true, url }]);
  const ownWorktree = !!tab.changesCounts?.worktree;  // the worktree bar says where it stands
  const signature = JSON.stringify([language(), refs, where, mrs, ownWorktree, session?.ghost, session?.kept]);
  if (signature === tab.ctxSignature) return;
  tab.ctxSignature = signature;
  const bar = tab.ctxBar;
  const parts = [];
  if (session?.ghost) parts.push(el('span', 'ctx-tag ghost', t('ghost.tag')));
  else if (session?.kept) {
    const tag = el('span', 'ctx-tag', t('kept.tag'));
    tag.title = t('kept.hint');
    parts.push(tag);
  }
  if (where?.repo && !ownWorktree) {
    const box = el('span', 'ctx-where');
    box.append(icon('branch'));
    const branch = where.branch || t('ctx.detached', { sha: where.sha || '?' });
    box.append(el('strong', '', branch));
    const facts = [where.linked ? t('ctx.worktree', { name: where.top.split('/').pop() }) : where.repo];
    if (where.ahead) facts.push(`↑${where.ahead}`);
    if (where.behind) facts.push(`↓${where.behind}`);
    if (where.dirty) facts.push(t('ctx.dirty', { n: where.dirty }));
    if (where.branch && !where.upstream) facts.push(t('ctx.noUpstream'));
    box.append(el('span', 'ctx-facts', facts.join(' · ')));
    box.title = [where.top, where.upstream && t('ctx.upstream', { upstream: where.upstream })].filter(Boolean).join('\n');
    parts.push(box);
  }
  const chips = el('span', 'ctx-chips');
  for (const [ticket, url] of refs.tickets.slice(0, CHIP_TICKETS)) chips.append(ticketChip(tab, ticket, url));
  for (const [url, mr] of mrs) chips.append(refChip(`!${mrIid(url)}`, url, mrFacts(mr)));
  for (const url of refs.sentry.slice(0, CHIP_SENTRY)) chips.append(refChip(`Sentry ${url.match(/issues\/(\d+)/)?.[1] || ''}`, url, { cls: 'is-sentry' }));
  const rest = [...refs.tickets.slice(CHIP_TICKETS).map(([key, url]) => [key, url]),
    ...refs.mrs.slice(CHIP_MRS).map((url) => [`!${mrIid(url)}`, url]),
    ...refs.sentry.slice(CHIP_SENTRY).map((url) => [`Sentry ${url.match(/issues\/(\d+)/)?.[1] || ''}`, url])];
  if (rest.length) {
    const more = el('button', 'ref-chip is-more', t('ctx.more', { n: rest.length }));
    more.type = 'button';
    more.onclick = (ev) => showMenu(ev, more, rest.slice(0, 30).map(([label, url]) => ({ icon: 'file', label, action: () => openExternal(url) })));
    chips.append(more);
  }
  if (chips.childElementCount) parts.push(chips);
  bar.replaceChildren(...parts);
  bar.hidden = !parts.length;
}

// ---- answering Claude's questions -----------------------------------------------------------
// Claude's last answer often ends in choices (a) … b) …, per question K7, D15 or 1.), open
// questions, or review findings to post or apply. Under it, a form turns clicks into one prompt:
// "K7: a / K8: b – but keep the job".

const OPTION_LINE = /^\s*(?:[-*+]\s+)?\**\(?([a-h])\)\**[:.]?\s+(.+)$/;
const HEAD_LINE = /^\s*(?:#{1,6}\s+(.+)|\*\*(.+?)\*\*.*|(\d{1,3})[.)]\s+(.+))$/;
const LABEL_ID = /^(?:\*\*)?([A-Z]{1,3}\d{1,3}|\d{1,3})\b/;
const INLINE_OPTION = /(?<![\w(])\(?([a-h])\)/g;
const INLINE_ID = /\b([A-Z]{1,3}\d{1,3})\b/;
const QUESTION_LINE = /^\s*(?:\*\*)?(\d{1,3}|[A-Z]{1,3}\d{1,3})[.):]?(?:\*\*)?\s+(.+\?)\s*(?:\*\*)?$/;
const FINDING_SECTION = /^#{1,4}\s*(?:\d+[.)]?\s*)?(blocking|required|suggestions?|vorschläge|nits?|findings?)\b/i;
const LOCATION_LINE = /^\s*(?:(?:\d+[.)]|[-*])\s+)?(?:\*\*)?`([^`\s]+:\d+(?:[-–]\d+)?)`(?:\*\*)?\s*[:—–-]?\s*(.*)$/;
const DECISION_LINES = 40;  // choices and questions come at the end of an answer; earlier "a)" are lists

const stripCode = (text) => text.replace(/```[\s\S]*?```/g, '');
const tail = (text) => stripCode(text).split('\n').filter((line) => line.trim()).slice(-DECISION_LINES);
const plain = (text) => text.replace(/[*_`#>]/g, '').replace(/\s+/g, ' ').trim();

function parseChoices(text) {
  const groups = [];
  let header = null;
  let group = null;
  for (const line of tail(text)) {
    const option = line.match(OPTION_LINE);
    if (option && !line.trim().startsWith('|')) {
      if (!group || group.header !== header) {
        group = { header, options: [] };
        groups.push(group);
      }
      if (!group.options.some((o) => o.key === option[1])) group.options.push({ key: option[1], text: plain(option[2]).slice(0, 140) });
      continue;
    }
    const head = line.match(HEAD_LINE);
    if (head) header = plain(head[1] || head[2] || `${head[3]}. ${head[4]}`);
  }
  const listed = groups.filter((g) => g.options.length >= 2).map((g) => {
    const id = g.header?.match(LABEL_ID)?.[1];
    return { ...g, label: id || '', title: g.header || '' };
  });
  // The usual end of an answer: "How do you decide G4: a), b) or c)?" – the choices in the question.
  const asked = [];
  for (const line of tail(text)) {
    const clean = plain(line);
    if (!clean.endsWith('?')) continue;
    const keys = [...new Set([...clean.matchAll(INLINE_OPTION)].map((m) => m[1]))];
    if (keys.length < 2) continue;
    asked.push({ header: clean, label: clean.match(INLINE_ID)?.[1] || '', title: clean.slice(0, 120),
      options: keys.map((key) => ({ key, text: clean })) });
  }
  const covered = (g) => asked.some((a) => g.options.every((o) => a.options.some((k) => k.key === o.key)));
  return [...listed.filter((g) => !covered(g)), ...asked];
}

function parseQuestions(text, choices) {
  const labelled = new Set(choices.map((g) => g.label).filter(Boolean));
  const out = [];
  for (const line of tail(text)) {
    const m = line.match(QUESTION_LINE);
    if (m && !labelled.has(m[1]) && !OPTION_LINE.test(line)) out.push({ label: m[1], text: plain(m[2]).slice(0, 200) });
  }
  return out.slice(0, 20);
}

function parseFindings(text) {
  const findings = [];
  let section = null;
  for (const line of stripCode(text).split('\n')) {
    if (/^#{1,4}\s/.test(line)) {
      section = line.match(FINDING_SECTION)?.[1] || null;
      continue;
    }
    if (!section) continue;
    const at = line.match(LOCATION_LINE);
    if (at) findings.push({ severity: section, where: at[1], text: plain(at[2] || '').slice(0, 160) });
    else if (findings.length && findings.at(-1).severity === section && !findings.at(-1).text && line.trim()) {
      findings.at(-1).text = plain(line).slice(0, 160);
    }
  }
  return findings;
}

// Yes or no to the question the answer ends with.
function endsInQuestion(text) {
  const last = stripCode(text).trim().split('\n').filter((line) => line.trim()).at(-1) || '';
  return /\?\**\s*$/.test(last);
}

function answerForm(tab, item) {
  const text = item.text || '';
  const findings = parseFindings(text);
  const choices = findings.length ? [] : parseChoices(text);
  const questions = findings.length ? [] : parseQuestions(text, choices);
  const yesNo = endsInQuestion(text);
  if (!findings.length && !choices.length && !questions.length && !yesNo) return null;
  tab.answerDraft = tab.answerDraft?.uid === item.uid ? tab.answerDraft : { uid: item.uid, picked: {}, notes: {}, findings: null };
  const draft = tab.answerDraft;
  const form = el('div', 'answer-form f-answerHelpers');
  if (findings.length) {
    draft.findings ||= findings.map(() => true);
    form.append(el('div', 'answer-title', t('pick.title', { n: findings.length })));
    findings.forEach((finding, n) => {
      const row = el('label', 'answer-finding');
      const box = el('input');
      box.type = 'checkbox';
      box.checked = draft.findings[n];
      box.onchange = () => { draft.findings[n] = box.checked; };
      const where = el('code', '', finding.where);
      row.append(box, el('span', 'answer-sev', finding.severity), where, el('span', 'answer-text', finding.text));
      form.append(row);
    });
  }
  for (const group of choices) {
    const key = group.label || group.title || 'q';
    const row = el('div', 'answer-group');
    const label = el('div', 'answer-label', group.label || group.title || t('answer.choice'));
    label.title = group.title;
    const buttons = el('div', 'answer-options');
    for (const option of group.options) {
      const button = el('button', 'answer-option', `${option.key})`);
      button.type = 'button';
      button.title = option.text;
      button.classList.toggle('on', draft.picked[key] === option.key);
      button.onclick = () => {
        draft.picked[key] = draft.picked[key] === option.key ? null : option.key;
        for (const other of buttons.children) other.classList.toggle('on', other === button && draft.picked[key] === option.key);
      };
      buttons.append(button);
    }
    const note = el('input', 'answer-note');
    note.placeholder = t('answer.note');
    note.value = draft.notes[key] || '';
    note.oninput = () => { draft.notes[key] = note.value; };
    row.append(label, buttons, note);
    form.append(row);
  }
  for (const question of questions) {
    const key = `q:${question.label}`;
    const row = el('div', 'answer-group');
    const label = el('div', 'answer-label', question.label);
    label.title = question.text;
    const input = el('input', 'answer-note wide');
    input.placeholder = question.text;
    input.value = draft.notes[key] || '';
    input.oninput = () => { draft.notes[key] = input.value; };
    row.append(label, input);
    form.append(row);
  }
  const extra = el('textarea', 'answer-extra');
  extra.rows = 1;
  extra.placeholder = t('answer.extra');
  extra.value = draft.notes['*'] || '';
  extra.oninput = () => { draft.notes['*'] = extra.value; };
  const actions = el('div', 'answer-actions');
  const sent = async (text, button) => {
    if (await sendToChat(tab, text, { button })) tab.answerDraft = null;
  };
  if (findings.length) {
    const chosen = () => findings.filter((_, n) => draft.findings[n]);
    const list = () => chosen().map((f, n) => `${n + 1}. \`${f.where}\` (${f.severity})`).join('\n');
    const post = el('button', 'btn primary', t('pick.post'));
    post.onclick = () => (chosen().length ? sent([t('pick.postPrompt'), list(), extra.value.trim()].filter(Boolean).join('\n'), post) : toast(t('pick.none')));
    const apply = el('button', 'btn', t('pick.apply'));
    apply.onclick = () => (chosen().length ? sent([t('pick.applyPrompt'), list(), extra.value.trim()].filter(Boolean).join('\n'), apply) : toast(t('pick.none')));
    actions.append(post, apply);
  }
  if (choices.length || questions.length) {
    const send = el('button', 'btn primary', t('answer.send'));
    send.onclick = () => {
      const lines = [];
      for (const group of choices) {
        const key = group.label || group.title || 'q';
        const pick = draft.picked[key];
        const note = (draft.notes[key] || '').trim();
        if (!pick && !note) continue;
        const answer = [pick && `${pick})`, note].filter(Boolean).join(' – ');
        lines.push(choices.length === 1 && !group.label ? answer : `${group.label || group.title}: ${answer}`);
      }
      for (const question of questions) {
        const note = (draft.notes[`q:${question.label}`] || '').trim();
        if (note) lines.push(`${question.label}. ${note}`);
      }
      if (extra.value.trim()) lines.push(extra.value.trim());
      if (!lines.length) {
        toast(t('answer.empty'));
        return;
      }
      sent(lines.join('\n'), send);
    };
    actions.append(send);
  }
  if (yesNo && !findings.length) {
    const yes = el('button', 'btn', t('answer.yes'));
    yes.onclick = () => sent([t('answer.yesText'), extra.value.trim()].filter(Boolean).join(' – '), yes);
    const no = el('button', 'btn', t('answer.no'));
    no.onclick = () => sent([t('answer.noText'), extra.value.trim()].filter(Boolean).join(' – '), no);
    actions.append(yes, no);
  }
  form.append(extra, actions);
  return form;
}

// ---- code blocks in answers: rewrite, SQL placeholders, results back --------------------------

const PROSE_LANGS = ['', 'text', 'txt', 'plaintext', 'markdown', 'md'];
const SQL_LANGS = ['sql', 'mysql', 'mariadb', 'pgsql', 'postgres', 'postgresql', 'sqlite', 'tsql', 'plsql'];
const SQL_START = /^\s*(select|with|update|delete|insert|explain|show|describe|replace)\b/i;

// Values still to fill in: <kundennr>, {id}, :id, a lone ?, XXX, TODO.
function sqlPlaceholders(sql) {
  const found = new Set();
  const text = sql.replace(/'(?:[^'\\]|\\.)*'/g, (s) => (/<[^<>]+>|XXX|TODO/.test(s) ? s : "''"));  // inside strings only <…>, XXX, TODO
  for (const m of text.matchAll(/<[^<>\n]{1,40}>|\{\{?\s*\w+\s*\}?\}|(?<![:\w]):[a-zA-Z_]\w*|(?<![\w'"])\?(?![\w'"])|\bX{3,}\b|\bTODO\b/g)) found.add(m[0]);
  return [...found].slice(0, 6);
}

// The column names of a query's outer SELECT, where they can be told: aliases, or the last name.
function sqlColumns(sql) {
  const m = sql.match(/^\s*(?:with\b[\s\S]*?\)\s*)?select\s+(?:distinct\s+)?([\s\S]+?)\s+from\s/i);
  if (!m) return [];
  const cols = [];
  let depth = 0;
  let part = '';
  for (const ch of m[1]) {
    if (ch === '(') depth++;
    if (ch === ')') depth--;
    if (ch === ',' && depth === 0) {
      cols.push(part);
      part = '';
    } else part += ch;
  }
  cols.push(part);
  return cols.map((col) => {
    const c = col.trim();
    const alias = c.match(/\bas\s+[`"']?([\w ]+?)[`"']?$/i) || c.match(/[\s)][`"']?(\w+)[`"']?$/);
    if (alias) return alias[1];
    return c.split('.').pop().replace(/[`"']/g, '');
  }).filter((c) => c && c.length <= 40).slice(0, 30);
}

// A block without a language that reads like sentences (a ticket text, a reply), not a command.
const looksLikeProse = (text) => /\p{L}{3,}\s+\p{L}{3,}\s+\p{L}{3,}/u.test(text) && !/^\s*[$#>]|[{};]\s*$/m.test(text);

function enhanceAnswerBlocks(tab, node) {
  let sqlNo = 0;
  for (const box of node.querySelectorAll('.codeblock')) {
    const bar = box.querySelector('.codeblock-bar');
    const code = box.querySelector('code');
    if (!bar || !code) continue;
    const text = code.textContent.replace(/\n$/, '');
    const lang = (bar.querySelector('.codeblock-lang')?.textContent || '').toLowerCase();
    const tools = el('span', 'codeblock-tools f-answerHelpers');
    if (SQL_LANGS.includes(lang) || (lang === 'code' && SQL_START.test(text))) {
      sqlNo += 1;
      const n = sqlNo;
      const holes = sqlPlaceholders(text);
      if (holes.length) {
        const warn = el('span', 'codeblock-warn', `⚠ ${holes.join(' ')}`);
        warn.title = t('sql.placeholders');
        tools.append(warn);
        const copy = bar.querySelector('.codeblock-copy');
        copy?.addEventListener('click', () => {
          if (feature('answerHelpers')) toast(t('sql.placeholdersCopied', { list: holes.join(', ') }));
        });
      }
      const result = el('button', 'codeblock-copy', t('sql.result'));
      result.type = 'button';
      result.title = t('sql.resultHint');
      result.onclick = () => sqlResultBox(tab, box, n, text);
      tools.append(result);
    } else if (PROSE_LANGS.includes(lang) || (lang === 'code' && looksLikeProse(text))) {
      for (const [key, prompt] of [['rw.short', 'rw.shortPrompt'], ['rw.en', 'rw.enPrompt'], ['rw.de', 'rw.dePrompt'], ['rw.ste', 'rw.stePrompt']]) {
        const button = el('button', 'codeblock-copy', t(key));
        button.type = 'button';
        button.title = t('rw.hint');
        button.onclick = () => sendToChat(tab, `${t(prompt)}\n\`\`\`\n${text}\n\`\`\``, { show: false, button });
        tools.append(button);
      }
    }
    if (tools.childElementCount) bar.insertBefore(tools, bar.querySelector('.codeblock-copy'));
  }
}

function sqlResultBox(tab, box, n, sql) {
  if (box.nextElementSibling?.classList.contains('sql-result')) {
    box.nextElementSibling.querySelector('textarea').focus();
    return;
  }
  const form = el('div', 'sql-result f-answerHelpers');
  const area = el('textarea');
  area.rows = 5;
  area.placeholder = t('sql.paste');
  const cols = sqlColumns(sql);
  const send = el('button', 'btn primary', t('sql.send'));
  const cancel = el('button', 'btn', t('cancel'));
  cancel.onclick = () => form.remove();
  send.onclick = async () => {
    const rows = area.value.replace(/\s+$/, '');
    const head = t('sql.resultPrompt', { n, first: plain(sql.split('\n')[0]).slice(0, 80) })
      + (cols.length ? `\n${t('sql.columns', { cols: cols.join(' | ') })}` : '');
    const body = rows ? `\n\`\`\`\n${rows}\n\`\`\`` : `\n${t('sql.noRows')}`;
    if (await sendToChat(tab, head + body, { show: false, button: send })) form.remove();
  };
  const actions = el('div', 'answer-actions');
  actions.append(cancel, send);
  form.append(area, actions);
  box.after(form);
  area.focus();
}

// ---- the merge requests page ----------------------------------------------------------------
// Every open merge request of the projects the user works in, on every GitLab glab is signed in
// to (clida/mrs.py): by default the ones nobody has reviewed yet, else all, the ones asking for the
// user's review, or their own; by author and by a search. Each shows every reviewer's state, and
// the user approves, takes an approval back or requests changes from here, or has a chat review it.

const MR_VIEWS = ['pending', 'all', 'asked', 'mine'];
const MR_REVIEWED = ['REVIEWED', 'REQUESTED_CHANGES', 'APPROVED'];
const mrFilter = () => (state.mrFilter ||= { view: 'pending', author: '', query: '', ...store.get('mrFilter', {}) });

const mrInView = (row, view) => (view === 'pending' ? !row.draft && !row.reviewed_any
  : view === 'asked' ? row.asked : view === 'mine' ? row.mine : true);

function mrMatches(row) {
  const { view, author, query } = mrFilter();
  if (!mrInView(row, view) || (author && row.author !== author)) return false;
  const words = query.trim().toLowerCase();
  if (!words) return true;
  const text = [`!${row.iid}`, row.title, row.author, row.author_name, row.source, row.project].join(' ').toLowerCase();
  return words.split(/\s+/).every((word) => text.includes(word));
}

function openMrPage() {
  const dialog = $('#mr-dialog');
  if (!dialog.open) dialog.showModal();
  loadMrs(false);
}

async function loadMrs(fresh) {
  if (!fresh && !state.mrPage?.data) {
    // The list as last loaded, at once; the up to date one follows in a few seconds.
    try {
      const last = await api('GET', '/api/mrs?last=1');
      if (last?.rows) state.mrPage = { data: last };
    } catch { /* a server from before this: just wait for the load */ }
  }
  state.mrPage = { ...(state.mrPage || {}), loading: true, error: null };
  renderMrPage();
  try {
    state.mrPage = { data: await api('GET', `/api/mrs${fresh ? '?fresh=1' : ''}`) };
  } catch (e) {
    state.mrPage = { ...state.mrPage, loading: false, error: e.message };
  }
  renderMrPage();
}

function renderMrPage() {
  const body = $('#mr-body');
  // Drawn again when the fresh list comes: what is being typed into the search stays, and its place.
  const typing = document.activeElement?.classList.contains('mr-search') ? document.activeElement : null;
  const caret = typing ? [typing.selectionStart, typing.selectionEnd] : null;
  const { data, error, loading } = state.mrPage || {};
  const head = el('div', 'conn-head');
  const refresh = el('button', 'btn', t(loading ? 'mr.loading' : 'mr.refresh'));
  refresh.disabled = !!loading;
  refresh.onclick = () => loadMrs(true);
  head.append(el('p', 'settings-hint', t('mr.hint')), refresh);
  const parts = [head];
  if (error) parts.push(el('p', 'settings-hint settings-warn', error));
  for (const message of data?.errors || []) parts.push(el('p', 'settings-hint settings-warn', message));
  if (data && data.hosts === 0) parts.push(el('p', 'settings-hint settings-warn', t('mr.noHosts')));
  if (data) {
    parts.push(mrFilterBar(data.rows));
    const list = el('div', 'mr-list');
    state.mrList = list;
    parts.push(list);
  } else if (loading) parts.push(el('p', 'settings-hint', t('mr.loadingLong')));
  body.replaceChildren(...parts);
  if (data) renderMrList();
  if (caret) {
    const search = body.querySelector('.mr-search');
    search?.focus();
    search?.setSelectionRange(...caret);
  }
}

function mrFilterBar(rows) {
  const filter = mrFilter();
  const bar = el('div', 'mr-filters');
  const view = el('select');
  for (const key of MR_VIEWS) {
    const option = el('option', '', t(`mr.view.${key}`, { n: rows.filter((row) => mrInView(row, key)).length }));
    option.value = key;
    view.append(option);
  }
  view.value = filter.view;
  const author = el('select');
  const everyone = el('option', '', t('mr.allAuthors'));
  everyone.value = '';
  author.append(everyone);
  const names = new Map(rows.map((row) => [row.author, row.author_name || row.author]));
  for (const [name, full] of [...names].sort((a, b) => a[1].localeCompare(b[1]))) {
    const option = el('option', '', full);
    option.value = name;
    author.append(option);
  }
  author.value = names.has(filter.author) ? filter.author : '';
  const search = el('input', 'mr-search');
  search.type = 'search';
  search.placeholder = t('mr.search');
  search.value = filter.query;
  const changed = () => {
    Object.assign(filter, { view: view.value, author: author.value, query: search.value });
    store.set('mrFilter', filter);
    renderMrList();
  };
  view.onchange = changed;
  author.onchange = changed;
  search.oninput = changed;
  bar.append(view, author, search);
  return bar;
}

function renderMrList() {
  const list = state.mrList;
  const rows = state.mrPage?.data?.rows;
  if (!list || !rows) return;
  const shown = rows.filter(mrMatches);
  const projects = new Set(rows.map((row) => row.project));
  list.replaceChildren(...(shown.length ? shown.map((row) => mrRow(row, projects.size > 1))
    : [el('p', 'settings-hint', t(`mr.none.${mrFilter().view}`))]));
}

function mrBadge(text, cls = '') {
  return el('span', `mr-badge ${cls}`, text);
}

const REVIEW_STATE_CLASS = { APPROVED: 'good', REQUESTED_CHANGES: 'bad', REVIEWED: 'warn', REVIEW_STARTED: 'warn' };

function mrRow(row, withProject) {
  const box = el('div', 'conn-row mr-row');
  const what = el('div', 'conn-what');
  const title = el('a', 'mr-title', `!${row.iid} ${row.title}`);
  title.href = row.url;
  title.onclick = (ev) => {
    ev.preventDefault();
    openExternal(row.url);
  };
  const when = row.created ? dates().short.format(new Date(row.created)) : '';
  const meta = el('div', 'mr-meta', [row.mine ? t('mr.byYou') : row.author_name || row.author,
    withProject ? row.project : '', when && t('mr.created', { when })].filter(Boolean).join(' · '));
  const badges = el('div', 'mr-badges');
  if (row.draft) badges.append(mrBadge(t('mr.draft')));
  if (!row.reviewed_any) badges.append(mrBadge(t('mr.noReview'), 'warn'));
  for (const reviewer of row.reviewers) {
    const who = reviewer.user === state.mrPage?.data?.me?.[row.host] ? t('mr.you') : reviewer.user;
    badges.append(mrBadge(`${who}: ${t(`mr.rstate.${reviewer.state || 'UNREVIEWED'}`)}`, REVIEW_STATE_CLASS[reviewer.state] || ''));
  }
  for (const user of row.approved_by.filter((name) => !row.reviewers.some((r) => r.user === name))) {
    badges.append(mrBadge(`${user}: ${t('mr.rstate.APPROVED')}`, 'good'));
  }
  if (row.new_pushes) badges.append(mrBadge(t('mr.newPushes', { n: row.new_pushes }), 'warn'));
  if (row.threads_open) badges.append(mrBadge(t('mr.openThreads', { n: row.threads_open }), 'warn'));
  if (row.pipeline) badges.append(mrBadge(t('mr.pipeline', { status: row.pipeline }), row.pipeline === 'success' ? 'good' : row.pipeline === 'failed' ? 'bad' : ''));
  if (row.conflicts) badges.append(mrBadge(t('mr.conflicts'), 'bad'));
  if (row.behind) badges.append(mrBadge(t('mr.behindTarget', { target: row.target }), 'warn'));
  what.append(title, meta, badges);
  if (row.chats?.length) {
    const chats = el('div', 'mr-chats');
    for (const chat of row.chats) {
      const link = el('button', 'link-btn', chat.title);
      link.type = 'button';
      link.onclick = () => {
        $('#mr-dialog').close();
        openSession(chat.id);
      };
      chats.append(link);
    }
    what.append(chats);
  }
  const actions = el('div', 'conn-actions');
  const button = (label, onclick, cls = 'btn') => {
    const b = el('button', cls, label);
    b.type = 'button';
    b.disabled = !!row.busy;
    b.onclick = onclick;
    actions.append(b);
  };
  const chat = row.chats?.[0];
  if (!row.mine) {
    if (row.approved_by_me) button(t('mr.unapprove'), () => mrAct(row, 'unapprove'));
    else if (row.can_approve) button(t('mr.approve'), () => mrAct(row, 'approve'), 'btn approve');
    if (row.my_state !== 'REQUESTED_CHANGES') button(t('mr.requestChanges'), () => mrAct(row, 'request_changes'), 'btn danger');
    const reviewedByMe = row.approved_by_me || MR_REVIEWED.includes(row.my_state);
    if (chat && row.new_pushes) button(t('mr.reviewAgain'), () => inChat(chat.id, t('mr.reviewAgainPrompt', { url: row.url })), 'btn primary');
    if (!chat || !reviewedByMe) button(t('mr.startReview'), () => startMrChat(row, `${t('mr.reviewTitle')} !${row.iid}`, reviewCommand(row.url)));
  } else {
    if (row.threads_open) button(t('mr.fixThreads'), () => (chat ? inChat(chat.id, t('mr.fixThreadsPrompt', { url: row.url })) : startMrChat(row, `!${row.iid}`, t('mr.fixThreadsPrompt', { url: row.url }))), 'btn primary');
    if (row.conflicts || row.behind) button(t('mr.resolve'), () => (chat ? inChat(chat.id, t('mr.resolvePrompt', { url: row.url })) : startMrChat(row, `!${row.iid}`, t('mr.resolvePrompt', { url: row.url }))));
  }
  if (chat) button(t('mr.openChat'), () => {
    $('#mr-dialog').close();
    openSession(chat.id);
  });
  box.append(what, actions);
  return box;
}

// Approve, take the approval back, or request changes, as the user: asked first, since it shows on
// GitLab for everyone. An approval holds the version shown here; GitLab refuses it after a new push.
async function mrAct(row, action) {
  const subject = el('strong', '', `!${row.iid} ${row.title}`);
  if (!(await ask({ title: t(`mr.act.${action}.title`), text: textWith(`mr.act.${action}.text`, { mr: subject }),
    yes: t(`mr.act.${action}.yes`), danger: action === 'request_changes' }))) return;
  row.busy = true;
  renderMrList();
  try {
    const fresh = await api('POST', '/api/mrs/action', { url: row.url, action, sha: action === 'approve' ? row.head_sha : null });
    const rows = state.mrPage?.data?.rows || [];
    const at = rows.findIndex((other) => other.url === row.url);
    if (at >= 0 && fresh.url) rows[at] = { ...rows[at], ...fresh, busy: false };
    toast(t(`mr.act.${action}.done`, { iid: row.iid }));
    for (const tab of state.tabs) tab.ctxSignature = null;  // the chips show the new state
    state.mrStates?.delete(row.url);
  } catch (e) {
    toast(e.message);
  } finally {
    row.busy = false;
    renderMrList();
  }
}

const reviewCommand = (url) => (state.mrPage?.data?.review || '/code-review {url}').replaceAll('{url}', url);

async function inChat(sid, text) {
  $('#mr-dialog').close();
  openSession(sid);
  const tab = state.tabs.find((other) => tabSession(other) === sid);
  if (tab) await sendToChat(tab, text, { show: true });
}

// A new chat in the local checkout of the merge request's project, with the prompt sent.
async function startMrChat(mr, title, prompt) {
  if (!mr.cwd) {
    toast(t('mr.noCheckout', { project: mr.project || '' }));
    return;
  }
  const folder = state.folders.find((f) => /review/i.test(f.name))?.id || null;
  let started;
  try {
    started = await api('POST', '/api/terminals', { cwd: mr.cwd, title, folder });
  } catch (e) {
    toast(e.message);
    return;
  }
  $('#mr-dialog').close();
  await refreshSessions();
  if (!findTab(started.id)) addTab(started.id, 'terminal', started.session_id);
  activate(started.id);
  const tab = findTab(started.id);
  if (tab) await sendToChat(tab, prompt, { show: true });
}

// ---- the worktrees page ---------------------------------------------------------------------
// Every worktree of a repository, also the ones Claude made with git worktree add: which are
// merged into the remote's default branch, which hold uncommitted work, which chat used them.
// Done ones go in one go; the main checkout can catch up with its upstream.

async function openWtPage() {
  const dialog = $('#wt-dialog');
  if (!dialog.open) dialog.showModal();
  state.wt ||= { picked: new Set(), filter: 'all', sizes: new Map() };
  try {
    state.wt.repos = (await api('GET', '/api/repos')).repos;
  } catch (e) {
    state.wt.error = e.message;
  }
  state.wt.top ||= state.wt.repos?.[0]?.top || null;
  loadWorktrees();
}

async function loadWorktrees() {
  const wt = state.wt;
  if (!wt.top) {
    renderWtPage();
    return;
  }
  wt.loading = true;
  wt.error = null;
  renderWtPage();
  try {
    wt.data = await api('GET', `/api/worktrees?top=${encodeURIComponent(wt.top)}`);
    const paths = new Set(wt.data.worktrees.map((w) => w.path));
    wt.picked = new Set([...wt.picked].filter((p) => paths.has(p)));
  } catch (e) {
    wt.error = e.message;
  }
  wt.loading = false;
  renderWtPage();
}

// Done: merged into the default branch, or a detached checkout (a review's) of pushed commits.
const wtDone = (w) => (w.merged || (!w.branch && w.pushed)) && !w.dirty && !w.running && w.exists;
// What removing loses: uncommitted files, or commits only a detached HEAD has.
const wtLoses = (w) => w.dirty || (!w.branch && !w.merged && !w.pushed);

function renderWtPage() {
  const wt = state.wt;
  const body = $('#wt-body');
  const head = el('div', 'wt-head');
  const repo = el('select');
  for (const r of wt.repos || []) {
    const option = el('option', '', r.label);
    option.value = r.top;
    repo.append(option);
  }
  repo.value = wt.top || '';
  repo.onchange = () => {
    wt.top = repo.value;
    wt.picked.clear();
    loadWorktrees();
  };
  const filter = el('select');
  for (const key of ['all', 'done', 'open', 'dirty']) {
    const option = el('option', '', t(`wt.filter.${key}`));
    option.value = key;
    filter.append(option);
  }
  filter.value = wt.filter;
  filter.onchange = () => {
    wt.filter = filter.value;
    renderWtPage();
  };
  const reload = el('button', 'btn', t(wt.loading ? 'wt.loading' : 'wt.reload'));
  reload.disabled = !!wt.loading;
  reload.onclick = loadWorktrees;
  head.append(repo, filter, reload);
  const parts = [head];
  if (wt.error) parts.push(el('p', 'settings-hint settings-warn', wt.error));
  const data = wt.data;
  if (data && data.top === wt.top) {
    const main = data.main || {};
    const mainRow = el('div', 'wt-main');
    const facts = [main.branch || t('ctx.detached', { sha: main.sha || '?' })];
    if (main.behind) facts.push(`↓${main.behind}`);
    if (main.ahead) facts.push(`↑${main.ahead}`);
    if (main.dirty) facts.push(t('ctx.dirty', { n: main.dirty }));
    mainRow.append(el('span', '', t('wt.main', { facts: facts.join(' · ') })));
    const pull = el('button', 'btn', t('wt.pull'));
    pull.title = t('wt.pullHint');
    pull.onclick = async () => {
      pull.disabled = true;
      try {
        const done = await api('POST', '/api/worktrees/pull', { top: wt.top });
        toast(done.said || t('wt.pulled'));
      } catch (e) {
        toast(e.message);
      }
      loadWorktrees();
    };
    mainRow.append(pull);
    parts.push(mainRow);
    const all = data.worktrees;
    const done = all.filter(wtDone);
    const shown = all.filter((w) => (wt.filter === 'done' ? wtDone(w) : wt.filter === 'open' ? !wtDone(w) : wt.filter === 'dirty' ? w.dirty : true));
    const summary = el('div', 'wt-summary');
    summary.append(el('span', '', t('wt.summary', { n: all.length, done: done.length, dirty: all.filter((w) => w.dirty).length })));
    const pickDone = el('button', 'btn', t('wt.pickDone', { n: done.length }));
    pickDone.disabled = !done.length;
    pickDone.onclick = () => {
      for (const w of done) wt.picked.add(w.path);
      renderWtPage();
    };
    const remove = el('button', 'btn danger', t('wt.remove', { n: wt.picked.size }));
    remove.disabled = !wt.picked.size || wt.removing;
    remove.onclick = () => removeWorktrees();
    summary.append(pickDone, remove);
    parts.push(summary);
    const list = el('div', 'wt-list');
    for (const w of shown) list.append(wtRow(w));
    if (!shown.length) list.append(el('p', 'settings-hint', t('wt.none')));
    parts.push(list);
  } else if (wt.loading) parts.push(el('p', 'settings-hint', t('wt.loadingLong')));
  body.replaceChildren(...parts);
}

function wtRow(w) {
  const wt = state.wt;
  const row = el('label', 'wt-row');
  const box = el('input');
  box.type = 'checkbox';
  box.checked = wt.picked.has(w.path);
  box.disabled = w.running;
  box.onchange = () => {
    if (box.checked) wt.picked.add(w.path);
    else wt.picked.delete(w.path);
    renderWtPage();
  };
  const what = el('div', 'wt-what');
  const name = el('div', 'wt-name');
  name.append(el('strong', '', w.name), el('span', 'muted', ` ${w.branch || t('ctx.detached', { sha: (w.head || '').slice(0, 9) })}`));
  name.title = w.path;
  const badges = el('div', 'mr-badges');
  badges.append(w.merged ? mrBadge(t('wt.merged'), 'good') : !w.branch && w.pushed ? mrBadge(t('wt.pushed'), 'good') : mrBadge(t('wt.notMerged')));
  if (w.dirty) badges.append(mrBadge(t('ctx.dirty', { n: w.dirty }), 'warn'));
  if (w.running) badges.append(mrBadge(t('wt.running'), 'bad'));
  if (w.clida) badges.append(mrBadge('CLIDA'));
  if (!w.exists) badges.append(mrBadge(t('wt.gone'), 'warn'));
  if (w.changed) badges.append(mrBadge(t('wt.changed', { when: dates().day.format(new Date(w.changed * 1000)) })));
  const size = wt.sizes.get(w.path);
  const sizeBtn = el('button', 'link-btn', size == null ? t('wt.size') : `${(size / 1e6).toFixed(0)} MB`);
  sizeBtn.type = 'button';
  sizeBtn.onclick = async (ev) => {
    ev.preventDefault();
    sizeBtn.disabled = true;
    try {
      wt.sizes.set(w.path, (await api('POST', '/api/worktrees/size', { top: wt.top, path: w.path })).bytes);
    } catch (e) {
      toast(e.message);
    }
    renderWtPage();
  };
  badges.append(sizeBtn);
  what.append(name, badges);
  if (w.chats?.length) {
    const chats = el('div', 'mr-chats');
    for (const chat of w.chats) {
      const link = el('button', 'link-btn', chat.title);
      link.type = 'button';
      link.onclick = (ev) => {
        ev.preventDefault();
        $('#wt-dialog').close();
        openSession(chat.id);
      };
      chats.append(link);
    }
    what.append(chats);
  }
  row.append(box, what);
  return row;
}

async function removeWorktrees() {
  const wt = state.wt;
  const picked = wt.data.worktrees.filter((w) => wt.picked.has(w.path));
  if (!picked.length) return;
  const dirty = picked.filter((w) => w.dirty);
  const unmerged = picked.filter((w) => w.branch && !w.merged);
  const lonely = picked.filter((w) => !w.branch && !w.merged && !w.pushed);
  const text = [t('wt.removeText', { n: picked.length })];
  if (unmerged.length) text.push(' ', t('wt.removeUnmerged', { n: unmerged.length }));
  if (lonely.length) text.push(' ', t('wt.removeLonely', { n: lonely.length }));
  if (dirty.length) text.push(' ', t('wt.removeDirty', { n: dirty.length }));
  if (!(await ask({ title: t('wt.removeTitle'), text, yes: t('wt.remove', { n: picked.length }), danger: true }))) return;
  wt.removing = true;
  renderWtPage();
  let results = [];
  try {
    results = (await api('POST', '/api/worktrees/remove', { top: wt.top, paths: picked.map((w) => w.path), force: picked.some(wtLoses) })).results;
  } catch (e) {
    toast(e.message);
  }
  wt.removing = false;
  const failed = results.filter((r) => r.error);
  wt.picked = new Set(failed.map((r) => r.path));
  toast(failed.length
    ? t('wt.removedSome', { n: results.length - failed.length, failed: failed.length, error: `${failed[0].path.split('/').pop()}: ${failed[0].error}` })
    : t('wt.removed', { n: results.length, branches: results.filter((r) => r.branch_deleted).length }));
  refreshSessions();
  loadWorktrees();
}

// ---- start page: what was done with Claude on which day (clida/journal.py) ----------------------
// Shown while no tab is active: after the last tab is closed, or with a click on "CLIDA". A calendar
// of a month (each day shaded by its prompts), the month's figures, and the chats of the day picked,
// for the daily standup; on request Claude sums the day up.

const isoDay = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
const dateOf = (iso) => new Date(`${iso}T00:00:00`);  // local midnight
const homeShown = () => !$('#home').hidden;
const journal = () => (state.journal ||= { month: null, day: null, monthData: null, dayData: null, open: new Set(),
  summing: null, summaryError: null, seq: 0 });

function goHome() {
  state.active = null;
  for (const tab of state.tabs) tab.root.classList.remove('active');
  saveTabs();
  paint();
}

// quiet: a refresh of what is shown (every 20 s); renders only what changed.
async function loadJournal({ quiet = false } = {}) {
  const j = journal();
  const today = isoDay(new Date());
  // The page opens on the last day worked before today, what the daily asks about; so again on a
  // new day, as the window stays open for days.
  const fresh = !j.day || (!quiet && j.openedOn !== today);
  if (fresh) {
    j.day = null;
    j.month = today.slice(0, 7);
    j.openedOn = today;
  }
  if (!quiet) renderHome();
  await loadMonth({ quiet });
  if (fresh) {
    j.day = j.monthData?.previous || today;
    if (j.day.slice(0, 7) !== j.month) {
      j.month = j.day.slice(0, 7);
      await loadMonth();
    } else {
      renderCalendar();
    }
  }
  await loadDay({ quiet });
}

async function loadMonth({ quiet = false } = {}) {
  const j = journal();
  const month = j.month;
  try {
    const data = await api('GET', `/api/journal/month?m=${month}`);
    if (j.month !== month) return;  // another month was picked meanwhile
    const same = quiet && JSON.stringify(data) === JSON.stringify(j.monthData);
    j.monthData = data;
    j.monthError = null;
    if (same) return;
  } catch (e) {
    if (j.month !== month) return;
    j.monthError = e.message;
  }
  renderCalendar();
  renderStats();
}

async function loadDay({ quiet = false } = {}) {
  const j = journal();
  const day = j.day;
  const seq = ++j.seq;
  if (!quiet) {
    j.dayData = j.dayData?.day === day ? j.dayData : null;
    renderDay();
  }
  try {
    const data = await api('GET', `/api/journal/day?d=${day}`);
    if (seq !== j.seq) return;
    const same = quiet && JSON.stringify(data) === JSON.stringify(j.dayData);
    j.dayData = data;
    j.dayError = null;
    if (same) return;
  } catch (e) {
    if (seq !== j.seq) return;
    j.dayError = e.message;
  }
  renderDay();
}

function pickDay(iso) {
  const j = journal();
  j.day = iso;
  if (iso.slice(0, 7) !== j.month) {
    j.month = iso.slice(0, 7);
    j.monthData = null;
    renderStats();
    loadMonth();
  }
  renderCalendar();
  loadDay();
}

function shiftMonth(step) {
  const j = journal();
  const [y, m] = j.month.split('-').map(Number);
  j.month = isoDay(new Date(y, m - 1 + step, 1)).slice(0, 7);
  renderCalendar();
  renderStats();
  loadMonth();
}

function renderHome() {
  renderCalendar();
  renderStats();
  renderDay();
}

function homeButton(name, label, onclick) {
  const button = el('button', 'icon-btn');
  button.type = 'button';
  button.append(icon(name));
  button.title = label;
  button.setAttribute('aria-label', label);
  button.onclick = onclick;
  return button;
}

// 0 for a day without chats, else 1-4 by its prompts, on a log scale: one long day would leave all
// others in the palest step.
function dayLevel(info, max) {
  if (!info) return 0;
  if (!info.prompts) return 1;
  return 1 + Math.min(3, Math.floor((4 * Math.log1p(info.prompts)) / Math.log1p(max) - 1e-9));
}

function dayFigures(info) {
  if (!info) return t('home.noChats');
  const parts = [t('home.promptsN', { n: info.prompts }), t('home.chatsN', { n: info.chats })];
  if (info.cost) parts.push(`≈ ${money(info.cost)}`);
  return parts.join(' · ');
}

function renderCalendar() {
  const j = journal();
  const box = $('#home-cal');
  if (!j.month) return;
  const data = j.monthData?.month === j.month ? j.monthData : null;
  const [y, m] = j.month.split('-').map(Number);
  const first = new Date(y, m - 1, 1);
  const today = isoDay(new Date());

  const head = el('div', 'cal-head');
  const prev = homeButton('chevronLeft', t('home.prevMonth'), () => shiftMonth(-1));
  prev.disabled = !!data?.first && j.month <= data.first.slice(0, 7);
  const next = homeButton('chevronRight', t('home.nextMonth'), () => shiftMonth(1));
  next.disabled = j.month >= today.slice(0, 7);
  head.append(prev, el('h2', 'cal-title', dates().month.format(first)), next);

  const grid = el('div', 'cal-grid');
  for (let i = 0; i < 7; i++) grid.append(el('span', 'cal-wd', dates().weekday.format(new Date(2024, 0, 1 + i))));  // a Monday
  for (let i = 0; i < (first.getDay() + 6) % 7; i++) grid.append(el('span', 'cal-pad'));
  const days = data?.days || {};
  const max = Math.max(1, ...Object.values(days).map((d) => d.prompts));
  for (let d = 1, n = new Date(y, m, 0).getDate(); d <= n; d++) {
    const iso = `${j.month}-${String(d).padStart(2, '0')}`;
    const info = days[iso];
    const cell = el('button', 'cal-day', String(d));
    cell.type = 'button';
    cell.dataset.level = String(dayLevel(info, max));
    cell.classList.toggle('today', iso === today);
    cell.classList.toggle('picked', iso === j.day);
    cell.setAttribute('aria-pressed', String(iso === j.day));
    cell.disabled = iso > today;
    cell.title = `${dates().long.format(dateOf(iso))}\n${data ? dayFigures(info) : t('home.loading')}`;
    cell.onclick = () => pickDay(iso);
    grid.append(cell);
  }

  const legend = el('div', 'cal-legend');
  legend.title = t('home.legendHint');
  legend.append(el('span', '', t('home.less')));
  for (let level = 0; level <= 4; level++) {
    const swatch = el('span', 'cal-swatch');
    swatch.dataset.level = String(level);
    legend.append(swatch);
  }
  legend.append(el('span', '', t('home.more')));
  box.replaceChildren(head, grid, legend);
}

function renderStats() {
  const j = journal();
  const box = $('#home-stats');
  if (!j.month) return;
  const data = j.monthData?.month === j.month ? j.monthData : null;
  const [y, m] = j.month.split('-').map(Number);
  const head = el('h2', 'home-card-title', t('home.monthFigures', { month: dates().month.format(new Date(y, m - 1, 1)) }));
  if (!data) {
    box.replaceChildren(head, el('p', 'home-note', j.monthError || t('home.loading')));
    return;
  }
  if (!data.totals.days) {
    box.replaceChildren(head, el('p', 'home-note', t('home.monthEmpty')));
    return;
  }
  const kpis = el('div', 'home-kpis');
  for (const [value, label] of [
    [String(data.totals.days), t('home.kpiDays')],
    [String(data.totals.chats), t('home.kpiChats')],
    [count(data.totals.prompts), t('home.kpiPrompts')],
    [`≈ ${money(data.totals.cost)}`, t('home.kpiCost')],
  ]) {
    const tile = el('div', 'home-kpi');
    tile.append(el('strong', '', value), el('span', '', label));
    kpis.append(tile);
  }
  const parts = [head, kpis];

  if (data.projects.length) {
    const list = el('div', 'home-bars');
    const top = Math.max(...data.projects.map((p) => p.prompts), 1);
    for (const project of data.projects) {
      const row = el('div', 'home-bar');
      row.title = `${project.label}\n${t('home.promptsN', { n: project.prompts })} · ${t('home.chatsN', { n: project.chats })}`;
      const track = el('span', 'home-bar-track');
      const fill = el('span', 'home-bar-fill');
      fill.style.width = `${Math.max(2, (100 * project.prompts) / top)}%`;
      track.append(fill);
      row.append(el('span', 'home-bar-label', project.label), track, el('span', 'home-bar-value', count(project.prompts)));
      list.append(row);
    }
    parts.push(el('h3', 'home-sub', t('home.projects')), list);
  }

  if (data.tickets.length) {
    const chips = el('div', 'home-chips');
    for (const ticket of data.tickets) {
      chips.append(refChip(ticket.key, ticket.url, { cls: 'is-ticket', title: `${ticket.url}\n${t('home.ticketChats', { n: ticket.chats })}` }));
    }
    parts.push(el('h3', 'home-sub', t('home.tickets')), chips);
  }

  if (data.hours.some(Boolean)) {
    const chart = el('div', 'home-hours');
    const top = Math.max(...data.hours);
    data.hours.forEach((n, hour) => {
      const col = el('span', 'home-hour');
      col.title = t('home.hourTitle', { from: String(hour).padStart(2, '0'), to: String((hour + 1) % 24).padStart(2, '0'), n });
      const bar = el('span', 'home-hour-bar');
      bar.style.height = n ? `${Math.max(4, (100 * n) / top)}%` : '0';
      col.append(bar);
      chart.append(col);
    });
    const axis = el('div', 'home-hours-axis');
    for (const hour of [0, 6, 12, 18, 24]) axis.append(el('span', '', String(hour)));
    parts.push(el('h3', 'home-sub', t('home.hours')), chart, axis);
  }
  box.replaceChildren(...parts);
}

const clockOf = (seconds) => dates().clock.format(new Date(seconds * 1000));

function dayTotals(data) {
  const prompts = data.chats.flatMap((chat) => chat.prompts);
  const times = prompts.map(([when]) => when).sort((a, b) => a - b);
  return {
    prompts: prompts.length,
    cost: data.chats.reduce((sum, chat) => sum + chat.cost, 0),
    from: times[0], to: times[times.length - 1],
  };
}

// The day's chats as bullet points to paste into the daily's notes.
function dayAsText(data) {
  const lines = [dates().long.format(dateOf(data.day))];
  for (const chat of data.chats) {
    const named = [...chat.refs.tickets.map(([key]) => key), ...chat.refs.mrs.map((url) => `!${mrIid(url)}`)];
    lines.push(`- ${chat.title}${named.length ? ` (${named.join(', ')})` : ''}`);
  }
  return lines.join('\n');
}

function renderDay() {
  const j = journal();
  const box = $('#home-day');
  if (!j.day) {
    box.replaceChildren(el('p', 'home-note', t('home.loading')));
    return;
  }
  const today = isoDay(new Date());
  const data = j.dayData?.day === j.day ? j.dayData : null;

  const head = el('div', 'day-head');
  head.append(el('h2', 'day-title', dates().long.format(dateOf(j.day))));
  const jump = el('div', 'seg day-jump');
  const previous = j.monthData?.previous;
  for (const [label, hint, iso] of [[t('home.lastWorkday'), t('home.lastWorkdayHint'), previous], [t('home.today'), '', today]]) {
    const button = el('button', iso === j.day ? 'on' : '', label);
    button.type = 'button';
    button.disabled = !iso;
    if (hint) button.title = hint;
    button.onclick = () => pickDay(iso);
    jump.append(button);
  }
  head.append(jump);
  const parts = [head];

  if (!data) {
    parts.push(el('p', 'home-note', j.dayError || t('home.loading')));
    box.replaceChildren(...parts);
    return;
  }
  if (!data.chats.length) {
    parts.push(el('p', 'home-note', t('home.dayEmpty')));
    box.replaceChildren(...parts);
    return;
  }
  const totals = dayTotals(data);
  const figures = [t('home.chatsN', { n: data.chats.length }), t('home.promptsN', { n: totals.prompts })];
  if (totals.cost) figures.push(`≈ ${money(totals.cost)}`);
  if (totals.from) figures.push(`${clockOf(totals.from)}–${clockOf(totals.to)}`);
  parts.push(el('p', 'day-figures', figures.join(' · ')));

  const actions = el('div', 'day-actions');
  const copy = el('button', 'btn');
  copy.type = 'button';
  copy.title = t('home.copyListHint');
  copy.append(icon('copy'), el('span', '', t('home.copyList')));
  copy.onclick = () => copyText(dayAsText(data), copy);
  actions.append(copy);
  const summing = j.summing === data.day || data.summing_up;
  if (!data.summary && !summing) {
    const sum = el('button', 'btn primary f-standupSummary', t('home.summarize'));
    sum.type = 'button';
    sum.title = t('home.summarizeHint');
    sum.onclick = () => summarizeDay(data.day);
    actions.append(sum);
  }
  parts.push(actions);

  const summary = summaryBox(data, totals, summing);
  if (summary) parts.push(summary);

  const list = el('div', 'day-chats');
  for (const chat of data.chats) list.append(dayChat(data.day, chat));
  parts.push(list);
  box.replaceChildren(...parts);
}

function summaryBox(data, totals, summing) {
  const j = journal();
  const error = j.summaryError?.day === data.day ? j.summaryError.message : null;
  if (!data.summary && !summing && !error) return null;
  const box = el('section', 'day-summary');
  if (summing) {
    box.append(el('p', 'home-note busy', t('home.summing')));
    return box;
  }
  if (error) box.append(el('p', 'error', error));
  const s = data.summary;
  if (!s) return box;
  const body = el('div', 'md day-summary-text');
  renderMarkdown(body, s.text);
  const made = new Date(s.made * 1000);
  const when = `${dates().short.format(made)} ${dates().clock.format(made)}`;
  const foot = el('div', 'day-summary-foot');
  const meta = el('span', 'day-summary-meta', t('home.summaryMade', { when, cost: s.cost ? money(s.cost) : '' }));
  if (s.prompts !== totals.prompts || s.chats !== data.chats.length) meta.append(' · ', el('span', 'day-summary-stale', t('home.summaryStale')));
  const buttons = el('span', 'day-summary-buttons');
  foot.append(meta, buttons);
  const copy = el('button', 'btn');
  copy.type = 'button';
  copy.append(icon('copy'), el('span', '', t('copy')));
  copy.onclick = () => copyText(s.text, copy);
  const again = el('button', 'btn f-standupSummary', t('home.resummarize'));
  again.type = 'button';
  again.title = t('home.summarizeHint');
  again.onclick = () => summarizeDay(data.day);
  buttons.append(copy, again);
  box.append(body, foot);
  return box;
}

async function summarizeDay(day) {
  const j = journal();
  j.summing = day;
  j.summaryError = null;
  renderDay();
  try {
    const { summary } = await api('POST', '/api/journal/summary', { day });
    j.seq++;  // a refresh still on its way knows nothing of it
    if (j.dayData?.day === day) j.dayData.summary = summary;
  } catch (e) {
    j.summaryError = { day, message: e.message };
  }
  j.summing = null;
  if (j.dayData?.day === day) j.dayData.summing_up = false;
  renderDay();
}

function dayChat(day, chat) {
  const j = journal();
  const item = el('article', 'day-chat');
  const head = el('div', 'day-chat-head');
  const known = state.byId.has(chat.id);
  const title = el(known ? 'button' : 'span', 'day-chat-title', chat.title);
  if (known) {
    title.type = 'button';
    title.title = t('home.openChat');
    title.onclick = () => openSession(chat.id);
  } else {
    title.title = t('home.promptsOnlyHint');
  }
  head.append(title);
  if (chat.prompts.length) head.append(el('span', 'day-chat-time', `${clockOf(chat.prompts[0][0])}–${clockOf(chat.prompts[chat.prompts.length - 1][0])}`));
  item.append(head);

  const meta = el('div', 'day-chat-meta');
  if (chat.cwd_label) meta.append(el('span', 'day-chat-folder', chat.cwd_label));
  if (chat.cost) meta.append(el('span', '', `≈ ${money(chat.cost)}`));
  if (!known) meta.append(el('span', 'day-chat-flag', t('home.promptsOnly')));
  for (const [key, url] of chat.refs.tickets.slice(0, 4)) meta.append(refChip(key, url, { cls: 'is-ticket' }));
  for (const url of chat.refs.mrs.slice(0, 3)) meta.append(refChip(`!${mrIid(url)}`, url));
  item.append(meta);
  if (chat.note) item.append(el('p', 'day-chat-note', chat.note));

  if (chat.prompts.length) {
    const key = `${day} ${chat.id}`;
    const details = el('details', 'day-prompts');
    details.open = j.open.has(key);
    details.ontoggle = () => (details.open ? j.open.add(key) : j.open.delete(key));
    details.append(el('summary', '', t('home.showPrompts', { n: chat.prompts.length })));
    const list = el('ol');
    for (const [when, text] of chat.prompts) {
      const row = el('li');
      row.append(el('time', '', clockOf(when)), el('span', '', text));
      list.append(row);
    }
    details.append(list);
    item.append(details);
  } else {
    item.append(el('p', 'home-note', t('home.workedOn')));
  }
  return item;
}

// ---- keeping the chats: the CLI's cleanupPeriodDays --------------------------------------------

async function checkRetention() {
  if (!feature('keepChats')) return;  // CLIDA keeps no chats then: nothing to offer
  let data;
  try {
    data = await api('GET', '/api/retention');
  } catch {
    return;  // a server from before this
  }
  const box = $('#retention');
  box.hidden = !data.warn || store.get('retentionDismissed', false) || !feature('keepChats');  // off meanwhile
  if (box.hidden) return;
  const set = el('button', 'btn primary', t('retention.set'));
  set.onclick = async () => {
    try {
      await api('PUT', '/api/retention', { days: 3650 });
      box.hidden = true;
      toast(t('retention.done'));
    } catch (e) {
      toast(e.message);
    }
  };
  const later = el('button', 'btn', t('retention.dismiss'));
  later.onclick = () => {
    store.set('retentionDismissed', true);
    box.hidden = true;
  };
  box.replaceChildren(el('p', '', t('retention.text', { days: data.days || 30 })), set, later);
}

// ---- wiring -------------------------------------------------------------------------------

// The texts of the page itself (index.html), with the key names of this platform.
function translatePage() {
  for (const node of document.querySelectorAll('[data-i18n]')) node.textContent = t(node.dataset.i18n);
  for (const node of document.querySelectorAll('[data-i18n-placeholder]')) node.placeholder = t(node.dataset.i18nPlaceholder);
  for (const node of document.querySelectorAll('[data-i18n-title]')) node.title = t(node.dataset.i18nTitle);
  applySearchMode();
  for (const node of document.querySelectorAll('[data-i18n-label]')) {
    const label = t(node.dataset.i18nLabel);
    node.setAttribute('aria-label', label);
    node.title = node.dataset.keys ? `${label} (${appKey(node.dataset.keys)})` : label;
  }
  const keys = [
    [appKey('newChat'), t('chat.new')],
    [appKey('toggleSidebar'), t('keys.sidebar')],
    [`${appKey('prevTab')} / ${appKey('nextTab')}`, t('keys.tabs')],
    [appKey('terminalNewline'), t('keys.newline')],
  ];
  $('#keys').replaceChildren(...keys.flatMap(([combo, what]) => [el('dt', '', combo), el('dd', '', what)]));
}

function wire() {
  // First of all: a key for the shortcuts page goes there and nowhere else (no app shortcut, no
  // reload, no closing of the dialog on Esc).
  window.addEventListener('keydown', captureKey, true);
  window.addEventListener('keyup', captureKey, true);
  window.addEventListener('pagehide', () => navigator.sendBeacon(`/api/windows/${WINDOW_ID}/closed`));
  window.addEventListener('clida-theme', () => {  // also when "system" follows the OS
    for (const tab of state.tabs) if (tab.term) tab.term.options.theme = terminalTheme();
    // Light to dark or back: the running CLIs redraw to match (see push_theme in clida/app.py).
    const mode = colorMode();
    if (mode === state.colorMode) return;
    state.colorMode = mode;
    api('POST', '/api/terminals/theme', { mode }).catch(() => {});  // a server from before this: nothing to tell
  });
  state.colorMode = colorMode();  // what the running CLIs saw when they started
  for (const node of document.querySelectorAll('[data-icon]')) node.append(icon(node.dataset.icon));
  document.addEventListener('click', (ev) => {
    const action = ev.target.closest('[data-action]')?.dataset.action;
    if (action === 'toggle-sidebar') setCollapsed(!$('#app').classList.contains('collapsed'));
    else if (action === 'home') goHome();
    else if (action === 'new-chat') openNewDialog();
    else if (action === 'new-folder' && ev.detail < 2) newFolder();  // a double click makes one folder
    else if (action === 'sort-chats') sortChats();
    else if (action === 'settings') openSettings();
    else if (action === 'merge-requests') openMrPage();
    else if (action === 'worktrees') openWtPage();
    else if (action === 'close-dialog') ev.target.closest('dialog')?.close();
  });
  $('#new-form').addEventListener('submit', submitNewChat);
  listPicker($('#new-cwd'));
  $('#move-form').addEventListener('submit', submitMove);
  $('#new-worktree').addEventListener('change', loadNewBranches);
  $('#new-cwd').addEventListener('change', loadNewBranches);
  for (const prefix of ['new', 'move']) {
    const choice = branchChoice(prefix);
    listPicker(choice.base, { none: 'branches.none' });
    listPicker(choice.branch, { none: 'branches.none' });
    // The new chat's folder is the one in its field; the moved chat's, the one its branches came from.
    const fetchRemote = () => fetchBranches(choice, prefix === 'new' ? $('#new-cwd').value.trim() : choice.box.dataset.cwd,
      $(`#${prefix}-error`));
    choice.fetch.onclick = fetchRemote;
    for (const input of [choice.base, choice.branch]) {
      input.pickAction = { run: fetchRemote, running: () => Boolean(choice.fetching),
        label: 'branches.fetch', runningLabel: 'branches.fetching' };
    }
    for (const radio of [choice.fresh, choice.existing]) {
      radio.addEventListener('change', () => {
        showWorktreeMode(choice);
        (choice.existing.checked ? choice.branch : choice.base).focus();
      });
    }
  }
  $('#ask-cancel').onclick = () => answer(false);
  $('#ask-yes').onclick = () => answer(true);
  $('#ask-dialog').addEventListener('cancel', (ev) => {  // Esc
    ev.preventDefault();
    answer(false);
  });
  $('#settings-done').onclick = closeSettings;
  $('#settings-close').onclick = closeSettings;
  $('#settings-dialog').addEventListener('cancel', (ev) => {  // Esc: as the close button
    ev.preventDefault();
    closeSettings();
  });
  for (const button of document.querySelectorAll('[data-settings-tab]')) {
    button.onclick = () => showSettingsTab(button.dataset.settingsTab);
  }
  const search = $('#settings-search');
  search.oninput = () => {
    $('#settings-pages').scrollTop = 0;
    layoutSettings();
  };
  search.onkeydown = (ev) => {
    ev.stopPropagation();  // text, not shortcuts
    if (ev.key === 'Escape' && search.value) {  // Esc empties the search first, then closes
      ev.preventDefault();
      search.value = '';
      layoutSettings();
    }
  };
  $('#settings-fold-all').onclick = foldAll;
  let marking = false;
  $('#settings-pages').addEventListener('scroll', () => {
    if (marking) return;
    marking = true;
    requestAnimationFrame(() => {
      marking = false;
      markSettingsNav();
    });
  });
  $('#keys-save').onclick = saveKeys;
  $('#keys-discard').onclick = discardKeys;
  $('#keys-reset-all').onclick = resetAllKeys;
  dropZone($('#session-list'), null);
  // A file dropped anywhere must not make the window open it and leave CLIDA; onto a running
  // terminal it becomes an attachment.
  window.addEventListener('dragover', (ev) => {
    if (!hasFiles(ev)) return;
    ev.preventDefault();
    ev.dataTransfer.dropEffect = ev.target.closest?.('#views') && liveTerminalTab() ? 'copy' : 'none';
  });
  window.addEventListener('drop', (ev) => {
    if (hasFiles(ev)) ev.preventDefault();
    showDropHint(false);
  });
  $('#views').addEventListener('dragenter', (ev) => { if (hasFiles(ev)) showDropHint(true); });
  $('#views').addEventListener('dragleave', (ev) => {
    if (!$('#views').contains(ev.relatedTarget)) showDropHint(false);
  });
  $('#views').addEventListener('drop', (ev) => {
    if (!hasFiles(ev)) return;
    ev.preventDefault();
    ev.stopPropagation();
    showDropHint(false);
    const { files, folders } = droppedFiles(ev);
    attachFiles(liveTerminalTab(), files, folders);
  });
  $('#attach-input').addEventListener('change', (ev) => {
    attachFiles(state.attachTarget, ev.target.files);
    ev.target.value = '';
  });
  // Links in rendered messages and notes (DOMPurify gives them target=_blank as a fallback).
  const externalLink = (ev) => {
    const link = ev.target.closest?.('a[href]');
    if (!link || !/^(https?|mailto):/i.test(link.href) || (ev.type === 'auxclick' && ev.button !== 1)) return;
    if (new URL(link.href).origin === location.origin) return;  // a relative link or #anchor: not a web page
    ev.preventDefault();
    openExternal(link.href);
  };
  document.addEventListener('click', externalLink);
  document.addEventListener('auxclick', externalLink);  // middle click
  window.addEventListener('pointermove', tabPointerMove);
  window.addEventListener('pointerup', tabPointerUp);
  window.addEventListener('pointercancel', tabPointerUp);

  // Only chats and folders have a menu. Text fields keep the browser's own (paste, spelling).
  document.addEventListener('contextmenu', (ev) => {
    if (ev.target.closest('input, textarea')) return;
    ev.preventDefault();
    const item = ev.target.closest('#session-list .item');
    const folder = ev.target.closest('#session-list .folder-head');
    if (item) chatMenu(item.dataset.id, ev, item);
    else if (folder) folderMenu(folder.dataset.folder, ev, folder);
    else closeMenu();
  });
  document.addEventListener('mousedown', (ev) => {
    if (state.menu && !state.menu.menu.contains(ev.target)) closeMenu();
  }, true);
  window.addEventListener('blur', closeMenu);
  window.addEventListener('resize', closeMenu);
  $('#session-list').addEventListener('scroll', closeMenu);
  $('#search').addEventListener('input', () => {
    renderSidebar();
    paintSidebar();
    searchMessages();
  });
  $('#search-advanced').addEventListener('change', (ev) => setSearchAdvanced(ev.target.checked));
  document.addEventListener('keydown', changesKey);

  // No developer tools from the keyboard: F12, Ctrl+Shift+I/J/C and Ctrl+U (view source); on a Mac
  // Cmd+Option+I/J/C/U. The browser checks with the page before it acts on these. Its own menu in
  // the window's title bar still offers them; no page can reach that.
  window.addEventListener('keydown', (ev) => {
    const letter = /^Key([A-Z])$/.exec(ev.code)?.[1].toLowerCase() || ev.key.toLowerCase();
    const devtools = ev.key === 'F12' || (MAC
      ? ev.metaKey && ev.altKey && 'ijcu'.includes(letter) && letter.length === 1
      : ev.ctrlKey && ((ev.shiftKey && 'ijc'.includes(letter) && letter.length === 1) || (!ev.shiftKey && !ev.altKey && letter === 'u')));
    if (!devtools) return;
    ev.preventDefault();
    // The terminal still gets these two: Ctrl+Shift+C copies there, Ctrl+U clears the input line.
    const terminalToo = !MAC && ev.ctrlKey && (letter === 'u' || (ev.shiftKey && letter === 'c'));
    if (!terminalToo) ev.stopPropagation();
  }, true);

  // F5 reloads, but saves open notes first, as after a server restart; the browser's own reload
  // would drop what is being written.
  window.addEventListener('keydown', (ev) => {
    if (!['F5', 'BrowserRefresh'].includes(ev.key) || ev.ctrlKey || ev.altKey || ev.metaKey || ev.shiftKey) return;
    ev.preventDefault();
    ev.stopPropagation();
    reloadSafely();
  }, true);

  // Nor the browser's own shortcuts that make no sense in an app: print, save or open a page,
  // bookmarks, history, downloads, Ctrl+R reload, caret browsing, Edge's reader and read aloud, back and
  // forward. Only preventDefault: the terminal still gets these keys (Ctrl+R searches the CLI's
  // history, Ctrl+O shows its transcript, Ctrl+G opens the editor). Find (Ctrl+F) and zoom stay.
  // Ctrl+W, Ctrl+N and Ctrl+T cannot be taken from the browser by any page.
  window.addEventListener('keydown', (ev) => {
    // By the key's label, as the browser matches its own shortcuts: by position (ev.code), the Z of
    // a German keyboard is a Y, and Ctrl+Shift+Z (redo) would be taken for Edge's Ctrl+Shift+Y.
    const letter = /^[a-z]$/i.test(ev.key) ? ev.key.toLowerCase() : '';
    const mod = MAC ? ev.metaKey && !ev.ctrlKey : ev.ctrlKey && !ev.metaKey;
    const browserKey = ['F1', 'F5', 'F6', 'F7', 'F9', 'BrowserBack', 'BrowserForward', 'BrowserRefresh', 'BrowserHome'].includes(ev.key)  // F5 with a modifier: hard reload
      || (mod && !ev.altKey && !ev.shiftKey && 'psodhjr'.includes(letter) && letter)
      || (mod && !ev.altKey && ev.shiftKey && 'drsuy'.includes(letter) && letter)  // bookmark all, hard reload, web capture, read aloud, collections
      || (!MAC && ev.ctrlKey && ev.shiftKey && ev.key === 'Delete')  // clear browsing data
      || (!MAC && ev.altKey && !ev.ctrlKey && ['ArrowLeft', 'ArrowRight', 'Home'].includes(ev.key))
      || (MAC && ev.metaKey && !ev.altKey && ['[', ']'].includes(ev.key));  // not Cmd+Left/Right: line start/end in text
    if (browserKey) ev.preventDefault();
  }, true);
  // The mouse's back and forward buttons. Capture phase: the terminal stops mouse events itself
  // while the CLI tracks the mouse, and they would never get here.
  for (const type of ['mouseup', 'auxclick']) {
    window.addEventListener(type, (ev) => { if (ev.button === 3 || ev.button === 4) ev.preventDefault(); }, true);
  }

  // Capture phase, so the terminal never sees the app's own shortcuts.
  window.addEventListener('keydown', (ev) => {
    // As set on the shortcuts page; by default Ctrl+Shift+B/O/F and Ctrl+PgUp/PgDn, on a Mac
    // Cmd+Shift+B/O/F and Cmd+Option+Left/Right (no PgUp key there).
    if (keyMatches(ev, appKeys.toggleSidebar)) setCollapsed(!$('#app').classList.contains('collapsed'));
    else if (keyMatches(ev, appKeys.newChat)) openNewDialog();
    else if (keyMatches(ev, appKeys.prevTab)) cycleTab(-1);
    else if (keyMatches(ev, appKeys.nextTab)) cycleTab(1);
    else if (keyMatches(ev, appKeys.searchChats)) { setCollapsed(false); $('#search').focus(); }
    else return;
    ev.preventDefault();
    ev.stopPropagation();
  }, true);

  // The working state opened over the terminal goes away with a click anywhere else, into the
  // terminal as well (the click still reaches it); in the history it stays open until closed.
  document.addEventListener('pointerdown', (ev) => {
    const tab = activeTab();
    if (!tab?.root.classList.contains('term-shown') || !tab.memoryBar.classList.contains('open')) return;
    if (tab.memoryBar.contains(ev.target)) return;
    store.set('memoryOpen', false);
    for (const other of state.tabs) renderMemory(other);
  }, true);

  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    if (state.active) state.attention.delete(state.active);
    if (state.active) closeNotice(state.active);  // seen now
    refreshSessions();
  });
  window.addEventListener('focus', () => {
    if (state.active) state.attention.delete(state.active);
    if (state.active) closeNotice(state.active);
    paint();
  });
}

async function start() {
  setLanguage(store.get('language', 'de'));
  translatePage();
  if (!(await claimWindow())) {
    stepAside();
    return;
  }
  state.claimed = true;
  wire();
  initVoice({ api, toast, el, icon, activeTab, sendToChat, feature, keyLabel,
    tabOpen: (tab) => state.tabs.includes(tab), setting: (key) => state.serverSettings?.[key] });
  if (store.get('collapsed', false)) {
    $('#app').classList.add('collapsed');
    $('.sidebar').inert = true;
  }
  setHistoryWidth(store.get('historyWidth', HISTORY_WIDTH.start));
  await reloadSettings();
  await loadKeys();
  checkRetention();
  translatePage();  // with the user's shortcuts in titles and on the start page
  await refreshSessions();
  const wanted = store.get('active', null);  // read first: addTab saves the tabs, and the active one with them
  const savedTabs = store.get('tabs', []);
  for (const saved of savedTabs) {
    if (!saved || findTab(saved.id)) continue;
    const sid = saved.sid || saved.id;
    const view = ['terminal', 'changes'].includes(saved.view) ? saved.view : 'history';
    if (state.terminals.has(saved.id)) addTab(saved.id, view, sid);
    else if (state.byId.has(sid) && !state.tabs.some((tab) => tabSession(tab) === sid)) addTab(sid, view === 'terminal' ? 'history' : view, sid);
  }
  const linked = location.hash.slice(1);
  // A terminal gone with a restart: its chat now sits in a history tab of its own id.
  const wantedSid = savedTabs.find((saved) => saved?.id === wanted)?.sid;
  if (state.byId.has(linked) || state.bySession.has(linked)) {
    history.replaceState(null, '', location.pathname);
    openSession(linked);
  } else if (findTab(wanted)) activate(wanted);
  else if (wantedSid && findTab(wantedSid)) activate(wantedSid);
  else if (state.tabs.length && wanted !== null) activate(state.tabs[0].id);  // null: the start page was shown
  paint();
  askNotifyPermission();
  everyTwoSeconds(() => {
    if (state.ticking) return;  // an answer is slow (WSL's relay can hang): no pile of requests behind it
    state.ticking = true;
    refreshStatus().finally(() => { state.ticking = false; });
  });
  setInterval(refreshSessions, 20000);
}

start();

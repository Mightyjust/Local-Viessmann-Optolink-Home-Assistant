'use strict';
/* Heizung dashboard. Plain JS, no external requests: works on a LAN without internet. */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const TOKEN_KEY = 'vlh.token';

const S = {
  values: {}, burner: null, faults: null, status: null, caps: null, circuits: null, hot: null,
  usage: null, catalog: null, diag: null, hist: null, sched: null, holiday: null,
  conn: { connected: true }, phase: 'starting',
  ws: null, wsOpen: false, apiDown: false, lastOk: 0,
  view: 'plant', range: 6, pending: {},
  series: new Set(['boiler_temp', 'flow_temp_m2', 'dhw_temp', 'outside_temp']),
};

const SERIES = [
  ['boiler_temp', 'Kessel', '#e8672a'],
  ['flow_temp_m2', 'Vorlauf M2', '#8e5bd0'],
  ['dhw_temp', 'Warmwasser', '#2e86ab'],
  ['outside_temp', 'Außen', '#3c9d6b'],
  ['flue_gas_temp', 'Abgas', '#7a8b94'],
];

/* ------------------------------------------------------------------ helpers */
const nf = (d) => new Intl.NumberFormat('de-DE', { minimumFractionDigits: d, maximumFractionDigits: d });
const NF = [nf(0), nf(1), nf(2)];
const fmt = (v, d = 1) => (v == null || Number.isNaN(v) ? '–' : NF[d].format(v));
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const V = (n) => S.values[n];
const num = (v) => (v && v.available && typeof v.value === 'number' ? v.value : null);
const isStale = (v) => !!(v && v.available && (v.stale || !v.valid));
const dur = (s) => {
  if (s == null) return '';
  if (s < 90) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  return `${h} h ${m} min`;
};

const STOPS = [[0, [62, 124, 177]], [25, [79, 163, 165]], [45, [224, 177, 58]], [65, [232, 116, 42]], [90, [201, 58, 43]]];
function tcolor(t) {
  if (t == null) return null;
  if (t <= STOPS[0][0]) return `rgb(${STOPS[0][1]})`;
  for (let i = 1; i < STOPS.length; i++) {
    if (t <= STOPS[i][0]) {
      const [t0, c0] = STOPS[i - 1], [t1, c1] = STOPS[i];
      const f = (t - t0) / (t1 - t0);
      return `rgb(${c0.map((c, k) => Math.round(c + (c1[k] - c) * f))})`;
    }
  }
  return `rgb(${STOPS[STOPS.length - 1][1]})`;
}

function toast(msg, bad = false) {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast' + (bad ? ' bad' : '');
  el.hidden = false;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { el.hidden = true; }, bad ? 6000 : 3500);
}

/* ---------------------------------------------------------------------- API */
const token = () => localStorage.getItem(TOKEN_KEY) || '';

async function api(path, opt = {}) {
  const headers = { Authorization: `Bearer ${token()}`, ...(opt.headers || {}) };
  if (opt.body) headers['Content-Type'] = 'application/json';
  const res = await fetch(`/api/v1${path}`, { ...opt, headers });
  if (res.status === 401) { showLogin(); throw Object.assign(new Error('auth'), { status: 401 }); }
  if (!res.ok) {
    let detail = null;
    try { detail = (await res.json()).detail; } catch { /* ignore */ }
    const msg = typeof detail === 'string' ? detail : detail?.message || `Fehler ${res.status}`;
    throw Object.assign(new Error(msg), { status: res.status, detail });
  }
  return res.json();
}

function showLogin(msg) {
  const dlg = $('#login');
  if (!dlg.open) dlg.showModal();
  const err = $('#login-err');
  err.hidden = !msg;
  err.textContent = msg || '';
  setTimeout(() => $('#token-in').focus(), 50);
}

$('#login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const t = $('#token-in').value.trim();
  const res = await fetch('/api/v1/status', { headers: { Authorization: `Bearer ${t}` } }).catch(() => null);
  if (res && res.ok) {
    localStorage.setItem(TOKEN_KEY, t);
    $('#token-in').value = '';
    $('#login').close();
    boot();
  } else {
    showLogin(res ? 'Token ungültig.' : 'Gateway nicht erreichbar.');
  }
});

/* ------------------------------------------------------------ data refresh */
async function refreshCore() {
  try {
    const [values, burner, faults, status, sched, hol] = await Promise.all([
      api('/values'), api('/burner'), api('/faults'), api('/status'), api('/schedules').catch(() => null), api('/holiday').catch(() => null),
    ]);
    if (sched) {
      S.sched = sched;
      const key = JSON.stringify(sched);
      if (key !== S.schedKey) {
        S.schedKey = key;
        if (S.view === 'times' && !S.zt.dirty) { S.zt.draft = null; renderTimes(); }
      }
    }
    if (hol) S.holiday = hol;
    S.values = values; S.burner = burner; S.faults = faults; S.status = status;
    S.conn = status.connection; S.phase = status.phase;
    S.apiDown = false; S.lastOk = Date.now();
  } catch (e) {
    if (e.status === 401) return;
    if (e.status === 503) {                         // gateway up, device not ready yet
      S.apiDown = false;
      try { S.status = await api('/status'); S.phase = S.status.phase; S.conn = S.status.connection; } catch { /* ignore */ }
    } else {
      S.apiDown = true;
    }
  }
  scheduleRender();
}

async function loadStatic() {
  try {
    const [caps, circuits, hot] = await Promise.all([api('/capabilities'), api('/heating-circuits'), api('/hot-water')]);
    S.caps = caps; S.circuits = circuits; S.hot = hot;
  } catch { /* retried on next boot/refresh */ }
}

/* ----------------------------------------------------------------- WebSocket */
function connectWS() {
  if (S.ws) return;
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/api/v1/ws`);
  const used = token();
  S.ws = ws;
  ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: used }));
  ws.onmessage = (ev) => onEvent(JSON.parse(ev.data));
  ws.onclose = (ev) => {
    S.ws = null; S.wsOpen = false; scheduleRender();
    if (ev.code === 4401) {
      if (token() !== used) { setTimeout(connectWS, 300); return; }          // this device just changed the token
      if (S.tokenChanging) { setTimeout(connectWS, 800); return; }
      showLogin('Token ungültig oder geändert. Bitte neu anmelden.');
      return;
    }
    setTimeout(connectWS, 3000 + Math.random() * 2000);
  };
  ws.onerror = () => ws.close();
}

function onEvent(m) {
  S.lastOk = Date.now();
  switch (m.type) {
    case 'snapshot':
      S.wsOpen = true;
      if (m.values) S.values = m.values;
      if (m.burner) S.burner = m.burner;
      if (m.connection) S.conn = m.connection;
      if (m.phase) S.phase = m.phase;
      break;
    case 'value_changed': {
      const v = S.values[m.name];
      if (v) Object.assign(v, { value: m.value, available: true, valid: true, stale: false, age_s: 0, timestamp: new Date().toISOString() });
      break;
    }
    case 'burner_started': case 'burner_stopped':
      api('/burner').then((b) => { S.burner = b; scheduleRender(); }).catch(() => {});
      return;
    case 'fault_detected': case 'fault_cleared':
      api('/faults').then((f) => { S.faults = f; scheduleRender(); }).catch(() => {});
      return;
    case 'connection_lost': S.conn = { ...S.conn, connected: false }; break;
    case 'connection_restored': S.conn = { ...S.conn, connected: true }; refreshCore(); break;
    case 'resync': refreshCore(); return;
    default: return;
  }
  scheduleRender();
}

/* --------------------------------------------------------------- rendering */
let raf = 0;
function scheduleRender() {
  if (raf) return;
  raf = requestAnimationFrame(() => { raf = 0; render(); });
}

function render() {
  renderHeader();
  renderPlant();
  if (S.view === 'control') updateControlNow();
}

function renderHeader() {
  const el = $('#conn');
  let state = 'ok', text = S.wsOpen ? 'Live' : 'Alle 15 s';
  if (S.apiDown) { state = 'bad'; text = 'Gateway nicht erreichbar'; }
  else if (S.phase === 'unsupported_device') { state = 'bad'; text = 'Gerät nicht unterstützt'; }
  else if (S.phase !== 'running') { state = 'warn'; text = 'Startet …'; }
  else if (S.conn && S.conn.connected === false) { state = 'bad'; text = 'Keine Verbindung zur Heizung'; }
  else if (Date.now() - S.lastOk > 60000) { state = 'warn'; text = 'Verzögert'; }
  el.dataset.state = state;
  $('span', el).textContent = text;
  el.title = S.lastOk ? `Letzte Aktualisierung vor ${dur((Date.now() - S.lastOk) / 1000)}` : '';

  const d = S.status?.device;
  $('#devname').textContent = d?.model ? `${d.model}, Gerät ${d.device_id}` : (d?.device_id ? `Gerät ${d.device_id}` : 'Verbinde …');

  const banner = $('#banner');
  let msg = null, info = false;
  if (S.faults?.active) msg = 'Störung gemeldet. Die Regelung meldet eine Sammelstörung. Die Ursache steht am Regler.';
  else if (S.apiDown) msg = 'Das Gateway antwortet nicht. Angezeigte Werte sind nicht aktuell.';
  else if (S.conn && S.conn.connected === false && S.phase === 'running') msg = 'Keine Verbindung zur Heizung. Angezeigte Werte sind nicht aktuell.';
  else if (S.phase === 'unsupported_device') msg = S.status?.detail || 'Für dieses Gerät gibt es kein Profil.';
  else if (S.phase === 'connecting') { msg = S.status?.detail ? `Warte auf die Heizung: ${S.status.detail}` : 'Warte auf die Heizung …'; info = true; }
  banner.hidden = !msg;
  banner.textContent = msg || '';
  banner.className = 'banner' + (info ? ' info' : '');
}

function setText(id, text, v) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.classList.toggle('stale', isStale(v));
}

function renderPlant() {
  const t = (n) => num(V(n));
  const bt = t('boiler_temp'), dhw = t('dhw_temp'), flow = t('flow_temp_m2');
  setText('t-boiler', fmt(bt), V('boiler_temp'));
  setText('t-out', bt == null && t('outside_temp') == null ? '–' : `${fmt(t('outside_temp'))} °C`, V('outside_temp'));
  setText('t-flue', t('flue_gas_temp') == null ? '–' : `${fmt(t('flue_gas_temp'), 0)} °C`, V('flue_gas_temp'));
  setText('t-boiler-set', t('boiler_setpoint') == null ? '' : `Soll ${fmt(t('boiler_setpoint'))} °C`, V('boiler_setpoint'));
  setText('t-dhw', fmt(dhw), V('dhw_temp'));
  setText('t-dhw-set', t('dhw_setpoint') == null ? '' : `Soll ${fmt(t('dhw_setpoint'), 0)} °C`, V('dhw_setpoint'));
  setText('t-flow', fmt(flow), V('flow_temp_m2'));
  setText('t-room', t('room_setpoint_normal_m2') == null ? '' : `Raum-Soll ${fmt(t('room_setpoint_normal_m2'), 0)} °C`, V('room_setpoint_normal_m2'));
  const circ = V('circulation_pump');
  setText('t-circ', circ?.available ? `Zirkulation ${circ.value ? 'an' : 'aus'}` : '', circ);

  const therm = $('#therm');
  if (bt != null) {
    const h = Math.max(0, Math.min(1, (bt - 10) / 80)) * 112;
    therm.setAttribute('y', 196 - h); therm.setAttribute('height', h); therm.style.fill = tcolor(bt);
  }
  const fill = $('#tank-fill');
  if (dhw != null) {
    const h = Math.max(0, Math.min(1, (dhw - 10) / 60)) * 140;
    fill.setAttribute('y', 436 - h); fill.setAttribute('height', h); fill.style.fill = tcolor(dhw);
  }

  const pumpL = V('dhw_charge_pump')?.value === true && !isStale(V('dhw_charge_pump'));
  const pumpR = V('heating_pump_m2')?.value === true && !isStale(V('heating_pump_m2'));
  $('#pump-l').classList.toggle('on', pumpL);
  $('#pump-r').classList.toggle('on', pumpR);
  $('#flow-l').classList.toggle('on', pumpL);
  $('#flow-r').classList.toggle('on', pumpR);
  $('#pipe-l').style.stroke = pumpL && bt != null ? tcolor(bt) : '';
  $('#pipe-r').style.stroke = pumpR && flow != null ? tcolor(flow) : '';
  $('#schema .rad').classList.toggle('on', pumpR);

  const b = S.burner?.active;
  const on = b && b.available && !isStale(b) ? b.value : null;
  $('#flame').classList.toggle('on', on === true);
  const line = $('#burner-line');
  line.dataset.on = String(on);
  let main = 'Brennerstatus wird ermittelt', sub = 'Dafür sind zwei Messungen nötig.';
  if (b && b.available && isStale(b)) { main = 'Brennerstatus veraltet'; sub = 'Keine aktuelle Messung.'; }
  else if (on === true) { main = 'Brenner läuft'; sub = S.burner.active_for_s != null ? `seit ${dur(S.burner.active_for_s)}` : ''; }
  else if (on === false) { main = 'Brenner aus'; sub = S.burner.last_cycle_s ? `Letzter Lauf etwa ${dur(S.burner.last_cycle_s)}` : ''; }
  $('#burner-main').textContent = main;
  $('#burner-sub').textContent = sub;
  line.title = b?.basis || '';

  $('#facts').innerHTML = factsHtml();
}

const QDOUBT = 'Dieser Wert ist noch nicht am Regler-Display gegengeprüft.';
const QENUM = 'Die Bedeutung dieser Codes ist noch nicht am Regler bestätigt.';
function row(label, v, text, sub) {
  const flagged = v && (v.status === 'tested_doubtful' || v.label_verified === false);
  const q = flagged ? `<span class="q" title="${v.label_verified === false ? QENUM : QDOUBT}">?</span>` : '';
  const stale = isStale(v) ? ' class="stale"' : '';
  return `<li${stale}><span class="k">${esc(label)}${q}${sub ? `<small>${esc(sub)}</small>` : ''}</span><span class="v">${text}</span></li>`;
}
const val = (n, d = 1, unit = '°C') => { const x = num(V(n)); return x == null ? '–' : `${fmt(x, d)} <small>${unit}</small>`; };
const onoff = (n) => { const v = V(n); return v?.available ? (v.value ? 'an' : 'aus') : '–'; };

const DAYS = [['mo', 'Mo'], ['di', 'Di'], ['mi', 'Mi'], ['do', 'Do'], ['fr', 'Fr'], ['sa', 'Sa'], ['so', 'So']];
function slotsText(slots) {
  if (slots == null) return '–';
  return slots.length ? slots.map((x) => `${x.on}–${x.off}`).join(', ') : 'aus';
}
function schedRow(sc) {
  const first = sc.days.mo;
  const stale = Object.values(sc.days).some((d) => d.stale || !d.valid);
  const flagged = sc.status === 'tested_doubtful';
  const q = flagged ? `<span class="q" title="${QDOUBT}">?</span>` : '';
  let text;
  let sub = '';
  if (sc.uniform) {
    text = `täglich ${slotsText(first.slots)}`;
  } else {
    // group consecutive days with identical slots, e.g. "Mo–Fr 06:00–22:00"
    const groups = [];
    for (const [k, label] of DAYS) {
      const t = slotsText(sc.days[k].slots);
      const last = groups[groups.length - 1];
      if (last && last.t === t) last.to = label; else groups.push({ from: label, to: label, t });
    }
    text = groups.map((g) => `${g.from === g.to ? g.from : `${g.from}–${g.to}`} ${g.t}`).join('<br>');
  }
  return `<li${stale ? ' class="stale"' : ''}><span class="k">${esc(sc.label)}${q}${sub}</span><span class="v" style="white-space:normal">${text}</span></li>`;
}

const dateDe = (iso) => (iso ? iso.split('-').reverse().join('.') : '–');
function holidayRows() {
  return Object.values(S.holiday || {}).map((h) => {
    const text = !h.known ? '–' : h.set ? `${dateDe(h.start)} bis ${dateDe(h.end)}` : 'nicht gesetzt';
    return `<li${h.stale || !h.valid ? ' class="stale"' : ''}><span class="k">Ferienprogramm ${esc(h.label)}</span><span class="v">${text}</span></li>`;
  }).join('');
}

function factsHtml() {
  if (!Object.keys(S.values).length) return '<p class="note">Noch keine Messwerte.</p>';
  const rt = V('burner_runtime_s');
  const hours = num(rt) == null ? '–' : `${fmt(num(rt) / 3600, 0)} <small>h</small>`;
  const mode = V('operating_mode_m2');
  const modeTxt = mode?.available ? esc(mode.value_label || `Code ${mode.value}`) : '–';
  const clock = V('controller_clock');
  const clockTxt = clock?.available ? new Date(clock.value).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' }) : '–';
  const sect = (h, rows) => `<h2>${h}</h2><ul class="rows">${rows.join('')}</ul>`;
  return [
    sect('Temperaturen', [
      row('Außentemperatur', V('outside_temp'), val('outside_temp')),
      row('Kessel', V('boiler_temp'), val('boiler_temp'), num(V('boiler_setpoint')) != null ? `Soll ${fmt(num(V('boiler_setpoint')))} °C` : ''),
      row('Vorlauf Heizkreis M2', V('flow_temp_m2'), val('flow_temp_m2')),
      row('Warmwasser', V('dhw_temp'), val('dhw_temp'), num(V('dhw_setpoint')) != null ? `Soll ${fmt(num(V('dhw_setpoint')), 0)} °C` : ''),
      row('Abgas', V('flue_gas_temp'), val('flue_gas_temp')),
    ]),
    sect('Pumpen', [
      row('Heizkreispumpe M2', V('heating_pump_m2'), onoff('heating_pump_m2')),
      row('Speicherladepumpe', V('dhw_charge_pump'), onoff('dhw_charge_pump')),
      row('Zirkulationspumpe', V('circulation_pump'), onoff('circulation_pump')),
      row('Interne Pumpe', V('internal_pump'), onoff('internal_pump')),
    ]),
    sect('Brenner', [
      row('Laufzeit gesamt', rt, hours),
      row('Brennerstarts gesamt', V('burner_starts'), num(V('burner_starts')) == null ? '–' : fmt(num(V('burner_starts')), 0)),
    ]),
    sect('Einstellungen am Regler', [
      row('Betriebsart M2', mode, modeTxt),
      row('Raum-Soll normal', V('room_setpoint_normal_m2'), val('room_setpoint_normal_m2', 0)),
      row('Raum-Soll reduziert', V('room_setpoint_reduced_m2'), val('room_setpoint_reduced_m2', 0)),
      row('Heizkurve Neigung', V('heating_curve_slope_m2'), val('heating_curve_slope_m2', 1, '')),
      row('Heizkurve Niveau', V('heating_curve_level_m2'), val('heating_curve_level_m2', 0, 'K')),
      row('Reglerzeit', clock, clockTxt),
    ]),
    S.sched ? `<h2>Zeitprogramme <span class="tag">nur lesen</span></h2><ul class="rows">${Object.values(S.sched).map(schedRow).join('')}${holidayRows()}</ul>` : '',
  ].join('');
}

/* -------------------------------------------------------------------- trend */
const chartEl = $('#chart');
let chartData = null;

async function loadTrend() {
  const names = [...S.series, 'burner_active'].join(',');
  try {
    S.hist = await api(`/history?names=${names}&hours=${S.range}`);
    drawChart();
  } catch (e) {
    $('#trend-note').textContent = e.status === 404 ? 'Der Verlauf ist abgeschaltet.' : 'Verlauf konnte nicht geladen werden.';
  }
}

function renderChips() {
  $('#series-chips').innerHTML = SERIES.map(([n, label, c]) =>
    `<button class="chip-btn" style="--c:${c}" data-s="${n}" aria-pressed="${S.series.has(n)}"><i></i>${label}</button>`).join('');
}

function drawChart() {
  const W = Math.max(280, chartEl.clientWidth || 340), H = 270;
  chartEl.setAttribute('viewBox', `0 0 ${W} ${H}`);
  const pad = { l: 34, r: 10, t: 10, b: 44 };
  const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
  const now = Date.now() / 1000, t0 = now - S.range * 3600;
  const active = SERIES.filter(([n]) => S.series.has(n));
  const data = {};
  let lo = Infinity, hi = -Infinity;
  for (const [n] of active) {
    const pts = (S.hist?.series?.[n] || []).filter((p) => p[0] >= t0);
    data[n] = pts;
    for (const p of pts) { lo = Math.min(lo, p[1]); hi = Math.max(hi, p[1]); }
  }
  const any = Object.values(data).some((d) => d.length > 1);
  $('#trend-note').textContent = any
    ? 'Der Verlauf liegt im Arbeitsspeicher des Raspberry Pi (24 h) und beginnt nach einem Neustart neu. Die Langzeithistorie übernimmt Home Assistant.'
    : 'Es gibt noch nicht genug Messpunkte. Der Verlauf füllt sich minütlich.';
  if (!isFinite(lo)) { lo = 0; hi = 100; }
  lo -= 1; hi += 1;
  const raw = Math.max(hi - lo, 4) / 4, mag = 10 ** Math.floor(Math.log10(raw)), f = raw / mag;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * mag;
  lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
  const X = (t) => pad.l + ((t - t0) / (now - t0)) * pw;
  const Y = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * ph;
  let g = '';
  for (let v = lo; v <= hi + 1e-9; v += step) {
    const y = Y(v);
    g += `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y}" y2="${y}"/><text x="${pad.l - 5}" y="${y + 3}" text-anchor="end">${fmt(v, 0)}</text>`;
  }
  for (let i = 0; i <= 3; i++) {
    const t = t0 + ((now - t0) * i) / 3, x = X(t);
    const d = new Date(t * 1000);
    g += `<text x="${Math.min(x, W - 16)}" y="${H - 22}" text-anchor="${i === 0 ? 'start' : i === 3 ? 'end' : 'middle'}">${d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}</text>`;
  }
  for (const [n, , c] of active) {
    const pts = data[n];
    let d = '', prev = null;
    for (const p of pts) {
      d += `${prev == null || p[0] - prev > 300 ? 'M' : 'L'}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`;
      prev = p[0];
    }
    if (d) g += `<path class="ln" d="${d}" stroke="${c}"/>`;
  }
  const burner = (S.hist?.series?.burner_active || []).filter((p) => p[0] >= t0 - 86400);
  for (let i = 0; i < burner.length; i++) {
    if (burner[i][1] !== 1) continue;
    const a = Math.max(burner[i][0], t0), b = Math.min(burner[i + 1] ? burner[i + 1][0] : now, now);
    if (b > a) g += `<rect class="band" x="${X(a).toFixed(1)}" y="${H - 16}" width="${Math.max(1.5, X(b) - X(a)).toFixed(1)}" height="8" rx="2"/>`;
  }
  g += `<text x="${pad.l}" y="${H - 3}">Brenner an</text>`;
  g += '<line class="cross" id="cross" y1="10" y2="' + (H - 34) + '" style="display:none"/>';
  chartEl.innerHTML = g;
  chartData = { data, pad, pw, t0, now, X, W, active };
}

function chartPointer(ev) {
  if (!chartData) return;
  const r = chartEl.getBoundingClientRect();
  const x = ((ev.clientX - r.left) / r.width) * chartData.W;
  const { pad, pw, t0, now, data, active } = chartData;
  if (x < pad.l || x > pad.l + pw) return hideTip();
  const t = t0 + ((x - pad.l) / pw) * (now - t0);
  const cross = $('#cross');
  cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.style.display = '';
  const lines = active.map(([n, label, c]) => {
    const pts = data[n];
    if (!pts.length) return '';
    let best = pts[0];
    for (const p of pts) if (Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
    return `<span style="color:${c}">■</span> ${label} <b>${fmt(best[1])} °C</b>`;
  }).filter(Boolean);
  const tip = $('#tip');
  tip.innerHTML = `${new Date(t * 1000).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}<br>${lines.join('<br>')}`;
  tip.hidden = false;
  tip.style.left = x > chartData.W / 2 ? '8px' : 'auto';
  tip.style.right = x > chartData.W / 2 ? 'auto' : '8px';
}
function hideTip() { $('#tip').hidden = true; const c = $('#cross'); if (c) c.style.display = 'none'; }
chartEl.addEventListener('pointermove', chartPointer);
chartEl.addEventListener('pointerdown', chartPointer);
chartEl.addEventListener('pointerleave', hideTip);
window.addEventListener('resize', () => { if (S.view === 'trend') drawChart(); });

$('#series-chips').addEventListener('click', (e) => {
  const b = e.target.closest('[data-s]');
  if (!b) return;
  const n = b.dataset.s;
  S.series.has(n) ? S.series.delete(n) : S.series.add(n);
  renderChips(); loadTrend();
});
$('#range').addEventListener('click', (e) => {
  const b = e.target.closest('[data-h]');
  if (!b) return;
  S.range = Number(b.dataset.h);
  $$('#range button').forEach((x) => x.classList.toggle('on', x === b));
  loadTrend();
});

/* -------------------------------------------------------------------- usage */
async function loadUsage() {
  try { S.usage = await api('/consumption'); } catch (e) { $('#usage').innerHTML = `<p class="note">${e.status === 404 ? 'Verbrauchserfassung ist abgeschaltet.' : 'Verbrauch konnte nicht geladen werden.'}</p>`; return; }
  const u = S.usage;
  const cols = [['Heute', u.today], ['7 Tage', u.last_7_days], ['30 Tage', u.last_30_days], ['Gesamt', u.total]];
  const cell = (fn) => cols.map(([, w]) => `<div class="n">${fn(w)}</div>`).join('');
  const rows = [
    ['Brennerlaufzeit', (w) => `${fmt(w.runtime_h, 1)} h`],
    ['Brennerstarts', (w) => fmt(w.starts, 0)],
    ['Heizöl', (w) => (w.liters == null ? '–' : `${fmt(w.liters, 0)} l`)],
    ['Energie', (w) => (w.kwh == null ? '–' : `${fmt(w.kwh, 0)} kWh`)],
  ];
  $('#usage').innerHTML = `
    <div class="bar"><h2 style="font-size:18px">Verbrauch <span class="tag">berechnet</span></h2></div>
    <div class="grid4">
      <div class="h"></div>${cols.map(([h]) => `<div class="h">${h}</div>`).join('')}
      ${rows.map(([label, fn]) => `<div>${label}</div>${cell(fn)}`).join('')}
    </div>
    ${u.configured ? `<div class="callout">Berechnet aus der Brennerlaufzeit mit ${fmt(u.oil_flow_l_per_h, 2)} l/h Öldurchsatz${u.calibration_factor !== 1 ? ` und Kalibrierfaktor ${fmt(u.calibration_factor, 2)}` : ''}. Der Energiewert nutzt ${fmt(u.heating_value_kwh_per_l, 1)} kWh je Liter und beschreibt den Energieinhalt des Öls, nicht die abgegebene Wärme.</div>`
      : `<div class="callout warn"><strong>Öldurchsatz fehlt.</strong> Heizöl und Energie erscheinen, sobald der Durchsatz der Düse in der Konfiguration steht (<code>consumption.oil_flow_l_per_h</code>). Ein Standardwert wird bewusst nicht angenommen. Laufzeit und Starts sind schon jetzt echte Zählerwerte.</div>`}
    <p class="note">Erfassung seit ${esc(u.tracking_since)}. Ausfälle des Raspberry Pi werden über den Zähler der Regelung nachgeholt.${u.counter_resets || u.ignored_anomalies ? ` Zähler-Rücksetzungen: ${u.counter_resets}, verworfene Sprünge: ${u.ignored_anomalies}.` : ''}</p>`;
}

/* ------------------------------------------------------------------ control */
const HINTS = { dhw_setpoint: 'Trinkwasserhygiene: Den Sollwert nicht dauerhaft unter 50 °C absenken.' };
const mapTarget = () => {
  const m = {};
  for (const [cid, c] of Object.entries(S.circuits || {})) for (const [role, v] of Object.entries(c)) if (v && v.name) m[v.name] = { path: `/heating-circuits/${cid}`, role };
  for (const [role, v] of Object.entries(S.hot || {})) if (v && v.name) m[v.name] = { path: '/hot-water', role: role === 'setpoint' ? 'setpoint' : role };
  return m;
};

function renderControl() {
  const caps = S.caps;
  const box = $('#control');
  if (!caps) { box.innerHTML = '<p class="note">Funktionen werden geladen …</p>'; return; }
  const tgt = mapTarget();
  const items = caps.writable_datapoints.filter((w) => tgt[w.name]);
  const head = caps.writes_enabled
    ? '<div class="callout">Änderungen werden erst nach Bestätigung gesendet und danach vom Regler zurückgelesen. Erst dann gelten sie als gesetzt.</div>'
    : '<div class="callout warn"><strong>Steuern ist ausgeschaltet.</strong> Das Dashboard liest die Heizung nur. Schreiben wird in der Konfiguration (<code>writes.enabled</code>) und je Datenpunkt im Geräteprofil freigegeben, nach einem dokumentierten Erstest.</div>';
  const group = (title, names) => {
    const list = items.filter((w) => names(w.name));
    if (!list.length) return '';
    return `<div class="sec"><h2>${title}</h2>${list.map(ctlHtml).join('')}</div>`;
  };
  box.innerHTML = head
    + group('Heizkreis M2', (n) => n.endsWith('_m2'))
    + group('Warmwasser', (n) => n.startsWith('dhw'))
    + holidayCtl(caps);
}

function holidayCtl(caps) {
  const h = Object.entries(S.holiday || {})[0];
  if (!h) return '';
  const [cid, x] = h;
  const open = caps.writes_enabled && x.known;
  const dis = open ? '' : ' disabled';
  const today = new Date().toISOString().slice(0, 10);
  const cur = x.set ? `${dateDe(x.start)} bis ${dateDe(x.end)}` : 'nicht gesetzt';
  return `<div class="sec"><h2>Ferienprogramm</h2><div class="ctl" data-holiday="${esc(cid)}">
    <div class="head"><span class="name">Abreise und Rückreise</span><span class="now">Regler: ${cur}</span></div>
    <div class="dates"><label>Abreisetag<input type="date" data-hstart min="${today}" value="${x.start || ''}"${dis}></label>
    <label>Rückreisetag<input type="date" data-hend min="${today}" value="${x.end || ''}"${dis}></label></div>
    <div class="stepper"><button class="primary" data-hset${dis}>Setzen</button><button data-hclear${dis}>Löschen</button></div>
    <p class="why">Der Regler hält die Anlage in dieser Zeit im Ferienbetrieb. Es wird erst nach Bestätigung gesendet und danach zurückgelesen.</p></div></div>`;
}

$('#control').addEventListener('click', async (e) => {
  const c = e.target.closest('[data-holiday]');
  if (!c) return;
  const set = e.target.closest('[data-hset]'), clr = e.target.closest('[data-hclear]');
  if (!set && !clr) return;
  const cid = c.dataset.holiday;
  const start = $('[data-hstart]', c).value, end = $('[data-hend]', c).value;
  if (set && (!start || !end)) { toast('Bitte Abreisetag und Rückreisetag wählen.'); return; }
  const msg = set ? `Ferienprogramm von ${dateDe(start)} bis ${dateDe(end)} setzen?` : 'Ferienprogramm löschen?';
  if (!(await confirmDialog('Ferienprogramm ändern?', msg))) return;
  try {
    await api(`/holiday/${cid}`, { method: 'PUT', body: JSON.stringify(set ? { start, end } : { clear: true }) });
    toast(set ? 'Ferienprogramm gesetzt, vom Regler bestätigt.' : 'Ferienprogramm gelöscht.');
    await refreshCore();
    renderControl();
  } catch (err) { toast(err.message || 'Fehler beim Setzen'); }
});

function ctlHtml(w) {
  const open = w.writable_now;
  const why = !S.caps.writes_enabled ? '' : (!w.verified ? 'Noch nicht freigegeben: Dieser Datenpunkt wurde noch nicht geprüft.' : '');
  const hint = HINTS[w.name] ? `<p class="why">${esc(HINTS[w.name])}</p>` : '';
  const dis = open ? '' : ' disabled';
  if (w.enum) {
    const modes = Object.entries(w.enum).filter(([k]) => Number(k) >= w.min && Number(k) <= w.max)
      .map(([k, label]) => `<button data-mode="${k}" aria-pressed="false"${dis}>${esc(label)}</button>`).join('');
    return `<div class="ctl" data-dp="${w.name}"><div class="head"><span class="name">${esc(w.label)}${w.enum_verified ? '' : `<span class="q" title="${QENUM}">?</span>`}</span><span class="now" data-now="${w.name}"></span></div>
      <div class="modes">${modes}</div>${why ? `<p class="why">${why}</p>` : ''}</div>`;
  }
  const step = w.step || 1, dec = step < 1 ? 1 : 0;
  return `<div class="ctl" data-dp="${w.name}" data-min="${w.min}" data-max="${w.max}" data-step="${step}" data-dec="${dec}">
    <div class="head"><span class="name">${esc(w.label)}</span><span class="now" data-now="${w.name}"></span></div>
    <div class="stepper">
      <button class="s" data-d="-1" aria-label="Verringern"${dis}>−</button>
      <output data-out>–</output>
      <button class="s" data-d="1" aria-label="Erhöhen"${dis}>+</button>
      <button class="primary apply" data-apply disabled>Übernehmen</button>
    </div>${why ? `<p class="why">${why}</p>` : ''}${hint}</div>`;
}

function updateControlNow() {
  for (const el of $$('[data-now]')) {
    const v = V(el.dataset.now);
    const label = v?.available ? (v.value_label || `${fmt(v.value, v.value % 1 ? 1 : 0)}${v.unit ? ' ' + v.unit : ''}`) : '–';
    el.textContent = `Regler: ${label}`;
  }
  for (const c of $$('#control .ctl')) {
    if (!c.dataset.dp) continue;   // holiday form has its own handler
    const n = c.dataset.dp, v = V(n);
    if (c.querySelector('[data-mode]')) {
      $$('[data-mode]', c).forEach((b) => b.setAttribute('aria-pressed', String(v?.available && Number(b.dataset.mode) === v.value)));
      continue;
    }
    const out = $('[data-out]', c);
    const pend = S.pending[n];
    const cur = num(v);
    out.textContent = fmt(pend ?? cur, Number(c.dataset.dec));
    const apply = $('[data-apply]', c);
    apply.disabled = !(pend != null && cur != null && Math.abs(pend - cur) > 1e-9) || !S.caps.writes_enabled;
  }
}

$('#control').addEventListener('click', async (e) => {
  const c = e.target.closest('.ctl');
  if (!c) return;
  const n = c.dataset.dp, tgt = mapTarget()[n];
  const w = S.caps.writable_datapoints.find((x) => x.name === n);
  const d = e.target.closest('[data-d]');
  if (d && !d.disabled) {
    const step = Number(c.dataset.step), min = Number(c.dataset.min), max = Number(c.dataset.max);
    const base = S.pending[n] ?? num(V(n));
    if (base == null) return;
    const next = Math.round((base + Number(d.dataset.d) * step) / step) * step;
    S.pending[n] = Math.min(max, Math.max(min, Number(next.toFixed(3))));
    updateControlNow();
    return;
  }
  const m = e.target.closest('[data-mode]');
  const ap = e.target.closest('[data-apply]');
  if (!m && !ap) return;
  const value = m ? Number(m.dataset.mode) : S.pending[n];
  const cur = V(n);
  const label = m ? (w.enum[value] || value) : `${fmt(value, Number(c.dataset.dec))} ${w.unit || ''}`.trim();
  const from = m ? (cur?.value_label || cur?.value) : `${fmt(num(cur), Number(c.dataset.dec))} ${w.unit || ''}`.trim();
  if (!(await confirmDialog(`${w.label} ändern?`, `Von „${from}“ auf „${label}“. Der Regler bestätigt den Wert nach dem Schreiben durch Zurücklesen.`))) return;
  try {
    const r = await api(tgt.path, { method: 'PATCH', body: JSON.stringify({ [tgt.role]: value }) });
    delete S.pending[n];
    toast(`Gesetzt: ${w.label}, vom Regler bestätigt.`);
    await refreshCore();
    updateControlNow();
    return r;
  } catch (err) {
    toast(err.message, true);
  }
});

function confirmDialog(title, text) {
  return new Promise((resolve) => {
    const dlg = $('#confirm');
    $('#confirm-title').textContent = title;
    $('#confirm-text').textContent = text;
    dlg.returnValue = 'cancel';
    dlg.addEventListener('close', () => resolve(dlg.returnValue === 'ok'), { once: true });
    dlg.showModal();
  });
}

/* -------------------------------------------------------------------- times */
const T_DAYS = [['mo', 'Montag', 'Mo'], ['di', 'Dienstag', 'Di'], ['mi', 'Mittwoch', 'Mi'], ['do', 'Donnerstag', 'Do'],
  ['fr', 'Freitag', 'Fr'], ['sa', 'Samstag', 'Sa'], ['so', 'Sonntag', 'So']];
const T_PROGS = [['m2_heating', 'Heizung'], ['hot_water', 'Warmwasser'], ['circulation', 'Zirkulation']];
const T_OFF = { m2_heating: 'Ganztägig reduziert', hot_water: 'Warmwasser aus', circulation: 'Zirkulation aus' };
S.zt = { prog: 'm2_heating', day: 'mo', draft: null, targets: new Set(['mo']), dirty: false };

const tMin = (t) => { const [h, m] = t.split(':').map(Number); return h * 60 + m; };
const tStr = (x) => `${String(Math.floor(x / 60)).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`;
const tText = (slots) => (slots == null ? '–' : slots.length ? slots.map((x) => `${x.on}–${x.off}`).join('  ·  ') : 'aus');

function tBar(slots) {
  const segs = (slots || []).map((s) => {
    const a = tMin(s.on), b = tMin(s.off);
    return `<i style="left:${(a / 14.4).toFixed(2)}%;width:${((b - a) / 14.4).toFixed(2)}%"></i>`;
  }).join('');
  return `<span class="tbar">${segs}</span>`;
}

function tValidate(draft) {
  let prev = -1;
  for (const s of draft) {
    const a = tMin(s.on), b = tMin(s.off);
    if (a >= b) return `Zeitfenster ${s.on}–${s.off}: Ein muss vor Aus liegen.`;
    if (a < prev) return 'Die Zeitfenster müssen aufsteigend sein und dürfen sich nicht überlappen.';
    prev = b;
  }
  return '';
}

function tSelect(i, role, value) {
  const [h, m] = value.split(':').map(Number);
  const hours = Array.from({ length: 25 }, (_, k) => `<option value="${k}"${k === h ? ' selected' : ''}>${String(k).padStart(2, '0')}</option>`).join('');
  const mins = [0, 10, 20, 30, 40, 50].map((k) => `<option value="${k}"${k === m ? ' selected' : ''}>${String(k).padStart(2, '0')}</option>`).join('');
  const dis = S.sched?.[S.zt.prog]?.writable ? '' : ' disabled';
  return `<span class="tsel"><select data-i="${i}" data-r="${role}h" aria-label="${role === 'on' ? 'Ein' : 'Aus'}, Stunde"${dis}>${hours}</select>`
    + `<b>:</b><select data-i="${i}" data-r="${role}m" aria-label="${role === 'on' ? 'Ein' : 'Aus'}, Minute"${h === 24 ? ' disabled' : dis}>${mins}</select></span>`;
}

function tLoadDraft() {
  const z = S.zt;
  const slots = S.sched?.[z.prog]?.days?.[z.day]?.slots;
  z.draft = (slots || []).map((s) => ({ on: s.on, off: s.off }));
  z.dirty = false;
}

function renderTimes() {
  const box = $('#times');
  if (!S.sched) { box.innerHTML = '<p class="note">Zeitprogramme werden geladen …</p>'; return; }
  const z = S.zt, prog = S.sched[z.prog];
  if (!prog) { z.prog = Object.keys(S.sched)[0]; return renderTimes(); }
  if (!z.draft) tLoadDraft();
  const progs = T_PROGS.filter(([k]) => S.sched[k]);
  const seg = `<div class="seg" role="group" aria-label="Programm">${progs.map(([k, l]) => `<button data-prog="${k}" class="${k === z.prog ? 'on' : ''}">${l}</button>`).join('')}</div>`;
  const rows = T_DAYS.map(([k, name, short]) => {
    const d = prog.days[k];
    const on = k === z.day ? ' on' : '';
    const off = d.slots && !d.slots.length ? ' dim' : '';
    return `<li><button class="tday${on}${off}" data-day="${k}" aria-label="${name}: ${tText(d.slots)}"${on ? ' aria-current="true"' : ''}>`
      + `<span class="dn">${short}</span><span class="tcol">${tBar(d.slots)}<span class="tt">${tText(d.slots)}</span></span></button></li>`;
  }).join('');
  const notice = prog.writable ? '' : `<div class="callout warn">${
    S.caps?.writes_enabled === false
      ? '<strong>Steuern ist ausgeschaltet.</strong> Die Zeitprogramme werden nur angezeigt.'
      : '<strong>Nur Anzeige.</strong> Dieses Programm ist noch nicht zum Schreiben freigegeben.'}</div>`;
  const flag = prog.status === 'tested_doubtful' ? `<p class="note">Werte dieses Programms sind noch nicht am Display geprüft.</p>` : '';
  box.innerHTML = `<div class="bar">${seg}</div>${notice}${flag}
    <div class="tscale" aria-hidden="true"><span></span><span class="ticks"><em>0</em><em>6</em><em>12</em><em>18</em><em>24</em></span></div>
    <ul class="tdays prog-${z.prog}">${rows}</ul>
    <div id="teditor"></div>`;
  renderTimeEditor();
}

function renderTimeEditor() {
  const el = $('#teditor');
  if (!el) return;
  const z = S.zt, prog = S.sched[z.prog];
  const can = !!prog.writable;
  const dayName = T_DAYS.find((d) => d[0] === z.day)[1];
  const err = tValidate(z.draft);
  const last = z.draft.length ? tMin(z.draft[z.draft.length - 1].off) : 360;
  const slotRows = z.draft.map((s, i) => `<div class="tslot"><span class="tn">${i + 1}</span>${tSelect(i, 'on', s.on)}<span class="tto">bis</span>${tSelect(i, 'off', s.off)}`
    + `<button class="tdel" data-del="${i}" aria-label="Zeitfenster ${i + 1} entfernen"${can ? '' : ' disabled'}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div>`).join('');
  const addDis = !can || z.draft.length >= 4 || last >= 1440 - 10 ? ' disabled' : '';
  const chips = T_DAYS.map(([k, , short]) => `<button class="chip${z.targets.has(k) ? ' on' : ''}" data-target="${k}" aria-pressed="${z.targets.has(k)}"${can ? '' : ' disabled'}>${short}</button>`).join('');
  const names = T_DAYS.filter((d) => z.targets.has(d[0])).map((d) => d[2]).join(', ');
  el.innerHTML = `<div class="tedit">
    <h2>${dayName}</h2>
    ${slotRows || `<p class="note tnone">${T_OFF[z.prog]} – an diesem Tag ist kein Zeitfenster eingetragen.</p>`}
    <button class="ghost tadd" data-add${addDis}>+ Zeitfenster</button>
    <div class="tapply"><span class="tl">Speichern für</span><div class="tchips">${chips}</div>
      <div class="tquick"><button class="link-btn" data-quick="wk"${can ? '' : ' disabled'}>Mo–Fr</button><button class="link-btn" data-quick="we"${can ? '' : ' disabled'}>Sa–So</button><button class="link-btn" data-quick="all"${can ? '' : ' disabled'}>Alle Tage</button></div>
    </div>
    <p class="err tcheck" ${err ? '' : 'hidden'}>${esc(err)}</p>
    <div class="row"><button class="ghost" data-reset${z.dirty ? '' : ' disabled'}>Zurücksetzen</button>
      <button class="primary" data-save${can && z.dirty && !err && z.targets.size ? '' : ' disabled'}>Speichern${z.targets.size ? ` (${names})` : ''}</button></div>
  </div>`;
}

$('#times').addEventListener('click', async (e) => {
  const z = S.zt;
  const prog = e.target.closest('[data-prog]');
  if (prog) { z.prog = prog.dataset.prog; z.day = 'mo'; z.targets = new Set(['mo']); z.draft = null; renderTimes(); return; }
  const day = e.target.closest('[data-day]');
  if (day) { z.day = day.dataset.day; z.targets = new Set([z.day]); z.draft = null; renderTimes(); return; }
  const tg = e.target.closest('[data-target]');
  if (tg) { const k = tg.dataset.target; z.targets.has(k) ? z.targets.delete(k) : z.targets.add(k); z.dirty = true; renderTimeEditor(); return; }
  const quick = e.target.closest('[data-quick]');
  if (quick) {
    const q = quick.dataset.quick;
    z.targets = new Set(T_DAYS.map((d) => d[0]).filter((k, i) => (q === 'wk' ? i < 5 : q === 'we' ? i >= 5 : true)));
    z.dirty = true; renderTimeEditor(); return;
  }
  const del = e.target.closest('[data-del]');
  if (del) { z.draft.splice(Number(del.dataset.del), 1); z.dirty = true; renderTimeEditor(); return; }
  if (e.target.closest('[data-add]')) {
    const start = z.draft.length ? tMin(z.draft[z.draft.length - 1].off) : 360;
    z.draft.push({ on: tStr(start), off: tStr(Math.min(start + 120, 1440)) });
    z.dirty = true; renderTimeEditor(); return;
  }
  if (e.target.closest('[data-reset]')) { z.draft = null; z.targets = new Set([z.day]); renderTimes(); return; }
  const save = e.target.closest('[data-save]');
  if (!save || save.disabled) return;
  const order = T_DAYS.map((d) => d[0]).filter((k) => z.targets.has(k));
  const names = T_DAYS.filter((d) => z.targets.has(d[0])).map((d) => d[2]).join(', ');
  const label = T_PROGS.find((p) => p[0] === z.prog)[1];
  const what = z.draft.length ? z.draft.map((s) => `${s.on}–${s.off}`).join(', ') : T_OFF[z.prog].toLowerCase();
  if (!(await confirmDialog(`Zeitprogramm ${label} ändern?`, `Für ${names}: ${what}. Der Regler bestätigt jeden Tag durch Zurücklesen.`))) return;
  save.disabled = true;
  let done = 0;
  try {
    for (const k of order) {
      await api(`/schedules/${z.prog}/${k}`, { method: 'PUT', body: JSON.stringify({ slots: z.draft }) });
      done += 1;
    }
    toast(done === 1 ? 'Gespeichert, vom Regler bestätigt.' : `${done} Tage gespeichert, vom Regler bestätigt.`);
  } catch (err) {
    toast(`${done ? `${done} von ${order.length} Tagen gespeichert. ` : ''}${err.message}`, true);
  }
  await refreshCore();
  z.draft = null; z.targets = new Set([z.day]);
  renderTimes();
});

$('#times').addEventListener('change', (e) => {
  const sel = e.target.closest('select[data-i]');
  if (!sel) return;
  const z = S.zt, i = Number(sel.dataset.i), role = sel.dataset.r.slice(0, -1);
  const row = sel.closest('.tslot');
  const get = (r) => ({ h: Number($(`select[data-r="${r}h"]`, row).value), m: Number($(`select[data-r="${r}m"]`, row).value) });
  const v = get(role);
  if (v.h === 24) v.m = 0;
  z.draft[i][role] = `${String(v.h).padStart(2, '0')}:${String(v.m).padStart(2, '0')}`;
  z.dirty = true;
  renderTimeEditor();
});

/* ------------------------------------------------------------------- system */
const STATUS_LABEL = { tested: 'Getestet', tested_doubtful: 'Wert ungeprüft', documented: 'Dokumentiert', untested: 'Ungetestet', unsupported: 'Nicht verfügbar', unknown: 'Unbekannt' };

async function loadSystem() {
  const box = $('#system');
  try {
    const [status, diag, cat] = await Promise.all([api('/status'), api('/diagnostics'), api('/datapoints').catch(() => null)]);
    S.status = status; S.diag = diag; S.catalog = cat;
  } catch { box.innerHTML = '<p class="note">Systemdaten konnten nicht geladen werden.</p>'; return; }
  const s = S.status, d = s.device || {}, o = S.diag.optolink;
  const r = (k, v) => `<li><span class="k">${k}</span><span class="v">${v}</span></li>`;
  const up = dur(s.uptime_s);
  box.innerHTML = `
    <div class="sec"><h2>Gateway</h2><ul class="rows">
      ${r('Version', esc(s.version))}${r('Laufzeit', up)}${r('Status', esc(s.phase === 'running' ? 'Läuft' : s.phase))}
      ${r('Schreibzugriff', s.writes_enabled ? 'freigegeben' : 'aus')}${r('Verbundene Live-Clients', s.websocket_clients)}
    </ul></div>
    <div class="sec"><h2>Heizung</h2><ul class="rows">
      ${r('Modell', esc(d.model || '–'))}${r('Geräte-ID', esc(d.device_id || '–'))}${r('Erweiterte Kennung', esc(d.device_id_ext || '–'))}
      ${r('Familie', esc(d.family || '–'))}${r('Protokoll', esc(d.protocol || '–'))}${r('Anlagenschema (Code)', esc(d.system_scheme ?? '–'))}
    </ul>${d.verification ? `<p class="note">${esc(d.verification)}. Das Typenschild wurde noch nicht abgeglichen.</p>` : ''}</div>
    <div class="sec"><h2>Kommunikation</h2><ul class="rows">
      ${r('Verbindung', o.connected ? 'verbunden' : 'getrennt')}${r('Anfragen', fmt(o.requests, 0))}${r('Erfolgreich', fmt(o.successes, 0))}
      ${r('Zeitüberschreitungen', fmt(o.timeouts, 0))}${r('Protokollfehler', fmt(o.protocol_errors, 0))}${r('Wiederholungen', fmt(o.retries, 0))}
      ${r('Wiederverbindungen', fmt(o.reconnects, 0))}${r('Letzte erfolgreiche Abfrage', o.last_successful_read ? new Date(o.last_successful_read).toLocaleTimeString('de-DE') : '–')}
      ${r('Letzter Fehler', esc(o.last_error || 'keiner'))}
    </ul></div>
    ${checkHtml()}
    <div class="sec"><h2>Datenpunkte</h2>${catalogHtml()}</div>
    <p class="note"><a class="link" href="/api/docs">API-Dokumentation</a>.
      <button class="ghost" id="tokbtn" style="margin-left:8px">Token ändern</button>
      <button class="ghost" id="logout" style="margin-left:8px">Abmelden</button></p>`;
  $('#tokbtn').onclick = openTokenDialog;
  $('#logout').onclick = () => { localStorage.removeItem(TOKEN_KEY); location.reload(); };
}

function openTokenDialog() {
  const dlg = $('#tokdlg');
  $('#tok-new').value = ''; $('#tok-err').hidden = true;
  $('#tok-edit').hidden = false; $('#tok-done').hidden = true;
  dlg.showModal();
}
$('#tok-cancel').onclick = () => $('#tokdlg').close();
$('#tok-close').onclick = () => $('#tokdlg').close();
$('#tok-copy').onclick = async () => {
  try { await navigator.clipboard.writeText($('#tok-show').textContent); toast('Token kopiert.'); }
  catch { const r = document.createRange(); r.selectNodeContents($('#tok-show')); getSelection().removeAllRanges(); getSelection().addRange(r); toast('Zum Kopieren lange drücken.'); }
};
$('#tok-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const own = $('#tok-new').value.trim();
  const err = $('#tok-err');
  err.hidden = true;
  S.tokenChanging = true;
  try {
    const r = await api('/token', { method: 'POST', body: JSON.stringify(own ? { new_token: own } : {}) });
    const fresh = r.token || own;
    localStorage.setItem(TOKEN_KEY, fresh);
    $('#tok-show').textContent = fresh;
    $('#tok-done').hidden = false; $('#tok-edit').hidden = true;
    if (!r.token) { $('#tokdlg').close(); toast('Token geändert.'); }
  } catch (ex) {
    err.textContent = ex.message; err.hidden = false;
  } finally { setTimeout(() => { S.tokenChanging = false; }, 3000); }
});

/* What has been checked on the real heating: derived from the profile (write.verified), plus fixed notes. */
const CHECK_NOTES = {
  operating_mode_m2: 'Betriebsart (Abschaltbetrieb, Nur Warmwasser, Heizen und Warmwasser)',
  party_m2: 'Partybetrieb', economy_m2: 'Sparbetrieb',
};
const DAY_RE = / (Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)$/;
function checkHtml() {
  const c = S.catalog;
  if (!c) return '';
  const uniq = (a) => [...new Set(a)];
  const name = (d) => CHECK_NOTES[d.name] || d.label.replace(DAY_RE, (m) => '').replace(/^Zeitprogramm (.*)$/, 'Zeitprogramm $1 (alle Tage)');
  const done = uniq(c.datapoints.filter((d) => d.write_verified).map(name));
  const testing = uniq(c.datapoints.filter((d) => d.write_candidate && !d.write_verified).map((d) => (d.test_release ? `${name(d)} (Test läuft, noch nicht bestätigt)` : name(d))));
  const readOk = c.by_status.tested || 0, readDoubt = c.by_status.tested_doubtful || 0, na = c.by_status.unsupported || 0;
  const li = (cls, t) => `<li class="${cls}"><i aria-hidden="true"></i><span>${esc(t)}</span></li>`;
  const open = [
    'Zirkulation: Ob eine Pumpe vorhanden ist, ist noch nicht geklärt. Das Programm wird nur angezeigt.',
    'Brennerstarts: Zählerstand noch nicht am Display bestätigt.',
    'Fehlerhistorie: wird nicht gelesen, nur die Sammelstörung.',
    'Typenschild: noch nicht mit der Geräte-ID abgeglichen.',
  ];
  return `<div class="sec"><h2>Prüfstand</h2>
    <p class="note">Was am echten Gerät gelesen und am Display verglichen wurde.</p>
    <h3 class="sub-h">Lesen</h3>
    <ul class="checks">${li('ok', `${readOk} Datenpunkte gelesen und plausibel`)}${li('part', `${readDoubt} gelesen, Bedeutung oder Wert ungeprüft`)}${li('off', `${na} nicht verfügbar (kein Fühler)`)}</ul>
    <h3 class="sub-h">Schreiben, getestet und freigegeben</h3>
    <ul class="checks">${done.length ? done.map((t) => li('ok', t)).join('') : li('off', 'noch nichts freigegeben')}</ul>
    ${testing.length ? `<h3 class="sub-h">Schreiben, noch nicht freigegeben</h3><ul class="checks">${testing.map((t) => li('part', t)).join('')}</ul>` : ''}
    <h3 class="sub-h">Bewusst gesperrt</h3>
    <ul class="checks">${li('off', 'Betriebsart-Codes 3 und 4 („Externes Programm“: Der Heizkreis steht still)')}${li('off', 'Codier- und Konfigurationswerte des Reglers')}</ul>
    <h3 class="sub-h">Offen</h3>
    <ul class="checks">${open.map((t) => li('part', t)).join('')}</ul></div>`;
}

function catalogHtml() {
  const c = S.catalog;
  if (!c) return '<p class="note">Katalog nicht verfügbar.</p>';
  const counts = Object.entries(c.by_status).map(([k, n]) => `${n} ${STATUS_LABEL[k] || k}`).join(', ');
  const items = c.datapoints.map((d) => `<div class="dp"><span>${esc(d.label)}${d.enabled ? '' : ' (abgeschaltet)'}</span><span class="tag">${STATUS_LABEL[d.status] || d.status}${d.write_verified ? ' · Schreiben freigegeben' : ''}</span>
    <small><code>${d.address}</code>, ${d.length} Byte, Gruppe ${esc(d.group)}${d.poll_s ? `, alle ${fmt(d.poll_s, 0)} s` : ', einmal beim Start'}${d.note ? `. ${esc(d.note)}` : ''}</small></div>`).join('');
  return `<details><summary>${c.datapoints.length} Datenpunkte: ${esc(counts)}</summary>${items}</details>`;
}

/* ---------------------------------------------------------------- navigation */
function setView(v) {
  S.view = v;
  $$('.view').forEach((s) => s.classList.toggle('on', s.id === `view-${v}`));
  $$('#tabs button').forEach((b) => { const on = b.dataset.view === v; b.classList.toggle('on', on); on ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'); });
  history.replaceState(null, '', `#${v}`);
  if (v === 'trend') { renderChips(); loadTrend(); }
  if (v === 'usage') loadUsage();
  if (v === 'control') { renderControl(); updateControlNow(); }
  if (v === 'times') { S.zt.draft = null; S.zt.targets = new Set([S.zt.day]); renderTimes(); }
  if (v === 'system') loadSystem();
  window.scrollTo(0, 0);
}
$('#tabs').addEventListener('click', (e) => { const b = e.target.closest('[data-view]'); if (b) setView(b.dataset.view); });

/* --------------------------------------------------------------------- boot */
let timers = [];
async function boot() {
  timers.forEach(clearInterval); timers = [];
  await Promise.all([refreshCore(), loadStatic()]);
  connectWS();
  timers.push(setInterval(refreshCore, 15000));
  timers.push(setInterval(() => { renderHeader(); }, 5000));
  timers.push(setInterval(() => {
    if (S.view === 'trend') loadTrend();
    if (S.view === 'usage') loadUsage();
    if (S.view === 'system') loadSystem();
  }, 60000));
  const v = location.hash.slice(1);
  if (['plant', 'trend', 'usage', 'control', 'times', 'system'].includes(v)) setView(v);
}

(function init() {
  // Convenience for phones: open http://pi:8080/#token=... once; the token is stored and removed from the URL.
  const m = location.hash.match(/token=([^&]+)/);
  if (m) { localStorage.setItem(TOKEN_KEY, decodeURIComponent(m[1])); history.replaceState(null, '', location.pathname); }
  fetch('/api/v1/health').then((r) => r.json()).catch(() => ({ auth_required: true })).then((h) => {
    S.authRequired = h.auth_required !== false;
    if (S.authRequired && !token()) { showLogin(); return; }
    boot();
  });
})();

'use strict';
/* Monitor motor – logica de interfață, interpretare și verificări combinate. */

const P = Object.fromEntries(PARAMS.map(p => [p.id, p]));
const STALE_S = 6;
const HIST_S = 600;
const S_ORDER = { bad: 3, warn: 2, info: 1, ok: 0 };
const S_LABEL = { ok: '✓ OK', info: 'i Info', warn: '! Atenție', bad: '✕ Problemă' };
const S_ICON = { ok: '✓', info: 'i', warn: '!', bad: '✕' };

let snap = null;
let clockSkew = 0;
const hist = {};        // pid -> [[t, v]]
const lastT = {};
const timers = {};      // pentru verificări susținute
let activeTab = 'all';
let modalPid = null, modalRange = 300;
let runningSince = null;

const $ = s => document.querySelector(s);
const fmt = (v, d = 0) => v == null || Number.isNaN(v) ? '—' : Number(v).toLocaleString('ro-RO', { minimumFractionDigits: d, maximumFractionDigits: d });

// ------------------------------------------------------------- date
function val(pid) {
  if (!snap) return null;
  const e = snap.values[pid];
  if (!e || typeof e.v !== 'number') return null;
  if (snap.now - e.t > (snap.status?.stale_s || STALE_S)) return null;
  return e.v;
}
function entry(pid) { return snap && snap.values[pid]; }

function flags() {
  const rpm = val('rpm'), spd = val('speed'), ped = val('accel_pedal'), cool = val('coolant');
  const f = {};
  f.running = rpm != null ? rpm > 400 : null;
  f.off = rpm != null && rpm <= 400;
  f.idle = !!f.running && rpm < 1100 && (spd == null || spd < 3) && (ped == null || ped < 5);
  f.warm = cool == null ? true : cool >= 80;
  f.cold = cool != null && cool < 60;
  f.idleWarm = f.idle && f.warm;
  f.notIdleWarm = !f.idleWarm;
  f.load = !!f.running && rpm > 1800 && ((ped != null && ped > 50) || (val('load') ?? 0) > 60);
  const ra = val('dpf_regen_active');
  // fără semnal explicit: >560 °C înainte de DPF menținut 20 s = probabil regenerare
  f.regen = ra != null ? ra >= 0.5 : sustained('regen_guess', (val('egt_dpf_in') ?? 0) > 560, 20);
  f.regenGuess = ra == null && f.regen;
  return f;
}

function bandsFor(p, f) {
  if (p.ctx) for (const k of Object.keys(p.ctx)) if (f[k]) return { bands: p.ctx[k], ctx: k };
  return { bands: p.bands, ctx: null };
}
function evalParam(p, v, f) {
  if (v == null) return { s: 'stale', t: 'Fără date' };
  const { bands } = bandsFor(p, f);
  const x = p.abs ? Math.abs(v) : v;
  for (const b of bands) if (b.to === undefined || x < b.to) return { s: b.s, t: b.t };
  return { s: 'info', t: '' };
}

// ------------------------------------------------------------- verificări combinate
function sustained(key, cond, secs) {
  const now = Date.now();
  if (!cond) { delete timers[key]; return false; }
  timers[key] ??= now;
  return now - timers[key] >= secs * 1000;
}

function derived(f) {
  const out = [];
  const add = (s, title, text, pid) => out.push({ s, title, text, pid });
  const rpm = val('rpm');

  // Turbo specificat vs real
  const bs = val('boost_spec'), ba = val('boost_actual'), vane = val('turbo_vane');
  if (bs != null && ba != null && f.running) {
    const d = ba - bs;
    const active = rpm > 1500 && bs > 1150;
    if (sustained('under_bad', active && d < -300, 3))
      add('bad', `Subalimentare turbo: ${fmt(d)} mbar sub valoarea cerută`,
        `${vane != null && vane > 85 ? 'Turbina e comandată la maxim și tot nu atinge presiunea. ' : ''}Cauze frecvente: furtun intercooler fisurat/desprins, geometrie variabilă gripată, actuator vacuum/N75, conductă de vacuum, senzor G31 murdar, turbină uzată.`, 'boost_actual');
    else if (sustained('under_warn', active && d < -150, 3))
      add('warn', `Presiune turbo sub cea cerută (${fmt(d)} mbar)`, 'Abatere moderată susținută. Urmărește la accelerare plină în treapta 3, de la 1500 la 3500 rpm.', 'boost_actual');
    if (sustained('over', active && d > 250, 2))
      add('warn', `Supra-presiune turbo (+${fmt(d)} mbar)`, 'Geometria variabilă rămâne închisă / se mișcă greu (calamină pe palete) sau N75 defect. Poate duce la regim de avarie.', 'boost_actual');
    if (f.off && val('baro') != null && Math.abs(ba - val('baro')) > 40)
      add('warn', 'Senzor presiune turbo vs atmosferică diferă', `Cu motorul oprit ar trebui să fie egale (diferență ${fmt(ba - val('baro'))} mbar). Senzor G31 suspect.`, 'boost_actual');
  }

  // Masă aer
  const ms = val('maf_spec'), ma = val('maf_actual');
  if (ms != null && ma != null && ms > 0 && f.running && rpm > 1000) {
    const r = ma / ms;
    if (sustained('maf_lo', r < 0.85, 3))
      add(r < 0.7 ? 'bad' : 'warn', `Debit aer sub cel cerut (${fmt((r - 1) * 100)} %)`,
        'Supapa EGR rămâne deschisă/înțepenită, debitmetru (G70) murdar/îmbătrânit, filtru de aer înfundat sau pierderi pe admisie.', 'maf_actual');
    else if (sustained('maf_hi', r > 1.2, 3))
      add('warn', `Debit aer peste cel cerut (+${fmt((r - 1) * 100)} %)`, 'Debitmetru care măsoară greșit sau EGR care nu se deschide când e comandat.', 'maf_actual');
  }

  // Rampă
  const rs = val('rail_spec'), rr = val('rail_actual');
  if (rs != null && rr != null && f.running) {
    const d = rr - rs;
    if (sustained('rail_bad', Math.abs(d) > 200, 1.5))
      add('bad', `Presiune rampă departe de cea cerută (${d > 0 ? '+' : ''}${fmt(d)} bar)`,
        'Pompă de înaltă presiune slăbită, filtru de motorină înfundat, aer în sistem, regulator de presiune (N276/N290) sau injectoare cu retur mare.', 'rail_actual');
    else if (sustained('rail_warn', Math.abs(d) > (f.idle ? 50 : 100), 3))
      add('warn', `Abatere presiune rampă (${d > 0 ? '+' : ''}${fmt(d)} bar)`, 'Abatere susținută. Verifică filtrul de motorină și testul de retur la injectoare.', 'rail_actual');
  }

  // Injectoare – dezechilibru
  const corr = [1, 2, 3, 4].map(n => val(`inj_corr_${n}`));
  if (f.idleWarm && corr.filter(c => c != null).length >= 3) {
    const c = corr.filter(x => x != null);
    const spread = Math.max(...c) - Math.min(...c);
    const worst = corr.reduce((w, x, i) => x != null && Math.abs(x) > Math.abs(corr[w] ?? 0) ? i : w, 0);
    if (spread > 3.5)
      add('warn', `Dezechilibru între injectoare (${fmt(spread, 1)} mg)`, `Cilindrul ${worst + 1} se abate cel mai mult (${fmt(corr[worst], 2)} mg). Fă test de retur la injectoare și test de compresie.`, `inj_corr_${worst + 1}`);
  }

  // DPF: măsurat vs calculat
  const sc = val('dpf_soot_calc'), sm = val('dpf_soot_meas');
  if (sc != null && sm != null && Math.abs(sm - sc) > 10)
    add('warn', `Funingine măsurată vs calculată diferă cu ${fmt(Math.abs(sm - sc), 1)} g`,
      sm > sc ? 'Măsurată mai mare: furtunele senzorului G450 înfundate/umede, senzor defect sau filtru colmatat cu cenușă.'
              : 'Măsurată mai mică: furtun fisurat/desprins la senzor, senzor defect sau filtru fisurat (verifică fum/funingine la eșapament).', 'dpf_soot_meas');

  // DPF: contrapresiune prea mică la turație mare
  const dp = val('dpf_dp');
  if (dp != null && rpm != null && sustained('dp_low', rpm > 2800 && dp < 8, 3))
    add('warn', 'Presiune diferențială DPF prea mică la turație mare', 'Furtun desprins/fisurat la senzor, senzor defect sau filtru spart/golit.', 'dpf_dp');

  // Regenerare
  if (f.regen)
    add('info', f.regenGuess ? 'Probabil regenerare DPF în curs' : 'Regenerare DPF în curs',
      'Nu opri motorul. Continuă drumul la turație constantă (2000–3000 rpm) 10–15 minute până se termină.', 'dpf_regen_active');
  const km = val('dpf_km_since_regen');
  if (sc != null && sc > 24 && !f.regen && f.running && f.warm && rpm > 2000 && sustained('noregen', true, 600))
    add('warn', 'Funinginea e mare dar regenerarea nu pornește', 'Verifică coduri de eroare (senzori temperatură/presiune, EGR), nivelul de combustibil (>1/4) și temperatura lichidului de răcire.', 'dpf_soot_calc');
  if (km != null && km < 120 && sc != null && sc > 18 && !f.regen)
    add('info', 'Regenerări dese', `Doar ${fmt(km)} km de la ultima regenerare și funinginea crește deja. Urmărește dacă se repetă (EGR, injectoare, termostat).`, 'dpf_km_since_regen');

  // Termostat
  const cool = val('coolant'), spd = val('speed');
  if (f.running && runningSince && (Date.now() - runningSince) > 15 * 60e3 && cool != null && cool < 75 && spd != null && spd > 40)
    add('warn', 'Motorul nu ajunge la temperatură', `După ${Math.round((Date.now() - runningSince) / 60e3)} min de mers, lichidul are doar ${fmt(cool)} °C – termostat blocat deschis. Crește consumul și umple DPF-ul.`, 'coolant');

  // Motor rece + sarcină
  const oil = val('oil_temp');
  if (f.running && ((oil != null && oil < 50) || (oil == null && cool != null && cool < 50)) && rpm > 3200)
    add('warn', 'Turații mari cu motorul rece', 'Uleiul nu este încă la temperatură. Ține turația sub ~3000 rpm până la 60–70 °C ulei.', oil != null ? 'oil_temp' : 'coolant');

  return out;
}

// ------------------------------------------------------------- randare
const tiles = {};

function buildTabs() {
  const t = $('#tabs');
  t.innerHTML = '';
  const mk = (id, label) => {
    const b = document.createElement('button');
    b.dataset.id = id;
    b.innerHTML = `${label}<span class="cnt"></span>`;
    b.onclick = () => { activeTab = id; render(); };
    t.appendChild(b);
  };
  mk('all', 'Toate');
  GROUPS.forEach(g => mk(g.id, g.name));
}

function buildGroups() {
  const root = $('#groups');
  root.innerHTML = '';
  for (const g of GROUPS) {
    const sec = document.createElement('section');
    sec.className = 'group';
    sec.id = 'g-' + g.id;
    sec.innerHTML = `<h2>${g.name}</h2><div class="grid"></div><div class="empty" hidden>Nicio valoare din această zonă în sursa curentă. Cu VCDS: adaugă valorile în „Valori măsurate avansate” (vezi README).</div>`;
    root.appendChild(sec);
    const grid = sec.querySelector('.grid');
    for (const p of PARAMS.filter(p => p.group === g.id && !p.id.endsWith('_spec'))) {
      const el = document.createElement('div');
      el.className = 'tile';
      el.hidden = true;
      el.innerHTML = `
        <div class="t-head"><span class="t-name">${p.name}</span><span class="pill"></span></div>
        <div class="t-val"><span class="n">—</span><span class="u"></span></div>
        <div class="t-pair"></div>
        <div class="scale-wrap"><div class="scale"></div><div class="marker"></div><div class="marker spec" hidden></div></div>
        <div class="t-text"></div>
        <canvas class="spark"></canvas>`;
      el.onclick = () => openModal(p.id);
      grid.appendChild(el);
      tiles[p.id] = el;
    }
  }
}

function pct(p, v) { return Math.max(0, Math.min(100, (v - p.min) / (p.max - p.min) * 100)); }

function scaleHtml(p, bands) {
  // benzile sunt pe valoare (sau pe |valoare| pentru abs)
  const segs = [];
  if (p.abs) {
    // oglindit în jurul lui 0
    const lim = p.max;
    const mirrored = [];
    let prev = 0;
    for (const b of bands) { const to = Math.min(b.to ?? lim, lim); if (to > prev) mirrored.push([prev, to, b.s]); prev = to; }
    const left = [...mirrored].reverse().map(([a, b, s]) => [-b, -a, s]);
    for (const [a, b, s] of [...left, ...mirrored]) segs.push([a, b, s]);
  } else {
    let prev = p.min;
    for (const b of bands) {
      const to = Math.min(b.to ?? p.max, p.max);
      if (to > prev) segs.push([prev, to, b.s]);
      prev = Math.max(prev, to);
    }
  }
  return segs.map(([a, b, s]) => `<span class="${s}" style="width:${(b - a) / (p.max - p.min) * 100}%"></span>`).join('');
}

function displayVal(p, v) {
  if (p.bool) return p.bool[v >= 0.5 ? 1 : 0];
  return fmt(v, p.dec);
}

function render() {
  if (!snap) return;
  const f = flags();
  if (f.running && !runningSince) runningSince = Date.now();
  if (f.off) runningSince = null;

  const issues = [];
  const groupWorst = {};
  for (const p of PARAMS) {
    const el = tiles[p.id];
    const e = entry(p.id);
    const v = val(p.id);
    const r = evalParam(p, v, f);
    if (!e) { if (el) el.hidden = true; continue; }
    if (r.s === 'warn' || r.s === 'bad') {
      issues.push({ s: r.s, title: `${p.name}: ${displayVal(p, v)} ${p.bool ? '' : unitOf(p)}`, text: r.t, pid: p.id });
      groupWorst[p.group] = Math.max(groupWorst[p.group] ?? 0, S_ORDER[r.s]);
    }
    if (!el) continue;
    el.hidden = false;
    el.className = 'tile ' + (v == null ? 'stale' : r.s);
    const pill = el.querySelector('.pill');
    pill.className = 'pill ' + (v == null ? '' : r.s);
    pill.textContent = v == null ? 'fără date' : S_LABEL[r.s];
    el.querySelector('.n').textContent = v == null ? (e.txt ?? '—') : displayVal(p, v);
    el.querySelector('.u').textContent = p.bool ? '' : unitOf(p);
    el.querySelector('.t-text').textContent = v == null ? 'Valoarea nu se mai actualizează.' : r.t;
    const { bands, ctx } = bandsFor(p, f);
    const sc = el.querySelector('.scale');
    const key = (ctx || 'def') + p.id;
    if (sc.dataset.k !== key) { sc.innerHTML = scaleHtml(p, bands); sc.dataset.k = key; }
    const mk = el.querySelector('.marker:not(.spec)');
    mk.style.left = v == null ? '0%' : pct(p, v) + '%';
    // pereche specificat
    const pairEl = el.querySelector('.t-pair');
    const specM = el.querySelector('.marker.spec');
    if (p.pair) {
      const sv = val(p.pair);
      if (sv != null && v != null) {
        const d = v - sv;
        pairEl.textContent = `specificat ${fmt(sv, p.dec)} · abatere ${d > 0 ? '+' : ''}${fmt(d, p.dec)} ${unitOf(p)}`;
        specM.hidden = false; specM.style.left = pct(p, sv) + '%';
      } else { pairEl.textContent = ''; specM.hidden = true; }
    } else if (ctx) {
      pairEl.textContent = { idle: 'praguri pentru ralanti', idleWarm: 'praguri pentru ralanti cald', off: 'praguri motor oprit', running: 'praguri motor pornit', regen: 'praguri în regenerare', notIdleWarm: '' }[ctx] || '';
    } else pairEl.textContent = '';
    drawSpark(el.querySelector('.spark'), p, r.s);
  }

  // grupuri goale / tab-uri
  for (const g of GROUPS) {
    const sec = $('#g-' + g.id);
    const any = PARAMS.some(p => p.group === g.id && entry(p.id) && tiles[p.id]);
    sec.querySelector('.empty').hidden = any;
    sec.hidden = !(activeTab === 'all' || activeTab === g.id);
    const b = document.querySelector(`.tabs button[data-id="${g.id}"]`);
    const w = groupWorst[g.id] ?? 0;
    const c = b.querySelector('.cnt');
    const n = issues.filter(i => P[i.pid]?.group === g.id).length;
    c.className = 'cnt ' + (w === 3 ? 'bad' : w === 2 ? 'warn' : '');
    c.textContent = n ? n : '';
  }
  document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.id === activeTab));

  // rezumat
  const der = derived(f);
  const all = [...der, ...issues].sort((a, b) => S_ORDER[b.s] - S_ORDER[a.s]);
  const nBad = all.filter(a => a.s === 'bad').length, nWarn = all.filter(a => a.s === 'warn').length;
  const hasData = Object.keys(snap.values).length > 0;
  const vi = $('#vIcon');
  if (!hasData) { vi.className = 'v-icon'; vi.textContent = '…'; $('#vTitle').textContent = 'Aștept date'; $('#vSub').textContent = snap.status.msg || ''; }
  else if (nBad) { vi.className = 'v-icon bad'; vi.textContent = '✕'; $('#vTitle').textContent = `${nBad} problem${nBad > 1 ? 'e' : 'ă'}${nWarn ? ` și ${nWarn} avertizăr${nWarn > 1 ? 'i' : 'e'}` : ''}`; $('#vSub').textContent = 'Vezi detaliile de mai jos. Apasă pe o alertă pentru grafic.'; }
  else if (nWarn) { vi.className = 'v-icon warn'; vi.textContent = '!'; $('#vTitle').textContent = `${nWarn} avertizăr${nWarn > 1 ? 'i' : 'e'}`; $('#vSub').textContent = 'Nimic critic, dar merită urmărit.'; }
  else { vi.className = 'v-icon ok'; vi.textContent = '✓'; $('#vTitle').textContent = 'Toate valorile disponibile sunt în parametri'; $('#vSub').textContent = `${Object.keys(snap.values).length} valori monitorizate.`; }

  const chips = [];
  if (f.running === null) chips.push(['Turație necunoscută', false]);
  else if (f.off) chips.push(['Motor oprit', false]);
  else chips.push([f.idle ? 'Ralanti' : f.load ? 'Sarcină mare' : 'În mers', true]);
  if (val('coolant') != null) chips.push([f.warm ? 'Motor cald' : f.cold ? 'Motor rece' : 'Se încălzește', !f.warm]);
  if (f.regen) chips.push(['Regenerare DPF activă', true]);
  if (snap.recording) chips.push(['● Înregistrare', true]);
  $('#chips').innerHTML = chips.map(([t, hl]) => `<span class="chip ${hl ? 'hl' : ''}">${t}</span>`).join('');

  $('#alerts').innerHTML = all.map(a => `<div class="alert ${a.s}" data-pid="${a.pid || ''}"><span class="ai">${S_ICON[a.s]}</span><div><b>${a.title}</b><span class="why">${a.text}</span></div></div>`).join('');

  renderExtras();
  renderDtcs();
  if (modalPid) drawModal();
}

function unitOf(p) {
  const e = entry(p.id);
  return e?.u || p.unit || '';
}

function drawSpark(cv, p, s) {
  const h = hist[p.id];
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, ht = cv.clientHeight;
  if (!w) return;
  if (cv.width !== w * dpr) { cv.width = w * dpr; cv.height = ht * dpr; }
  const g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, ht);
  if (!h || h.length < 2) return;
  const tEnd = h[h.length - 1][0], tStart = tEnd - 60;
  const pts = h.filter(x => x[0] >= tStart);
  if (pts.length < 2) return;
  let lo = Math.min(...pts.map(x => x[1])), hi = Math.max(...pts.map(x => x[1]));
  if (hi - lo < (p.max - p.min) * 0.15) { const m = (hi + lo) / 2, r = (p.max - p.min) * 0.075; lo = m - r; hi = m + r; }
  const css = getComputedStyle(document.documentElement);
  g.strokeStyle = css.getPropertyValue(s === 'stale' ? '--stale' : '--' + s).trim() || '#888';
  g.lineWidth = 2; g.lineJoin = 'round';
  g.beginPath();
  pts.forEach(([t, v], i) => {
    const x = (t - tStart) / 60 * w, y = ht - 3 - (v - lo) / (hi - lo) * (ht - 6);
    i ? g.lineTo(x, y) : g.moveTo(x, y);
  });
  g.stroke();
}

// ------------------------------------------------------------- extras / mapare
function renderExtras() {
  const ex = snap.extras || {};
  const names = Object.keys(ex);
  $('#extrasBox').hidden = !names.length;
  if (!names.length) return;
  const box = $('#extras');
  const opts = '<option value="">— asociază cu… —</option>' + PARAMS.map(p => `<option value="${p.id}">${p.name}</option>`).join('');
  for (const n of names) {
    let el = box.querySelector(`[data-n="${CSS.escape(n)}"]`);
    if (!el) {
      el = document.createElement('div');
      el.className = 'extra'; el.dataset.n = n;
      el.innerHTML = `<span class="muted small"></span><span class="ev"></span><select>${opts}</select>`;
      el.querySelector('.small').textContent = n;
      el.querySelector('select').onchange = e => fetch('/api/mapping', { method: 'POST', body: JSON.stringify({ column: n, param: e.target.value }) });
      box.appendChild(el);
    }
    const e = ex[n];
    el.querySelector('.ev').textContent = `${typeof e.v === 'number' ? fmt(e.v, 2) : e.v} ${e.u || ''}`;
  }
  box.querySelectorAll('.extra').forEach(el => { if (!(el.dataset.n in ex)) el.remove(); });
}

// ------------------------------------------------------------- erori (Auto-Scan VCDS + OBD)
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const SEV_ORDER = { bad: 3, warn: 2, info: 1 };
let scanList = null, scanData = null, scanVin = null, scanPath = null, lastDtcKey = null;

async function loadScans(keepSelection = true) {
  const r = await (await fetch('/api/scans')).json();
  scanList = r.files;
  $('#errDirs').textContent = 'Folder rapoarte: ' + r.dirs.join(', ');
  if (!keepSelection || !scanVin || !scanList.some(f => f.vin === scanVin)) scanVin = r.vin;
  const vins = [...new Set(scanList.map(f => f.vin))];
  $('#errVin').innerHTML = vins.length ? vins.map(v => `<option value="${v}">${v}${v.slice(6, 8) === '1K' && v.startsWith('WVW') ? ' (VW Golf/Jetta)' : ''}</option>`).join('') : '<option value="">(niciun raport)</option>';
  $('#errVin').value = scanVin || '';
  const files = scanList.filter(f => f.vin === scanVin);
  // dacă a apărut un raport nou, îl selectăm automat
  if (!scanPath || !files.some(f => f.path === scanPath) || (files[0] && files[0].path !== scanPath && files[0].mtime > (scanData?._mtime ?? 0))) scanPath = files[0]?.path || null;
  $('#errFile').innerHTML = files.length ? files.map((f, i) => `<option value="${esc(f.path)}">${f.date} · ${f.km.toLocaleString('ro-RO')} km${i === 0 ? ' (cel mai recent)' : ''}</option>`).join('') : '<option value="">—</option>';
  if (scanPath) $('#errFile').value = scanPath;
  await loadScan();
}

async function loadScan() {
  if (!scanPath) { scanData = null; renderErrors(); return; }
  if (scanData && scanData.path === scanPath) { renderErrors(); return; }
  const d = await (await fetch('/api/scan?path=' + encodeURIComponent(scanPath))).json();
  scanData = d.error ? null : d;
  if (scanData) scanData._mtime = scanList.find(f => f.path === scanPath)?.mtime;
  renderErrors();
}

function faultHtml(f) {
  const det = (f.details || []);
  const km = det.find(([k]) => /rulaj|mileage/i.test(k))?.[1];
  const date = det.find(([k]) => /^(data|date)$/i.test(k))?.[1];
  return `<div class="fault">
    <span class="fi ${f.severity}">${S_ICON[f.severity]}</span>
    <div>
      <div class="ft">${esc(f.title)}</div>
      <div class="codes"><code>${esc(f.code)}</code>${f.pcode && f.pcode !== f.code ? `<code>${esc(f.pcode)}</code>` : ''}
        <span class="pill ${f.severity}">${S_LABEL[f.severity]}</span>
        ${f.intermittent ? '<span class="chip">intermitent</span>' : (f.type ? '' : '<span class="chip">prezent (static)</span>')}
        ${f.type ? `<span class="chip">${esc(f.type)}</span>` : ''}
        ${km ? `<span class="chip">la ${esc(km)}</span>` : ''}${date && !/^20[6-9]\d/.test(date) ? `<span class="chip">${esc(date)}</span>` : ''}</div>
      ${f.text || f.symptom ? `<div class="orig">VCDS: ${esc(f.text)}${f.symptom ? ' – ' + esc(f.symptom) : ''}</div>` : ''}
      <div class="adv">${esc(f.advice)}</div>
      ${det.length ? `<details><summary>Condiții la apariția erorii (${det.length})</summary><table>${det.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join('')}</table></details>` : ''}
    </div></div>`;
}

function renderErrors() {
  // OBD (ELM327)
  const d = snap?.dtcs;
  $('#errObd').innerHTML = d == null ? '' : `<div class="mod"><div class="mod-h"><span class="addr">OBD</span><span>Coduri OBD-II citite prin ELM327</span>
      <button class="btn small comp" id="btnDtc">↻ Citește din nou</button></div>
      ${d.length ? d.map(faultHtml).join('') : '<div class="fault"><span class="fi ok">✓</span><div>Niciun cod OBD memorat sau în așteptare.</div></div>'}</div>`;
  const b = $('#btnDtc');
  if (b) b.onclick = async () => { const r = await (await fetch('/api/dtc', { method: 'POST' })).json(); if (!r.ok) alert(r.msg); };

  const sum = $('#errSummary'), list = $('#errList');
  let n = (d || []).length, worst = Math.max(0, ...(d || []).map(f => SEV_ORDER[f.severity] || 0));
  if (!scanData) {
    sum.innerHTML = `<div class="err-sum"><div class="v-icon">?</div><div><div class="v-title">Niciun raport Auto-Scan găsit</div>
      <div class="v-sub">Rulează un Auto-Scan în VCDS și salvează-l (vezi instrucțiunile de mai jos).</div></div></div>`;
    list.innerHTML = '';
  } else {
    const faulty = scanData.modules.filter(m => m.faults.length);
    const okm = scanData.modules.filter(m => !m.faults.length);
    const all = faulty.flatMap(m => m.faults);
    n += all.length;
    worst = Math.max(worst, ...all.map(f => SEV_ORDER[f.severity] || 0));
    const days = scanData._mtime ? Math.floor((Date.now() / 1000 - scanData._mtime) / 86400) : 0;
    const cls = all.length ? (worst === 3 ? 'bad' : worst === 2 ? 'warn' : 'ok') : 'ok';
    sum.innerHTML = `<div class="err-sum"><div class="v-icon ${cls}">${all.length ? (cls === 'ok' ? 'i' : S_ICON[cls]) : '✓'}</div><div>
        <div class="v-title">${all.length ? `${all.length} ${all.length === 1 ? 'eroare' : 'erori'} în ${faulty.length} ${faulty.length === 1 ? 'modul' : 'module'}` : 'Nicio eroare în modulele scanate'}</div>
        <div class="v-sub">Auto-Scan din ${esc(scanList.find(f => f.path === scanPath)?.date)} · ${scanData.km ? scanData.km.toLocaleString('ro-RO') + ' km · ' : ''}${scanData.modules.length} module scanate${scanData.car ? ' · ' + esc(scanData.car) : ''}</div></div></div>
      ${days >= 3 ? `<div class="err-old">Raportul are ${days} zile. Pentru erorile de acum, rulează din nou Auto-Scan în VCDS și salvează-l; apare aici automat.</div>` : ''}`;
    list.innerHTML = faulty.sort((a, b) => Math.max(...b.faults.map(f => SEV_ORDER[f.severity])) - Math.max(...a.faults.map(f => SEV_ORDER[f.severity])))
      .map(m => `<div class="mod"><div class="mod-h"><span class="addr">${esc(m.addr)}</span><span>${esc(m.name)}</span><span class="comp">${esc(m.component || '')}</span></div>
        ${m.faults.sort((a, b) => SEV_ORDER[b.severity] - SEV_ORDER[a.severity]).map(faultHtml).join('')}</div>`).join('')
      + (okm.length ? `<div class="ok-mods">✓ Fără erori: ${okm.map(m => `${esc(m.addr)} ${esc(m.name)}`).join(' · ')}</div>` : '');
  }
  const badge = $('#errBadge');
  badge.textContent = n ? n : (scanData || d ? '✓' : '');
  badge.className = 'badge ' + (n ? (worst === 3 ? 'bad' : worst === 2 ? 'warn' : 'info') : 'ok');
}

function renderDtcs() {
  const key = JSON.stringify(snap.dtcs);
  if (key !== lastDtcKey) { lastDtcKey = key; renderErrors(); }
}

$('#btnErr').onclick = () => { $('#errors').hidden = false; loadScans(); };
$('#closeErrors').onclick = () => { $('#errors').hidden = true; };
$('#errors').onclick = e => { if (e.target.id === 'errors') $('#errors').hidden = true; };
$('#errRefresh').onclick = () => { scanData = null; loadScans(); };
$('#errVin').onchange = e => { scanVin = e.target.value; scanPath = null; scanData = null; fetch('/api/scan/vin', { method: 'POST', body: JSON.stringify({ vin: scanVin }) }); loadScans(); };
$('#errFile').onchange = e => { scanPath = e.target.value; loadScan(); };
setInterval(() => loadScans().catch(() => {}), 30000);

// ------------------------------------------------------------- modal grafic
function openModal(pid) {
  modalPid = pid;
  const p = P[pid];
  $('#modal').hidden = false;
  $('#mTitle').textContent = p.name;
  $('#mHelp').textContent = p.help || '';
  const list = (bands) => bands.map(b => `<div><span class="pill ${b.s}">${S_LABEL[b.s]}</span><span>${b.to !== undefined ? `sub ${p.abs ? '±' : ''}${fmt(b.to, b.to % 1 ? 1 : 0)} ${p.unit}` : 'rest'} – ${b.t}</span></div>`).join('');
  const ctxName = { off: 'Motor oprit', idle: 'La ralanti', idleWarm: 'La ralanti cald', notIdleWarm: 'În afara ralantiului cald', running: 'Motor pornit', regen: 'În regenerare DPF', load: 'Sub sarcină' };
  let html = '';
  if (p.ctx) for (const [k, b] of Object.entries(p.ctx)) html += `<div class="ctxh">${ctxName[k] || k}</div>` + list(b);
  html += `<div class="ctxh">${p.ctx ? 'În rest' : 'Praguri de referință'}</div>` + list(p.bands);
  $('#mBands').innerHTML = html;
  drawModal();
}

function drawModal() {
  const p = P[modalPid];
  const cv = $('#mChart');
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const css = getComputedStyle(document.documentElement);
  const col = n => css.getPropertyValue(n).trim();
  const series = [{ id: p.id, color: col('--ink'), name: 'Real' }];
  if (p.pair) series.push({ id: p.pair, color: col('--info'), name: 'Specificat', dash: [5, 4] });
  const tEnd = snap.now, tStart = tEnd - modalRange;
  const L = 56, R = 12, T = 10, B = 26, w = W - L - R, h = H - T - B;
  let lo = p.min, hi = p.max;
  const all = series.flatMap(s => (hist[s.id] || []).filter(x => x[0] >= tStart).map(x => x[1]));
  if (all.length) { lo = Math.min(lo, ...all); hi = Math.max(hi, ...all); }
  const X = t => L + (t - tStart) / modalRange * w, Y = v => T + h - (v - lo) / (hi - lo) * h;
  g.clearRect(0, 0, W, H);
  // benzi de prag (contextul implicit)
  const f = flags();
  const { bands } = bandsFor(p, f);
  let prev = lo;
  const drawBand = (a, b, s) => { g.fillStyle = col('--' + s); g.globalAlpha = 0.09; g.fillRect(L, Y(b), w, Y(a) - Y(b)); g.globalAlpha = 1; };
  if (p.abs) { let pv = 0; for (const b of bands) { const to = Math.min(b.to ?? hi, hi); drawBand(pv, to, b.s); drawBand(-to, -pv, b.s); pv = to; } }
  else for (const b of bands) { const to = Math.min(b.to ?? hi, hi); if (to > prev) drawBand(prev, to, b.s); prev = Math.max(prev, to); }
  // grilă
  g.strokeStyle = col('--line'); g.fillStyle = col('--muted'); g.lineWidth = 1; g.font = '11px Segoe UI';
  for (let i = 0; i <= 4; i++) {
    const v = lo + (hi - lo) * i / 4, y = Y(v);
    g.beginPath(); g.moveTo(L, y); g.lineTo(L + w, y); g.stroke();
    g.textAlign = 'right'; g.fillText(fmt(v, Math.abs(hi - lo) < 10 ? 1 : 0), L - 6, y + 4);
  }
  g.textAlign = 'center';
  for (let i = 0; i <= 5; i++) { const t = tStart + modalRange * i / 5; g.fillText(`-${Math.round((tEnd - t) / (modalRange > 120 ? 60 : 1))}${modalRange > 120 ? ' min' : ' s'}`, X(t), H - 8); }
  // serii
  for (const s of series) {
    const pts = (hist[s.id] || []).filter(x => x[0] >= tStart);
    if (pts.length < 2) continue;
    g.strokeStyle = s.color; g.lineWidth = 2; g.setLineDash(s.dash || []);
    g.beginPath(); pts.forEach(([t, v], i) => i ? g.lineTo(X(t), Y(v)) : g.moveTo(X(t), Y(v))); g.stroke();
    g.setLineDash([]);
  }
  $('#mLegend').innerHTML = series.length > 1 ? series.map(s => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join('') : '';
  const v = val(p.id);
  const r = evalParam(p, v, f);
  $('#mNow').innerHTML = v == null ? 'fără date' : `Acum: <b>${displayVal(p, v)} ${p.bool ? '' : unitOf(p)}</b> · <span class="pill ${r.s}">${S_LABEL[r.s]}</span> ${r.t}`;
  cv._map = { X, Y, tStart, series, L, w, p };
}

$('#mChart').addEventListener('mousemove', e => {
  const m = e.target._map; if (!m) return;
  const rect = e.target.getBoundingClientRect();
  const x = e.clientX - rect.left;
  if (x < m.L || x > m.L + m.w) { $('#mTip').hidden = true; return; }
  const t = m.tStart + (x - m.L) / m.w * modalRange;
  const lines = m.series.map(s => {
    const h = hist[s.id] || []; let best = null;
    for (const pt of h) if (!best || Math.abs(pt[0] - t) < Math.abs(best[0] - t)) best = pt;
    return best && Math.abs(best[0] - t) < 3 ? `${s.name}: <b>${fmt(best[1], m.p.dec)}</b> ${unitOf(m.p)}` : null;
  }).filter(Boolean);
  const tip = $('#mTip');
  if (!lines.length) { tip.hidden = true; return; }
  tip.hidden = false;
  tip.innerHTML = `<span class="muted">-${fmt(snap.now - t, 0)} s</span><br>${lines.join('<br>')}`;
  tip.style.left = Math.min(x + 12, rect.width - 160) + 'px'; tip.style.top = '10px';
});
$('#mChart').addEventListener('mouseleave', () => { $('#mTip').hidden = true; });
$('#closeModal').onclick = () => { modalPid = null; $('#modal').hidden = true; };
$('#modal').onclick = e => { if (e.target.id === 'modal') $('#closeModal').onclick(); };
$('#mRanges').onclick = e => { const r = e.target.dataset.r; if (!r) return; modalRange = +r; $('#mRanges').querySelectorAll('button').forEach(b => b.classList.toggle('on', b === e.target)); drawModal(); };
$('#alerts').onclick = e => { const a = e.target.closest('.alert'); if (a?.dataset.pid && P[a.dataset.pid]) openModal(a.dataset.pid); };
document.addEventListener('keydown', e => { if (e.key === 'Escape') { $('#closeModal').onclick(); $('#drawer').hidden = true; $('#errors').hidden = true; } });

// ------------------------------------------------------------- stream
function onSnap(s) {
  snap = s;
  clockSkew = Date.now() / 1000 - s.now;
  // toate punctele noi (VCDS livrează logul în pachete de multe rânduri odată)
  for (const [pid, t, v] of s.points || []) {
    if (lastT[pid] !== undefined && t <= lastT[pid]) continue;
    lastT[pid] = t;
    const h = (hist[pid] ??= []);
    h.push([t, v]);
    while (h.length && h[0][0] < s.now - HIST_S) h.shift();
  }
  const st = s.status || {};
  const c = $('#conn');
  c.className = 'conn ' + (st.state || '');
  $('#connText').textContent = st.msg || '';
  $('#connDetail').textContent = st.msg || '';
  const rb = $('#btnRec');
  rb.classList.toggle('rec-on', !!s.recording);
  rb.textContent = s.recording ? '■ Oprește înregistrarea' : '● Înregistrează';
  rb.title = s.recording ? 'Se salvează în ' + s.recording : 'Înregistrează toate valorile într-un fișier CSV';
  scheduleRender();
}
let rq = false;
function scheduleRender() { if (rq) return; rq = true; requestAnimationFrame(() => { rq = false; render(); }); }
// re-evaluare periodică (valori care devin vechi)
setInterval(() => { if (snap) { snap.now = Date.now() / 1000 - clockSkew; scheduleRender(); } }, 1000);

function connectStream() {
  const es = new EventSource('/api/stream');
  es.onmessage = ev => onSnap(JSON.parse(ev.data));
  es.onerror = () => { $('#conn').className = 'conn error'; $('#connText').textContent = 'Serverul local nu răspunde – rulează start.bat'; };
}

// ------------------------------------------------------------- panou conexiune
async function loadConfig() {
  const cfg = await (await fetch('/api/config')).json();
  document.querySelector(`input[name=src][value="${cfg.source}"]`)?.click();
  $('#vcdsDir').value = cfg.vcds_log_dir === 'auto' ? '' : cfg.vcds_log_dir;
  $('#vcdsDir').placeholder = 'auto: ' + cfg.vcds_dir_resolved;
  $('#simScenario').value = cfg.sim_scenario;
  $('#baud').value = String(cfg.baud);
  $('#replaySpeed').value = String(cfg.replay_speed);
  await loadPorts(cfg.com_port);
  await loadFiles(cfg.replay_file);
}
async function loadPorts(sel) {
  const ports = await (await fetch('/api/ports')).json();
  $('#comPort').innerHTML = ports.length ? ports.map(p => `<option value="${p.port}">${p.port} – ${p.desc}</option>`).join('') : '<option value="">(niciun port COM găsit)</option>';
  if (sel) $('#comPort').value = sel;
}
async function loadFiles(sel) {
  const files = await (await fetch('/api/vcds/files')).json();
  $('#replayFile').innerHTML = files.length ? files.map(f => `<option value="${f.path}">${f.name} (${new Date(f.mtime * 1000).toLocaleString('ro-RO')})</option>`).join('') : '<option value="">(niciun log găsit)</option>';
  if (sel) $('#replayFile').value = sel;
}
document.querySelectorAll('input[name=src]').forEach(r => r.addEventListener('change', () => {
  document.querySelectorAll('.sub-opt').forEach(s => s.classList.toggle('show', s.dataset.for === r.value));
}));
$('#btnConn').onclick = () => { $('#drawer').hidden = false; loadFiles($('#replayFile').value); };
$('#closeDrawer').onclick = () => { $('#drawer').hidden = true; };
$('#drawer').onclick = e => { if (e.target.id === 'drawer') $('#drawer').hidden = true; };
$('#refreshPorts').onclick = () => loadPorts($('#comPort').value);
$('#btnConnect').onclick = async () => {
  const source = document.querySelector('input[name=src]:checked')?.value;
  for (const k in hist) delete hist[k];
  for (const k in lastT) delete lastT[k];
  await fetch('/api/connect', { method: 'POST', body: JSON.stringify({
    source, sim_scenario: $('#simScenario').value, com_port: $('#comPort').value, baud: +$('#baud').value,
    vcds_log_dir: $('#vcdsDir').value.trim() || 'auto', replay_file: $('#replayFile').value, replay_speed: +$('#replaySpeed').value,
  }) });
  $('#drawer').hidden = true;
};
$('#btnDisconnect').onclick = () => fetch('/api/disconnect', { method: 'POST' });
$('#btnRec').onclick = () => fetch('/api/record', { method: 'POST', body: JSON.stringify({ on: !snap?.recording }) });

buildTabs();
buildGroups();
connectStream();
loadConfig();
loadScans().catch(() => {});

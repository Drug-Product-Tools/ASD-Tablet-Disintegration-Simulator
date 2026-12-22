'use strict';
// tabpore app: choosing a scan, its settings, progress of the analyses and the list of them.
const $ = id => document.getElementById(id);
let INFO = null;          // /api/info
let SCAN = null;          // what /api/inspect found
let INPUT = null;         // {upload: id} or {path: '...'}
let LOAD = {};            // raw volume parameters
let PREFILL = null;       // settings of an earlier analysis, for "run again"
const CROP = {z0: 0, z1: 0, Z: 1};
let uploadAbort = null;

// ---------------------------------------------------------------- helpers
async function api(path, opts = {}) {
  const headers = {...(opts.headers || {})};
  if (typeof opts.body === 'string') headers['Content-Type'] = 'application/json';
  const r = await fetch(path, {credentials: 'same-origin', ...opts, headers});
  const ct = r.headers.get('Content-Type') || '';
  const data = ct.includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.error) || (typeof data === 'string' && data.length < 300 && data) || 'HTTP ' + r.status);
  return data;
}
const post = (path, body) => api(path, {method: 'POST', body: JSON.stringify(body || {})});
const nf = (v, d = 0) => v == null || !isFinite(v) ? '–' : (+v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
const pct = (v, d = 1) => v == null ? '–' : nf(v, d) + ' %';
function fmtBytes(b) { if (b == null) return '–'; const u = ['bytes', 'kB', 'MB', 'GB', 'TB']; let i = 0; while (b >= 1000 && i < u.length - 1) { b /= 1000; i++; } return (i ? b.toFixed(b < 10 ? 1 : 0) : b) + ' ' + u[i]; }
function fmtDur(s) { if (s == null || !isFinite(s)) return ''; s = Math.max(0, Math.round(s)); if (s < 60) return s + ' s'; const m = Math.floor(s / 60); if (m < 60) return m + ' min ' + (s % 60) + ' s'; return Math.floor(m / 60) + ' h ' + (m % 60) + ' min'; }
function fmtT(s) { return s >= 1 ? s.toFixed(s >= 10 ? 0 : 1) + ' s' : s >= 1e-3 ? (s * 1e3).toFixed(s >= 0.01 ? 0 : 1) + ' ms' : s >= 1e-6 ? (s * 1e6).toFixed(s >= 1e-5 ? 0 : 1) + ' µs' : (s * 1e9).toFixed(0) + ' ns'; }
function fmtWhen(iso) { if (!iso) return ''; const d = new Date(iso); return isNaN(d) ? iso : d.toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'}); }
function el(tag, attrs = {}, ...kids) { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) { if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v != null) e.setAttribute(k, v); } for (const c of kids) if (c != null) e.append(c); return e; }
const store = {get(k) { try { return localStorage.getItem('tabpore.' + k); } catch { return null; } }, set(k, v) { try { localStorage.setItem('tabpore.' + k, v); } catch { /* private mode */ } }};
function confirmBox(title, text, yes) {
  return new Promise(ok => {
    const d = $('confirm');
    $('cf-h').textContent = title; $('cf-text').textContent = text; $('cf-yes').textContent = yes;
    const done = v => { d.close(); $('cf-yes').onclick = $('cf-no').onclick = null; ok(v); };
    $('cf-yes').onclick = () => done(true); $('cf-no').onclick = () => done(false);
    d.oncancel = () => done(false);
    d.showModal();
  });
}

// ---------------------------------------------------------------- choosing a scan
const STAGES = ['pick', 'upl', 'insp', 'rawq', 'setup'];
function stage(s) { for (const id of STAGES) $(id).hidden = id !== s; if (s !== 'pick') $('pick-err').hidden = true; }
function pickError(msg) { stage('pick'); const e = $('pick-err'); e.textContent = msg; e.hidden = false; }
function resetPick() { SCAN = INPUT = null; LOAD = {}; PREFILL = null; stage('pick'); $('pick-err').hidden = true; }

const SKIP = n => n.startsWith('.') || n === 'Thumbs.db' || n === 'desktop.ini';
async function filesFromDrop(dt) {
  const items = [...(dt.items || [])].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  if (!items.length) return [...dt.files].map(f => ({file: f, path: f.name}));
  const out = [];
  const walk = async (entry, prefix) => {
    if (entry.isFile) { const f = await new Promise((ok, no) => entry.file(ok, no)); out.push({file: f, path: prefix + f.name}); return; }
    if (!entry.isDirectory) return;
    const rd = entry.createReader();
    for (;;) {
      const batch = await new Promise((ok, no) => rd.readEntries(ok, no));
      if (!batch.length) break;
      for (const e of batch) await walk(e, prefix + entry.name + '/');
    }
  };
  for (const e of items) await walk(e, '');
  return out;
}

async function uploadFiles(list) {
  list = list.filter(x => !SKIP(x.file.name));
  if (!list.length) { pickError('No files found there.'); return; }
  PREFILL = null; LOAD = {};
  stage('upl');
  const total = list.reduce((a, x) => a + x.file.size, 0), top = list[0].path.split('/')[0];
  $('upl-name').textContent = list.length === 1 ? list[0].file.name : (list[0].path.includes('/') ? top : list.length + ' files') + ' · ' + nf(list.length) + ' files';
  let id;
  try { ({id} = await post('/api/uploads')); } catch (e) { pickError(e.message); return; }
  let done = 0, aborted = false, next = 0;
  const live = new Map(), t0 = performance.now(), bar = $('upl-bar').firstElementChild;
  const update = () => {
    let got = done; for (const v of live.values()) got += v.loaded;
    bar.style.width = (100 * got / Math.max(total, 1)).toFixed(1) + '%';
    const s = (performance.now() - t0) / 1000, rate = got / Math.max(s, 0.001);
    $('upl-text').textContent = 'Copying into tabpore’s folder: ' + fmtBytes(got) + ' of ' + fmtBytes(total) + (s > 1 ? ' · ' + fmtBytes(rate) + '/s' : '');
  };
  uploadAbort = () => { aborted = true; for (const v of live.values()) v.xhr.abort(); };
  const put = (x, i) => new Promise((ok, no) => {
    const xhr = new XMLHttpRequest(), rec = {xhr, loaded: 0};
    live.set(i, rec);
    xhr.open('PUT', '/api/uploads/' + encodeURIComponent(id) + '?path=' + encodeURIComponent(x.path));
    xhr.upload.onprogress = e => { rec.loaded = e.loaded; update(); };
    xhr.onload = () => { live.delete(i); if (xhr.status < 300) { done += x.file.size; update(); ok(); } else { let m = 'The copy failed (' + xhr.status + ')'; try { m = JSON.parse(xhr.responseText).error || m; } catch { /* text */ } no(new Error(m)); } };
    xhr.onerror = () => { live.delete(i); no(new Error('The copy failed.')); };
    xhr.onabort = () => { live.delete(i); no(new Error('stopped')); };
    xhr.send(x.file);
  });
  update();
  try {
    await Promise.all(Array.from({length: Math.min(4, list.length)}, async () => {
      while (next < list.length && !aborted) { const i = next++; await put(list[i], i); }
    }));
  } catch (e) { uploadAbort = null; if (aborted) resetPick(); else pickError(e.message); return; }
  uploadAbort = null;
  if (aborted) { resetPick(); return; }
  INPUT = {upload: id};
  await inspect();
}

async function inspect() {
  stage('insp');
  $('insp-text').textContent = 'Reading the scan and making previews…';
  try { SCAN = await post('/api/inspect', {...INPUT, load: LOAD}); }
  catch (e) {
    if (/raw volume needs/i.test(e.message)) { stage('rawq'); return; }
    pickError(e.message); return;
  }
  showSetup();
}

function rawGo() {
  const z = +$('r-z').value, y = +$('r-y').value, x = +$('r-x').value;
  if (!(z > 0 && y > 0 && x > 0)) { $('r-z').focus(); return; }
  LOAD = {raw_shape: [z, y, x], raw_dtype: $('r-dt').value, raw_big_endian: $('r-be').checked, raw_header_bytes: +$('r-h').value || 0};
  inspect();
}

// ---------------------------------------------------------------- setup form
function niceVs(v) { return v == null ? '' : +(+v).toPrecision(6); }
function showSetup() {
  const S = SCAN, [Z, Y, X] = S.shape_zyx;
  stage('setup');
  $('s-name').textContent = S.name;
  const vsTxt = S.voxel_size_um ? niceVs(S.voxel_size_um) + ' µm voxels (' + S.voxel_size_source + ')' : 'voxel size not in the file';
  $('s-facts').replaceChildren(
    el('span', {}, el('b', {text: nf(Z)}), ' slices of ', el('b', {text: nf(X) + ' × ' + nf(Y)})),
    el('span', {text: S.kind + ', ' + S.dtype + ', ' + fmtBytes(S.size_bytes) + (S.n_files > 2 ? ' in ' + nf(S.n_files) + ' files' : '')}),
    el('span', {text: vsTxt}));
  $('img-xz').src = S.previews.xz; $('img-xy').src = S.previews.xy;
  const P = PREFILL || {};
  const stem = S.name.replace(/\.(tiff?|mhd|mha|raw|vol|bin|npy)$/i, '');
  $('i-sample').value = (PREFILL && PREFILL.__sample) || stem;
  $('i-vs').value = P.voxel_size_um != null ? niceVs(P.voxel_size_um) : niceVs(S.voxel_size_um);
  $('vs-src').textContent = S.voxel_size_um ? 'found in ' + S.voxel_size_source : 'needed: the length of one voxel edge';
  CROP.Z = Z;
  const cr = P.crop;
  CROP.z0 = cr && cr[0] != null ? Math.max(0, Math.min(Z - 1, cr[0])) : 0;
  CROP.z1 = cr && cr[1] != null ? Math.max(CROP.z0, Math.min(Z - 1, cr[1] - 1)) : Z - 1;
  $('i-z0').max = $('i-z1').max = Z - 1;
  fillSettings(INFO.defaults, P);
  syncCrop();
  if (PREFILL) $('more').open = true;
  estimate();
  $('start-err').hidden = true;
  $('new').scrollIntoView({block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
}

function fillSettings(def, given) {
  for (const e of document.querySelectorAll('#setup [data-k]')) {
    const k = e.dataset.k, v = k in given ? given[k] : def[k];
    if (e.type === 'checkbox') e.checked = e.dataset.on ? v === e.dataset.on : !!v;
    else if (e.type === 'number') { const sc = +(e.dataset.scale || 1); e.value = v == null ? '' : +(v * sc).toPrecision(6); }
    else e.value = k === 'low_memory' ? String(v === 'auto' || v == null ? 'auto' : !!v) : String(v);
  }
  $('l-thrv').hidden = $('i-thr').value !== 'manual';
}

function collectSettings() {
  const s = {voxel_size_um: parseFloat($('i-vs').value)};
  for (const e of document.querySelectorAll('#setup [data-k]')) {
    const k = e.dataset.k;
    if (e.type === 'checkbox') s[k] = e.dataset.on ? (e.checked ? e.dataset.on : e.dataset.off) : e.checked && !e.disabled;
    else if (e.type === 'number') { const t = e.value.trim(); s[k] = t === '' ? null : parseFloat(t) / +(e.dataset.scale || 1); }
    else s[k] = k === 'low_memory' ? (e.value === 'auto' ? 'auto' : e.value === 'true') : k === 'bin_factor' ? +e.value : e.value;
  }
  if (s.threshold_method !== 'manual') delete s.threshold_value;
  for (const k of ['min_pore_voxels', 'closing_radius_um', 'shell_exclusion_um', 'surface_tension_n_m', 'viscosity_pa_s', 'contact_angle_deg'])
    if (s[k] == null || !isFinite(s[k])) delete s[k];
  if (s.min_pore_voxels != null) s.min_pore_voxels = Math.round(s.min_pore_voxels);
  if (CROP.z0 > 0 || CROP.z1 < CROP.Z - 1) s.crop = [CROP.z0, CROP.z1 + 1, null, null, null, null];
  return s;
}

function estimate() {
  if (!SCAN) return;
  const [, Y, X] = SCAN.shape_zyx, b = +document.querySelector('[data-k=bin_factor]').value || 1;
  const n = (CROP.z1 - CROP.z0 + 1) * Y * X / (b * b * b), cores = INFO.cores || 1;
  const min = Math.max(0.2, n / 1e6 * 1.0 * Math.max(0.5, (2 / cores) ** 0.7) / 60);
  const memGb = SCAN.memory.in_memory_gb * n / SCAN.n_voxels, ram = INFO.ram_gb;
  const lm = document.querySelector('[data-k=low_memory]').value;
  const slabs = lm === 'true' || (lm === 'auto' && ram && memGb > 0.7 * ram);
  const vtxt = n >= 1e9 ? (n / 1e9).toFixed(1) + ' billion' : Math.round(n / 1e6) + ' million';
  let t = 'The analysed part has ' + vtxt + ' voxels. Expect roughly ' + (min < 1.5 ? 'a minute' : Math.round(min) + ' minutes') +
    ' on this computer’s ' + cores + ' cores. ';
  if (slabs) t += 'It will be worked through in slabs (low-memory mode): a few GB of memory, and up to ' + Math.max(1, Math.round(n * 15 / 1e9)) + ' GB of free disk space while it runs.';
  else t += 'It will be analysed in memory: about ' + (memGb < 1 ? memGb.toFixed(1) : Math.round(memGb)) + ' GB' + (ram ? ' of the ' + Math.round(ram) + ' GB installed' : '') + '.';
  $('est').textContent = t;
}

// side-view handles for the slice range
function syncCrop() {
  const {Z, z0, z1} = CROP, ft = (Z - 1 - z1) / Z, fb = (Z - z0) / Z;
  $('hl-top').style.top = (100 * ft) + '%'; $('hl-bot').style.top = (100 * fb) + '%';
  $('sh-top').style.top = '0'; $('sh-top').style.height = (100 * ft) + '%';
  $('sh-bot').style.top = (100 * fb) + '%'; $('sh-bot').style.bottom = '0';
  $('hl-top').setAttribute('aria-valuenow', z1); $('hl-bot').setAttribute('aria-valuenow', z0);
  $('hl-top').setAttribute('aria-valuetext', 'slice ' + z1); $('hl-bot').setAttribute('aria-valuetext', 'slice ' + z0);
  $('i-z0').value = z0; $('i-z1').value = z1;
  estimate();
}
function setCrop(which, z) {
  const {Z} = CROP;
  z = Math.round(z);
  if (which === 'top') CROP.z1 = Math.max(CROP.z0, Math.min(Z - 1, z)); else CROP.z0 = Math.min(CROP.z1, Math.max(0, z));
  syncCrop();
}
function dragHandle(h, which) {
  const box = $('pv-xz');
  const at = e => { const r = box.getBoundingClientRect(), f = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
    setCrop(which, which === 'top' ? CROP.Z - 1 - f * CROP.Z : CROP.Z - f * CROP.Z); };
  h.addEventListener('pointerdown', e => { h.setPointerCapture(e.pointerId); at(e); e.preventDefault(); });
  h.addEventListener('pointermove', e => { if (h.hasPointerCapture(e.pointerId)) at(e); });
  h.addEventListener('keydown', e => {
    const st = e.shiftKey ? 10 : 1, cur = which === 'top' ? CROP.z1 : CROP.z0;
    if (e.key === 'ArrowUp') { setCrop(which, cur + st); e.preventDefault(); }
    if (e.key === 'ArrowDown') { setCrop(which, cur - st); e.preventDefault(); }
  });
}

async function start(e) {
  e.preventDefault();
  const err = $('start-err'); err.hidden = true;
  const s = collectSettings(), fail = m => { err.textContent = m; err.hidden = false; };
  if (!(s.voxel_size_um > 0)) { fail('Give the voxel size in µm: the lengths, the tablet outline and the water model need it.'); $('i-vs').focus(); return; }
  if ((s.tablet_mass_mg == null) !== (s.true_density_g_cm3 == null)) { fail('Give both the tablet mass and the true density, or neither.'); $('more').open = true; return; }
  if (s.contact_angle_deg != null && !(s.contact_angle_deg >= 0 && s.contact_angle_deg < 90)) { fail('The contact angle must be below 90° for water to be drawn in.'); $('more').open = true; return; }
  if (s.threshold_method === 'manual' && s.threshold_value == null) { fail('Give the grey value for the threshold.'); $('more').open = true; return; }
  $('b-start').disabled = true;
  try {
    const r = await post('/api/runs', {input: {...INPUT, load: LOAD}, sample: $('i-sample').value.trim(), settings: s});
    PREFILL = null;
    location.hash = '#run=' + encodeURIComponent(r.id);
  } catch (ex) { fail(ex.message); }
  finally { $('b-start').disabled = false; }
}

async function startFrom(rid) {
  try {
    const r = await api('/api/runs/' + encodeURIComponent(rid));
    const j = r.job || {};
    if (!j.input) throw new Error('This analysis has no saved settings.');
    INPUT = j.input.upload ? {upload: j.input.upload} : {path: j.input.path};
    LOAD = j.input.load || {};
    PREFILL = {...(j.settings || {}), __sample: j.sample};
    $('new').scrollIntoView({block: 'start'});
    await inspect();
  } catch (e) { pickError('Could not reopen that scan: ' + e.message); }
}

// ---------------------------------------------------------------- browsing this computer
let brCur = null;
async function browse(path) {
  try {
    const d = await api('/api/browse?path=' + encodeURIComponent(path || ''));
    brCur = d; store.set('browse', d.path);
    $('br-path').value = d.path;
    const ul = $('br-list'); ul.replaceChildren();
    const item = (label, kind, fn, extra) => ul.append(el('li', {}, el('button', {type: 'button', onclick: fn},
      el('span', {'aria-hidden': 'true', text: kind === 'folder' || kind === 'up' ? '📁' : kind === 'volume' ? '🧊' : '🖼'}), el('span', {text: label}), extra ? el('span', {class: 'k', text: extra}) : null)));
    if (d.parent) item('.. (up one folder)', 'up', () => browse(d.parent));
    else if (d.roots.length > 1) for (const r of d.roots) item(r, 'folder', () => browse(r));
    for (const x of d.entries) {
      const p = d.path.replace(/[\\/]+$/, '') + d.sep + x.name;
      if (x.kind === 'folder') item(x.name, 'folder', () => browse(p));
      else if (x.kind === 'volume') item(x.name, 'volume', () => useLocal(p), fmtBytes(x.bytes));
      else item(x.name, 'image', () => useLocal(d.path), fmtBytes(x.bytes));
    }
    if (d.n_images > 3) ul.append(el('li', {class: 'note', style: 'padding:6px 12px', text: '… and ' + nf(d.n_images - 3) + ' more images'}));
    const b = $('br-use');
    b.disabled = d.n_images < 2;
    b.textContent = d.n_images >= 2 ? 'Use this folder (' + nf(d.n_images) + ' images)' : 'Use this folder of slices';
  } catch (e) { $('br-hint').textContent = e.message; }
}
function useLocal(path) { $('browse').close(); PREFILL = null; LOAD = {}; INPUT = {path}; inspect(); }

// ---------------------------------------------------------------- list of analyses
let runsTimer = null;
async function loadRuns() {
  clearTimeout(runsTimer);
  let data;
  try { data = await api('/api/runs'); } catch (e) { $('runs').replaceChildren(el('p', {class: 'err', text: 'Could not list the analyses: ' + e.message})); return; }
  const box = $('runs'); box.replaceChildren();
  $('runs-empty').hidden = data.runs.length > 0;
  let active = false;
  for (const r of data.runs) {
    const R = r.result || {}, live = r.state === 'running' || r.state === 'queued';
    active ||= live;
    const stateTxt = {done: 'done', running: 'running', queued: 'waiting' + (r.queue_position ? ' (' + r.queue_position + ' in line)' : ''), failed: 'failed', cancelled: 'stopped', interrupted: 'interrupted', missing: 'folder missing'}[r.state] || r.state;
    const name = r.state === 'done' ? el('a', {href: '/view?run=' + encodeURIComponent(r.id), text: r.sample}) : el('a', {href: '#run=' + encodeURIComponent(r.id), text: r.sample});
    const nums = el('div', {class: 'nums'});
    if (r.state === 'done' && R.total_percent != null) {
      nums.append(el('span', {}, el('b', {text: pct(R.total_percent)}), ' total'), el('span', {class: 'o'}, el('b', {text: pct(R.open_percent)}), ' open'), el('span', {class: 'c'}, el('b', {text: pct(R.closed_percent)}), ' closed'));
    } else if (r.error) nums.append(el('span', {class: 'note', text: r.error.length > 140 ? r.error.slice(0, 140) + '…' : r.error}));
    const act = el('div', {class: 'act'});
    if (r.state === 'done') act.append(el('a', {class: 'btn primary', href: '/view?run=' + encodeURIComponent(r.id), text: 'Open'}));
    else if (r.state !== 'done') act.append(el('a', {class: 'btn', href: '#run=' + encodeURIComponent(r.id), text: live ? 'Progress' : 'Details'}));
    if (!r.external && !live) act.append(el('a', {class: 'btn', href: '#new?from=' + encodeURIComponent(r.id), text: 'Run again'}));
    if (!live) act.append(el('button', {type: 'button', class: 'quiet', onclick: () => delRun(r), text: 'Delete'}));
    box.append(el('div', {class: 'run'},
      el('div', {}, el('div', {class: 'nm'}, name), el('div', {class: 'sub'}, el('span', {class: 'badge ' + r.state, text: stateTxt}), el('span', {text: fmtWhen(r.created)}),
        R.voxel_size_um ? el('span', {text: niceVs(R.voxel_size_um) + ' µm voxels'}) : null, r.external ? el('span', {text: 'results folder added with --open'}) : null)),
      nums, act));
  }
  if (active) runsTimer = setTimeout(loadRuns, 3000);
}
async function delRun(r) {
  const txt = r.external ? 'The app forgets this results folder. The folder itself stays where it is.' :
    'This deletes the results of “' + r.sample + '” and, if no other analysis uses it, the copy of the scan in tabpore’s folder. Scans analysed where they are stay untouched.';
  if (!(await confirmBox('Delete this analysis?', txt, 'Delete'))) return;
  try { await post('/api/runs/' + encodeURIComponent(r.id) + '/delete'); } catch (e) { alert(e.message); }
  loadRuns();
}

// ---------------------------------------------------------------- progress of one analysis
const PLAN = [['Loading volume', 'Reading the scan'], ['1/6', 'Removing noise'], ['2/6', 'Choosing the grey-value threshold'],
  ['3/6', 'Finding the tablet and its pores'], ['4/6', 'Measuring porosity'], ['5/6', 'Measuring pore sizes'],
  ['6/6', 'Tracing the water channels'], ['Writing outputs', 'Writing the results'], ['Preparing the viewer', 'Preparing the viewer']];
let runTimer = null, runId = null, lastState = null;
function stopRunPoll() { clearTimeout(runTimer); runTimer = null; runId = null; }
async function showRun(rid) {
  if (runId !== rid) { lastState = null; $('r-log').textContent = ''; }
  runId = rid;
  $('v-home').hidden = true; $('v-run').hidden = false;
  clearTimeout(runTimer);
  let r;
  try { r = await api('/api/runs/' + encodeURIComponent(rid)); }
  catch (e) { $('r-title').textContent = 'Analysis not found'; $('r-sub').textContent = e.message; return; }
  if (runId !== rid) return;
  const st = r.status || {}, job = r.job || {}, set = job.settings || {}, now = r.now;
  document.title = r.sample + ' · tabpore';
  $('r-title').textContent = r.sample;
  $('r-sub').textContent = (r.input || '') + (set.voxel_size_um ? ' · ' + niceVs(set.voxel_size_um) + ' µm voxels' : '');
  const label = {done: 'Finished', running: 'Running', queued: 'Waiting for the analysis before it' + (r.queue_position > 1 ? ' (' + r.queue_position + ' in line)' : ''), failed: 'Failed', cancelled: 'Stopped', interrupted: 'Interrupted'}[r.state] || r.state;
  $('r-badge').replaceChildren(el('span', {class: 'badge ' + r.state, text: label}));
  const t0 = st.started, t1 = st.finished || (r.state === 'running' ? now : null);
  $('r-time').textContent = t0 && t1 ? (r.state === 'running' ? 'running for ' : 'took ') + fmtDur(t1 - t0) : '';
  // steps: the planned ones, ticked as they finish
  const steps = st.steps || [], ol = $('r-steps');
  ol.replaceChildren();
  const lowmem = st.mode && st.mode.startsWith('low');
  for (const [key, name] of PLAN) {
    const s = [...steps].reverse().find(x => x.name.startsWith(key));
    if (!s) {
      if (key === 'Loading volume' && (lowmem || steps.some(x => x.name.startsWith('1/6')))) continue;
      if (key === '5/6' && set.psd === false) continue;
      if (key === '6/6' && set.network === false) continue;
    }
    const isNow = s && !s.end && r.state === 'running', isDone = s && s.end;
    const ic = el('span', {class: 'ic', 'aria-hidden': 'true', text: isDone ? '✓' : ''});
    ol.append(el('li', {class: isDone ? 'done' : isNow ? 'now' : ''}, ic, el('span', {text: name + (isNow ? '…' : '')}),
      el('span', {text: isDone ? fmtDur(s.end - s.start) : isNow ? fmtDur(now - s.start) : ''})));
  }
  const err = $('r-err');
  err.hidden = !r.error || r.state === 'done';
  err.textContent = r.error || '';
  const w = (st.warnings || []).filter(Boolean);
  $('r-warn').hidden = !w.length;
  $('r-warn').replaceChildren(el('b', {text: 'Warnings'}), el('ul', {style: 'margin:6px 0 0;padding-left:1.2em'}, ...w.map(x => el('li', {text: x}))));
  const open = $('r-open');
  open.hidden = r.state !== 'done';
  open.textContent = r.viewer ? 'Open the results' : 'See the files';
  open.href = '/view?run=' + encodeURIComponent(rid);
  $('r-cancel').hidden = !(r.state === 'running' || r.state === 'queued');
  $('r-again').hidden = r.state === 'running' || r.state === 'queued' || r.external;
  if (r.log_tail && $('r-log').textContent !== r.log_tail) { $('r-log').textContent = r.log_tail; }
  if (r.state === 'done' && lastState && lastState !== 'done') { location.href = open.href; return; }
  lastState = r.state;
  if (r.state === 'running' || r.state === 'queued') runTimer = setTimeout(() => showRun(rid), 1000);
}

// ---------------------------------------------------------------- start-up
function route() {
  const h = location.hash;
  const m = h.match(/^#run=(.+)$/);
  if (m) { showRun(decodeURIComponent(m[1])); return; }
  stopRunPoll();
  document.title = 'tabpore';
  $('v-run').hidden = true; $('v-home').hidden = false;
  const f = h.match(/^#new\?from=(.+)$/);
  if (f) { history.replaceState(null, '', '#new'); startFrom(decodeURIComponent(f[1])); }
  else if (h === '#new') $('new').scrollIntoView({block: 'start'});
  else if (h === '#analyses') $('analyses').scrollIntoView({block: 'start'});
  loadRuns();
}

(async () => {
  try { INFO = await api('/api/info'); }
  catch (e) { document.body.prepend(el('p', {class: 'err', style: 'margin:16px', text: 'The app could not start: ' + e.message})); return; }
  $('ver').textContent = 'v' + INFO.version;
  if (!INFO.plotly) { const c = document.querySelector('[data-k=html]'); c.disabled = true; c.parentElement.append(el('small', {text: '(needs plotly: pip install plotly)'})); }
  $('ws-note').textContent = 'Results are kept in ' + INFO.workspace;
  route();
})();
window.addEventListener('hashchange', route);

$('b-files').onclick = () => $('f-files').click();
$('b-folder').onclick = () => $('f-folder').click();
$('f-files').onchange = e => { const fs = [...e.target.files].map(f => ({file: f, path: f.name})); e.target.value = ''; uploadFiles(fs); };
$('f-folder').onchange = e => { const fs = [...e.target.files].map(f => ({file: f, path: f.webkitRelativePath || f.name})); e.target.value = ''; uploadFiles(fs); };
$('b-local').onclick = () => { $('br-hint').textContent = 'Open the folder that holds the slice images, or pick a volume file.'; browse(store.get('browse') || ''); $('browse').showModal(); };
$('br-x').onclick = $('br-cancel').onclick = () => $('browse').close();
$('br-go').onclick = () => browse($('br-path').value);
$('br-path').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); browse($('br-path').value); } };
$('br-use').onclick = () => brCur && useLocal(brCur.path);
$('upl-cancel').onclick = () => uploadAbort && uploadAbort();
$('r-go').onclick = rawGo;
$('r-back').onclick = resetPick;
$('s-change').onclick = resetPick;
$('setup').onsubmit = start;
$('i-thr').onchange = () => { $('l-thrv').hidden = $('i-thr').value !== 'manual'; };
for (const k of ['bin_factor', 'low_memory']) document.querySelector('[data-k=' + k + ']').addEventListener('change', estimate);
$('i-z0').onchange = e => setCrop('bot', +e.target.value);
$('i-z1').onchange = e => setCrop('top', +e.target.value);
dragHandle($('hl-top'), 'top'); dragHandle($('hl-bot'), 'bot');
$('r-cancel').onclick = async () => {
  if (!(await confirmBox('Stop this analysis?', 'The results so far are discarded. The scan stays, so you can run it again.', 'Stop'))) return;
  try { await post('/api/runs/' + encodeURIComponent(runId) + '/cancel'); } catch (e) { alert(e.message); }
  showRun(runId);
};
$('r-again').onclick = () => { location.hash = '#new?from=' + encodeURIComponent(runId); };
const drop = $('drop');
for (const ev of ['dragenter', 'dragover']) drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('over'); });
for (const ev of ['dragleave', 'drop']) drop.addEventListener(ev, () => drop.classList.remove('over'));
drop.addEventListener('drop', async e => { e.preventDefault(); try { uploadFiles(await filesFromDrop(e.dataTransfer)); } catch (ex) { pickError('Could not read what was dropped: ' + ex.message); } });

'use strict';
// ASD Tablet Disintegration Simulator — interactive workbench, literature-band sliders,
// Three.js 3D cutaway voxel preview, kinetics chart, knock-out mechanism ranking & OAT sensitivity.
{
const $ = id => document.getElementById(id);

// ---------------------------------------------------------------- Theme toggle (shared with tabpore)
const MOON_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
const SUN_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>';
function syncThemeButtons() {
  const dark = document.documentElement.classList.contains('dark');
  for (const b of document.querySelectorAll('[data-theme-toggle]')) {
    b.innerHTML = (dark ? SUN_SVG : MOON_SVG) + '<span>' + (dark ? 'Light' : 'Dark') + '</span>';
  }
}
syncThemeButtons();
for (const b of document.querySelectorAll('[data-theme-toggle]')) {
  b.onclick = () => {
    const dark = document.documentElement.classList.toggle('dark');
    try { localStorage.setItem('tabpore.theme', dark ? 'dark' : 'light'); } catch {}
    syncThemeButtons();
    if (STATE.result) drawKinetics();
  };
}

let toastTimer;
function toast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
}

const ROLE_COLORS = {
  asd_polymer: '#9333EA',
  filler_insoluble: '#2563EB',
  filler_soluble: '#06B6D4',
  disintegrant: '#EA580C',
  salt_kosmotropic: '#10B981',
  salt_effervescent: '#14B8A6',
  salt_chaotropic: '#64748B',
  lubricant: '#475569',
};

const ROLE_LABELS = {
  asd_polymer: 'ASD polymer',
  filler_insoluble: 'Insoluble filler',
  filler_soluble: 'Soluble filler',
  disintegrant: 'Disintegrant',
  salt_kosmotropic: 'Kosmotropic salt',
  salt_effervescent: 'Effervescent salt',
  salt_chaotropic: 'Chaotropic salt',
  lubricant: 'Lubricant',
};

// ---------------------------------------------------------------- App State
const STATE = {
  schema: null,
  sourceKey: 'exemplar_scan_a', // exemplar_scan_a | exemplar_scan_b | run:<id>
  runId: null,
  exemplarId: 'exemplar_scan_a',
  title: '',
  seed: 42,
  structure: null,
  formulation: [],
  medium: null,
  endpoint: { mode: 'fragment_mm', max_fragment_mm: 2.0, detached_pct: 90.0 },
  params: {},
  defaults: {},
  result: null,
  pinned: [], // array of { id, label, result }
  tNorm: 0.14, // 0..1 fraction along t_horizon
  playing: false,
  speed: 1,
  cutaway: true,
  openInfoKey: null,
  // Draft state inside setup modal
  draft: null,
};

async function apiGet(url) {
  const r = await fetch(url, { credentials: 'same-origin' });
  if (!r.ok) {
    const txt = await r.text().catch(() => '');
    throw new Error(`${url}: HTTP ${r.status}${txt ? ' · ' + txt.slice(0, 120) : ''}`);
  }
  return r.json();
}
async function apiPost(url, body) {
  const r = await fetch(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    const txt = await r.text().catch(() => '');
    throw new Error(`${url}: HTTP ${r.status}${txt ? ' · ' + txt.slice(0, 120) : ''}`);
  }
  return r.json();
}

function fmtNum(v, step) {
  if (step >= 1) return String(Math.round(v));
  if (step >= 0.1) return Number(v).toFixed(1);
  return Number(v).toFixed(2);
}

function isOutOfBand(p, val) {
  if (!p.lit_range) return false;
  if (p.zero_is_off && Math.abs(val) < 1e-9) return false;
  return val < p.lit_range[0] - 1e-9 || val > p.lit_range[1] + 1e-9;
}

function sliderTagHtml(p, val) {
  if (p.zero_is_off && Math.abs(val) < 1e-9) {
    return `<span class="sl-tag user">Off · lit ${p.lit_range[0]}–${p.lit_range[1]} ${p.unit}</span>`;
  }
  if (isOutOfBand(p, val)) {
    return `<span class="sl-tag oob">Outside literature range</span>`;
  }
  if (p.lit_range) {
    return `<span class="sl-tag lit">Lit: ${p.lit_range[0]}–${p.lit_range[1]} ${p.unit}</span>`;
  }
  return `<span class="sl-tag user">User input</span>`;
}

// ---------------------------------------------------------------- Source loading
function loadExemplar(exId) {
  const ex = STATE.schema.exemplars.find(e => e.id === exId) || STATE.schema.exemplars[0];
  STATE.sourceKey = ex.id;
  STATE.exemplarId = ex.id;
  STATE.runId = null;
  STATE.title = ex.name;
  STATE.structure = structuredClone(ex.structure);
  STATE.formulation = structuredClone(ex.formulation);
  STATE.medium = structuredClone(ex.medium);
  STATE.endpoint = structuredClone(ex.endpoint);
  STATE.defaults = {};
  for (const p of STATE.schema.parameters) STATE.defaults[p.key] = p.default;
  Object.assign(STATE.defaults, ex.parameter_overrides || {});
  STATE.params = structuredClone(STATE.defaults);
  $('scan-switch').value = STATE.sourceKey;
}

function loadTabporeRun(rid) {
  const run = STATE.schema.ct_runs.find(r => r.id === rid);
  if (!run) {
    loadExemplar('exemplar_scan_a');
    return;
  }
  const ex = STATE.schema.exemplars[0];
  STATE.sourceKey = 'run:' + run.id;
  STATE.exemplarId = null;
  STATE.runId = run.id;
  STATE.title = run.sample + ' · CT disintegration';
  STATE.structure = structuredClone(run.structure);
  STATE.formulation = [
    { id: 'asd_hpmc', name: 'ASD · HPMC (25% DL)', role: 'asd_polymer', weight_pct: 66.0, true_density_g_cm3: 1.29, contact_angle_deg: 55.0, d10_um: 30, d50_um: 75, d90_um: 160 },
    { id: 'filler_mcc', name: 'MCC', role: 'filler_insoluble', weight_pct: 26.0, true_density_g_cm3: 1.56, contact_angle_deg: 42.0, d10_um: 40, d50_um: 100, d90_um: 190 },
    { id: 'disint_ccs', name: 'CCS', role: 'disintegrant', weight_pct: 4.0, true_density_g_cm3: 1.54, contact_angle_deg: 35.0, d10_um: 18, d50_um: 45, d90_um: 110 },
    { id: 'salt_kcl', name: 'KCl', role: 'salt_kosmotropic', weight_pct: 3.0, true_density_g_cm3: 1.98, contact_angle_deg: 25.0, d10_um: 20, d50_um: 65, d90_um: 150 },
    { id: 'lub_mgst', name: 'MgSt', role: 'lubricant', weight_pct: 1.0, true_density_g_cm3: 1.09, contact_angle_deg: 110.0, d10_um: 3, d50_um: 8, d90_um: 18 },
  ];
  STATE.medium = structuredClone(ex.medium);
  STATE.endpoint = structuredClone(ex.endpoint);
  STATE.defaults = {};
  for (const p of STATE.schema.parameters) STATE.defaults[p.key] = p.default;
  STATE.defaults.dry_tensile_mpa = run.structure.dry_tensile_mpa || 1.2;
  STATE.params = structuredClone(STATE.defaults);
  $('scan-switch').value = STATE.sourceKey;
}

function populateScanSwitch() {
  const sel = $('scan-switch');
  sel.innerHTML = '';
  const gEx = document.createElement('optgroup');
  gEx.label = 'Validation exemplars (Ghanizadeh Tabriz 2023)';
  for (const ex of STATE.schema.exemplars) {
    const o = document.createElement('option');
    o.value = ex.id;
    o.textContent = ex.short_name;
    gEx.appendChild(o);
  }
  sel.appendChild(gEx);

  if (STATE.schema.ct_runs.length) {
    const gCt = document.createElement('optgroup');
    gCt.label = 'Completed tabpore micro-CT scans';
    for (const r of STATE.schema.ct_runs) {
      const o = document.createElement('option');
      o.value = 'run:' + r.id;
      o.textContent = r.sample + ' (ε_open ' + r.structure.open_porosity_pct + '%)';
      gCt.appendChild(o);
    }
    sel.appendChild(gCt);
  }
}

// ---------------------------------------------------------------- Parameter Sliders Renderer
function renderSliders() {
  const wrap = $('params-container');
  wrap.innerHTML = '';
  const byGroup = new Map();
  for (const p of STATE.schema.parameters) {
    if (!byGroup.has(p.group)) byGroup.set(p.group, []);
    byGroup.get(p.group).push(p);
  }

  for (const grp of STATE.schema.groups) {
    const list = byGroup.get(grp.id) || [];
    if (!list.length) continue;
    const sec = document.createElement('div');
    sec.className = 'p-group';
    sec.innerHTML = `<div class="p-group-h"><h3>${grp.title}</h3><span>${grp.subtitle}</span></div>`;

    for (const p of list) {
      const val = STATE.params[p.key];
      const def = STATE.defaults[p.key] ?? p.default;
      const span = p.max - p.min || 1;
      const defPct = Math.max(0, Math.min(100, ((def - p.min) / span) * 100));
      let bandHtml = '';
      if (p.lit_range) {
        const loPct = Math.max(0, Math.min(100, ((p.lit_range[0] - p.min) / span) * 100));
        const hiPct = Math.max(0, Math.min(100, ((p.lit_range[1] - p.min) / span) * 100));
        bandHtml = `<div class="sl-lit-band" style="left:${loPct}%;width:${Math.max(1, hiPct - loPct)}%"></div>`;
      }
      const isOob = isOutOfBand(p, val);
      const tagHtml = sliderTagHtml(p, val);

      const item = document.createElement('div');
      item.className = 'sl-item';
      item.dataset.key = p.key;
      item.innerHTML = `
        <div class="sl-top">
          <span class="sl-lbl">
            <span>${p.label}</span>
            <span class="sym">${p.symbol}</span>
            <button type="button" class="info-btn${STATE.openInfoKey === p.key ? ' open' : ''}" data-info="${p.key}" aria-label="Guidance for ${p.label}">i</button>
          </span>
          <span class="sl-val${isOob ? ' oob' : ''}" id="val-${p.key}">${fmtNum(val, p.step)} ${p.unit}</span>
        </div>
        <div class="sl-track-wrap">
          <div class="sl-base-track"></div>
          ${bandHtml}
          <div class="sl-def-tick" style="left:${defPct}%" title="Default: ${fmtNum(def, p.step)} ${p.unit}"></div>
          <input type="range" class="asd-slider${isOob ? ' oob' : ''}" id="sl-${p.key}" min="${p.min}" max="${p.max}" step="${p.step}" value="${val}" aria-label="${p.label}">
        </div>
        <div class="sl-foot">
          <span>${p.min}–${p.max} ${p.unit}</span>
          <span id="tag-${p.key}">${tagHtml}</span>
        </div>
        <div class="sl-info-box" id="info-${p.key}" ${STATE.openInfoKey === p.key ? '' : 'hidden'}>
          <div>${p.guidance}</div>
          <div class="cit">Source: ${p.citation}</div>
        </div>
      `;
      sec.appendChild(item);

      const input = item.querySelector('input');
      input.addEventListener('input', () => {
        const nv = parseFloat(input.value);
        STATE.params[p.key] = nv;
        updateSingleSliderDecor(p, nv);
        schedulePreview();
      });
      const ibtn = item.querySelector('[data-info]');
      ibtn.addEventListener('click', () => {
        const box = $('info-' + p.key);
        const nowOpen = box.hidden;
        for (const b of wrap.querySelectorAll('.sl-info-box')) b.hidden = true;
        for (const b of wrap.querySelectorAll('.info-btn')) b.classList.remove('open');
        if (nowOpen) {
          box.hidden = false;
          ibtn.classList.add('open');
          STATE.openInfoKey = p.key;
        } else {
          STATE.openInfoKey = null;
        }
      });
    }
    wrap.appendChild(sec);
  }
}

function updateSingleSliderDecor(p, nv) {
  const valEl = $('val-' + p.key);
  const tagEl = $('tag-' + p.key);
  const slEl = $('sl-' + p.key);
  const isOob = isOutOfBand(p, nv);
  valEl.textContent = `${fmtNum(nv, p.step)} ${p.unit}`;
  valEl.classList.toggle('oob', isOob);
  slEl.classList.toggle('oob', isOob);
  tagEl.innerHTML = sliderTagHtml(p, nv);
}

// ---------------------------------------------------------------- Preview evaluation loop
let evalTimer;
function schedulePreview() {
  clearTimeout(evalTimer);
  evalTimer = setTimeout(runPreview, 65);
}

async function runPreview() {
  const payload = {
    exemplar_id: STATE.exemplarId,
    run_id: STATE.runId,
    structure: STATE.structure,
    formulation: STATE.formulation,
    medium: STATE.medium,
    endpoint: STATE.endpoint,
    params: STATE.params,
  };
  try {
    const res = await apiPost('/api/asd/preview', payload);
    STATE.result = res;
    renderAll();
  } catch (err) {
    toast('Preview error: ' + err.message);
  }
}

// ---------------------------------------------------------------- Render Results
function renderAll() {
  const R = STATE.result;
  if (!R) return;

  // Header
  $('wb-title').textContent = STATE.title;
  const st = R.structure;
  const med = R.medium;
  $('wb-meta').innerHTML = [
    `<span>${st.source_label}</span>`,
    `<span>${st.voxel_size_um} µm voxel</span>`,
    `<span>RVE ${st.rve_voxels || 160}³</span>`,
    `<span>seed ${STATE.seed}</span>`,
    `<span>${med.temp_c} °C · pH ${med.ph}</span>`,
    `<span>${R.endpoint.mode === 'fragment_mm' ? 'Endpoint ≤ ' + R.endpoint.max_fragment_mm + ' mm' : 'Endpoint ' + R.endpoint.detached_pct + '% detached'}</span>`,
  ].join('<span>·</span>');

  // Out-of-band counter
  const oob = R.out_of_band || [];
  $('oob-count').textContent = oob.length
    ? `${oob.length} slider${oob.length > 1 ? 's' : ''} outside literature range`
    : 'All range-checked sliders within literature bands';
  $('oob-count').style.color = oob.length ? 'var(--warn-ic)' : 'var(--mute)';

  // Mini formulation card
  renderMiniFormulation(R);

  // PRIMARY: Mechanism / Bottleneck ranking
  renderRanking(R);

  // SECONDARY: Predicted time & dimensionless diagnostics
  renderTimeAndDiagnostics(R);

  // TERTIARY: OAT Lever sensitivity tornado
  renderTornado(R);

  // Kinetics SVG chart
  drawKinetics();

  // 3D Stage update
  sync3DFromResult(R);

  // Pinned comparison table
  renderComparison();
}

function renderMiniFormulation(R) {
  const eff = R.effective_formulation || [];
  const list = $('mini-form-list');
  list.innerHTML = '';
  for (const row of eff) {
    const col = ROLE_COLORS[row.role] || '#64748B';
    const d = document.createElement('div');
    d.className = 'mini-form-row';
    d.innerHTML = `
      <span class="name"><i class="dot" style="background:${col}"></i>${row.name}</span>
      <span class="vals">${row.weight_norm_pct.toFixed(1)}% <span>→ ${row.volume_pct.toFixed(1)}% v/v</span></span>
    `;
    list.appendChild(d);
  }
  const bars = $('mini-wv-bars');
  const wSegs = eff.map(r => `<i style="width:${r.weight_norm_pct}%;background:${ROLE_COLORS[r.role] || '#64748B'}" title="${r.name}: ${r.weight_norm_pct}% w/w"></i>`).join('');
  const vSegs = eff.map(r => `<i style="width:${r.volume_pct}%;background:${ROLE_COLORS[r.role] || '#64748B'}" title="${r.name}: ${r.volume_pct}% v/v"></i>`).join('');
  bars.innerHTML = `
    <div class="wv-row"><span>w%</span><div class="wv-track">${wSegs}</div></div>
    <div class="wv-row"><span>v%</span><div class="wv-track">${vSegs}</div></div>
  `;

  const diag = R.diagnostics;
  const chip = $('mini-perc');
  chip.className = 'perc-chip ' + (diag.asd_percolating ? 'warn' : 'ok');
  chip.textContent = diag.asd_percolating
    ? `ASD percolating (φ ${diag.asd_volume_fraction.toFixed(2)} ≥ ${diag.percolation_pc.toFixed(2)})`
    : `Non-percolating (φ ${diag.asd_volume_fraction.toFixed(2)} < ${diag.percolation_pc.toFixed(2)})`;

  const st = R.structure;
  $('mini-ct-line').textContent =
    `CT open ε ${st.open_porosity_pct}% (total ${st.total_porosity_pct}%) · R_e ${st.effective_radius_um} µm · τ ${st.tortuosity} · Ø ${st.diameter_mm}×${st.thickness_mm} mm`;
}

function renderRanking(R) {
  const wrap = $('rank-list');
  wrap.innerHTML = '';
  const baseRes = STATE.pinned.length ? STATE.pinned[0].result : null;
  const baseMap = {};
  if (baseRes) {
    for (const b of baseRes.bottlenecks) baseMap[b.id] = b.share_pct;
  }

  R.bottlenecks.forEach((b, idx) => {
    const row = document.createElement('div');
    row.className = 'rank-row';
    let deltaHtml = '';
    if (baseRes && baseMap[b.id] != null) {
      const d = b.share_pct - baseMap[b.id];
      if (d !== 0) {
        deltaHtml = `<span class="rank-delta ${d > 0 ? 'up' : 'dn'}">${d > 0 ? '+' : ''}${d} pp</span>`;
      }
    }
    row.innerHTML = `
      <div class="rank-row-top">
        <span class="rank-title"><span class="num">${idx + 1}.</span>${b.title}</span>
        <span class="rank-pct">
          ${b.dominant ? '<span class="dom-pill">dominant</span>' : ''}
          ${deltaHtml}
          <span>${b.share_pct}%</span>
        </span>
      </div>
      <div class="rank-bar"><i style="width:${b.share_pct}%;background:${b.color}"></i></div>
      <div class="rank-desc">${b.description}</div>
    `;
    wrap.appendChild(row);
  });
}

function renderTimeAndDiagnostics(R) {
  const pt = R.predicted_time;
  const rg = R.regime;
  const pill = $('regime-pill');
  pill.className = 'regime-pill ' + rg.tone;
  pill.textContent = rg.label;

  $('pred-time').textContent = `~ ${pt.median_min} min`;
  $('pred-range').textContent = `(${pt.low_min}–${pt.high_min} min)`;

  const d = R.diagnostics;
  const gwPct = Math.min(100, (d.gel_wick_ratio / 3.0) * 100);
  const smPct = Math.min(100, (d.stress_margin / 2.0) * 100);
  const percPct = Math.min(100, d.asd_volume_fraction * 100);

  $('diag-grid').innerHTML = `
    <div class="diag-row">
      <span class="dl">Gelation / Wicking ratio (G/W)</span>
      <span class="dv">${d.gel_wick_ratio.toFixed(2)} ${d.gel_wick_ratio >= 1 ? '(gel wins)' : '(wicking wins)'}</span>
      <div class="diag-meter"><i style="width:${gwPct}%;background:${d.gel_wick_ratio >= 1 ? '#9333EA' : '#0284C7'}"></i></div>
    </div>
    <div class="diag-row">
      <span class="dl">Swelling / Wet cohesion margin</span>
      <span class="dv">${d.stress_margin.toFixed(2)}× ${d.stress_margin >= 1 ? '(fractures)' : '(sub-critical)'}</span>
      <div class="diag-meter"><i style="width:${smPct}%;background:${d.stress_margin >= 1 ? '#059669' : '#EA580C'}"></i></div>
    </div>
    <div class="diag-row">
      <span class="dl">ASD volume fraction vs p_c (${d.percolation_pc.toFixed(2)})</span>
      <span class="dv">φ = ${d.asd_volume_fraction.toFixed(2)} · m = ${d.wetting_exponent_m.toFixed(2)}</span>
      <div class="diag-meter"><i style="width:${percPct}%;background:${d.asd_percolating ? '#D97706' : '#059669'}"></i></div>
    </div>
  `;
}

function renderTornado(R) {
  const wrap = $('tornado');
  wrap.innerHTML = '';
  const items = R.sensitivity || [];
  const maxAbs = Math.max(0.5, ...items.map(r => Math.max(Math.abs(r.delta_fast_min), Math.abs(r.delta_slow_min))));

  for (const r of items) {
    const fastW = (Math.abs(r.delta_fast_min) / maxAbs) * 50;
    const slowW = (Math.abs(r.delta_slow_min) / maxAbs) * 50;
    const row = document.createElement('div');
    row.className = 't-row';
    row.innerHTML = `
      <span class="t-lbl" title="${r.label}">${r.label}</span>
      <div class="t-track">
        <div class="t-mid"></div>
        ${fastW > 0.3 ? `<div class="t-fast" style="left:${50 - fastW}%;width:${fastW}%"></div>` : ''}
        ${slowW > 0.3 ? `<div class="t-slow" style="left:50%;width:${slowW}%"></div>` : ''}
      </div>
      <span class="t-num">${r.delta_fast_min < 0 ? r.delta_fast_min.toFixed(1) : '0'} / +${r.delta_slow_min.toFixed(1)}</span>
    `;
    wrap.appendChild(row);
  }
}

// ---------------------------------------------------------------- Kinetics SVG Chart
function drawKinetics() {
  const svg = $('kin-svg');
  const R = STATE.result;
  if (!R) return;
  const K = R.kinetics;
  const W = 680, H = 215, ML = 42, MR = 16, MT = 12, MB = 28;
  const PW = W - ML - MR, PH = H - MT - MB;
  const tMax = K.t_horizon_s || 1800;

  const xOf = t => ML + (t / tMax) * PW;
  const yOf = p => MT + (1 - Math.max(0, Math.min(100, p)) / 100) * PH;
  const pathOf = (ts, ys) => ts.map((t, i) => (i ? 'L' : 'M') + xOf(t).toFixed(1) + ',' + yOf(ys[i]).toFixed(1)).join(' ');

  let out = '';
  // Grid lines
  for (const pct of [0, 25, 50, 75, 100]) {
    const y = yOf(pct);
    out += `<line class="grid" x1="${ML}" y1="${y}" x2="${W - MR}" y2="${y}"/>`;
    out += `<text x="${ML - 6}" y="${y + 3}" text-anchor="end" font-size="10">${pct}%</text>`;
  }
  const nTicks = 6;
  for (let i = 0; i <= nTicks; i++) {
    const t = (tMax * i) / nTicks;
    const x = xOf(t);
    out += `<line class="grid" x1="${x}" y1="${MT}" x2="${x}" y2="${MT + PH}" stroke-opacity="0.45"/>`;
    const lbl = t >= 120 ? (t / 60).toFixed(0) + 'm' : Math.round(t) + 's';
    out += `<text x="${x}" y="${H - 8}" text-anchor="middle" font-size="10">${lbl}</text>`;
  }
  out += `<line class="axis" x1="${ML}" y1="${MT + PH}" x2="${W - MR}" y2="${MT + PH}"/>`;

  // Optional pinned baseline dashed overlay (disintegrated mass + gel-blocked)
  const basePin = STATE.pinned.length ? STATE.pinned[0].result : null;
  $('leg-base').hidden = !basePin;
  if (basePin) {
    const BK = basePin.kinetics;
    out += `<path d="${pathOf(BK.t_s, BK.disintegrated_mass_pct)}" fill="none" stroke="#1D4ED8" stroke-width="1.6" stroke-dasharray="5 4" opacity="0.55"/>`;
    out += `<path d="${pathOf(BK.t_s, BK.gel_blocked_pct)}" fill="none" stroke="#9333EA" stroke-width="1.4" stroke-dasharray="5 4" opacity="0.45"/>`;
  }

  // Active curves
  out += `<path d="${pathOf(K.t_s, K.water_uptake_pct)}" fill="none" stroke="#06B6D4" stroke-width="2.1"/>`;
  out += `<path d="${pathOf(K.t_s, K.gel_blocked_pct)}" fill="none" stroke="#9333EA" stroke-width="2.1"/>`;
  out += `<path d="${pathOf(K.t_s, K.disintegrant_force_pct)}" fill="none" stroke="#EA580C" stroke-width="1.9"/>`;
  out += `<path d="${pathOf(K.t_s, K.disintegrated_mass_pct)}" fill="none" stroke="#1D4ED8" stroke-width="2.4"/>`;

  // Synced vertical cursor for current scrubber time
  const tCur = STATE.tNorm * tMax;
  const cx = xOf(tCur);
  out += `<line id="kin-cursor" x1="${cx}" y1="${MT}" x2="${cx}" y2="${MT + PH}" stroke="var(--ink-strong)" stroke-width="1.5" stroke-dasharray="3 3"/>`;
  svg.innerHTML = out;
}

// Click/drag on kinetics SVG scrubs the 3D view
(function bindKineticsScrub() {
  const svg = $('kin-svg');
  let dragging = false;
  function pick(e) {
    const rect = svg.getBoundingClientRect();
    const rx = ((e.clientX - rect.left) / rect.width) * 680;
    const norm = Math.max(0, Math.min(1, (rx - 42) / (680 - 42 - 16)));
    setScrubNorm(norm);
  }
  svg.addEventListener('pointerdown', e => { dragging = true; svg.setPointerCapture(e.pointerId); pick(e); });
  svg.addEventListener('pointermove', e => { if (dragging) pick(e); });
  svg.addEventListener('pointerup', () => { dragging = false; });
})();

// ---------------------------------------------------------------- Three.js 3D Cutaway Voxel Tablet
const GL = {
  ready: false,
  scene: null,
  camera: null,
  renderer: null,
  controls: null,
  mesh: null,
  shellMesh: null,
  voxels: [],
  dummy: null,
  color: null,
  lastAspect: null,
  lastPorosity: null,
};

function seededRng(seed) {
  let s = (seed >>> 0) || 42;
  return () => {
    s = (Math.imul(1664525, s) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function init3D() {
  if (!window.THREE) return;
  const canvas = $('asd-gl');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1.6, 0.1, 100);
  camera.position.set(2.35, 1.72, 2.45);

  const controls = new THREE.OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.minDistance = 1.4;
  controls.maxDistance = 6.5;

  scene.add(new THREE.AmbientLight(0xdbeafe, 0.72));
  const key = new THREE.DirectionalLight(0xffffff, 0.92);
  key.position.set(3.5, 5.2, 4.0);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x38bdf8, 0.35);
  rim.position.set(-4.0, -2.0, -3.0);
  scene.add(rim);

  GL.scene = scene;
  GL.camera = camera;
  GL.renderer = renderer;
  GL.controls = controls;
  GL.dummy = new THREE.Object3D();
  GL.color = new THREE.Color();
  GL.ready = true;

  const resize = () => {
    const box = canvas.parentElement.getBoundingClientRect();
    if (!box.width || !box.height) return;
    renderer.setSize(box.width, box.height, false);
    camera.aspect = box.width / box.height;
    camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(canvas.parentElement);
  resize();

  let lastTs = performance.now();
  function animate(now) {
    requestAnimationFrame(animate);
    const dt = Math.min(0.05, (now - lastTs) / 1000);
    lastTs = now;
    if (STATE.playing && STATE.result) {
      const next = STATE.tNorm + (dt * STATE.speed * 0.055);
      if (next >= 1) {
        setScrubNorm(1);
        setPlaying(false);
      } else {
        setScrubNorm(next);
      }
    }
    controls.update();
    renderer.render(scene, camera);
  }
  requestAnimationFrame(animate);
}

function buildTabletVoxels(aspect, openPorosity, seed) {
  if (!GL.ready) return;
  if (GL.mesh) { GL.scene.remove(GL.mesh); GL.mesh.geometry.dispose(); GL.mesh.material.dispose(); }
  if (GL.shellMesh) { GL.scene.remove(GL.shellMesh); GL.shellMesh.geometry.dispose(); GL.shellMesh.material.dispose(); }

  const rng = seededRng(seed);
  const R = 1.0;
  const H = Math.max(0.32, Math.min(0.84, aspect * 2.0));
  const nx = 32, ny = Math.max(10, Math.round(nx * (H / 2.0))), nz = 32;
  const dx = (2 * R) / nx;
  const dy = H / ny;

  const voxels = [];
  for (let iy = 0; iy < ny; iy++) {
    const y = -H / 2 + (iy + 0.5) * dy;
    const nyFrac = Math.abs(y) / (H / 2);
    for (let ix = 0; ix < nx; ix++) {
      const x = -R + (ix + 0.5) * dx;
      for (let iz = 0; iz < nz; iz++) {
        const z = -R + (iz + 0.5) * dx;
        const r = Math.hypot(x, z);
        const rMax = R * (1.0 - 0.045 * nyFrac * nyFrac);
        if (r > rMax) continue;

        // Smooth 3D micro-CT pore cavities (kept subtle so the tablet reads as a solid porous compact)
        const pNoise = 0.5 + 0.5 * (
          Math.sin(x * 8.4 + seed) * Math.cos(z * 7.8) * Math.cos(y * 10.5) * 0.65 +
          Math.sin((x - z) * 14.0) * 0.35
        );
        if (pNoise < openPorosity * 0.68) continue;

        const distSurf = Math.min(rMax - r, (H / 2) - Math.abs(y));
        const inCutOctant = x > 0.01 && z > 0.01 && y > -H * 0.25;
        // Cluster-based detachment mask so fragments peel off in realistic chunks rather than uniform dust
        const chunkNoise = 0.5 + 0.5 * Math.sin(x * 5.1 + y * 6.3 + seed) * Math.cos(z * 5.7 - y * 4.2);
        voxels.push({
          x, y, z,
          r,
          distSurf,
          inCutOctant,
          phaseRand: rng(),
          chunkNoise,
          driftDir: [
            x / (r + 0.08) + (rng() - 0.5) * 0.35,
            (y / (H * 0.5 + 0.08)) * 0.45 + (rng() - 0.5) * 0.35,
            z / (r + 0.08) + (rng() - 0.5) * 0.35,
          ],
          jitter: rng(),
        });
      }
    }
  }

  const geo = new THREE.BoxGeometry(dx * 1.01, dy * 1.01, dx * 1.01);
  const mat = new THREE.MeshStandardMaterial({ roughness: 0.65, metalness: 0.05 });
  const mesh = new THREE.InstancedMesh(geo, mat, voxels.length);
  mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  GL.scene.add(mesh);

  // Subtle translucent initial tablet envelope outline
  const cylGeo = new THREE.CylinderGeometry(R * 1.03, R * 1.03, H * 1.05, 48, 1, true);
  const cylMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.11, side: THREE.DoubleSide, depthWrite: false });
  const shellMesh = new THREE.Mesh(cylGeo, cylMat);
  GL.scene.add(shellMesh);

  GL.mesh = mesh;
  GL.shellMesh = shellMesh;
  GL.voxels = voxels;
  GL.lastAspect = aspect;
  GL.lastPorosity = openPorosity;
}

function update3DFrame() {
  if (!GL.ready || !GL.mesh || !STATE.result) return;
  const R = STATE.result;
  const vp = R.voxel_preview;
  const K = R.kinetics;
  const idx = Math.min(K.t_s.length - 1, Math.round(STATE.tNorm * (K.t_s.length - 1)));
  const tCur = K.t_s[idx];
  const wu = K.water_uptake_pct[idx] / 100;
  const gb = K.gel_blocked_pct[idx] / 100;
  const dm = K.disintegrated_mass_pct[idx] / 100;

  $('scrub-time').textContent = `t = ${Math.round(tCur)} s / ${Math.round(K.t_horizon_s)} s`;
  $('stage-hud').textContent =
    `t = ${Math.round(tCur)} s · Wetted ${Math.round(wu * 100)}% · Gel-sealed ${Math.round(gb * 100)}% · Detached ${Math.round(dm * 100)}%`;

  // Erosion/detachment shrinks the intact surface inward; gel rim sits on the outer wet boundary
  const erodeDepth = dm * 0.42;
  const gelThick = gb * 0.14;
  const wetThick = wu * 0.48;
  const disintFrac = vp.phi_disint;
  const dummy = GL.dummy;
  const col = GL.color;

  for (let i = 0; i < GL.voxels.length; i++) {
    const v = GL.voxels[i];
    if (STATE.cutaway && v.inCutOctant) {
      dummy.position.set(0, 0, 0);
      dummy.scale.set(0, 0, 0);
      dummy.updateMatrix();
      GL.mesh.setMatrixAt(i, dummy.matrix);
      continue;
    }

    const dEff = v.distSurf + (v.chunkNoise - 0.5) * 0.09;
    const isDisint = disintFrac > 0.002 && v.phaseRand < Math.min(0.24, disintFrac * 3.5);

    if (dm > 0.02 && dEff < erodeDepth) {
      // Most eroded outer voxels dissolve away; keep ~16% as crisp drifting detached fragments
      const depthPast = erodeDepth - dEff;
      if (v.jitter > 0.18 || depthPast > 0.24) {
        dummy.position.set(0, 0, 0);
        dummy.scale.set(0, 0, 0);
      } else {
        const prog = Math.min(1, depthPast / 0.24);
        const drift = 0.06 + prog * 0.34;
        const sc = Math.max(0.35, 1.0 - prog * 0.55);
        dummy.position.set(
          v.x + v.driftDir[0] * drift,
          v.y + v.driftDir[1] * drift,
          v.z + v.driftDir[2] * drift,
        );
        dummy.scale.set(sc, sc, sc);
        col.setHex(isDisint ? 0xf97316 : 0x60a5fa);
      }
    } else if (dEff < erodeDepth + gelThick && gb > 0.04) {
      // Hydrated polymer gel layer sealing the outer rim
      dummy.position.set(v.x, v.y, v.z);
      dummy.scale.set(1.04, 1.04, 1.04);
      col.setHex(isDisint ? 0xf97316 : 0xa855f7);
    } else if (dEff < erodeDepth + gelThick + wetThick) {
      // Wetted interior zone behind the gel shell
      const sc = isDisint ? 1.15 : 1.0;
      dummy.position.set(v.x, v.y, v.z);
      dummy.scale.set(sc, sc, sc);
      col.setHex(isDisint ? 0xf97316 : 0x06b6d4);
    } else {
      // Intact dry tablet core
      dummy.position.set(v.x, v.y, v.z);
      dummy.scale.set(1, 1, 1);
      col.setHex(0x94a3b8);
    }

    dummy.updateMatrix();
    GL.mesh.setMatrixAt(i, dummy.matrix);
    GL.mesh.setColorAt(i, col);
  }
  GL.mesh.instanceMatrix.needsUpdate = true;
  if (GL.mesh.instanceColor) GL.mesh.instanceColor.needsUpdate = true;
}

function sync3DFromResult(R) {
  const vp = R.voxel_preview;
  if (!GL.mesh || Math.abs((GL.lastAspect || 0) - vp.aspect_ratio) > 0.02 || Math.abs((GL.lastPorosity || 0) - vp.open_porosity) > 0.015) {
    buildTabletVoxels(vp.aspect_ratio, vp.open_porosity, STATE.seed);
  }
  update3DFrame();
}

function setScrubNorm(norm) {
  STATE.tNorm = Math.max(0, Math.min(1, norm));
  $('time-scrub').value = String(Math.round(STATE.tNorm * 1000));
  update3DFrame();
  drawKinetics();
}

function setPlaying(on) {
  STATE.playing = on;
  $('btn-play').textContent = on ? 'Pause' : 'Play';
}

// ---------------------------------------------------------------- Pinned Scenario Comparison
function pinCurrentScenario(customLabel) {
  if (!STATE.result) return;
  const label = customLabel || `${STATE.title.split('·')[0].trim()} (#${STATE.pinned.length + 1})`;
  STATE.pinned.push({
    id: 'pin-' + Date.now() + '-' + Math.random().toString(16).slice(2, 6),
    label,
    result: structuredClone(STATE.result),
  });
  renderAll();
  toast('Pinned "' + label + '" for comparison');
}

function renderComparison() {
  const sec = $('cmp-section');
  const tbody = $('cmp-body');
  sec.hidden = STATE.pinned.length === 0;
  if (!STATE.pinned.length) return;
  tbody.innerHTML = '';
  STATE.pinned.forEach((p, idx) => {
    const r = p.result;
    const top = r.bottlenecks[0];
    const tr = document.createElement('tr');
    if (idx === 0) tr.className = 'is-base';
    tr.innerHTML = `
      <td><strong>${p.label}</strong> ${idx === 0 ? '<span class="sl-tag lit">Baseline</span>' : ''}</td>
      <td class="mono" style="font-size:11.5px">ε_open ${r.structure.open_porosity_pct}% · σ_dry ${r.params.dry_tensile_mpa} MPa</td>
      <td><strong>${top.title}</strong> <span class="mono">(${top.share_pct}%)</span></td>
      <td><span class="regime-pill ${r.regime.tone}">${r.regime.label}</span></td>
      <td class="mono">${r.diagnostics.gel_wick_ratio.toFixed(2)}</td>
      <td class="mono"><strong>~ ${r.predicted_time.median_min} min</strong> <span style="color:var(--mute)">(${r.predicted_time.low_min}–${r.predicted_time.high_min})</span></td>
      <td style="text-align:right">
        <button type="button" class="btn ghost sm" data-unpin="${p.id}">Remove</button>
      </td>
    `;
    tbody.appendChild(tr);
  });
  for (const b of tbody.querySelectorAll('[data-unpin]')) {
    b.onclick = () => {
      STATE.pinned = STATE.pinned.filter(x => x.id !== b.dataset.unpin);
      renderAll();
    };
  }
}

// ---------------------------------------------------------------- 3-Step Configuration Modal
function openSetupModal(startStep = 1) {
  STATE.draft = {
    sourceKey: STATE.sourceKey,
    exemplarId: STATE.exemplarId,
    runId: STATE.runId,
    title: STATE.title,
    seed: STATE.seed,
    structure: structuredClone(STATE.structure),
    formulation: structuredClone(STATE.formulation),
    medium: structuredClone(STATE.medium),
    endpoint: structuredClone(STATE.endpoint),
  };
  setSetupStep(startStep);
  renderSetupStep1();
  renderSetupStep2();
  renderSetupStep3();
  $('setup-dlg').showModal();
}

function setSetupStep(step) {
  for (const b of $('setup-tabs').querySelectorAll('button')) {
    b.classList.toggle('active', Number(b.dataset.s) === step);
  }
  for (const s of [1, 2, 3]) $('step-' + s).hidden = s !== step;
}

function renderSetupStep1() {
  const exWrap = $('exemplar-cards');
  exWrap.innerHTML = '';
  for (const ex of STATE.schema.exemplars) {
    const sel = STATE.draft.sourceKey === ex.id;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'ct-card' + (sel ? ' selected' : '');
    btn.innerHTML = `
      <div class="ct-card-title"><span>${ex.short_name}</span><span class="sl-tag lit">Exemplar</span></div>
      <div class="ct-card-sub">ε_open ${ex.structure.open_porosity_pct}% · ε_tot ${ex.structure.total_porosity_pct}% · σ_t ${ex.structure.dry_tensile_mpa} MPa</div>
      <div class="ct-card-note">${ex.validation_note}</div>
    `;
    btn.onclick = () => {
      STATE.draft.sourceKey = ex.id;
      STATE.draft.exemplarId = ex.id;
      STATE.draft.runId = null;
      STATE.draft.title = ex.name;
      STATE.draft.structure = structuredClone(ex.structure);
      STATE.draft.formulation = structuredClone(ex.formulation);
      STATE.draft.medium = structuredClone(ex.medium);
      renderSetupStep1();
      renderSetupStep2();
      renderSetupStep3();
    };
    exWrap.appendChild(btn);
  }

  const ctWrap = $('workspace-ct-cards');
  ctWrap.innerHTML = '';
  if (!STATE.schema.ct_runs.length) {
    ctWrap.innerHTML = `<div class="card" style="grid-column:1/-1;padding:12px 14px;color:var(--mute);font-size:12px">No completed tabpore micro-CT analyses in this workspace yet. Run a scan in the <a href="/#setup">Pores workspace</a> or use the validation exemplars above.</div>`;
  } else {
    for (const run of STATE.schema.ct_runs) {
      const key = 'run:' + run.id;
      const sel = STATE.draft.sourceKey === key;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ct-card' + (sel ? ' selected' : '');
      btn.innerHTML = `
        <div class="ct-card-title"><span>${run.sample}</span><span class="sl-tag user">tabpore scan</span></div>
        <div class="ct-card-sub">ε_open ${run.structure.open_porosity_pct}% · ε_tot ${run.structure.total_porosity_pct}% · ${run.structure.voxel_size_um} µm voxel</div>
        <div class="ct-card-note">${run.structure.bonding_note}</div>
      `;
      btn.onclick = () => {
        STATE.draft.sourceKey = key;
        STATE.draft.exemplarId = null;
        STATE.draft.runId = run.id;
        STATE.draft.title = run.sample + ' · CT disintegration';
        STATE.draft.structure = structuredClone(run.structure);
        renderSetupStep1();
      };
      ctWrap.appendChild(btn);
    }
  }
  $('cfg-rve').value = STATE.draft.structure.rve_voxels || 160;
  $('cfg-seed').value = STATE.draft.seed;
}

function renderSetupStep2() {
  const addSel = $('preset-add-select');
  if (!addSel.options.length) {
    for (const pr of STATE.schema.excipient_presets) {
      const o = document.createElement('option');
      o.value = pr.id;
      o.textContent = `${pr.name} (ρ=${pr.true_density_g_cm3} g/cm³)`;
      addSel.appendChild(o);
    }
  }

  // Client-side w% -> v% conversion matching parameters.py
  const rows = STATE.draft.formulation;
  const vols = rows.map(r => Math.max(0, Number(r.weight_pct) || 0) / Math.max(0.1, Number(r.true_density_g_cm3) || 1.25));
  const sumW = rows.reduce((a, r) => a + Math.max(0, Number(r.weight_pct) || 0), 0) || 1;
  const sumV = vols.reduce((a, v) => a + v, 0) || 1;
  $('form-wt-sum').textContent = `Total: ${sumW.toFixed(1)}% w/w` + (Math.abs(sumW - 100) > 0.5 ? ' (auto-normalized)' : '');

  const tbody = $('form-tbody');
  tbody.innerHTML = '';
  const psdWarns = [];
  let phiAsd = 0;

  rows.forEach((r, idx) => {
    const vPct = (100 * vols[idx]) / sumV;
    if (r.role === 'asd_polymer') phiAsd += vols[idx] / sumV;
    const d10 = Number(r.d10_um) || 0, d50 = Number(r.d50_um) || 0, d90 = Number(r.d90_um) || 0;
    if (d10 > 0 && d50 > d10 && d90 > d50) {
      const rl = d50 / d10, rh = d90 / d50;
      const asym = Math.max(rl, rh) / Math.min(rl, rh);
      if (asym > 1.5) psdWarns.push(`${r.name}: asymmetric PSD (D50/D10=${rl.toFixed(2)} vs D90/D50=${rh.toFixed(2)}) — empirical curve preferable.`);
    }

    const tr = document.createElement('tr');
    const roleOpts = Object.entries(ROLE_LABELS).map(([k, lbl]) => `<option value="${k}"${r.role === k ? ' selected' : ''}>${lbl}</option>`).join('');
    tr.innerHTML = `
      <td><input type="text" value="${r.name}" data-f="name"></td>
      <td><select data-f="role">${roleOpts}</select></td>
      <td><input type="number" step="0.5" min="0" max="100" value="${r.weight_pct}" data-f="weight_pct"></td>
      <td><input type="number" step="0.01" min="0.5" max="4" value="${r.true_density_g_cm3}" data-f="true_density_g_cm3"></td>
      <td class="mono" style="font-weight:600">${vPct.toFixed(1)}%</td>
      <td><input type="number" step="1" min="1" value="${r.d10_um || ''}" data-f="d10_um"></td>
      <td><input type="number" step="1" min="1" value="${r.d50_um || ''}" data-f="d50_um"></td>
      <td><input type="number" step="1" min="1" value="${r.d90_um || ''}" data-f="d90_um"></td>
      <td><button type="button" class="btn ghost sm" data-del="${idx}" style="padding:0 6px" title="Remove">×</button></td>
    `;
    tbody.appendChild(tr);

    for (const inp of tr.querySelectorAll('[data-f]')) {
      inp.addEventListener('change', () => {
        const f = inp.dataset.f;
        r[f] = inp.type === 'number' ? parseFloat(inp.value) || 0 : inp.value;
        renderSetupStep2();
      });
    }
    tr.querySelector('[data-del]').onclick = () => {
      if (rows.length <= 1) { toast('Keep at least one component'); return; }
      rows.splice(idx, 1);
      renderSetupStep2();
    };
  });

  const wSegs = rows.map(r => `<i style="width:${(100 * (Number(r.weight_pct) || 0)) / sumW}%;background:${ROLE_COLORS[r.role] || '#64748B'}"></i>`).join('');
  const vSegs = rows.map((r, i) => `<i style="width:${(100 * vols[i]) / sumV}%;background:${ROLE_COLORS[r.role] || '#64748B'}"></i>`).join('');
  $('dlg-wv-bars').innerHTML = `
    <div class="wv-row"><span>w%</span><div class="wv-track">${wSegs}</div></div>
    <div class="wv-row"><span>v%</span><div class="wv-track">${vSegs}</div></div>
  `;

  const pc = STATE.schema.percolation_refs.site_sc_6.value;
  const chip = $('dlg-perc-chip');
  chip.className = 'perc-chip ' + (phiAsd >= pc ? 'warn' : 'ok');
  chip.textContent = phiAsd >= pc
    ? `ASD percolating (φ = ${phiAsd.toFixed(2)} ≥ p_c ${pc.toFixed(2)})`
    : `ASD below percolation (φ = ${phiAsd.toFixed(2)} < p_c ${pc.toFixed(2)})`;
  $('dlg-perc-note').textContent = STATE.schema.percolation_refs.compaction_density_note;
  $('dlg-psd-warns').textContent = psdWarns.join(' · ');
}

function renderSetupStep3() {
  const sel = $('cfg-med-preset');
  if (!sel.options.length) {
    for (const m of STATE.schema.medium_presets) {
      const o = document.createElement('option');
      o.value = m.id;
      o.textContent = m.name;
      sel.appendChild(o);
    }
  }
  sel.value = STATE.draft.medium.preset_id || 'hcl_145';
  $('cfg-temp').value = STATE.draft.medium.temp_c;
  $('cfg-ph').value = STATE.draft.medium.ph;
  for (const r of document.querySelectorAll('input[name="ep-mode"]')) {
    r.checked = r.value === STATE.draft.endpoint.mode;
  }
  $('cfg-frag-mm').value = STATE.draft.endpoint.max_fragment_mm;
  $('cfg-det-pct').value = STATE.draft.endpoint.detached_pct;
}

// ---------------------------------------------------------------- Event Bindings
function bindEvents() {
  $('scan-switch').addEventListener('change', e => {
    const v = e.target.value;
    if (v.startsWith('run:')) loadTabporeRun(v.slice(4));
    else loadExemplar(v);
    renderSliders();
    runPreview();
  });

  $('btn-reset-params').onclick = () => {
    STATE.params = structuredClone(STATE.defaults);
    renderSliders();
    runPreview();
    toast('Parameters reset to defaults');
  };

  $('btn-play').onclick = () => {
    if (STATE.tNorm >= 0.999) setScrubNorm(0);
    setPlaying(!STATE.playing);
  };
  $('time-scrub').addEventListener('input', e => {
    setPlaying(false);
    setScrubNorm(parseFloat(e.target.value) / 1000);
  });
  $('play-speed').addEventListener('change', e => { STATE.speed = parseFloat(e.target.value) || 1; });

  $('btn-cutaway').onclick = () => {
    STATE.cutaway = !STATE.cutaway;
    $('btn-cutaway').setAttribute('aria-pressed', String(STATE.cutaway));
    $('btn-cutaway').textContent = 'Cut-away: ' + (STATE.cutaway ? 'On' : 'Off');
    update3DFrame();
  };
  $('btn-cam-reset').onclick = () => {
    if (!GL.ready) return;
    GL.camera.position.set(2.35, 1.72, 2.45);
    GL.controls.target.set(0, 0, 0);
    GL.controls.update();
  };

  $('btn-pin').onclick = () => pinCurrentScenario();
  $('btn-clear-pins').onclick = () => { STATE.pinned = []; renderAll(); };

  $('btn-cmp-ab').onclick = async () => {
    try {
      const [ra, rb] = await Promise.all([
        apiPost('/api/asd/preview', { exemplar_id: 'exemplar_scan_a' }),
        apiPost('/api/asd/preview', { exemplar_id: 'exemplar_scan_b' }),
      ]);
      STATE.pinned = [
        { id: 'cmp-a', label: 'Scan A · 25% laser (F1)', result: ra },
        { id: 'cmp-b', label: 'Scan B · 40%/55% laser (F2/F3)', result: rb },
      ];
      renderAll();
      $('cmp-section').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      toast('Pinned Scan A vs Scan B (validation ordering check)');
    } catch (err) {
      toast('Comparison failed: ' + err.message);
    }
  };

  $('btn-export').onclick = () => {
    if (!STATE.result) return;
    const blob = new Blob([JSON.stringify(STATE.result, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = (STATE.sourceKey || 'asd_simulation') + '_preview.json';
    a.click();
    URL.revokeObjectURL(a.href);
    toast('Exported simulation JSON');
  };

  // Setup modal
  $('btn-open-setup').onclick = () => openSetupModal(1);
  $('btn-edit-form').onclick = () => openSetupModal(2);
  $('dlg-close').onclick = () => $('setup-dlg').close();
  $('dlg-cancel').onclick = () => $('setup-dlg').close();

  for (const b of $('setup-tabs').querySelectorAll('button')) {
    b.onclick = () => setSetupStep(Number(b.dataset.s));
  }

  $('btn-add-comp').onclick = () => {
    const id = $('preset-add-select').value;
    const pr = STATE.schema.excipient_presets.find(p => p.id === id);
    if (!pr) return;
    STATE.draft.formulation.push({
      id: pr.id,
      name: pr.name,
      role: pr.role,
      weight_pct: pr.role === 'disintegrant' ? 4.0 : pr.role.startsWith('salt_') ? 3.0 : pr.role === 'lubricant' ? 1.0 : 15.0,
      true_density_g_cm3: pr.true_density_g_cm3,
      contact_angle_deg: pr.contact_angle_deg,
      d10_um: pr.d10_um,
      d50_um: pr.d50_um,
      d90_um: pr.d90_um,
    });
    renderSetupStep2();
  };

  $('cfg-med-preset').addEventListener('change', e => {
    const m = STATE.schema.medium_presets.find(x => x.id === e.target.value);
    if (!m) return;
    STATE.draft.medium = { preset_id: m.id, name: m.name, temp_c: m.temp_c, ph: m.ph, ionic_strength_m: m.ionic_strength_m, viscosity_mpas: m.viscosity_mpas };
    $('cfg-temp').value = m.temp_c;
    $('cfg-ph').value = m.ph;
  });

  $('dlg-apply').onclick = () => {
    STATE.sourceKey = STATE.draft.sourceKey;
    STATE.exemplarId = STATE.draft.exemplarId;
    STATE.runId = STATE.draft.runId;
    STATE.title = STATE.draft.title;
    STATE.structure = structuredClone(STATE.draft.structure);
    STATE.structure.rve_voxels = Math.max(64, Math.min(320, parseInt($('cfg-rve').value, 10) || 160));
    STATE.seed = Math.max(1, parseInt($('cfg-seed').value, 10) || 42);
    STATE.formulation = structuredClone(STATE.draft.formulation);
    STATE.medium = {
      ...STATE.draft.medium,
      temp_c: parseFloat($('cfg-temp').value) || 37.0,
      ph: parseFloat($('cfg-ph').value) || 1.45,
    };
    const epMode = document.querySelector('input[name="ep-mode"]:checked')?.value || 'fragment_mm';
    STATE.endpoint = {
      mode: epMode,
      max_fragment_mm: parseFloat($('cfg-frag-mm').value) || 2.0,
      detached_pct: parseFloat($('cfg-det-pct').value) || 90.0,
    };
    if (STATE.structure.dry_tensile_mpa) {
      STATE.params.dry_tensile_mpa = STATE.structure.dry_tensile_mpa;
    }
    $('scan-switch').value = STATE.sourceKey;
    $('setup-dlg').close();
    renderSliders();
    runPreview();
    toast('Updated simulation configuration');
  };
}

// ---------------------------------------------------------------- Bootstrap
async function boot() {
  init3D();
  bindEvents();
  try {
    STATE.schema = await apiGet('/api/asd/schema');
    $('asd-ver').textContent = 'ASD v' + STATE.schema.version;
    populateScanSwitch();

    const qRun = new URLSearchParams(location.search).get('run');
    if (qRun && STATE.schema.ct_runs.some(r => r.id === qRun)) {
      loadTabporeRun(qRun);
    } else {
      loadExemplar('exemplar_scan_a');
    }
    renderSliders();
    await runPreview();
  } catch (err) {
    $('wb-title').textContent = 'Failed to load ASD Disintegration Simulator';
    toast(err.message);
  }
}

boot();
}

/* ASD Tablet Disintegration Simulator (v2) — 3D Micro-CT Voxel CA Frontend */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);

  // Role colors & labels (shared across Formulation, 2D Blend, Setup 2, and 3D Phases view)
  const ROLE_META = {
    asd_polymer:      { label: 'ASD Polymer',        color: '#9333EA', hex: 0x9333EA },
    filler_insoluble: { label: 'Insoluble Filler',   color: '#64748B', hex: 0x64748B },
    filler_soluble:   { label: 'Soluble Filler',     color: '#0EA5E9', hex: 0x0EA5E9 },
    disintegrant:     { label: 'Superdisintegrant',  color: '#F97316', hex: 0xF97316 },
    salt_kosmotropic: { label: 'Kosmotropic Salt',   color: '#10B981', hex: 0x10B981 },
    salt_effervescent:{ label: 'Effervescent Salt',  color: '#14B8A6', hex: 0x14B8A6 },
    salt_chaotropic:  { label: 'Chaotropic Salt',    color: '#EC4899', hex: 0xEC4899 },
    lubricant:        { label: 'Lubricant',          color: '#EAB308', hex: 0xEAB308 },
    _tablet_medium:   { label: 'Tablet, Medium & Endpoint', color: '#2563EB', hex: 0x2563EB },
  };

  // Phase codes from engine.py
  const PHASE_INFO = {
    0:  { label: 'Open CT pore',        color: '#1E293B', hex: 0x1E293B },
    1:  { label: 'Closed CT pore',      color: '#334155', hex: 0x334155 },
    2:  { label: 'ASD Polymer',         color: '#9333EA', hex: 0x9333EA },
    3:  { label: 'Insoluble Filler',    color: '#64748B', hex: 0x64748B },
    4:  { label: 'Soluble Filler',      color: '#0EA5E9', hex: 0x0EA5E9 },
    5:  { label: 'Superdisintegrant',   color: '#F97316', hex: 0xF97316 },
    6:  { label: 'Kosmotropic Salt',    color: '#10B981', hex: 0x10B981 },
    7:  { label: 'Effervescent Salt',   color: '#14B8A6', hex: 0x14B8A6 },
    8:  { label: 'Chaotropic Salt',     color: '#EC4899', hex: 0xEC4899 },
    9:  { label: 'Lubricant',           color: '#EAB308', hex: 0xEAB308 },
    10: { label: 'Homogeneous Blend',   color: '#7C3AED', hex: 0x7C3AED },
  };

  // Dynamic CA voxel states from engine.py
  const STATE_INFO = {
    1: { label: 'Dry solid',          color: '#94A3B8', hex: 0x94A3B8 },
    2: { label: 'Wetted solid',       color: '#06B6D4', hex: 0x06B6D4 },
    3: { label: 'Polymer gel',        color: '#A855F7', hex: 0xA855F7 },
    4: { label: 'Swelling disint.',   color: '#F97316', hex: 0xF97316 },
    5: { label: 'Open pore',          color: '#1E3A5F', hex: 0x1E3A5F },
    6: { label: 'Gel-blocked pore',   color: '#C026D3', hex: 0xC026D3 },
    7: { label: 'Detached fragment',  color: '#60A5FA', hex: 0x60A5FA },
  };

  // Application state
  const state = {
    schema: null,
    paramMap: {},
    activeTab: 'setup1',
    sourceKey: 'exemplar_scan_a', // exemplar id or 'run:<id>'
    exemplarId: 'exemplar_scan_a',
    runId: null,
    structure: null,
    simVoxelUm: 25,
    seed: 42,
    formulation: [],
    medium: null,
    endpoint: { mode: 'fragment_mm', max_fragment_mm: 2.0, detached_pct: 90.0 },
    params: {},
    selectedCompKey: null, // component id or '_tablet_medium'
    openInfoKeys: new Set(),
    result: null,
    stale: false,
    running: false,
    pinned: [],
    lastCalibration: null,
    // 3D Stage
    stageMode: 'states', // 'states' | 'phases'
    cutaway: true,
    playing: false,
    tFrac: 0.25,
    // 2D blend cache for hover probe
    blendGrid: null,
  };

  // ── Utilities ───────────────────────────────────────────────────────────
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
  }

  function toast(msg) {
    const el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove('show'), 2600);
  }

  function fmtVal(spec, v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    const dec = spec.step < 0.05 ? 2 : spec.step < 1 ? 1 : 0;
    const u = spec.unit ? ` ${spec.unit}` : '';
    return n.toFixed(dec) + u;
  }

  function fmtTime(sec) {
    if (!Number.isFinite(sec)) return '—';
    if (sec < 120) return `${Math.round(sec)} s`;
    return `${(sec / 60).toFixed(1)} min`;
  }

  function b64ToU8(b64) {
    const bin = atob(b64);
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return arr;
  }

  function mulberry32(a) {
    return function () {
      let t = (a += 0x6D2B79F5);
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function computeVolumeFractions(rows) {
    const valid = rows.filter((r) => Number(r.weight_pct) > 0);
    const totalW = valid.reduce((a, r) => a + Number(r.weight_pct), 0) || 1;
    const rawV = valid.map((r) => (Number(r.weight_pct) / totalW) / Math.max(Number(r.true_density_g_cm3) || 1.3, 0.2));
    const sumV = rawV.reduce((a, x) => a + x, 0) || 1;
    return valid.map((r, i) => {
      const d10 = Number(r.d10_um) || 0;
      const d50 = Number(r.d50_um) || 50;
      const d90 = Number(r.d90_um) || 0;
      let asymWarn = null;
      if (d10 > 0 && d50 > d10 && d90 > d50) {
        const ratio = (Math.log(d90) - Math.log(d50)) / (Math.log(d50) - Math.log(d10));
        if (ratio < 0.7 || ratio > 1.45) {
          asymWarn = `${r.name}: PSD log-asymmetry ratio ${ratio.toFixed(2)} (bimodal/skewed).`;
        }
      }
      const dRatio = d50 / Math.max(state.simVoxelUm, 1);
      return {
        ...r,
        weight_pct_norm: 100 * (Number(r.weight_pct) / totalW),
        volume_fraction: rawV[i] / sumV,
        volume_pct: 100 * (rawV[i] / sumV),
        d50_to_voxel: dRatio,
        voxel_regime: dRatio >= 1.4 ? 'resolved_domain' : 'subvoxel_blend',
        asymWarn,
      };
    });
  }

  // ── Theme toggle (matches tabpore) ──────────────────────────────────────
  function initTheme() {
    const btns = document.querySelectorAll('[data-theme-toggle]');
    const sync = () => {
      const dark = document.documentElement.classList.contains('dark');
      btns.forEach((b) => { b.textContent = dark ? '☀ Light' : '☾ Dark'; });
    };
    btns.forEach((b) => b.addEventListener('click', () => {
      const dark = document.documentElement.classList.toggle('dark');
      try { localStorage.setItem('tabpore.theme', dark ? 'dark' : 'light'); } catch (e) {}
      sync();
      if (state.result) renderKinetics();
    }));
    sync();
  }

  // ── Tab Navigation ──────────────────────────────────────────────────────
  function setActiveTab(tabId) {
    state.activeTab = tabId;
    document.querySelectorAll('.wf-tab').forEach((b) => {
      const on = b.dataset.tab === tabId;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    ['setup1', 'setup2', 'results', 'compare'].forEach((id) => {
      const p = $('panel-' + id);
      if (p) p.hidden = id !== tabId;
    });
    if (tabId === 'setup1') {
      renderBlend2D();
    } else if (tabId === 'setup2') {
      renderSetup2();
    } else if (tabId === 'results') {
      resize3D();
      if (state.result) {
        update3DFrame();
        renderKinetics();
      }
    } else if (tabId === 'compare') {
      renderCompareTable();
    }
  }

  // ── Source / Exemplar Loading ───────────────────────────────────────────
  function loadSource(sourceKey, autoRun) {
    state.sourceKey = sourceKey;
    const defaults = {};
    for (const p of state.schema.parameters) defaults[p.key] = p.default;

    if (sourceKey.startsWith('run:')) {
      const rid = sourceKey.slice(4);
      const run = (state.schema.ct_runs || []).find((r) => r.id === rid);
      const baseEx = state.schema.exemplars[0];
      state.runId = rid;
      state.exemplarId = baseEx.id;
      state.structure = { ...run.structure };
      state.formulation = baseEx.formulation.map((r) => ({ ...r }));
      state.medium = { ...baseEx.medium };
      state.endpoint = { ...baseEx.endpoint };
      state.params = { ...defaults, ...baseEx.parameter_overrides, dry_tensile_mpa: state.structure.dry_tensile_mpa || 1.2 };
    } else {
      const ex = state.schema.exemplars.find((e) => e.id === sourceKey) || state.schema.exemplars[0];
      state.runId = null;
      state.exemplarId = ex.id;
      state.structure = { ...ex.structure };
      state.formulation = ex.formulation.map((r) => ({ ...r }));
      state.medium = { ...ex.medium };
      state.endpoint = { ...ex.endpoint };
      state.params = { ...defaults, ...(ex.parameter_overrides || {}) };
    }

    state.selectedCompKey = state.formulation[0]?.id || '_tablet_medium';
    state.stale = true;
    syncHeaderControls();
    renderSetup1();
    renderSetup2();
    if (autoRun) runSimulation(false);
  }

  function syncHeaderControls() {
    const sw = $('scan-switch');
    if (sw) sw.value = state.sourceKey;
    $('wb-title').textContent = state.structure?.source_label || 'ASD Tablet Disintegration Simulator';
    const s = state.structure || {};
    $('wb-meta').textContent =
      `CT ε_open ${s.open_porosity_pct ?? '—'}% · ε_closed ${s.closed_porosity_pct ?? '—'}% · ` +
      `R_e ${s.effective_radius_um ?? '—'} µm · τ ${s.tortuosity ?? '—'} · Sim Δx = ${state.simVoxelUm} µm`;
    $('cfg-seed').value = state.seed;
    document.querySelectorAll('#voxel-size-group .seg-btn').forEach((b) => {
      b.classList.toggle('active', Number(b.dataset.um) === state.simVoxelUm);
    });
  }

  // ── TAB 1: Formulation & Voxel Blend ────────────────────────────────────
  function renderSetup1() {
    renderCtSourceCards();
    renderCtMetricsStrip();
    renderFormulationTable();
    renderBlend2D();
    updateRunSummaryText();
  }

  function renderCtSourceCards() {
    const wrap = $('ct-source-cards');
    const items = [];
    for (const ex of state.schema.exemplars) {
      const s = ex.structure;
      items.push({
        key: ex.id,
        title: ex.short_name,
        badge: `${ex.formulation.length} comp`,
        sub: `ε_open ${s.open_porosity_pct}% · R_e ${s.effective_radius_um} µm · σ_t ${s.dry_tensile_mpa} MPa`,
        note: ex.process,
      });
    }
    for (const r of (state.schema.ct_runs || [])) {
      const s = r.structure;
      items.push({
        key: 'run:' + r.id,
        title: `Workspace CT · ${r.sample}`,
        badge: 'Live CT',
        sub: `ε_open ${s.open_porosity_pct}% · R_e ${s.effective_radius_um} µm · voxel ${s.voxel_size_um} µm`,
        note: 'Real tabpore micro-CT segmentation labels.npy',
      });
    }
    wrap.innerHTML = items.map((it) => `
      <button type="button" class="ct-card ${state.sourceKey === it.key ? 'selected' : ''}" data-src="${esc(it.key)}">
        <div class="ct-card-title">
          <span>${esc(it.title)}</span>
          <span class="mode-badge">${esc(it.badge)}</span>
        </div>
        <div class="ct-card-sub">${esc(it.sub)}</div>
        <div class="ct-card-note">${esc(it.note)}</div>
      </button>
    `).join('');
    wrap.querySelectorAll('.ct-card').forEach((btn) => {
      btn.addEventListener('click', () => loadSource(btn.dataset.src, false));
    });
  }

  function renderCtMetricsStrip() {
    const s = state.structure || {};
    $('ct-metrics-strip').innerHTML = `
      <span>Tablet: <b>Ø ${s.diameter_mm} × ${s.thickness_mm} mm</b></span>
      <span>Open porosity: <b>${s.open_porosity_pct}%</b></span>
      <span>Closed porosity: <b>${s.closed_porosity_pct}%</b></span>
      <span>Throat R_e: <b>${s.effective_radius_um} µm</b></span>
      <span>Tortuosity τ: <b>${s.tortuosity}</b></span>
      <span>Dry σ_t: <b>${state.params.dry_tensile_mpa?.toFixed(2)} MPa</b></span>
      <span>Sim Δx: <b>${state.simVoxelUm} µm</b></span>
    `;
  }

  function renderFormulationTable() {
    const tbody = $('form-tbody');
    const conv = computeVolumeFractions(state.formulation);
    const vMap = new Map(conv.map((c) => [c.id, c]));

    const roleOpts = Object.entries(ROLE_META)
      .filter(([k]) => !k.startsWith('_'))
      .map(([k, v]) => `<option value="${k}">${v.label}</option>`)
      .join('');

    tbody.innerHTML = state.formulation.map((row, idx) => {
      const c = vMap.get(row.id);
      const rm = ROLE_META[row.role] || ROLE_META.filler_insoluble;
      const vPct = c ? c.volume_pct.toFixed(1) : '0.0';
      const ratio = c ? c.d50_to_voxel : (Number(row.d50_um) || 50) / state.simVoxelUm;
      const isRes = ratio >= 1.4;
      const chip = isRes
        ? `<span class="vreg-chip res" title="D50 ≥ 1.4·Δx: seeded as homogeneous multi-voxel particle domains">Resolved · ${ratio.toFixed(1)}×</span>`
        : `<span class="vreg-chip sub" title="D50 < 1.4·Δx: homogenized inside every solid voxel">Sub-voxel · ${ratio.toFixed(1)}×</span>`;
      return `
        <tr data-idx="${idx}">
          <td>
            <div style="display:flex;align-items:center;gap:6px">
              <span class="dot" style="background:${rm.color}"></span>
              <input type="text" data-f="name" value="${esc(row.name)}">
            </div>
          </td>
          <td>
            <select data-f="role">${roleOpts.replace(`value="${row.role}"`, `value="${row.role}" selected`)}</select>
          </td>
          <td><input type="number" data-f="weight_pct" min="0" max="100" step="0.5" value="${row.weight_pct}"></td>
          <td><input type="number" data-f="true_density_g_cm3" min="0.5" max="3.5" step="0.01" value="${row.true_density_g_cm3}"></td>
          <td class="mono" style="text-align:right;font-weight:600">${vPct}%</td>
          <td><input type="number" data-f="d50_um" min="2" max="500" step="1" value="${row.d50_um}"></td>
          <td>${chip}</td>
          <td style="text-align:right;white-space:nowrap">
            <button type="button" class="btn ghost sm" data-tune="${esc(row.id)}" title="Click to customize parameters for this component">Tune →</button>
            <button type="button" class="btn ghost sm" data-del="${idx}" title="Remove component" ${state.formulation.length <= 1 ? 'disabled' : ''}>×</button>
          </td>
        </tr>
      `;
    }).join('');

    // Wire table inputs
    tbody.querySelectorAll('input, select').forEach((inp) => {
      inp.addEventListener('change', () => {
        const tr = inp.closest('tr');
        const idx = Number(tr.dataset.idx);
        const f = inp.dataset.f;
        state.formulation[idx][f] = inp.type === 'number' ? Number(inp.value) : inp.value;
        state.stale = true;
        renderFormulationTable();
        renderBlend2D();
        updateRunSummaryText();
      });
    });

    // Wire Tune -> buttons (jumps directly to Step 2 with this component selected!)
    tbody.querySelectorAll('[data-tune]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedCompKey = btn.dataset.tune;
        setActiveTab('setup2');
      });
    });

    // Wire Delete buttons
    tbody.querySelectorAll('[data-del]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.del);
        if (state.formulation.length <= 1) return;
        const removed = state.formulation.splice(idx, 1)[0];
        if (state.selectedCompKey === removed.id) {
          state.selectedCompKey = state.formulation[0]?.id || '_tablet_medium';
        }
        state.stale = true;
        renderFormulationTable();
        renderBlend2D();
        updateRunSummaryText();
      });
    });

    // Summary bars & percolation check
    const rawSum = state.formulation.reduce((a, r) => a + (Number(r.weight_pct) || 0), 0);
    $('form-wt-sum').textContent = `Total: ${rawSum.toFixed(1)}% w/w${Math.abs(rawSum - 100) > 0.2 ? ' (auto-normalized)' : ''}`;

    const phiAsd = conv.filter((c) => c.role === 'asd_polymer').reduce((a, c) => a + c.volume_fraction, 0);
    const pc = state.schema.percolation_refs.site_sc_6.value;
    const perc = phiAsd >= pc;
    const chip = $('setup1-perc-chip');
    chip.className = 'perc-chip ' + (perc ? 'warn' : 'ok');
    chip.textContent = perc
      ? `ASD percolating (${(phiAsd * 100).toFixed(1)}% v/v ≥ ${(pc * 100).toFixed(1)}%)`
      : `ASD below p_c (${(phiAsd * 100).toFixed(1)}% v/v < ${(pc * 100).toFixed(1)}%)`;

    const wSegs = conv.map((c) => `<i style="width:${c.weight_pct_norm.toFixed(1)}%;background:${(ROLE_META[c.role]||{}).color||'#64748B'}" title="${esc(c.name)}: ${c.weight_pct_norm.toFixed(1)}% w/w"></i>`).join('');
    const vSegs = conv.map((c) => `<i style="width:${c.volume_pct.toFixed(1)}%;background:${(ROLE_META[c.role]||{}).color||'#64748B'}" title="${esc(c.name)}: ${c.volume_pct.toFixed(1)}% v/v"></i>`).join('');
    $('setup1-wv-bars').innerHTML = `
      <div class="wv-row"><span>w%</span><div class="wv-track">${wSegs}</div></div>
      <div class="wv-row"><span>v%</span><div class="wv-track">${vSegs}</div></div>
    `;

    $('setup1-perc-note').textContent =
      `3D site percolation reference p_c = ${(pc * 100).toFixed(2)}% (simple cubic 6-connected). ` +
      `Low-density ASD polymers occupy more true solid volume than weight % alone suggests.`;

    const warns = conv.map((c) => c.asymWarn).filter(Boolean);
    $('setup1-psd-warns').innerHTML = warns.length ? warns.map((w) => `⚠ ${esc(w)}`).join('<br>') : '';
  }

  // ── 2D Voxel-Scale Homogeneous Blend Visualizer ─────────────────────────
  function renderBlend2D() {
    const cv = $('blend-2d');
    if (!cv) return;
    const ctx = cv.getContext('2d');
    const W = cv.width;
    const H = cv.height;

    const conv = computeVolumeFractions(state.formulation);
    const resolved = conv.filter((c) => c.voxel_regime === 'resolved_domain');
    const subvoxel = conv.filter((c) => c.voxel_regime === 'subvoxel_blend');

    // Physical 1.2 mm × 1.2 mm ROI quantized to simVoxelUm
    const nCells = state.simVoxelUm <= 12 ? 48 : state.simVoxelUm <= 30 ? 32 : state.simVoxelUm <= 60 ? 20 : 12;
    const cellPx = W / nCells;

    const s = state.structure || {};
    const poreFrac = Math.min(0.55, Math.max(0.03, ((s.open_porosity_pct || 18) + (s.closed_porosity_pct || 4)) / 100));
    const rng = mulberry32(state.seed * 7919 + nCells * 31);

    // Smooth 2D scalar field for realistic CT pores
    const raw = new Float32Array(nCells * nCells);
    for (let i = 0; i < raw.length; i++) raw[i] = rng();
    const smooth = (src, passes) => {
      let cur = src;
      for (let p = 0; p < passes; p++) {
        const nxt = new Float32Array(nCells * nCells);
        for (let y = 0; y < nCells; y++) {
          for (let x = 0; x < nCells; x++) {
            let sum = 0, cnt = 0;
            for (let dy = -1; dy <= 1; dy++) {
              for (let dx = -1; dx <= 1; dx++) {
                const yy = y + dy, xx = x + dx;
                if (yy >= 0 && yy < nCells && xx >= 0 && xx < nCells) {
                  sum += cur[yy * nCells + xx];
                  cnt++;
                }
              }
            }
            nxt[y * nCells + x] = sum / cnt;
          }
        }
        cur = nxt;
      }
      return cur;
    };

    const poreField = smooth(raw, nCells >= 32 ? 2 : 1);
    const sortedP = Array.from(poreField).sort((a, b) => a - b);
    const pThr = sortedP[Math.floor(sortedP.length * poreFrac)] ?? 0.2;

    const solidIdx = [];
    const cellType = new Int16Array(nCells * nCells); // -1 = pore, -2 = homogenized blend, >=0 = resolved index
    for (let i = 0; i < nCells * nCells; i++) {
      if (poreField[i] <= pThr) {
        cellType[i] = -1;
      } else {
        solidIdx.push(i);
        cellType[i] = -2;
      }
    }

    if (resolved.length > 0 && solidIdx.length > 0) {
      if (resolved.length === 1) {
        for (const i of solidIdx) cellType[i] = 0;
      } else {
        const resV = resolved.reduce((a, c) => a + c.volume_fraction, 0) || 1;
        const fields = resolved.map((c) => {
          const r2 = new Float32Array(nCells * nCells);
          for (let i = 0; i < r2.length; i++) r2[i] = rng();
          const passes = c.d50_to_voxel >= 3 ? 2 : 1;
          return smooth(r2, passes);
        });
        const targets = resolved.map((c) => Math.round(solidIdx.length * (c.volume_fraction / resV)));
        targets[0] += solidIdx.length - targets.reduce((a, b) => a + b, 0);
        const order = resolved.map((_, i) => i).sort((a, b) => targets[a] - targets[b]);
        const free = new Set(solidIdx);
        for (const ci of order) {
          const need = Math.max(0, targets[ci]);
          const cands = Array.from(free).sort((a, b) => fields[ci][b] - fields[ci][a]);
          for (let k = 0; k < Math.min(need, cands.length); k++) {
            cellType[cands[k]] = ci;
            free.delete(cands[k]);
          }
        }
      }
    }

    // Compute homogenized RGB blend color for sub-voxel effective medium
    let br = 0, bg = 0, bb = 0;
    for (const c of conv) {
      const hex = (ROLE_META[c.role] || ROLE_META.filler_insoluble).hex;
      br += ((hex >> 16) & 255) * c.volume_fraction;
      bg += ((hex >> 8) & 255) * c.volume_fraction;
      bb += (hex & 255) * c.volume_fraction;
    }
    const homogColor = `rgb(${Math.round(br)}, ${Math.round(bg)}, ${Math.round(bb)})`;

    // Paint canvas
    ctx.fillStyle = '#0B1320';
    ctx.fillRect(0, 0, W, H);
    for (let y = 0; y < nCells; y++) {
      for (let x = 0; x < nCells; x++) {
        const t = cellType[y * nCells + x];
        if (t === -1) {
          ctx.fillStyle = '#0F1E33'; // CT open/closed pore
        } else if (t === -2) {
          ctx.fillStyle = homogColor;
        } else {
          const comp = resolved[t];
          ctx.fillStyle = (ROLE_META[comp.role] || ROLE_META.filler_insoluble).color;
        }
        ctx.fillRect(x * cellPx, y * cellPx, cellPx - (nCells <= 24 ? 1 : 0.4), cellPx - (nCells <= 24 ? 1 : 0.4));

        // If hybrid (resolved domain + sub-voxel additives), draw subtle stipple dot showing homogeneous sub-voxel phase inside every solid voxel
        if (t >= 0 && subvoxel.length > 0 && cellPx >= 8) {
          ctx.fillStyle = 'rgba(255,255,255,0.28)';
          ctx.fillRect(x * cellPx + cellPx * 0.35, y * cellPx + cellPx * 0.35, Math.max(2, cellPx * 0.22), Math.max(2, cellPx * 0.22));
        }
      }
    }

    // Scale bar (200 µm)
    const barPx = (200 / (nCells * state.simVoxelUm)) * W;
    ctx.fillStyle = 'rgba(9,15,23,0.82)';
    ctx.fillRect(10, H - 28, Math.max(76, barPx + 18), 20);
    ctx.fillStyle = '#F8FAFC';
    ctx.fillRect(18, H - 15, Math.min(barPx, W - 40), 3);
    ctx.font = '600 10px ui-monospace, SFMono-Regular, monospace';
    ctx.fillText(`200 µm (Δx=${state.simVoxelUm} µm)`, 18, H - 18);

    // Update badge, legend & explanation
    let modeLabel = 'Particle-resolved';
    let explain = '';
    if (resolved.length === 0) {
      modeLabel = 'Homogenized effective medium';
      explain = `At Δx = ${state.simVoxelUm} µm, every component has D50 < 1.4·Δx. Each solid CT voxel carries the exact homogeneous volume-fraction blend (${conv.map((c) => `${c.name.split(' ')[0]} ${c.volume_pct.toFixed(1)}%`).join(' · ')}).`;
    } else if (subvoxel.length > 0) {
      modeLabel = 'Hybrid resolved + sub-voxel';
      explain = `At Δx = ${state.simVoxelUm} µm, larger particles (${resolved.map((c) => c.name.split(' ')[0]).join(', ')}) form discrete homogeneous domains while fine excipients (${subvoxel.map((c) => c.name.split(' ')[0]).join(', ')}) are homogenized inside every solid voxel (stipple).`;
    } else {
      modeLabel = 'Particle-resolved homogeneous';
      explain = `At Δx = ${state.simVoxelUm} µm, all components satisfy D50 ≥ 1.4·Δx and are seeded homogeneously across micro-CT solid voxels matching exact true volume fractions.`;
    }
    $('blend-mode-badge').textContent = modeLabel;
    $('blend-explain').textContent = explain;

    const legItems = [`<span><i style="background:#0F1E33;border:1px solid #334155"></i>CT Pore</span>`];
    if (resolved.length === 0) {
      legItems.push(`<span><i style="background:${homogColor}"></i>Homogenized solid voxel</span>`);
    } else {
      for (const c of resolved) {
        legItems.push(`<span><i style="background:${(ROLE_META[c.role]||{}).color||'#64748B'}"></i>${esc(c.name.split(' ')[0])} (${c.volume_pct.toFixed(0)}% v)</span>`);
      }
      if (subvoxel.length > 0) {
        legItems.push(`<span><i style="background:rgba(148,163,184,0.6);border:1px dashed #fff"></i>Sub-voxel blend (${subvoxel.map((c) => c.name.split(' ')[0]).join('+')})</span>`);
      }
    }
    $('blend-legend').innerHTML = legItems.join('');

    state.blendGrid = { nCells, cellType, resolved, subvoxel, conv };
  }

  function initBlendHover() {
    const cv = $('blend-2d');
    if (!cv) return;
    cv.addEventListener('mousemove', (e) => {
      if (!state.blendGrid) return;
      const rect = cv.getBoundingClientRect();
      const { nCells, cellType, resolved, subvoxel, conv } = state.blendGrid;
      const x = Math.min(nCells - 1, Math.max(0, Math.floor(((e.clientX - rect.left) / rect.width) * nCells)));
      const y = Math.min(nCells - 1, Math.max(0, Math.floor(((e.clientY - rect.top) / rect.height) * nCells)));
      const t = cellType[y * nCells + x];
      const tip = $('blend-hover-tip');
      if (t === -1) {
        tip.textContent = `Voxel (${x}, ${y}) · Δx = ${state.simVoxelUm} µm · Micro-CT pore (water ingress pathway)`;
      } else if (t === -2) {
        tip.textContent = `Voxel (${x}, ${y}) · Homogenized blend: ` +
          conv.map((c) => `${c.name.split(' ')[0]} ${c.volume_pct.toFixed(1)}%v`).join(' · ');
      } else {
        const comp = resolved[t];
        const subTxt = subvoxel.length
          ? ` + sub-voxel blend (${subvoxel.map((c) => `${c.name.split(' ')[0]} ${c.volume_pct.toFixed(1)}%v`).join(', ')})`
          : '';
        tip.textContent = `Voxel (${x}, ${y}) · Resolved ${comp.name} domain (D50=${comp.d50_um} µm)${subTxt}`;
      }
    });
  }

  // ── TAB 2: Click-Each-Component Parameters & Run ────────────────────────
  function getParamKeysForItem(itemKey) {
    const rpk = state.schema.role_param_keys || {};
    if (itemKey === '_tablet_medium') return rpk._tablet_medium || [];
    const comp = state.formulation.find((c) => c.id === itemKey);
    if (!comp) return rpk._tablet_medium || [];
    const keys = rpk[comp.role] || [];
    return keys.length ? keys : rpk._tablet_medium || [];
  }

  function isParamOOB(spec, val) {
    if (!spec.lit_range) return false;
    if (spec.zero_is_off && Math.abs(val) < 1e-9) return false;
    return val < spec.lit_range[0] - 1e-9 || val > spec.lit_range[1] + 1e-9;
  }

  function renderSetup2() {
    if (!state.schema) return;
    const conv = computeVolumeFractions(state.formulation);
    const vMap = new Map(conv.map((c) => [c.id, c]));

    // Ensure selectedCompKey is valid
    const validIds = new Set([...state.formulation.map((c) => c.id), '_tablet_medium']);
    if (!validIds.has(state.selectedCompKey)) {
      state.selectedCompKey = state.formulation[0]?.id || '_tablet_medium';
    }

    // Render left master list of added components + Tablet/Medium/Endpoint
    const listItems = state.formulation.map((c) => {
      const rm = ROLE_META[c.role] || ROLE_META.filler_insoluble;
      const keys = getParamKeysForItem(c.id);
      const oob = keys.some((k) => state.paramMap[k] && isParamOOB(state.paramMap[k], state.params[k]));
      const vp = vMap.get(c.id)?.volume_pct ?? 0;
      return {
        key: c.id,
        name: c.name,
        sub: `${c.weight_pct}% w/w · ${vp.toFixed(1)}% v/v · ${rm.label}`,
        color: rm.color,
        nParams: keys.length,
        oob,
      };
    });
    const tmKeys = getParamKeysForItem('_tablet_medium');
    listItems.push({
      key: '_tablet_medium',
      name: 'Tablet Matrix, Medium & Endpoint',
      sub: `${state.medium?.name || 'Medium'} · USP ≤ ${state.endpoint.max_fragment_mm} mm`,
      color: ROLE_META._tablet_medium.color,
      nParams: tmKeys.length,
      oob: tmKeys.some((k) => state.paramMap[k] && isParamOOB(state.paramMap[k], state.params[k])),
    });

    const listEl = $('comp-master-list');
    listEl.innerHTML = listItems.map((it) => `
      <button type="button" class="comp-item ${state.selectedCompKey === it.key ? 'active' : ''}" data-ck="${esc(it.key)}">
        <div class="comp-item-main">
          <span class="dot" style="background:${it.color};width:9px;height:9px"></span>
          <div class="comp-item-txt">
            <strong>${esc(it.name)}</strong>
            <small>${esc(it.sub)}</small>
          </div>
        </div>
        <div class="comp-item-meta">
          ${it.oob ? '<span class="comp-oob-dot" title="Out of literature band"></span>' : ''}
          <span class="comp-cnt">${it.nParams}</span>
        </div>
      </button>
    `).join('');

    listEl.querySelectorAll('.comp-item').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedCompKey = btn.dataset.ck;
        renderSetup2();
      });
    });

    // Render right parameter editor for the selected component
    const isTM = state.selectedCompKey === '_tablet_medium';
    const comp = isTM ? null : state.formulation.find((c) => c.id === state.selectedCompKey);
    const rm = isTM ? ROLE_META._tablet_medium : (ROLE_META[comp.role] || ROLE_META.filler_insoluble);
    const keys = getParamKeysForItem(state.selectedCompKey);

    $('ed-comp-dot').style.background = rm.color;
    $('ed-comp-title').textContent = isTM ? 'Tablet Matrix, Medium & Endpoint' : comp.name;
    $('ed-comp-badge').textContent = rm.label;
    $('ed-comp-sub').textContent = isTM
      ? 'Global tablet dry tensile strength, wetting contact angle, sub-voxel porosity, dissolution medium, and USP disintegration endpoint.'
      : `Adjust the ${keys.length} physics parameters governing ${comp.name} (${comp.weight_pct}% w/w, D50 = ${comp.d50_um} µm).`;

    const container = $('comp-sliders-container');
    container.innerHTML = keys
      .map((k) => state.paramMap[k])
      .filter(Boolean)
      .map((spec) => renderSliderHTML(spec, state.params[spec.key], null))
      .join('');
    bindSliderContainer(container, false);

    // Toggle Medium & Endpoint controls
    const meBox = $('medium-endpoint-box');
    meBox.hidden = !isTM;
    if (isTM) {
      $('cfg-med-preset').value = state.medium?.preset_id || 'hcl_145';
      $('cfg-temp').value = state.medium?.temp_c ?? 37;
      $('cfg-ph').value = state.medium?.ph ?? 1.45;
      document.querySelectorAll('input[name="ep-mode"]').forEach((r) => {
        r.checked = r.value === state.endpoint.mode;
      });
      $('cfg-frag-mm').value = state.endpoint.max_fragment_mm;
      $('cfg-det-pct').value = state.endpoint.detached_pct;
    }

    updateRunSummaryText();
  }

  function renderSliderHTML(spec, val, impactMin) {
    const pct = (x) => Math.max(0, Math.min(100, ((x - spec.min) / (spec.max - spec.min)) * 100));
    const oob = isParamOOB(spec, val);
    const isOff = spec.zero_is_off && Math.abs(val) < 1e-9;

    let bandHtml = '';
    if (spec.lit_range) {
      const l = pct(spec.lit_range[0]);
      const r = pct(spec.lit_range[1]);
      bandHtml = `<div class="sl-lit-band" style="left:${l.toFixed(1)}%;width:${Math.max(2, r - l).toFixed(1)}%"></div>`;
    }
    const tickHtml = `<div class="sl-def-tick" style="left:${pct(spec.default).toFixed(1)}%"></div>`;

    let tagHtml = '';
    if (isOff) {
      tagHtml = `<span class="sl-tag user">Off</span>`;
    } else if (!spec.lit_range) {
      tagHtml = `<span class="sl-tag user">User input</span>`;
    } else if (oob) {
      tagHtml = `<span class="sl-tag oob">Out of lit. (${spec.lit_range[0]}–${spec.lit_range[1]})</span>`;
    } else {
      tagHtml = `<span class="sl-tag lit">Lit. ${spec.lit_range[0]}–${spec.lit_range[1]}</span>`;
    }

    const impactHtml = impactMin != null
      ? `<span class="sl-impact-badge" title="OAT sensitivity span">±${(impactMin / 2).toFixed(1)} min</span>`
      : '';

    const open = state.openInfoKeys.has(spec.key);
    return `
      <div class="sl-item" data-key="${spec.key}">
        <div class="sl-top">
          <span class="sl-lbl">
            <span>${esc(spec.label)}</span>
            <span class="sym">${esc(spec.symbol)}</span>
            <button type="button" class="info-btn ${open ? 'open' : ''}" data-info="${spec.key}" aria-label="Guidance for ${esc(spec.label)}">i</button>
          </span>
          <span class="sl-val ${oob ? 'oob' : ''}" data-val-for="${spec.key}">${fmtVal(spec, val)}</span>
        </div>
        <div class="sl-track-wrap">
          <div class="sl-base-track"></div>
          ${bandHtml}
          ${tickHtml}
          <input type="range" class="asd-slider ${oob ? 'oob' : ''}" data-slider="${spec.key}"
            min="${spec.min}" max="${spec.max}" step="${spec.step}" value="${val}">
        </div>
        <div class="sl-foot">
          <span>${spec.min} – ${spec.max} ${esc(spec.unit)}</span>
          <span style="display:inline-flex;align-items:center;gap:5px">${impactHtml}${tagHtml}</span>
        </div>
        ${open ? `
          <div class="sl-info-box">
            <div>${esc(spec.guidance)}</div>
            <div class="cit">Source: ${esc(spec.citation)}</div>
          </div>
        ` : ''}
      </div>
    `;
  }

  function bindSliderContainer(rootEl, fromTop5) {
    rootEl.querySelectorAll('input[data-slider]').forEach((inp) => {
      inp.addEventListener('input', () => {
        const k = inp.dataset.slider;
        const spec = state.paramMap[k];
        const v = Number(inp.value);
        state.params[k] = v;
        state.stale = true;

        const valEl = rootEl.querySelector(`[data-val-for="${k}"]`);
        const oob = isParamOOB(spec, v);
        if (valEl) {
          valEl.textContent = fmtVal(spec, v);
          valEl.classList.toggle('oob', oob);
        }
        inp.classList.toggle('oob', oob);

        if (fromTop5) {
          const sp = $('res-stale-pill');
          if (sp) sp.hidden = false;
        } else {
          renderCtMetricsStrip();
          updateRunSummaryText();
        }
      });
    });

    rootEl.querySelectorAll('button[data-info]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const k = btn.dataset.info;
        if (state.openInfoKeys.has(k)) state.openInfoKeys.delete(k);
        else state.openInfoKeys.add(k);
        if (fromTop5) renderTop5Panel();
        else renderSetup2();
      });
    });
  }

  function updateRunSummaryText() {
    const el = $('run-summary-text');
    if (!el || !state.schema) return;
    const conv = computeVolumeFractions(state.formulation);
    const nRes = conv.filter((c) => c.voxel_regime === 'resolved_domain').length;
    const nSub = conv.length - nRes;
    const modeStr = nRes === 0 ? 'Homogenized effective medium' : nSub > 0 ? 'Hybrid resolved + sub-voxel' : 'Particle-resolved homogeneous';
    el.textContent =
      `${state.structure?.source_label || 'CT Scan'} · Δx = ${state.simVoxelUm} µm (${modeStr}) · ` +
      `${state.formulation.length} component${state.formulation.length > 1 ? 's' : ''} · Medium pH ${state.medium?.ph ?? 1.45}`;
  }

  // ── 3D CA Simulation API Call ───────────────────────────────────────────
  function buildPayload() {
    return {
      exemplar_id: state.exemplarId,
      run_id: state.runId,
      structure: { ...state.structure, sim_voxel_um: state.simVoxelUm },
      formulation: state.formulation,
      medium: state.medium,
      endpoint: state.endpoint,
      params: state.params,
      seed: state.seed,
    };
  }

  async function runSimulation(switchToResults = true) {
    if (state.running) return;
    state.running = true;
    const progWrap = $('run-progress-wrap');
    const progFill = $('run-progress-fill');
    const progLbl = $('run-progress-lbl');
    const btnRun = $('btn-run-sim');
    const btnTop = $('btn-top-run');
    const btnRerun = $('btn-rerun-top5');

    if (progWrap) progWrap.hidden = false;
    if (progFill) progFill.style.width = '30%';
    if (progLbl) progLbl.textContent = 'Seeding 3D voxel lattice…';
    [btnRun, btnTop, btnRerun].forEach((b) => { if (b) b.disabled = true; });

    const t0 = performance.now();
    const timer = setTimeout(() => {
      if (progFill) progFill.style.width = '72%';
      if (progLbl) progLbl.textContent = 'Solving CA + knock-outs + Top-5 OAT…';
    }, 180);

    try {
      const resp = await fetch('/api/asd/simulate', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildPayload()),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const res = await resp.json();
      state.result = res;
      state.stale = false;
      const dt = ((performance.now() - t0) / 1000).toFixed(2);

      if (progFill) progFill.style.width = '100%';
      if (progLbl) progLbl.textContent = `Done in ${dt} s`;
      $('tab-res-dot').hidden = false;

      renderResults();
      if (switchToResults) {
        setActiveTab('results');
        toast(`3D CA simulation completed in ${dt} s`);
      }
    } catch (err) {
      toast(`Simulation failed: ${err.message}`);
    } finally {
      clearTimeout(timer);
      state.running = false;
      [btnRun, btnTop, btnRerun].forEach((b) => { if (b) b.disabled = false; });
      setTimeout(() => { if (progWrap) progWrap.hidden = true; }, 450);
    }
  }

  // ── TAB 3: Results Rendering (3D CA, Kinetics, Bottlenecks, Top-5) ──────
  function renderResults() {
    const r = state.result;
    if (!r) return;

    $('res-engine-badge').textContent = '3D Voxel CA Engine';
    $('res-engine-notice').textContent = r.engine_notice;
    $('res-stale-pill').hidden = !state.stale;

    // 1. Bottleneck ranking (PRIMARY)
    const baseRun = state.pinned[0]?.result;
    const baseMap = new Map((baseRun?.bottlenecks || []).map((b) => [b.id, b.share_pct]));
    $('rank-list').innerHTML = r.bottlenecks.map((b, i) => {
      let deltaHtml = '';
      if (baseMap.has(b.id)) {
        const d = b.share_pct - baseMap.get(b.id);
        if (Math.abs(d) >= 1) {
          deltaHtml = `<span class="rank-delta ${d > 0 ? 'up' : 'dn'}">${d > 0 ? '+' : ''}${d}%</span>`;
        }
      }
      return `
        <div class="rank-row">
          <div class="rank-row-top">
            <span class="rank-title">
              <span class="num">#${i + 1}</span>
              <span>${esc(b.title)}</span>
              ${b.dominant ? '<span class="dom-pill">Dominant</span>' : ''}
            </span>
            <span class="rank-pct">${deltaHtml}${b.share_pct}%</span>
          </div>
          <div class="rank-bar"><i style="width:${b.share_pct}%;background:${b.color}"></i></div>
          <div class="rank-desc">${esc(b.description)}</div>
        </div>
      `;
    }).join('');

    // 2. Predicted time & diagnostics (SECONDARY)
    const pt = r.predicted_time;
    const reg = r.regime;
    const pill = $('regime-pill');
    pill.textContent = reg.label;
    pill.className = 'regime-pill ' + reg.tone;
    $('pred-time').textContent = `~ ${fmtTime(pt.median_s)}`;
    $('pred-range').textContent = `(${fmtTime(pt.low_s)} – ${fmtTime(pt.high_s)})`;

    const d = r.diagnostics;
    const diags = [
      { l: 'Gel / wicking ratio (G/W)', v: d.gel_wick_ratio.toFixed(2), pct: Math.min(100, d.gel_wick_ratio * 35), col: '#9333EA' },
      { l: 'Swelling / cohesion margin', v: `${d.stress_margin.toFixed(2)}×`, pct: Math.min(100, d.stress_margin * 50), col: d.stress_margin >= 1 ? '#059669' : '#E11D48' },
      { l: 'Wetting exponent m', v: `${d.wetting_exponent_m.toFixed(2)} (${d.wetting_exponent_m > 0.72 ? 'Case II' : 'Darcy'})`, pct: Math.min(100, (d.wetting_exponent_m - 0.4) * 150), col: '#0284C7' },
      { l: '3D ASD percolation', v: `${(d.asd_volume_fraction * 100).toFixed(0)}% v/v (${d.asd_percolating ? 'Spanning' : 'Isolated'})`, pct: Math.min(100, d.asd_volume_fraction * 100), col: d.asd_percolating ? '#D97706' : '#059669' },
      { l: 'Salt gel suppression', v: `${d.salt_suppression_pct.toFixed(0)}%`, pct: d.salt_suppression_pct, col: '#10B981' },
    ];
    $('diag-grid').innerHTML = diags.map((g) => `
      <div class="diag-row">
        <span class="dl">${g.l}</span>
        <span class="dv">${g.v}</span>
        <div class="diag-meter"><i style="width:${Math.max(3, g.pct).toFixed(0)}%;background:${g.col}"></i></div>
      </div>
    `).join('');

    // 3. Top-5 Highest-Impact Interactive Parameters
    renderTop5Panel();

    // 4. Rebuild 3D CA geometry & Kinetics chart
    build3DFromCA(r.ca_3d);
    update3DFrame();
    renderKinetics();
  }

  function renderTop5Panel() {
    const r = state.result;
    const list = $('top5-list');
    if (!r || !list) return;
    const sensMap = new Map((r.sensitivity || []).map((s) => [s.key, s.span_min]));
    const keys = (r.top5_param_keys || []).slice(0, 5);
    list.innerHTML = keys
      .map((k) => state.paramMap[k])
      .filter(Boolean)
      .map((spec) => renderSliderHTML(spec, state.params[spec.key], sensMap.get(spec.key) ?? 0))
      .join('');
    bindSliderContainer(list, true);
  }

  // ── Real 3D Micro-CT Voxel CA Renderer (Three.js InstancedMesh) ─────────
  const gl = {
    inited: false,
    renderer: null,
    scene: null,
    camera: null,
    controls: null,
    mesh: null,
    ca: null, // decoded { shape, n, coords, phases, frames }
    dummy: null,
    colorTmp: null,
  };

  function init3D() {
    if (gl.inited || typeof THREE === 'undefined') return;
    const canvas = $('asd-gl');
    if (!canvas) return;
    gl.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    gl.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    gl.scene = new THREE.Scene();

    gl.camera = new THREE.PerspectiveCamera(36, 16 / 10, 0.1, 100);
    gl.camera.position.set(2.35, 1.85, 2.55);

    gl.controls = new THREE.OrbitControls(gl.camera, canvas);
    gl.controls.enableDamping = true;
    gl.controls.dampingFactor = 0.08;
    gl.controls.minDistance = 1.2;
    gl.controls.maxDistance = 8.0;

    gl.scene.add(new THREE.AmbientLight(0xffffff, 0.72));
    const dl1 = new THREE.DirectionalLight(0xffffff, 0.78);
    dl1.position.set(3, 5, 4);
    gl.scene.add(dl1);
    const dl2 = new THREE.DirectionalLight(0x93c5fd, 0.35);
    dl2.position.set(-4, -2, -3);
    gl.scene.add(dl2);

    gl.dummy = new THREE.Object3D();
    gl.colorTmp = new THREE.Color();
    gl.inited = true;

    window.addEventListener('resize', resize3D);
    resize3D();
    animate3D();
  }

  function resize3D() {
    if (!gl.inited) return;
    const wrap = $('asd-gl')?.parentElement;
    if (!wrap) return;
    const w = wrap.clientWidth;
    const h = wrap.clientHeight;
    if (w < 10 || h < 10) return;
    gl.renderer.setSize(w, h, false);
    gl.camera.aspect = w / h;
    gl.camera.updateProjectionMatrix();
  }

  function build3DFromCA(caRaw) {
    init3D();
    if (!gl.inited || !caRaw) return;
    if (gl.mesh) {
      gl.scene.remove(gl.mesh);
      gl.mesh.geometry.dispose();
      gl.mesh.material.dispose();
      gl.mesh = null;
    }

    const coords = b64ToU8(caRaw.coords_b64);
    const phases = b64ToU8(caRaw.phases_b64);
    const frames = caRaw.frames.map((f) => ({ t_s: f.t_s, states: b64ToU8(f.states_b64) }));
    const [nz, ny, nx] = caRaw.shape_zyx;
    const n = caRaw.n_voxels;

    gl.ca = { nz, ny, nx, n, coords, phases, frames };

    // Physical scaling: tablet diameter spans 2.0 scene units
    const scaleXY = 2.0 / Math.max(nx, ny, 1);
    const aspect = (state.structure?.thickness_mm || 3.5) / Math.max(state.structure?.diameter_mm || 10.0, 1.0);
    const scaleZ = (2.0 * aspect) / Math.max(nz, 1);
    gl.ca.scaleXY = scaleXY;
    gl.ca.scaleZ = scaleZ;

    const geo = new THREE.BoxGeometry(scaleXY * 0.94, scaleZ * 0.94, scaleXY * 0.94);
    const mat = new THREE.MeshStandardMaterial({ roughness: 0.42, metalness: 0.05 });
    gl.mesh = new THREE.InstancedMesh(geo, mat, n);
    gl.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    gl.scene.add(gl.mesh);
  }

  function renderStageLegend() {
    const leg = $('stage-legend');
    if (!leg) return;
    if (state.stageMode === 'states') {
      const items = [1, 2, 3, 4, 6, 7];
      leg.innerHTML = items.map((k) => `<span class="stage-chip"><i style="background:${STATE_INFO[k].color}"></i>${STATE_INFO[k].label}</span>`).join('');
    } else {
      const present = new Set();
      if (gl.ca) {
        for (let i = 0; i < gl.ca.n; i++) present.add(gl.ca.phases[i]);
      }
      const order = [2, 3, 4, 5, 6, 7, 9, 10, 0];
      const shown = order.filter((k) => present.has(k));
      leg.innerHTML = shown.map((k) => `<span class="stage-chip"><i style="background:${PHASE_INFO[k].color}"></i>${PHASE_INFO[k].label}</span>`).join('');
    }
  }

  function update3DFrame() {
    if (!gl.inited || !gl.mesh || !gl.ca || !state.result) return;
    const { nz, ny, nx, n, coords, phases, frames, scaleXY, scaleZ } = gl.ca;
    const k = state.result.kinetics;
    const tHorizon = k.t_horizon_s || 1800;
    const curT = state.tFrac * tHorizon;

    // Pick closest CA frame
    let fIdx = 0;
    let bestD = Infinity;
    for (let i = 0; i < frames.length; i++) {
      const dist = Math.abs(frames[i].t_s - curT);
      if (dist < bestD) { bestD = dist; fIdx = i; }
    }
    const states = frames[fIdx].states;

    const cx = (nx - 1) * 0.5;
    const cy = (ny - 1) * 0.5;
    const cz = (nz - 1) * 0.5;

    for (let i = 0; i < n; i++) {
      const vz = coords[i * 3];
      const vy = coords[i * 3 + 1];
      const vx = coords[i * 3 + 2];

      const px = (vx - cx) * scaleXY;
      const py = (vz - cz) * scaleZ; // vertical axis in Three.js is Y
      const pz = (vy - cy) * scaleXY;

      const st = states[i];
      const ph = phases[i];

      // Cutaway hides front-right quadrant (+x, +z) so tablet core is exposed
      const cutHidden = state.cutaway && px > 0.01 && pz > 0.01;
      // Hide empty open pores in states view so porosity reads cleanly as true voids
      const hideOpenPore = (state.stageMode === 'states' && st === 5) || (state.stageMode === 'phases' && ph === 0);

      if (cutHidden || hideOpenPore) {
        gl.dummy.position.set(0, 0, 0);
        gl.dummy.scale.set(0.0001, 0.0001, 0.0001);
      } else if (state.stageMode === 'states' && st === 7) {
        // Detached voxels drift slightly outward and shrink
        const drift = 1.0 + 0.28 * Math.min(1, state.tFrac * 1.3);
        gl.dummy.position.set(px * drift, py * drift - 0.10 * state.tFrac, pz * drift);
        gl.dummy.scale.set(0.45, 0.45, 0.45);
      } else {
        gl.dummy.position.set(px, py, pz);
        gl.dummy.scale.set(1, 1, 1);
      }
      gl.dummy.updateMatrix();
      gl.mesh.setMatrixAt(i, gl.dummy.matrix);

      const hex = state.stageMode === 'phases'
        ? (PHASE_INFO[ph]?.hex ?? 0x7C3AED)
        : (STATE_INFO[st]?.hex ?? 0x94A3B8);
      gl.colorTmp.setHex(hex);
      gl.mesh.setColorAt(i, gl.colorTmp);
    }

    gl.mesh.instanceMatrix.needsUpdate = true;
    if (gl.mesh.instanceColor) gl.mesh.instanceColor.needsUpdate = true;

    // Update scrubber & HUD
    $('time-scrub').value = Math.round(state.tFrac * 1000);
    $('scrub-time').textContent = `t = ${Math.round(curT)} s / ${Math.round(tHorizon)} s`;

    const kIdx = Math.min(k.t_s.length - 1, Math.round(state.tFrac * (k.t_s.length - 1)));
    const dm = k.disintegrated_mass_pct[kIdx] ?? 0;
    const frag = k.max_fragment_mm?.[kIdx];
    const modeTag = state.stageMode === 'phases'
      ? `Homogeneous blend (Δx=${state.simVoxelUm} µm)`
      : `Disintegrated ${dm.toFixed(0)}%${frag != null ? ` · Max frag ${frag.toFixed(1)} mm` : ''}`;
    $('stage-hud').textContent = `t = ${Math.round(curT)} s · ${modeTag}`;

    renderStageLegend();
    updateKineticsCursor();
  }

  let lastTs = 0;
  function animate3D(ts) {
    requestAnimationFrame(animate3D);
    if (!gl.inited) return;
    if (state.playing && state.result && state.activeTab === 'results') {
      const dt = lastTs ? Math.min(0.1, (ts - lastTs) / 1000) : 0.016;
      const spd = Number($('play-speed')?.value || 1);
      state.tFrac += dt * 0.08 * spd;
      if (state.tFrac >= 1) state.tFrac = 0;
      update3DFrame();
    }
    lastTs = ts || 0;
    if (state.activeTab === 'results') {
      gl.controls.update();
      gl.renderer.render(gl.scene, gl.camera);
    }
  }

  // ── Kinetics SVG Chart ──────────────────────────────────────────────────
  function renderKinetics() {
    const svg = $('kin-svg');
    const r = state.result;
    if (!svg || !r) return;
    const k = r.kinetics;
    const W = 680, H = 215;
    const pad = { l: 42, r: 16, t: 12, b: 28 };
    const pw = W - pad.l - pad.r;
    const ph = H - pad.t - pad.b;
    const tMax = k.t_horizon_s || 1800;

    const xOf = (t) => pad.l + (t / tMax) * pw;
    const yOf = (p) => pad.t + ph - (Math.max(0, Math.min(100, p)) / 100) * ph;
    const pathOf = (arr, tArr) => arr.map((v, i) => `${i === 0 ? 'M' : 'L'}${xOf(tArr[i]).toFixed(1)},${yOf(v).toFixed(1)}`).join(' ');

    const isDark = document.documentElement.classList.contains('dark');
    const gridCol = isDark ? '#1E293B' : '#E2E8F0';
    const txtCol = isDark ? '#94A3B8' : '#64748B';

    let html = '';
    for (const p of [0, 25, 50, 75, 100]) {
      const y = yOf(p);
      html += `<line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="${gridCol}" stroke-width="1"/>`;
      html += `<text x="${pad.l - 6}" y="${y + 3}" text-anchor="end" font-size="10" fill="${txtCol}" font-family="ui-monospace,monospace">${p}%</text>`;
    }
    for (let i = 0; i <= 5; i++) {
      const t = (tMax * i) / 5;
      const x = xOf(t);
      html += `<text x="${x}" y="${H - 8}" text-anchor="middle" font-size="10" fill="${txtCol}" font-family="ui-monospace,monospace">${tMax >= 300 ? (t / 60).toFixed(0) + 'm' : Math.round(t) + 's'}</text>`;
    }

    // Dashed pinned baseline overlay
    const baseK = state.pinned[0]?.result?.kinetics;
    $('leg-base').hidden = !baseK;
    if (baseK) {
      const bx = (t) => pad.l + Math.min(1, t / tMax) * pw;
      const bp = baseK.disintegrated_mass_pct.map((v, i) => `${i === 0 ? 'M' : 'L'}${bx(baseK.t_s[i]).toFixed(1)},${yOf(v).toFixed(1)}`).join(' ');
      html += `<path d="${bp}" fill="none" stroke="${txtCol}" stroke-width="1.8" stroke-dasharray="5,4" opacity="0.8"/>`;
    }

    html += `<path d="${pathOf(k.water_uptake_pct, k.t_s)}" fill="none" stroke="#06B6D4" stroke-width="2"/>`;
    html += `<path d="${pathOf(k.gel_blocked_pct, k.t_s)}" fill="none" stroke="#9333EA" stroke-width="2"/>`;
    html += `<path d="${pathOf(k.disintegrant_force_pct, k.t_s)}" fill="none" stroke="#EA580C" stroke-width="2"/>`;
    html += `<path d="${pathOf(k.disintegrated_mass_pct, k.t_s)}" fill="none" stroke="#1D4ED8" stroke-width="2.5"/>`;

    const cx = xOf(state.tFrac * tMax);
    html += `<line id="kin-cursor" x1="${cx.toFixed(1)}" y1="${pad.t}" x2="${cx.toFixed(1)}" y2="${H - pad.b}" stroke="#0F172A" stroke-width="1.5" stroke-dasharray="3,2" opacity="0.65"/>`;
    svg.innerHTML = html;
  }

  function updateKineticsCursor() {
    const cur = $('kin-cursor');
    if (!cur || !state.result) return;
    const x = 42 + state.tFrac * (680 - 42 - 16);
    cur.setAttribute('x1', x.toFixed(1));
    cur.setAttribute('x2', x.toFixed(1));
  }

  function initKineticsScrub() {
    const svg = $('kin-svg');
    if (!svg) return;
    let dragging = false;
    const scrubFromEvent = (e) => {
      const rect = svg.getBoundingClientRect();
      const relX = ((e.clientX - rect.left) / rect.width) * 680;
      state.tFrac = Math.max(0, Math.min(1, (relX - 42) / (680 - 42 - 16)));
      update3DFrame();
    };
    svg.addEventListener('pointerdown', (e) => { dragging = true; state.playing = false; $('btn-play').textContent = 'Play'; scrubFromEvent(e); });
    window.addEventListener('pointermove', (e) => { if (dragging) scrubFromEvent(e); });
    window.addEventListener('pointerup', () => { dragging = false; });
  }

  // ── TAB 4: Compare & Calibrate ──────────────────────────────────────────
  function pinCurrent(labelOverride) {
    if (!state.result) { toast('Run a simulation before pinning.'); return; }
    const label = labelOverride || `${state.structure?.source_label || 'Run'} · Δx=${state.simVoxelUm}µm (#${state.pinned.length + 1})`;
    state.pinned.push({
      id: 'pin_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6),
      label,
      payload: JSON.parse(JSON.stringify(buildPayload())),
      result: JSON.parse(JSON.stringify(state.result)),
    });
    $('tab-pin-count').textContent = String(state.pinned.length);
    renderCompareTable();
    renderResults();
    toast(`Pinned "${label}"`);
  }

  async function runCompareBenchmark() {
    const btn = $('btn-cmp-benchmark');
    if (btn) { btn.disabled = true; btn.textContent = 'Running 3D benchmark…'; }
    try {
      const specs = [
        { label: 'Scan A (25% laser · baseline)', payload: { exemplar_id: 'exemplar_scan_a', structure: { sim_voxel_um: 25 } } },
        { label: 'Scan B (40%/55% laser · dense)', payload: { exemplar_id: 'exemplar_scan_b', structure: { sim_voxel_um: 25 } } },
        { label: 'Scan A + 4% CCS + 4% KCl (rescued)', payload: { exemplar_id: 'exemplar_scan_a', structure: { sim_voxel_um: 25 }, params: { whatif_ccs_pct: 4.0, whatif_salt_pct: 4.0 } } },
      ];
      state.pinned = [];
      for (const s of specs) {
        const resp = await fetch('/api/asd/simulate', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(s.payload),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const res = await resp.json();
        state.pinned.push({ id: 'bm_' + state.pinned.length, label: s.label, payload: s.payload, result: res });
      }
      $('tab-pin-count').textContent = String(state.pinned.length);
      renderCompareTable();
      renderResults();
      toast('Scan A vs Scan B + Rescued benchmark pinned');
    } catch (e) {
      toast(`Benchmark failed: ${e.message}`);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Compare Scan A vs B + Rescued'; }
    }
  }

  function renderCompareTable() {
    const tbody = $('cmp-body');
    if (!tbody) return;
    $('tab-pin-count').textContent = String(state.pinned.length);
    if (!state.pinned.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--mute);padding:26px">No pinned scenarios yet. Click <b>Pin run</b> or run <b>Compare Scan A vs B + Rescued</b>.</td></tr>`;
      return;
    }
    tbody.innerHTML = state.pinned.map((p, idx) => {
      const r = p.result;
      const top = r.bottlenecks[0];
      return `
        <tr class="${idx === 0 ? 'is-base' : ''}">
          <td><strong>${esc(p.label)}</strong>${idx === 0 ? ' <span class="mode-badge">Baseline</span>' : ''}</td>
          <td class="mono">ε_open ${r.structure.open_porosity_pct}% · Δx=${r.structure.sim_voxel_um}µm</td>
          <td>${esc(top.title)} <span class="mono">(${top.share_pct}%)</span></td>
          <td><span class="regime-pill ${r.regime.tone}">${esc(r.regime.label)}</span></td>
          <td class="mono">${r.diagnostics.gel_wick_ratio.toFixed(2)}</td>
          <td class="mono"><strong>${fmtTime(r.predicted_time.median_s)}</strong> <span style="color:var(--mute)">(${fmtTime(r.predicted_time.low_s)}–${fmtTime(r.predicted_time.high_s)})</span></td>
          <td style="text-align:right;white-space:nowrap">
            ${idx > 0 ? `<button type="button" class="btn ghost sm" data-base="${idx}">Set baseline</button>` : ''}
            <button type="button" class="btn ghost sm" data-rmpin="${idx}">Remove</button>
          </td>
        </tr>
      `;
    }).join('');

    tbody.querySelectorAll('[data-base]').forEach((b) => {
      b.addEventListener('click', () => {
        const i = Number(b.dataset.base);
        const [item] = state.pinned.splice(i, 1);
        state.pinned.unshift(item);
        renderCompareTable();
        renderResults();
      });
    });
    tbody.querySelectorAll('[data-rmpin]').forEach((b) => {
      b.addEventListener('click', () => {
        state.pinned.splice(Number(b.dataset.rmpin), 1);
        renderCompareTable();
        renderResults();
      });
    });
  }

  async function runCalibration() {
    const targetMin = Number($('cal-target-min').value);
    if (!Number.isFinite(targetMin) || targetMin <= 0) { toast('Enter a positive USP time (min).'); return; }
    const btn = $('btn-run-calibrate');
    btn.disabled = true;
    btn.textContent = 'Fitting k_gel…';
    try {
      const resp = await fetch('/api/asd/calibrate', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...buildPayload(), target_time_min: targetMin }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const cal = await resp.json();
      state.lastCalibration = cal;
      const box = $('cal-result');
      box.hidden = false;
      box.textContent = `Fitted k_gel = ${cal.fitted_k_gel_um_s05} µm/s⁰·⁵ → Predicted ${cal.predicted_time_min} min vs Target ${cal.target_time_min} min (residual ${cal.residual_min >= 0 ? '+' : ''}${cal.residual_min} min)`;
      $('btn-apply-cal').hidden = false;
    } catch (e) {
      toast(`Calibration failed: ${e.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = 'Fit k_gel to USP data';
    }
  }

  // ── Bootstrap & Event Listeners ─────────────────────────────────────────
  function wireGlobalControls() {
    // Workflow tabs
    document.querySelectorAll('.wf-tab').forEach((b) => {
      b.addEventListener('click', () => setActiveTab(b.dataset.tab));
    });

    // Scan switcher dropdown
    $('scan-switch').addEventListener('change', (e) => loadSource(e.target.value, true));

    // Voxel size buttons
    document.querySelectorAll('#voxel-size-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.simVoxelUm = Number(b.dataset.um);
        state.stale = true;
        syncHeaderControls();
        renderCtMetricsStrip();
        renderFormulationTable();
        renderBlend2D();
        updateRunSummaryText();
      });
    });

    // Seed input
    $('cfg-seed').addEventListener('change', (e) => {
      state.seed = Math.max(1, Number(e.target.value) || 42);
      state.stale = true;
      renderBlend2D();
    });

    // Add formulation component from preset
    $('btn-add-comp').addEventListener('click', () => {
      const pid = $('preset-add-select').value;
      const p = state.schema.excipient_presets.find((x) => x.id === pid);
      if (!p) return;
      const uid = p.id + '_' + Date.now().toString(36).slice(-3);
      state.formulation.push({
        id: uid,
        name: p.name,
        role: p.role,
        weight_pct: p.role === 'lubricant' ? 1.0 : p.role === 'disintegrant' ? 4.0 : p.role.startsWith('salt') ? 4.0 : 15.0,
        true_density_g_cm3: p.true_density_g_cm3,
        contact_angle_deg: p.contact_angle_deg,
        d10_um: p.d10_um,
        d50_um: p.d50_um,
        d90_um: p.d90_um,
      });
      state.stale = true;
      renderFormulationTable();
      renderBlend2D();
      updateRunSummaryText();
      toast(`Added ${p.name} — click "Tune →" to adjust its parameters`);
    });

    // Step navigation & run buttons
    $('btn-goto-setup2').addEventListener('click', () => setActiveTab('setup2'));
    $('btn-back-setup1').addEventListener('click', () => setActiveTab('setup1'));
    $('btn-res-edit-setup').addEventListener('click', () => setActiveTab('setup2'));
    $('btn-open-all-params').addEventListener('click', () => setActiveTab('setup2'));

    $('btn-run-sim').addEventListener('click', () => runSimulation(true));
    $('btn-top-run').addEventListener('click', () => runSimulation(true));
    $('btn-rerun-top5').addEventListener('click', () => runSimulation(false));

    // Reset buttons
    $('btn-reset-all-params').addEventListener('click', () => {
      const ex = state.schema.exemplars.find((e) => e.id === state.exemplarId) || state.schema.exemplars[0];
      for (const p of state.schema.parameters) state.params[p.key] = p.default;
      Object.assign(state.params, ex.parameter_overrides || {});
      state.stale = true;
      renderSetup2();
      toast('Reset all parameters to literature defaults');
    });

    $('btn-reset-comp').addEventListener('click', () => {
      const ex = state.schema.exemplars.find((e) => e.id === state.exemplarId) || state.schema.exemplars[0];
      const keys = getParamKeysForItem(state.selectedCompKey);
      for (const k of keys) {
        const spec = state.paramMap[k];
        if (!spec) continue;
        state.params[k] = (ex.parameter_overrides && k in ex.parameter_overrides) ? ex.parameter_overrides[k] : spec.default;
      }
      state.stale = true;
      renderSetup2();
      toast('Reset component parameters');
    });

    // Medium & Endpoint inputs on Step 2
    $('cfg-med-preset').addEventListener('change', (e) => {
      const m = state.schema.medium_presets.find((x) => x.id === e.target.value);
      if (m) {
        state.medium = { preset_id: m.id, name: m.name, temp_c: m.temp_c, ph: m.ph, ionic_strength_m: m.ionic_strength_m, viscosity_mpas: m.viscosity_mpas };
        $('cfg-temp').value = m.temp_c;
        $('cfg-ph').value = m.ph;
        state.stale = true;
        updateRunSummaryText();
      }
    });
    $('cfg-temp').addEventListener('change', (e) => { state.medium.temp_c = Number(e.target.value) || 37; state.stale = true; });
    $('cfg-ph').addEventListener('change', (e) => { state.medium.ph = Number(e.target.value) || 1.45; state.stale = true; updateRunSummaryText(); });
    document.querySelectorAll('input[name="ep-mode"]').forEach((r) => {
      r.addEventListener('change', () => { state.endpoint.mode = r.value; state.stale = true; });
    });
    $('cfg-frag-mm').addEventListener('change', (e) => { state.endpoint.max_fragment_mm = Number(e.target.value) || 2.0; state.stale = true; });
    $('cfg-det-pct').addEventListener('change', (e) => { state.endpoint.detached_pct = Number(e.target.value) || 90; state.stale = true; });

    // 3D Stage controls
    document.querySelectorAll('#stage-mode-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.stageMode = b.dataset.mode;
        document.querySelectorAll('#stage-mode-group .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
        update3DFrame();
      });
    });
    $('btn-cutaway').addEventListener('click', () => {
      state.cutaway = !state.cutaway;
      $('btn-cutaway').textContent = `Cut-away: ${state.cutaway ? 'On' : 'Off'}`;
      $('btn-cutaway').setAttribute('aria-pressed', state.cutaway ? 'true' : 'false');
      update3DFrame();
    });
    $('btn-cam-reset').addEventListener('click', () => {
      if (!gl.inited) return;
      gl.camera.position.set(2.35, 1.85, 2.55);
      gl.controls.target.set(0, 0, 0);
      gl.controls.update();
    });
    $('btn-play').addEventListener('click', () => {
      state.playing = !state.playing;
      $('btn-play').textContent = state.playing ? 'Pause' : 'Play';
    });
    $('time-scrub').addEventListener('input', (e) => {
      state.playing = false;
      $('btn-play').textContent = 'Play';
      state.tFrac = Number(e.target.value) / 1000;
      update3DFrame();
    });

    // Pin, Compare, Export, Calibrate
    $('btn-pin').addEventListener('click', () => pinCurrent());
    $('btn-pin-here').addEventListener('click', () => pinCurrent());
    $('btn-clear-pins').addEventListener('click', () => {
      state.pinned = [];
      renderCompareTable();
      renderResults();
    });
    $('btn-cmp-benchmark').addEventListener('click', runCompareBenchmark);
    $('btn-run-calibrate').addEventListener('click', runCalibration);
    $('btn-apply-cal').addEventListener('click', () => {
      if (!state.lastCalibration) return;
      state.params.k_gel_um_s05 = state.lastCalibration.fitted_k_gel_um_s05;
      state.stale = true;
      toast(`Applied fitted k_gel = ${state.params.k_gel_um_s05} µm/s⁰·⁵`);
      runSimulation(true);
    });
    $('btn-export').addEventListener('click', () => {
      const blob = new Blob([JSON.stringify({ payload: buildPayload(), result: state.result, pinned: state.pinned }, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `asd_disintegration_${state.exemplarId}_${state.simVoxelUm}um.json`;
      a.click();
    });
  }

  async function init() {
    initTheme();
    initBlendHover();
    initKineticsScrub();

    try {
      const resp = await fetch('/api/asd/schema', { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.schema = await resp.json();
      for (const p of state.schema.parameters) state.paramMap[p.key] = p;
      $('asd-ver').textContent = `ASD v${state.schema.version}`;

      // Populate dropdowns
      const sw = $('scan-switch');
      sw.innerHTML = [
        ...state.schema.exemplars.map((e) => `<option value="${esc(e.id)}">${esc(e.short_name)}</option>`),
        ...(state.schema.ct_runs || []).map((r) => `<option value="run:${esc(r.id)}">Workspace CT · ${esc(r.sample)}</option>`),
      ].join('');

      $('preset-add-select').innerHTML = state.schema.excipient_presets
        .map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${(ROLE_META[p.role]||{}).label || p.role})</option>`)
        .join('');

      $('cfg-med-preset').innerHTML = state.schema.medium_presets
        .map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`)
        .join('');

      wireGlobalControls();

      // Default to URL ?run= or ?exemplar= or Scan A; pre-run 3D CA in background while landing on Tab 1
      const qp = new URLSearchParams(location.search);
      const initialSrc = qp.get('run') ? 'run:' + qp.get('run') : (qp.get('exemplar') || 'exemplar_scan_a');
      loadSource(initialSrc, true);
      setActiveTab('setup1');
    } catch (e) {
      $('wb-meta').textContent = `Failed to initialize simulator: ${e.message}`;
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();

/* ASD Tablet Disintegration Simulator (v2.1) — Full Micro-CT Voxel CA & Volume-PSD Frontend */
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
    0:  { label: 'Open CT pore',        color: '#06B6D4', hex: 0x06B6D4 },
    1:  { label: 'Closed CT pore',      color: '#F59E0B', hex: 0xF59E0B },
    2:  { label: 'ASD Polymer (res.)',  color: '#9333EA', hex: 0x9333EA },
    3:  { label: 'Insol. Filler (res.)',color: '#64748B', hex: 0x64748B },
    4:  { label: 'Sol. Filler (res.)',  color: '#0EA5E9', hex: 0x0EA5E9 },
    5:  { label: 'Disintegrant (res.)', color: '#F97316', hex: 0xF97316 },
    6:  { label: 'Kosmo. Salt (res.)',  color: '#10B981', hex: 0x10B981 },
    7:  { label: 'Efferv. Salt (res.)', color: '#14B8A6', hex: 0x14B8A6 },
    8:  { label: 'Chao. Salt (res.)',   color: '#EC4899', hex: 0xEC4899 },
    9:  { label: 'Lubricant (res.)',    color: '#EAB308', hex: 0xEAB308 },
    10: { label: 'Sub-voxel PSD blend', color: '#8B5CF6', hex: 0x8B5CF6 },
  };

  // Raw CT label codes (1=solid, 2=open pore, 3=closed pore)
  const CT_LABEL_INFO = {
    1: { label: 'CT Solid matrix',    color: '#94A3B8', hex: 0x94A3B8 },
    2: { label: 'CT Open pore',       color: '#06B6D4', hex: 0x06B6D4 },
    3: { label: 'CT Closed pore',     color: '#F59E0B', hex: 0xF59E0B },
  };

  // Dynamic CA voxel states from engine.py
  const STATE_INFO = {
    1: { label: 'Dry solid',          color: '#94A3B8', hex: 0x94A3B8 },
    2: { label: 'Wetted solid',       color: '#06B6D4', hex: 0x06B6D4 },
    3: { label: 'Polymer gel',        color: '#A855F7', hex: 0xA855F7 },
    4: { label: 'Swelling disint.',   color: '#F97316', hex: 0xF97316 },
    5: { label: 'Open pore',          color: '#0EA5E9', hex: 0x0EA5E9 },
    6: { label: 'Gel-blocked pore',   color: '#C026D3', hex: 0xC026D3 },
    7: { label: 'Detached fragment',  color: '#60A5FA', hex: 0x60A5FA },
  };

  // Application state
  const state = {
    schema: null,
    paramMap: {},
    activeTab: 'setup1',
    sourceKey: 'exemplar_scan_a',
    exemplarId: 'exemplar_scan_a',
    runId: null,
    structure: null,
    simVoxelUm: 25,
    simDomain: 'full_tablet',   // 'full_tablet' | 'micro_rve'
    gridPreset: 'standard',     // 'standard' | 'fine' | 'ultrafine'
    seed: 42,
    formulation: [],
    medium: null,
    endpoint: { mode: 'fragment_mm', max_fragment_mm: 2.0, detached_pct: 90.0 },
    params: {},
    selectedCompKey: null,
    openInfoKeys: new Set(),
    result: null,
    ctPreview: null,
    stale: false,
    running: false,
    pinned: [],
    lastCalibration: null,
    // Tab 1 preview state (full voxelized CT tablet by default!)
    pvTab: 'ct3d',      // 'ct3d' | 'blend2d'
    ct3dColor: 'ct',    // 'ct' | 'phases'
    ct3dSlice: 'full',  // 'full' | 'cutaway' | 'slice'
    // Tab 3 3D Stage (full voxelized CT tablet by default!)
    stageMode: 'states', // 'states' | 'ct' | 'phases'
    stageSlice: 'full',  // 'full' | 'cutaway' | 'slice'
    playing: false,
    tFrac: 0.25,
    blendGrid: null,
    psdModalIdx: -1,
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
    const st = Number(spec.step) || 1;
    const dec = st < 0.01 ? 3 : (st < 0.1 || Math.abs(st * 10 - Math.round(st * 10)) > 1e-6) ? 2 : st < 1 ? 1 : 0;
    const u = spec.unit ? ` ${spec.unit}` : '';
    return n.toFixed(dec) + u;
  }

  const SESSION_KEY = 'tabpore.asd.session.v1';
  function saveSessionState() {
    try {
      const compactPins = (state.pinned || []).map((p) => {
        const res = p.result ? { ...p.result } : null;
        if (res && res.ca_3d) delete res.ca_3d; // keep pinned comparison lightweight (< 50 KB)
        return { id: p.id, label: p.label, payload: p.payload, result: res };
      });
      sessionStorage.setItem(SESSION_KEY, JSON.stringify({
        sourceKey: state.sourceKey,
        simVoxelUm: state.simVoxelUm,
        simDomain: state.simDomain,
        gridPreset: state.gridPreset,
        seed: state.seed,
        formulation: state.formulation,
        medium: state.medium,
        endpoint: state.endpoint,
        params: state.params,
        pinned: compactPins,
      }));
    } catch (e) { /* ignore quota / private-mode errors */ }
  }

  function loadSessionState() {
    try {
      const raw = sessionStorage.getItem(SESSION_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (e) { return null; }
  }

  function fmtTime(sec) {
    if (!Number.isFinite(sec)) return '—';
    if (sec < 120) return `${Math.round(sec)} s`;
    return `${(sec / 60).toFixed(1)} min`;
  }

  function fmtUm(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    return n < 10 ? n.toFixed(1) : String(Math.round(n));
  }

  function fmtCount(v) {
    const n = Number(v);
    if (!Number.isFinite(n) || n <= 0) return '0';
    if (n >= 1e12) return `${(n / 1e12).toFixed(2)}T`;
    if (n >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
    if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
    if (n >= 1e3) return `${(n / 1e3).toFixed(1)}k`;
    return Math.round(n).toLocaleString();
  }

  function fmtRam(gb) {
    const n = Number(gb);
    if (!Number.isFinite(n) || n <= 0) return '—';
    if (n >= 1024) return `${(n / 1024).toFixed(1)} TB`;
    if (n >= 10) return `${Math.round(n).toLocaleString()} GB`;
    return `${n.toFixed(1)} GB`;
  }

  function b64ToU8(b64) {
    const bin = atob(b64);
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return arr;
  }

  function b64ToI16(b64) {
    const u8 = b64ToU8(b64);
    return new Int16Array(u8.buffer, u8.byteOffset, Math.floor(u8.byteLength / 2));
  }

  function b64ToU16(b64) {
    const u8 = b64ToU8(b64);
    return new Uint16Array(u8.buffer, u8.byteOffset, Math.floor(u8.byteLength / 2));
  }

  function mulberry32(a) {
    return function () {
      let t = (a += 0x6D2B79F5);
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function erfApprox(x) {
    const sign = x >= 0 ? 1 : -1;
    const a = Math.abs(x);
    const t = 1 / (1 + 0.3275911 * a);
    const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-a * a);
    return sign * y;
  }
  function normCdf(z) {
    return 0.5 * (1 + erfApprox(z / Math.SQRT2));
  }

  // Analytical volume PSD split (matches parameters.py psd_volume_distribution down to 0.5 µm)
  function evalPsdSplit(row, dx) {
    const vx = Math.max(0.5, Number(dx) || 25);
    const cutoff = Math.max(0.7, vx * 1.4);
    const bins = Array.isArray(row.psd_bins) && row.psd_bins.length >= 2 ? row.psd_bins : null;
    if (bins) {
      let fRes = 0;
      let tot = 0;
      for (const b of bins) {
        const w = Number(b.vol_frac ?? b.vol_pct ?? 0);
        tot += w;
        if (Number(b.d_um) >= cutoff) fRes += w;
      }
      fRes = tot > 0 ? Math.max(0, Math.min(1, fRes / tot)) : 0;
      return {
        source: 'empirical_psd',
        d10: Number(row.d10_um) || 10,
        d50: Number(row.d50_um) || 50,
        d90: Number(row.d90_um) || 120,
        cutoff,
        fRes,
        fSub: 1 - fRes,
      };
    }
    const d50 = Math.max(0.2, Number(row.d50_um) || 65);
    const d10 = Math.max(0.1, Math.min(Number(row.d10_um) || d50 * 0.45, d50 * 0.95));
    const d90 = Math.max(d50 * 1.05, Number(row.d90_um) || d50 * 2.0);
    const z90 = 1.2815515655;
    const mu = Math.log(d50);
    const sigLo = Math.max(0.05, Math.log(d50 / d10) / z90);
    const sigHi = Math.max(0.05, Math.log(d90 / d50) / z90);
    const sigAtC = cutoff <= d50 ? sigLo : sigHi;
    const fSub = Math.max(0, Math.min(1, normCdf((Math.log(cutoff) - mu) / sigAtC)));
    return {
      source: 'd10_d50_d90_lognormal',
      d10, d50, d90, cutoff,
      fRes: 1 - fSub,
      fSub,
      sigLo, sigHi, mu,
    };
  }

  function computeVolumeFractions(rows) {
    const valid = rows.filter((r) => Number(r.weight_pct) > 0);
    const totalW = valid.reduce((a, r) => a + Number(r.weight_pct), 0) || 1;
    const rawV = valid.map((r) => (Number(r.weight_pct) / totalW) / Math.max(Number(r.true_density_g_cm3) || 1.3, 0.2));
    const sumV = rawV.reduce((a, x) => a + x, 0) || 1;
    return valid.map((r, i) => {
      const psd = evalPsdSplit(r, state.simVoxelUm);
      let asymWarn = null;
      if (psd.source !== 'empirical_psd' && psd.d10 > 0 && psd.d50 > psd.d10 && psd.d90 > psd.d50) {
        const ratio = (Math.log(psd.d90) - Math.log(psd.d50)) / (Math.log(psd.d50) - Math.log(psd.d10));
        if (ratio < 0.7 || ratio > 1.45) {
          asymWarn = `${r.name}: PSD log-asymmetry ${ratio.toFixed(2)} — consider uploading actual PSD CSV.`;
        }
      }
      const vf = rawV[i] / sumV;
      return {
        ...r,
        weight_pct_norm: 100 * (Number(r.weight_pct) / totalW),
        volume_fraction: vf,
        volume_pct: 100 * vf,
        psd,
        f_resolved: psd.fRes,
        f_subvoxel: psd.fSub,
        phi_resolved: vf * psd.fRes,
        phi_subvoxel: vf * psd.fSub,
        asymWarn,
      };
    });
  }

  // ── Theme toggle ────────────────────────────────────────────────────────
  function initTheme() {
    const btns = document.querySelectorAll('[data-theme-toggle]');
    const sync = () => {
      const dark = document.documentElement.classList.contains('dark');
      btns.forEach((b) => { b.textContent = dark ? '☀ Light' : '☾ Dark'; });
    };
    btns.forEach((b) => b.addEventListener('click', () => {
      document.documentElement.classList.add('theme-switching');
      const dark = document.documentElement.classList.toggle('dark');
      try { localStorage.setItem('tabpore.theme', dark ? 'dark' : 'light'); } catch (e) {}
      sync();
      if (state.result) renderKinetics();
      requestAnimationFrame(() => requestAnimationFrame(() => {
        document.documentElement.classList.remove('theme-switching');
      }));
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
      resizeViewer(glPreview);
      if (state.pvTab === 'blend2d') renderBlend2D();
    } else if (tabId === 'setup2') {
      renderSetup2();
    } else if (tabId === 'results') {
      resizeViewer(glMain);
      if (state.result) {
        updateMain3DFrame();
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
    scheduleCtPreview();
    if (autoRun) runSimulation(false);
  }

  function syncHeaderControls() {
    const sw = $('scan-switch');
    if (sw) sw.value = state.sourceKey;
    const poresLink = $('nav-pores-link');
    if (poresLink) {
      const fallbackRid = state.runId || state.schema?.ct_runs?.[0]?.id || null;
      poresLink.href = fallbackRid ? `/view?run=${encodeURIComponent(fallbackRid)}` : '/#queue';
    }
    $('wb-title').textContent = state.structure?.source_label || 'ASD Tablet Disintegration Simulator';
    const s = state.structure || {};
    const domLbl = state.simDomain === 'micro_rve' ? 'True-Scale RVE' : 'Full Tablet';
    $('wb-meta').textContent =
      `CT ε_open ${s.open_porosity_pct ?? '—'}% · ε_closed ${s.closed_porosity_pct ?? '—'}% · ` +
      `R_e ${s.effective_radius_um ?? '—'} µm · Sim Δx = ${state.simVoxelUm} µm (${domLbl} · ${state.gridPreset})`;
    $('cfg-seed').value = state.seed;
    const vxInp = $('cfg-voxel-um');
    if (vxInp) vxInp.value = state.simVoxelUm;
    document.querySelectorAll('#voxel-size-group .seg-btn').forEach((b) => {
      b.classList.toggle('active', Math.abs(Number(b.dataset.um) - state.simVoxelUm) < 1e-6);
    });
    document.querySelectorAll('#sim-domain-group .seg-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.dom === state.simDomain);
    });
    document.querySelectorAll('#grid-preset-group .seg-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.gp === state.gridPreset);
    });
    saveSessionState();
  }

  // ── TAB 1: Formulation, Volume PSD & Full CT Tablet Preview ─────────────
  function renderSetup1() {
    renderCtSourceCards();
    renderCtMetricsStrip();
    renderFormulationTable();
    if (state.pvTab === 'blend2d') renderBlend2D();
    updateRunSummaryText();
  }

  function renderCtSourceCards() {
    const userWrap = $('ct-user-cards');
    const benchWrap = $('ct-source-cards');
    const runs = state.schema.ct_runs || [];
    const cntEl = $('ct-runs-count');
    if (cntEl) cntEl.textContent = `(${runs.length})`;

    if (userWrap) {
      if (!runs.length) {
        userWrap.innerHTML = `
          <div class="ct-empty-hint">
            <span>No completed <b>tabpore</b> micro-CT scans in this workspace yet. Run a scan in <b>Pores (CT)</b>, attach an existing results folder, or click <b>Run sample CT scan</b> above to segment a real 3D tablet volume.</span>
          </div>
        `;
      } else {
        userWrap.innerHTML = runs.map((r) => {
          const s = r.structure;
          const key = 'run:' + r.id;
          return `
            <button type="button" class="ct-card real-ct ${state.sourceKey === key ? 'selected' : ''}" data-src="${esc(key)}">
              <div class="ct-card-title">
                <span>${esc(r.sample)}</span>
                <span class="perc-chip ok">${r.has_real_ct_volume ? 'Real 3D CT' : 'CT Summary'}</span>
              </div>
              <div class="ct-card-sub">ε_open ${s.open_porosity_pct}% · ε_closed ${s.closed_porosity_pct}% · R_e ${s.effective_radius_um} µm · vox ${s.voxel_size_um} µm</div>
              <div class="ct-card-note">${r.has_real_ct_volume ? 'Full segmented 3D micro-CT voxel volume loaded from tabpore viewer/' : 'Porosity & geometry extracted from tabpore summary.json'}</div>
            </button>
          `;
        }).join('');
        userWrap.querySelectorAll('.ct-card').forEach((btn) => {
          btn.addEventListener('click', () => loadSource(btn.dataset.src, false));
        });
      }
    }

    benchWrap.innerHTML = state.schema.exemplars.map((ex) => {
      const s = ex.structure;
      return `
        <button type="button" class="ct-card ${state.sourceKey === ex.id ? 'selected' : ''}" data-src="${esc(ex.id)}">
          <div class="ct-card-title">
            <span>${esc(ex.short_name)}</span>
            <span class="mode-badge">${ex.formulation.length} comp</span>
          </div>
          <div class="ct-card-sub">ε_open ${s.open_porosity_pct}% · R_e ${s.effective_radius_um} µm · σ_t ${s.dry_tensile_mpa} MPa</div>
          <div class="ct-card-note">${esc(ex.process)}</div>
        </button>
      `;
    }).join('');
    benchWrap.querySelectorAll('.ct-card').forEach((btn) => {
      btn.addEventListener('click', () => loadSource(btn.dataset.src, false));
    });
  }

  function rebuildScanSwitchDropdown() {
    const sw = $('scan-switch');
    if (!sw || !state.schema) return;
    sw.innerHTML = [
      ...(state.schema.ct_runs || []).map((r) => `<option value="run:${esc(r.id)}">Micro-CT · ${esc(r.sample)}</option>`),
      ...state.schema.exemplars.map((e) => `<option value="${esc(e.id)}">${esc(e.short_name)}</option>`),
    ].join('');
    sw.value = state.sourceKey;
  }

  async function refreshCtRuns(selectRunId) {
    try {
      const resp = await fetch('/api/asd/schema', { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.schema = await resp.json();
      rebuildScanSwitchDropdown();
      renderCtSourceCards();
      if (selectRunId) {
        loadSource('run:' + selectRunId, true);
      } else {
        toast(`Loaded ${(state.schema.ct_runs || []).length} completed tabpore CT scan(s)`);
      }
    } catch (e) {
      toast(`Failed to refresh CT scans: ${e.message}`);
    }
  }

  function renderCtMetricsStrip() {
    const s = state.structure || {};
    const domTxt = state.simDomain === 'micro_rve' ? 'True-Scale CT RVE (exact Δx)' : 'Full CT Tablet';
    $('ct-metrics-strip').innerHTML = `
      <span>Tablet: <b>Ø ${s.diameter_mm} × ${s.thickness_mm} mm</b></span>
      <span>Open porosity: <b>${s.open_porosity_pct}%</b></span>
      <span>Closed porosity: <b>${s.closed_porosity_pct}%</b></span>
      <span>Throat R_e: <b>${s.effective_radius_um} µm</b></span>
      <span>Tortuosity τ: <b>${s.tortuosity}</b></span>
      <span>Dry σ_t: <b>${state.params.dry_tensile_mpa?.toFixed(2)} MPa</b></span>
      <span>Sim Δx: <b>${state.simVoxelUm} µm</b> (cutoff ${fmtUm(state.simVoxelUm * 1.4)} µm · ${domTxt})</span>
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
      const psd = c ? c.psd : evalPsdSplit(row, state.simVoxelUm);
      const resPct = Math.round(psd.fRes * 100);
      const isEmp = psd.source === 'empirical_psd';
      const cls = resPct >= 85 ? 'res' : resPct <= 10 ? 'sub' : 'mix';
      const chipTxt = isEmp
        ? `Emp · ${resPct}% res`
        : (resPct >= 95 ? `${resPct}% res` : resPct <= 5 ? `${100 - resPct}% sub` : `${resPct}% res · ${100 - resPct}% sub`);
      const chipTip = `Volume PSD at Δx=${state.simVoxelUm} µm (cutoff ${fmtUm(psd.cutoff)} µm): ${resPct}% discrete 3D spheres, ${100 - resPct}% sub-voxel homogeneous fines`;
      return `
        <tr data-idx="${idx}">
          <td>
            <div style="display:flex;align-items:center;gap:5px">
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
          <td><input type="number" data-f="d10_um" min="0.1" max="400" step="0.5" value="${row.d10_um ?? 20}" ${isEmp ? 'disabled title="Derived from uploaded empirical PSD"' : ''}></td>
          <td><input type="number" data-f="d50_um" min="0.2" max="500" step="0.5" value="${row.d50_um ?? 60}" ${isEmp ? 'disabled title="Derived from uploaded empirical PSD"' : ''}></td>
          <td><input type="number" data-f="d90_um" min="0.5" max="1000" step="0.5" value="${row.d90_um ?? 140}" ${isEmp ? 'disabled title="Derived from uploaded empirical PSD"' : ''}></td>
          <td><span class="vreg-chip ${cls}" title="${esc(chipTip)}">${chipTxt}</span></td>
          <td style="text-align:right;white-space:nowrap">
            <button type="button" class="btn ghost sm" data-psd="${idx}" title="Inspect volume PSD curve or upload measured CSV">PSD</button>
            <button type="button" class="btn ghost sm" data-tune="${esc(row.id)}" title="Customize physics parameters for this component">Tune →</button>
            <button type="button" class="btn ghost sm" data-del="${idx}" title="Remove component" ${state.formulation.length <= 1 ? 'disabled' : ''}>×</button>
          </td>
        </tr>
      `;
    }).join('');

    tbody.querySelectorAll('input, select').forEach((inp) => {
      inp.addEventListener('change', () => {
        const tr = inp.closest('tr');
        const idx = Number(tr.dataset.idx);
        const f = inp.dataset.f;
        const row = state.formulation[idx];
        let val = inp.type === 'number' ? Number(inp.value) : inp.value;
        if (f === 'weight_pct') val = Math.max(0, Math.min(100, Number.isFinite(val) ? val : 0));
        if (f === 'true_density_g_cm3') val = Math.max(0.5, Math.min(3.5, Number.isFinite(val) ? val : 1.2));
        row[f] = val;
        if (f === 'd10_um' || f === 'd50_um' || f === 'd90_um') {
          let d10 = Math.max(0.1, Number(row.d10_um) || 10);
          let d50 = Math.max(0.2, Number(row.d50_um) || 40);
          let d90 = Math.max(0.5, Number(row.d90_um) || 100);
          let fixed = false;
          if (f === 'd10_um' && d10 > d50) { d10 = Math.max(0.1, +(d50 * 0.95).toFixed(1)); fixed = true; }
          if (f === 'd50_um') {
            if (d50 < d10) { d10 = Math.max(0.1, +(d50 * 0.95).toFixed(1)); fixed = true; }
            if (d50 > d90) { d90 = +(d50 * 1.05).toFixed(1); fixed = true; }
          }
          if (f === 'd90_um' && d90 < d50) { d90 = +(d50 * 1.05).toFixed(1); fixed = true; }
          row.d10_um = d10;
          row.d50_um = d50;
          row.d90_um = d90;
          if (fixed) toast('Adjusted PSD quantiles to maintain D10 ≤ D50 ≤ D90');
        }
        state.stale = true;
        saveSessionState();
        renderFormulationTable();
        if (state.pvTab === 'blend2d') renderBlend2D();
        scheduleCtPreview();
        updateRunSummaryText();
      });
    });

    tbody.querySelectorAll('[data-psd]').forEach((btn) => {
      btn.addEventListener('click', () => openPsdDialog(Number(btn.dataset.psd)));
    });

    tbody.querySelectorAll('[data-tune]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedCompKey = btn.dataset.tune;
        setActiveTab('setup2');
      });
    });

    tbody.querySelectorAll('[data-del]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.del);
        if (state.formulation.length <= 1) return;
        const removed = state.formulation.splice(idx, 1)[0];
        if (state.selectedCompKey === removed.id) {
          state.selectedCompKey = state.formulation[0]?.id || '_tablet_medium';
        }
        state.stale = true;
        saveSessionState();
        renderFormulationTable();
        if (state.pvTab === 'blend2d') renderBlend2D();
        scheduleCtPreview();
        updateRunSummaryText();
      });
    });

    // Summary bars, total PSD split & percolation check
    const rawSum = state.formulation.reduce((a, r) => a + (Number(r.weight_pct) || 0), 0);
    const totResPct = conv.reduce((a, c) => a + c.phi_resolved * 100, 0);
    const totSubPct = Math.max(0, 100 - totResPct);
    const sumOff = Math.abs(rawSum - 100) > 0.5;
    const sumWarnTxt = rawSum <= 0
      ? ' · ⚠ Total must be > 0%'
      : sumOff
        ? ' · ⚠ != 100% (auto-normalized)'
        : '';
    const wtEl = $('form-wt-sum');
    wtEl.textContent = `Total: ${rawSum.toFixed(1)}% w/w${sumWarnTxt} · Solid PSD split: ${totResPct.toFixed(0)}% resolved / ${totSubPct.toFixed(0)}% sub-voxel`;
    wtEl.style.color = rawSum <= 0 ? 'var(--bad)' : sumOff ? 'var(--warn-ink)' : '';
    ['btn-run-sim', 'btn-top-run'].forEach((id) => {
      const b = $(id);
      if (b && !state.running) b.disabled = rawSum <= 0;
    });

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
      `Each component's volume PSD is voxelized into discrete 3D spheres pooled and randomly interleaved across all components inside the CT solid mask.`;

    const warns = conv.map((c) => c.asymWarn).filter(Boolean);
    if (sumOff && rawSum > 0) {
      warns.unshift(`Weight percentages sum to ${rawSum.toFixed(1)}% (not 100%) — fractions are auto-normalized to 100% for simulation.`);
    }
    $('setup1-psd-warns').innerHTML = warns.length ? warns.map((w) => `⚠ ${esc(w)}`).join('<br>') : '';

    // Update blend summary text on Tab 1 right card
    const isRve = state.simDomain === 'micro_rve';
    let modeLabel = isRve ? 'True-Scale 1:1 Spheres + Sub-voxel' : 'Coarse-Grained Full Tablet (Parcels)';
    if (totResPct <= 10) modeLabel = 'Homogenized effective medium';
    else if (totSubPct <= 10) modeLabel = isRve ? 'True-Scale 1:1 Particle-Resolved' : 'Coarse-Grained Full Tablet (Parcels)';
    $('blend-mode-badge').textContent = modeLabel;
    const cutTxt = fmtUm(state.simVoxelUm * 1.4);
    $('blend-explain').textContent = isRve
      ? `True-Scale CT RVE at exact Δx = ${state.simVoxelUm} µm (cutoff ${cutTxt} µm): ` +
        `${totResPct.toFixed(0)}% of CT solid volume is packed with literal 1:1 volume-PSD spheres randomly interleaved across components, ` +
        `while ${totSubPct.toFixed(0)}% (fines < ${cutTxt} µm) forms the homogeneous sub-voxel matrix.`
      : `Full CT Tablet (coarse-grained parcel grid, PSD cutoff ${cutTxt} µm): ` +
        `${totResPct.toFixed(0)}% of CT solid volume uses representative coarse-grained parcels matching the volume-PSD ratios across the whole tablet silhouette, ` +
        `while ${totSubPct.toFixed(0)}% (< ${cutTxt} µm) forms the sub-voxel matrix. Switch to True-Scale CT RVE for literal 1:1 spheres.`;
  }

  // ── Volume PSD Viewer & Empirical Upload Modal ──────────────────────────
  function openPsdDialog(idx) {
    state.psdModalIdx = idx;
    const row = state.formulation[idx];
    if (!row) return;
    $('psd-dlg-title').textContent = `Volume PSD · ${row.name}`;
    const errEl = $('psd-dlg-err');
    if (errEl) { errEl.hidden = true; errEl.textContent = ''; }
    const existing = Array.isArray(row.psd_bins) && row.psd_bins.length >= 2
      ? row.psd_bins.map((b) => `${b.d_um}, ${b.vol_pct ?? (b.vol_frac * 100).toFixed(2)}`).join('\n')
      : '';
    $('psd-text').value = existing;
    renderPsdChart(row);
    $('psd-dlg').showModal();
  }

  function renderPsdChart(row) {
    const svg = $('psd-svg');
    const psd = evalPsdSplit(row, state.simVoxelUm);
    const isEmp = psd.source === 'empirical_psd';
    $('psd-dlg-badge').textContent = isEmp ? `Empirical PSD (${row.psd_bins.length} bins)` : 'Split log-normal (D10/D50/D90)';
    $('psd-dlg-meta').textContent =
      `D10 = ${psd.d10} µm · D50 = ${psd.d50} µm · D90 = ${psd.d90} µm · Cutoff 1.4·Δx = ${fmtUm(psd.cutoff)} µm ` +
      `→ ${(psd.fRes * 100).toFixed(1)}% spheres / ${(psd.fSub * 100).toFixed(1)}% sub-voxel`;

    const W = 600, H = 185, pad = { l: 38, r: 16, t: 24, b: 28 };
    const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
    const dMin = Math.max(0.2, Math.min(psd.d10 * 0.25, psd.cutoff * 0.4, 1.5));
    const dMax = Math.max(psd.d90 * 2.4, psd.cutoff * 2.5, 400);
    const lnMin = Math.log(dMin), lnMax = Math.log(dMax);
    const xOf = (d) => pad.l + ((Math.log(Math.max(dMin, Math.min(dMax, d))) - lnMin) / (lnMax - lnMin)) * pw;

    const isDark = document.documentElement.classList.contains('dark');
    const gridCol = isDark ? '#1E293B' : '#E2E8F0';
    const txtCol = isDark ? '#94A3B8' : '#64748B';
    const pillBg = isDark ? '#0F172A' : '#FFFFFF';

    // Build log-spaced density bars
    let bars = [];
    if (isEmp) {
      const mx = Math.max(...row.psd_bins.map((b) => Number(b.vol_pct ?? b.vol_frac * 100) || 0), 1e-6);
      bars = row.psd_bins.map((b) => ({
        d: Number(b.d_um),
        yNorm: (Number(b.vol_pct ?? b.vol_frac * 100) || 0) / mx,
      }));
    } else {
      const N = 48;
      const pts = [];
      for (let i = 0; i < N; i++) {
        const lnD = lnMin + ((lnMax - lnMin) * (i + 0.5)) / N;
        const d = Math.exp(lnD);
        const sig = d <= psd.d50 ? psd.sigLo : psd.sigHi;
        const dens = Math.exp(-0.5 * ((lnD - psd.mu) / sig) ** 2) / sig;
        pts.push({ d, dens });
      }
      const mx = Math.max(...pts.map((p) => p.dens), 1e-9);
      bars = pts.map((p) => ({ d: p.d, yNorm: p.dens / mx }));
    }

    let html = `<line x1="${pad.l}" y1="${pad.t + ph}" x2="${W - pad.r}" y2="${pad.t + ph}" stroke="${gridCol}" stroke-width="1"/>`;
    const bw = Math.max(4, Math.min(18, pw / Math.max(bars.length, 10) - 1.5));
    for (const b of bars) {
      const x = xOf(b.d) - bw * 0.5;
      const h = Math.max(1, b.yNorm * (ph - 6));
      const col = b.d >= psd.cutoff ? '#0284C7' : '#9333EA';
      html += `<rect x="${x.toFixed(1)}" y="${(pad.t + ph - h).toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${col}" opacity="0.82" rx="1.5"/>`;
    }

    // X-axis log ticks (down to 0.5 µm)
    for (const tk of [0.5, 1, 2, 5, 10, 25, 50, 100, 250, 500]) {
      if (tk < dMin || tk > dMax) continue;
      const tx = xOf(tk);
      html += `<line x1="${tx.toFixed(1)}" y1="${pad.t + ph}" x2="${tx.toFixed(1)}" y2="${pad.t + ph + 4}" stroke="${txtCol}"/>`;
      html += `<text x="${tx.toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="10" fill="${txtCol}" font-family="ui-monospace,monospace">${tk}µm</text>`;
    }

    // Cutoff line at 1.4 * dx with top-band pill badge so it never overlaps histogram peaks
    const cx = xOf(psd.cutoff);
    const cutLabel = `1.4·Δx = ${fmtUm(psd.cutoff)} µm`;
    const lblW = cutLabel.length * 6.3 + 10;
    const lblX = Math.max(pad.l, Math.min(W - pad.r - lblW, cx - lblW * 0.5));
    html += `<line x1="${cx.toFixed(1)}" y1="${pad.t - 4}" x2="${cx.toFixed(1)}" y2="${pad.t + ph}" stroke="#EF4444" stroke-width="1.8" stroke-dasharray="4,3"/>`;
    html += `<rect x="${lblX.toFixed(1)}" y="3" width="${lblW.toFixed(1)}" height="16" rx="4" fill="${pillBg}" stroke="#EF4444" stroke-width="1"/>`;
    html += `<text x="${(lblX + lblW * 0.5).toFixed(1)}" y="14" text-anchor="middle" font-size="10" font-weight="600" fill="#EF4444" font-family="ui-monospace,monospace">${cutLabel}</text>`;
    svg.innerHTML = html;
  }

  // ── 2D Real Micro-CT Mid-Slice Spherical Blend Probe (Tab 1 secondary tab) ──
  function pickNiceScaleUm(spanUm) {
    const target = spanUm * 0.28;
    const steps = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000];
    let best = steps[0];
    for (const s of steps) {
      if (s <= target * 1.25) best = s;
    }
    return best;
  }

  function renderBlend2D() {
    const cv = $('blend-2d');
    if (!cv) return;
    const ctx = cv.getContext('2d');
    const W = cv.width, H = cv.height;
    const pv = state.ctPreview;
    const ms = pv?.mid_slice_2d;
    const conv = pv?.effective_formulation || computeVolumeFractions(state.formulation);

    ctx.fillStyle = '#070D17';
    ctx.fillRect(0, 0, W, H);

    if (!ms || !ms.ct_b64) {
      ctx.fillStyle = '#94A3B8';
      ctx.font = '500 12px ui-monospace, SFMono-Regular, monospace';
      ctx.fillText('Loading 3D micro-CT spherical cross-section…', 24, H / 2);
      return;
    }

    const [ny, nx] = ms.shape_yx;
    const ct = b64ToU8(ms.ct_b64);
    const phases = b64ToU8(ms.phases_b64);
    const compIdx = b64ToI16(ms.comp_b64);
    const pidArr = ms.pid_b64 ? b64ToU16(ms.pid_b64) : null;
    const diamX10 = b64ToU16(ms.diam_x10_b64);

    // Weighted sub-voxel fines blend color
    const subSum = conv.reduce((a, c) => a + (c.phi_subvoxel || 0), 0) || 1;
    let br = 0, bg = 0, bb = 0;
    for (const c of conv) {
      const w = (c.phi_subvoxel || 0) / subSum;
      const hex = (ROLE_META[c.role] || ROLE_META.filler_insoluble).hex;
      br += ((hex >> 16) & 255) * w;
      bg += ((hex >> 8) & 255) * w;
      bb += (hex & 255) * w;
    }
    const homogColor = `rgb(${Math.round(br)}, ${Math.round(bg)}, ${Math.round(bb)})`;

    const cellPx = Math.min(W / Math.max(nx, 1), H / Math.max(ny, 1));
    const ox = (W - nx * cellPx) * 0.5;
    const oy = (H - ny * cellPx) * 0.5;
    const gap = cellPx >= 10 ? 0.35 : 0.0;

    for (let y = 0; y < ny; y++) {
      for (let x = 0; x < nx; x++) {
        const k = y * nx + x;
        const ctl = ct[k];
        if (ctl === 0) continue; // exterior air
        if (ctl === 2) {
          ctx.fillStyle = '#0C2A45'; // CT open pore
        } else if (ctl === 3) {
          ctx.fillStyle = '#452809'; // CT closed pore
        } else {
          const ci = compIdx[k];
          if (ci >= 0 && conv[ci]) {
            ctx.fillStyle = (ROLE_META[conv[ci].role] || ROLE_META.filler_insoluble).color;
          } else {
            ctx.fillStyle = homogColor;
          }
        }
        ctx.fillRect(ox + x * cellPx, oy + y * cellPx, Math.max(1, cellPx - gap), Math.max(1, cellPx - gap));
      }
    }

    // Draw subtle inter-particle grain boundaries so individual 3D spheres remain visually distinct
    // even when adjacent spheres share the same component color (e.g., percolating ASD spheres).
    if (pidArr && cellPx >= 4) {
      ctx.strokeStyle = 'rgba(7, 13, 23, 0.38)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let y = 0; y < ny; y++) {
        for (let x = 0; x < nx; x++) {
          const k = y * nx + x;
          const p0 = pidArr[k];
          if (p0 === 0) continue;
          if (x + 1 < nx && pidArr[k + 1] > 0 && pidArr[k + 1] !== p0) {
            const lx = ox + (x + 1) * cellPx;
            ctx.moveTo(lx, oy + y * cellPx);
            ctx.lineTo(lx, oy + (y + 1) * cellPx);
          }
          if (y + 1 < ny && pidArr[k + nx] > 0 && pidArr[k + nx] !== p0) {
            const ly = oy + (y + 1) * cellPx;
            ctx.moveTo(ox + x * cellPx, ly);
            ctx.lineTo(ox + (x + 1) * cellPx, ly);
          }
        }
      }
      ctx.stroke();
    }

    // Adaptive physical scale bar (works from 0.5 µm RVEs up to 10 mm whole tablets!)
    const voxUm = Number(ms.voxel_um) || state.simVoxelUm;
    const spanUm = nx * voxUm;
    const barUm = pickNiceScaleUm(spanUm);
    const barPx = (barUm / spanUm) * (nx * cellPx);
    const barLbl = barUm >= 1000 ? `${(barUm / 1000).toFixed(barUm % 1000 === 0 ? 0 : 1)} mm` : `${barUm} µm`;
    const tagTxt = `${barLbl} · slice z=${ms.mid_z} (grid ${fmtUm(voxUm)} µm · PSD Δx=${state.simVoxelUm} µm)`;
    ctx.font = '600 10px ui-monospace, SFMono-Regular, monospace';
    const boxW = Math.min(W - 16, Math.max(barPx + 24, ctx.measureText(tagTxt).width + 20));
    ctx.fillStyle = 'rgba(7,13,23,0.86)';
    ctx.fillRect(8, H - 30, boxW, 22);
    ctx.fillStyle = '#F8FAFC';
    ctx.fillRect(15, H - 14, Math.min(barPx, boxW - 16), 2.5);
    ctx.fillText(tagTxt, 15, H - 18);

    const legItems = [
      `<span><i style="background:#0C2A45;border:1px solid #38BDF8"></i>CT Open Pore</span>`,
      `<span><i style="background:#452809;border:1px solid #F59E0B"></i>Closed Pore</span>`,
    ];
    for (const c of conv) {
      if ((c.phi_resolved || 0) > 0.002) {
        legItems.push(`<span><i style="background:${(ROLE_META[c.role]||{}).color||'#64748B'}"></i>${esc(c.name.split(' ')[0])} (${((c.realized_res_vol_pct ?? c.phi_resolved * 100)).toFixed(0)}%)</span>`);
      }
    }
    const totSub = conv.reduce((a, c) => a + (c.phi_subvoxel || 0), 0);
    if (totSub > 0.02) {
      legItems.push(`<span><i style="background:${homogColor};border:1px dashed #fff"></i>Sub-voxel fines (${(totSub * 100).toFixed(0)}%)</span>`);
    }
    $('blend-legend').innerHTML = legItems.join('');
    state.blendGrid = { ny, nx, ox, oy, cellPx, ct, phases, compIdx, diamX10, conv, midZ: ms.mid_z, voxUm };
  }

  function initBlendHover() {
    const cv = $('blend-2d');
    if (!cv) return;
    cv.addEventListener('mousemove', (e) => {
      if (!state.blendGrid) return;
      const rect = cv.getBoundingClientRect();
      const { ny, nx, ox, oy, cellPx, ct, compIdx, diamX10, conv, midZ, voxUm } = state.blendGrid;
      const px = ((e.clientX - rect.left) / rect.width) * cv.width;
      const py = ((e.clientY - rect.top) / rect.height) * cv.height;
      const x = Math.floor((px - ox) / cellPx);
      const y = Math.floor((py - oy) / cellPx);
      const tip = $('blend-hover-tip');
      if (x < 0 || x >= nx || y < 0 || y >= ny) return;
      const k = y * nx + x;
      const ctl = ct[k];
      if (ctl === 0) {
        tip.textContent = `(${x}, ${y}, ${midZ}) · Exterior air outside tablet silhouette`;
      } else if (ctl === 2) {
        tip.textContent = `(${x}, ${y}, ${midZ}) · Real Micro-CT open pore (water ingress channel · voxel ${fmtUm(voxUm)} µm)`;
      } else if (ctl === 3) {
        tip.textContent = `(${x}, ${y}, ${midZ}) · Real Micro-CT closed pore (isolated void)`;
      } else {
        const ci = compIdx[k];
        if (ci >= 0 && conv[ci]) {
          const c = conv[ci];
          const dSph = (diamX10[k] || 0) / 10.0;
          const isParcel = state.ctPreview?.voxel_blend?.verification?.scale_context?.representation_kind === 'coarse_grained_parcels';
          const entLbl = isParcel ? 'Coarse-grained parcel' : '1:1 Physical Sphere';
          tip.textContent =
            `(${x}, ${y}, ${midZ}) · ${entLbl}: ${c.name} · PSD Ø = ${dSph > 0 ? dSph.toFixed(1) : fmtUm(c.d50_um)} µm ` +
            `(D10=${c.d10_um}, D50=${c.d50_um}, D90=${c.d90_um} µm)`;
        } else {
          const subSum = conv.reduce((a, c) => a + (c.phi_subvoxel || 0), 0) || 1;
          tip.textContent = `(${x}, ${y}, ${midZ}) · Sub-voxel fines matrix (< ${fmtUm(state.simVoxelUm * 1.4)} µm): ` +
            conv.filter((c) => (c.phi_subvoxel || 0) > 0.005).map((c) => `${c.name.split(' ')[0]} ${(100 * c.phi_subvoxel / subSum).toFixed(0)}%`).join(' · ');
        }
      }
    });
  }

  // ── Shared Three.js Full Voxelized CT Tablet Viewer Engine ──────────────
  function makeViewerState(canvasId) {
    return {
      canvasId, inited: false, renderer: null, scene: null, camera: null, controls: null,
      mesh: null, data: null, dummy: null, colorTmp: null,
    };
  }
  const glPreview = makeViewerState('ct-preview-gl');
  const glMain = makeViewerState('asd-gl');

  function initViewer(v) {
    if (v.inited || typeof THREE === 'undefined') return;
    const canvas = $(v.canvasId);
    if (!canvas) return;
    v.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
    v.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    v.scene = new THREE.Scene();

    v.camera = new THREE.PerspectiveCamera(36, 16 / 10, 0.1, 100);
    v.camera.position.set(2.35, 1.95, 2.55);

    v.controls = new THREE.OrbitControls(v.camera, canvas);
    v.controls.enableDamping = true;
    v.controls.dampingFactor = 0.08;
    v.controls.minDistance = 1.1;
    v.controls.maxDistance = 8.0;

    v.scene.add(new THREE.AmbientLight(0xffffff, 0.72));
    const dl1 = new THREE.DirectionalLight(0xffffff, 0.80);
    dl1.position.set(3, 5, 4);
    v.scene.add(dl1);
    const dl2 = new THREE.DirectionalLight(0x93c5fd, 0.36);
    dl2.position.set(-4, -2, -3);
    v.scene.add(dl2);

    v.dummy = new THREE.Object3D();
    v.colorTmp = new THREE.Color();
    v.inited = true;
    resizeViewer(v);
  }

  function resizeViewer(v) {
    if (!v.inited) return;
    const wrap = $(v.canvasId)?.parentElement;
    if (!wrap) return;
    const w = wrap.clientWidth, h = wrap.clientHeight;
    if (w < 10 || h < 10) return;
    v.renderer.setSize(w, h, false);
    v.camera.aspect = w / h;
    v.camera.updateProjectionMatrix();
  }

  function buildViewerMesh(v, raw3d) {
    initViewer(v);
    if (!v.inited || !raw3d) return;
    if (v.mesh) {
      v.scene.remove(v.mesh);
      v.mesh.geometry.dispose();
      v.mesh.material.dispose();
      v.mesh = null;
    }
    const coords = b64ToU8(raw3d.coords_b64);
    const phases = b64ToU8(raw3d.phases_b64);
    const ctLabels = raw3d.ct_labels_b64 ? b64ToU8(raw3d.ct_labels_b64) : null;
    const frames = raw3d.frames ? raw3d.frames.map((f) => ({ t_s: f.t_s, states: b64ToU8(f.states_b64) })) : null;
    const [nz, ny, nx] = raw3d.shape_zyx;
    const n = raw3d.n_voxels;

    const scaleXY = 2.0 / Math.max(nx, ny, 1);
    let scaleZ;
    if (Array.isArray(raw3d.spacing_xyz_um) && raw3d.spacing_xyz_um.length === 3 && raw3d.spacing_xyz_um[0] > 0) {
      scaleZ = scaleXY * (raw3d.spacing_xyz_um[2] / raw3d.spacing_xyz_um[0]);
    } else {
      const aspect = (state.structure?.thickness_mm || 3.5) / Math.max(state.structure?.diameter_mm || 10.0, 1.0);
      scaleZ = (2.0 * aspect) / Math.max(nz, 1);
    }

    v.data = { nz, ny, nx, n, coords, phases, ctLabels, frames, scaleXY, scaleZ };
    const geo = new THREE.BoxGeometry(scaleXY * 0.96, scaleZ * 0.96, scaleXY * 0.96);
    const mat = new THREE.MeshStandardMaterial({ roughness: 0.44, metalness: 0.04 });
    v.mesh = new THREE.InstancedMesh(geo, mat, n);
    v.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    v.scene.add(v.mesh);
    resizeViewer(v);
  }

  function paintVoxelTablet(v, colorMode, sliceMode, frameStates, tFracForDrift) {
    if (!v.inited || !v.mesh || !v.data) return;
    const { nz, ny, nx, n, coords, phases, ctLabels, scaleXY, scaleZ } = v.data;
    const cx = (nx - 1) * 0.5, cy = (ny - 1) * 0.5, cz = (nz - 1) * 0.5;
    const midZ = Math.floor(nz * 0.5);

    for (let i = 0; i < n; i++) {
      const vz = coords[i * 3];
      const vy = coords[i * 3 + 1];
      const vx = coords[i * 3 + 2];

      const px = (vx - cx) * scaleXY;
      const py = (vz - cz) * scaleZ;
      const pz = (vy - cy) * scaleXY;

      const st = frameStates ? frameStates[i] : 1;
      const ph = phases[i];
      const ctl = ctLabels ? ctLabels[i] : (ph === 0 ? 2 : ph === 1 ? 3 : 1);

      let hidden = false;
      if (sliceMode === 'cutaway' && px > 0.01 && pz > 0.01) hidden = true;
      if (sliceMode === 'slice' && Math.abs(vz - midZ) > 1) hidden = true;

      // In Disintegration states or PSD Blend mode on Full/Cutaway, keep open pores recessed as real voids;
      // in CT Pores mode, show open & closed pores explicitly in vivid cyan & amber!
      if (!hidden && colorMode !== 'ct') {
        if ((colorMode === 'states' && st === 5) || (colorMode === 'phases' && ph === 0)) {
          hidden = true;
        }
      }

      if (hidden) {
        v.dummy.position.set(0, 0, 0);
        v.dummy.scale.set(0.0001, 0.0001, 0.0001);
      } else if (colorMode === 'states' && st === 7) {
        const drift = 1.0 + 0.28 * Math.min(1, tFracForDrift * 1.3);
        v.dummy.position.set(px * drift, py * drift - 0.10 * tFracForDrift, pz * drift);
        v.dummy.scale.set(0.45, 0.45, 0.45);
      } else {
        v.dummy.position.set(px, py, pz);
        v.dummy.scale.set(1, 1, 1);
      }
      v.dummy.updateMatrix();
      v.mesh.setMatrixAt(i, v.dummy.matrix);

      let hex = 0x94A3B8;
      if (colorMode === 'ct') {
        hex = CT_LABEL_INFO[ctl]?.hex ?? 0x94A3B8;
      } else if (colorMode === 'phases') {
        hex = PHASE_INFO[ph]?.hex ?? 0x8B5CF6;
      } else {
        hex = STATE_INFO[st]?.hex ?? 0x94A3B8;
      }
      v.colorTmp.setHex(hex);
      v.mesh.setColorAt(i, v.colorTmp);
    }

    v.mesh.instanceMatrix.needsUpdate = true;
    if (v.mesh.instanceColor) v.mesh.instanceColor.needsUpdate = true;
  }

  function legendHtmlFor(colorMode, vData) {
    if (colorMode === 'ct') {
      return [1, 2, 3].map((k) => `<span class="stage-chip"><i style="background:${CT_LABEL_INFO[k].color}"></i>${CT_LABEL_INFO[k].label}</span>`).join('');
    }
    if (colorMode === 'states') {
      return [1, 2, 3, 4, 6, 7].map((k) => `<span class="stage-chip"><i style="background:${STATE_INFO[k].color}"></i>${STATE_INFO[k].label}</span>`).join('');
    }
    const present = new Set();
    if (vData) {
      for (let i = 0; i < vData.n; i++) present.add(vData.phases[i]);
    }
    return [2, 3, 4, 5, 6, 7, 9, 10].filter((k) => present.has(k))
      .map((k) => `<span class="stage-chip"><i style="background:${PHASE_INFO[k].color}"></i>${PHASE_INFO[k].label}</span>`).join('');
  }

  // Fetch & render full voxelized CT tablet on Tab 1
  let previewTimer = null;
  function scheduleCtPreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(fetchCtPreview, 120);
  }

  async function fetchCtPreview() {
    if (!state.schema) return;
    try {
      const resp = await fetch('/api/asd/ct_preview', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          exemplar_id: state.exemplarId,
          run_id: state.runId,
          sim_domain: state.simDomain,
          grid_preset: state.gridPreset,
          structure: { ...state.structure, sim_voxel_um: state.simVoxelUm, sim_domain: state.simDomain, grid_preset: state.gridPreset },
          formulation: state.formulation,
          seed: state.seed,
        }),
      });
      if (!resp.ok) return;
      const pv = await resp.json();
      state.ctPreview = pv;
      buildViewerMesh(glPreview, pv.tablet_3d);
      updatePreview3D();
      if (state.pvTab === 'blend2d') renderBlend2D();
    } catch (e) { /* non-fatal preview error */ }
  }

  function renderPsdVerification(pv) {
    const box = $('psd-verif-box');
    if (!box) return;
    const ver = pv?.voxel_blend?.verification;
    if (!ver) { box.hidden = true; return; }
    box.hidden = false;
    const sc = ver.scale_context || null;
    const isParcel = sc?.representation_kind === 'coarse_grained_parcels';
    const isRve = pv.sim_domain === 'micro_rve';
    const hiOk = ver.homogeneity_index_pct >= 80;
    const volOk = ver.max_vol_err_pct <= 1.5;
    const unitShort = isParcel ? 'parcels' : 'sph';
    const unitLong = isParcel ? 'coarse-grained parcels' : '1:1 spheres';

    const rowsHtml = (ver.per_component || []).map((c) => {
      const col = (ROLE_META[c.role] || ROLE_META.filler_insoluble).color;
      const dTxt = c.n_spheres > 0
        ? `D50 ${c.realized_d50_um} (${c.target_d50_um}) µm`
        : `sub-voxel (< ${fmtUm(state.simVoxelUm * 1.4)} µm)`;
      const wtTxt = c.whole_tablet_particles > 0 ? ` · ~${fmtCount(c.whole_tablet_particles)}/tab` : '';
      return `
        <div class="psd-verif-row">
          <span class="nm"><i class="dot" style="background:${col}"></i>${esc(c.name.split(' ')[0])}</span>
          <span>${c.n_spheres.toLocaleString()} ${unitShort} · ${c.realized_res_vol_pct}% (tgt ${c.target_res_vol_pct}%) · ${dTxt}${wtTxt}</span>
        </div>
      `;
    }).join('');

    let scaleHtml = '';
    if (sc) {
      const cutUm = fmtUm(state.simVoxelUm * 1.4);
      const rveInvStr = sc.rve_inverse_ratio >= 1000
        ? Math.round(sc.rve_inverse_ratio).toLocaleString()
        : sc.rve_inverse_ratio.toFixed(1);
      const modeExplain = isRve
        ? `<b>True-Scale Micro-CT RVE:</b> This ${pv.structure.rve_box_um} µm cube is <b>1/${rveInvStr}</b> of the ${sc.tablet_envelope_mm3} mm³ tablet, so its <b>${ver.n_spheres_total.toLocaleString()}</b> literal 1:1 spheres scale to <b>~${fmtCount(sc.scaled_whole_tablet_spheres)}</b> resolved particles across the whole tablet.`
        : isParcel
          ? `<b>Coarse-Grained Parcel Mode:</b> To fit the full ${sc.tablet_envelope_mm3} mm³ tablet on a desktop PC, each macro grid cell is <b>~${fmtUm(sc.grid_voxel_um)} µm</b> (holding tens–hundreds of real particles). Switch to <b>True-Scale CT RVE</b> for literal 1:1 particles.`
          : `<b>True-Scale Resolution:</b> Grid voxel (${fmtUm(sc.grid_voxel_um)} µm) matches Δx = ${sc.sim_voxel_um} µm.`;
      scaleHtml = `
        <div class="scale-ctx-box">
          <div class="scale-ctx-head">
            <span>Whole-Tablet Physical Scale &amp; HPC Requirement</span>
            <span class="psd-verif-pill ${isParcel ? 'warn' : 'ok'}">${isParcel ? 'Coarse-Grained Parcels' : 'True-Scale 1:1 Spheres'}</span>
          </div>
          <div class="scale-ctx-grid">
            <span>Whole tablet: <b>~${fmtCount(sc.whole_tablet_particles_total)}</b> real particles</span>
            <span>Resolved (≥${cutUm} µm): <b>~${fmtCount(sc.whole_tablet_particles_resolved)}</b></span>
            <span>Full tablet @ ${sc.sim_voxel_um} µm: <b>~${fmtCount(sc.full_tablet_voxels_at_dx)}</b> vox</span>
            <span>Est. RAM (HPC): <b>~${fmtRam(sc.full_tablet_ram_gb)}</b></span>
          </div>
          <p class="scale-ctx-note">${modeExplain} Full-tablet single-particle simulation across millions of particles requires <b>supercomputing / HPC</b>.</p>
        </div>
      `;
    }

    const maxD50 = Math.max(0, ...(ver.per_component || []).map((c) => Number(c.target_d50_um) || 0));
    const boxUm = Number(pv?.structure?.rve_box_um) || 0;
    const rveNote = (isRve && boxUm > 0 && boxUm < maxD50)
      ? `<div style="font-size:11px;color:var(--warn-ink);padding-top:3px;border-top:1px dashed var(--rule)">ℹ RVE box (${boxUm} µm) is smaller than the coarsest particles (D50 = ${maxD50} µm), so large grains appear as partial cross-sections intersecting the sub-volume. Use larger Δx or Grid to fit many full coarse spheres, or micronized PSDs for 0.5–2 µm RVEs.</div>`
      : '';
    box.innerHTML = `
      <div class="psd-verif-head">
        <span>3D ${isParcel ? 'Parcel PSD' : 'Spherical PSD'} &amp; Mixing Check</span>
        <div class="psd-verif-pills">
          <span class="psd-verif-pill ${isParcel ? 'warn' : ''}">${ver.n_spheres_total.toLocaleString()} ${unitLong}</span>
          <span class="psd-verif-pill ${hiOk ? 'ok' : ''}">Homogeneity ${ver.homogeneity_index_pct}%</span>
          <span class="psd-verif-pill ${volOk ? 'ok' : ''}">Vol err ≤ ${ver.max_vol_err_pct}%</span>
        </div>
      </div>
      <div class="psd-verif-rows">${rowsHtml}</div>
      ${scaleHtml}
      ${rveNote}
    `;
  }

  function updatePreview3D() {
    const pv = state.ctPreview;
    if (!pv || !glPreview.inited) return;
    paintVoxelTablet(glPreview, state.ct3dColor, state.ct3dSlice, null, 0);
    const st = pv.ct_stats;
    const isRve = pv.sim_domain === 'micro_rve';
    const isParcel = pv?.voxel_blend?.verification?.scale_context?.representation_kind === 'coarse_grained_parcels';
    const isReal = pv.ct_origin === 'tabpore_real_ct' || pv.ct_origin === 'tabpore_real_ct_rve';
    const orig = isReal ? (isRve ? 'Real tabpore CT RVE' : 'Real tabpore CT') : (isRve ? 'Calibrated CT RVE' : 'Benchmark CT');
    const spUm = pv.tablet_3d.spacing_xyz_um?.[0] ?? state.simVoxelUm;
    const scaleTxt = isRve ? `${pv.structure.rve_box_um} µm cube @ exact ${spUm} µm` : `macro grid ~${fmtUm(spUm)} µm`;
    $('ct3d-hud').textContent =
      `${orig} · ${pv.tablet_3d.shape_zyx.join('×')} (${pv.tablet_3d.n_voxels.toLocaleString()} vox · ${scaleTxt}) · Open pores ${st.open_pore_pct}%`;
    $('ct3d-legend').innerHTML = legendHtmlFor(state.ct3dColor, glPreview.data);
    $('ct-origin-lbl').textContent = `${orig} · ${pv.voxel_blend.resolved_vol_pct}% ${isParcel ? 'parcels' : '1:1 spheres'} / ${pv.voxel_blend.subvoxel_vol_pct}% sub`;
    renderPsdVerification(pv);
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

    const validIds = new Set([...state.formulation.map((c) => c.id), '_tablet_medium']);
    if (!validIds.has(state.selectedCompKey)) {
      state.selectedCompKey = state.formulation[0]?.id || '_tablet_medium';
    }

    const listItems = state.formulation.map((c) => {
      const rm = ROLE_META[c.role] || ROLE_META.filler_insoluble;
      const keys = getParamKeysForItem(c.id);
      const oob = keys.some((k) => state.paramMap[k] && isParamOOB(state.paramMap[k], state.params[k]));
      const vp = vMap.get(c.id)?.volume_pct ?? 0;
      return {
        key: c.id,
        name: c.name,
        sub: `${c.weight_pct}% w · ${vp.toFixed(1)}% v · D50=${c.d50_um}µm`,
        color: rm.color,
        nParams: keys.length,
        oob,
      };
    });
    const tmKeys = getParamKeysForItem('_tablet_medium');
    const medShort = (state.medium?.name || 'Medium').split('·')[0].trim();
    const epShort = state.endpoint?.mode === 'detached_pct'
      ? `Detached ≥ ${state.endpoint.detached_pct}%`
      : `USP ≤ ${state.endpoint.max_fragment_mm} mm`;
    listItems.push({
      key: '_tablet_medium',
      name: 'Tablet Matrix, Medium & Endpoint',
      sub: `${medShort} · pH ${state.medium?.ph ?? '—'} · ${epShort}`,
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

    const isTM = state.selectedCompKey === '_tablet_medium';
    const comp = isTM ? null : state.formulation.find((c) => c.id === state.selectedCompKey);
    const rm = isTM ? ROLE_META._tablet_medium : (ROLE_META[comp.role] || ROLE_META.filler_insoluble);
    const keys = getParamKeysForItem(state.selectedCompKey);

    $('ed-comp-dot').style.background = rm.color;
    $('ed-comp-title').textContent = isTM ? 'Tablet Matrix, Medium & Endpoint' : comp.name;
    $('ed-comp-badge').textContent = rm.label;
    $('ed-comp-sub').textContent = isTM
      ? 'Global tablet dry tensile strength, wetting contact angle, sub-voxel porosity, dissolution medium, and USP disintegration endpoint.'
      : `Adjust the ${keys.length} physics parameters governing ${comp.name} (${comp.weight_pct}% w/w · D10=${comp.d10_um}, D50=${comp.d50_um}, D90=${comp.d90_um} µm).`;

    const container = $('comp-sliders-container');
    container.innerHTML = keys
      .map((k) => state.paramMap[k])
      .filter(Boolean)
      .map((spec) => renderSliderHTML(spec, state.params[spec.key], null))
      .join('');
    bindSliderContainer(container, false);

    const meBox = $('medium-endpoint-box');
    meBox.hidden = !isTM;
    if (isTM) {
      $('cfg-med-preset').value = state.medium?.preset_id || 'hcl_145';
      $('cfg-temp').value = state.medium?.temp_c ?? 37;
      $('cfg-ph').value = state.medium?.ph ?? 1.45;
      document.querySelectorAll('input[name="ep-mode"]').forEach((r) => { r.checked = r.value === state.endpoint.mode; });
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
    if (isOff) tagHtml = `<span class="sl-tag user">Off</span>`;
    else if (!spec.lit_range) tagHtml = `<span class="sl-tag user">User input</span>`;
    else if (oob) tagHtml = `<span class="sl-tag oob">Out of lit. (${spec.lit_range[0]}–${spec.lit_range[1]})</span>`;
    else tagHtml = `<span class="sl-tag lit">Lit. ${spec.lit_range[0]}–${spec.lit_range[1]}</span>`;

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
    const totRes = conv.reduce((a, c) => a + c.phi_resolved * 100, 0);
    const domTxt = state.simDomain === 'micro_rve' ? 'True-Scale RVE' : 'Full Tablet';
    el.textContent =
      `${state.structure?.source_label || 'CT Scan'} · Δx = ${state.simVoxelUm} µm (${domTxt} · ${state.gridPreset} · ${totRes.toFixed(0)}% spheres) · ` +
      `${state.formulation.length} component${state.formulation.length > 1 ? 's' : ''} · Medium pH ${state.medium?.ph ?? 1.45}`;
  }

  // ── 3D CA Simulation API Call ───────────────────────────────────────────
  function buildPayload() {
    return {
      exemplar_id: state.exemplarId,
      run_id: state.runId,
      sim_domain: state.simDomain,
      grid_preset: state.gridPreset,
      structure: { ...state.structure, sim_voxel_um: state.simVoxelUm, sim_domain: state.simDomain, grid_preset: state.gridPreset },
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
    if (progLbl) progLbl.textContent = 'Seeding full CT voxel lattice…';
    [btnRun, btnTop, btnRerun].forEach((b) => { if (b) b.disabled = true; });

    const t0 = performance.now();
    const timer = setTimeout(() => {
      if (progFill) progFill.style.width = '72%';
      if (progLbl) progLbl.textContent = 'Solving 3D CA + knock-outs + Top-5 OAT…';
    }, 220);

    try {
      const resp = await fetch('/api/asd/simulate', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildPayload()),
      });
      if (!resp.ok) {
        let msg = `HTTP ${resp.status}`;
        try { const ed = await resp.json(); if (ed?.error) msg = ed.error; } catch (_) {}
        throw new Error(msg);
      }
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
      setTimeout(() => { if (progWrap && !state.running) progWrap.hidden = true; }, 450);
    } catch (err) {
      if (progWrap) progWrap.hidden = true;
      toast(`Simulation failed: ${err.message}`);
    } finally {
      clearTimeout(timer);
      state.running = false;
      [btnRun, btnTop, btnRerun].forEach((b) => { if (b) b.disabled = false; });
    }
  }

  // ── TAB 3: Results Rendering ────────────────────────────────────────────
  function renderResults() {
    const r = state.result;
    if (!r) return;

    const badgeTxt = r.ct_origin === 'tabpore_real_ct_rve'
      ? 'Real Micro-CT RVE · 3D CA'
      : r.ct_origin === 'tabpore_real_ct'
        ? 'Real Micro-CT · 3D CA'
        : r.ct_origin === 'benchmark_ct_rve_micro'
          ? 'Benchmark CT RVE · 3D CA'
          : 'Benchmark CT · 3D CA';
    $('res-engine-badge').textContent = badgeTxt;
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

    renderTop5Panel();
    buildViewerMesh(glMain, r.ca_3d);
    updateMain3DFrame();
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

  function updateMain3DFrame() {
    if (!glMain.inited || !glMain.mesh || !glMain.data || !state.result) return;
    const frames = glMain.data.frames;
    const k = state.result.kinetics;
    const tHorizon = k.t_horizon_s || 1800;
    const curT = state.tFrac * tHorizon;

    let fIdx = 0, bestD = Infinity;
    for (let i = 0; i < frames.length; i++) {
      const dist = Math.abs(frames[i].t_s - curT);
      if (dist < bestD) { bestD = dist; fIdx = i; }
    }

    paintVoxelTablet(glMain, state.stageMode, state.stageSlice, frames[fIdx].states, state.tFrac);

    $('time-scrub').value = Math.round(state.tFrac * 1000);
    $('scrub-time').textContent = `t = ${Math.round(curT)} s / ${Math.round(tHorizon)} s`;

    const kIdx = Math.min(k.t_s.length - 1, Math.round(state.tFrac * (k.t_s.length - 1)));
    const dm = k.disintegrated_mass_pct[kIdx] ?? 0;
    const frag = k.max_fragment_mm?.[kIdx];
    let modeTag = `Disintegrated ${dm.toFixed(0)}%${frag != null ? ` · Max frag ${frag.toFixed(1)} mm` : ''}`;
    if (state.stageMode === 'ct') modeTag = `Full CT volume (${glMain.data.n.toLocaleString()} voxels)`;
    else if (state.stageMode === 'phases') modeTag = `Volume-PSD blend (Δx=${state.simVoxelUm} µm)`;
    $('stage-hud').textContent = `t = ${Math.round(curT)} s · ${modeTag}`;
    $('stage-legend').innerHTML = legendHtmlFor(state.stageMode, glMain.data);
    updateKineticsCursor();
  }

  // Unified animation loop for BOTH Tab 1 preview viewer and Tab 3 main CA viewer
  let lastTs = 0;
  function animateAll(ts) {
    requestAnimationFrame(animateAll);
    if (state.activeTab === 'setup1' && state.pvTab === 'ct3d' && glPreview.inited) {
      glPreview.controls.update();
      glPreview.renderer.render(glPreview.scene, glPreview.camera);
    }
    if (state.activeTab === 'results' && glMain.inited) {
      if (state.playing && state.result) {
        const dt = lastTs ? Math.min(0.1, (ts - lastTs) / 1000) : 0.016;
        const spd = Number($('play-speed')?.value || 1);
        state.tFrac += dt * 0.08 * spd;
        if (state.tFrac >= 1) state.tFrac = 0;
        updateMain3DFrame();
      }
      glMain.controls.update();
      glMain.renderer.render(glMain.scene, glMain.camera);
    }
    lastTs = ts || 0;
  }

  // ── Kinetics SVG Chart ──────────────────────────────────────────────────
  function renderKinetics() {
    const svg = $('kin-svg');
    const r = state.result;
    if (!svg || !r) return;
    const k = r.kinetics;
    const W = 680, H = 215, pad = { l: 42, r: 16, t: 12, b: 28 };
    const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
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
      updateMain3DFrame();
    };
    svg.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      dragging = true;
      state.playing = false;
      $('btn-play').textContent = 'Play';
      scrubFromEvent(e);
    });
    window.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      e.preventDefault();
      scrubFromEvent(e);
    });
    window.addEventListener('pointerup', () => { dragging = false; });
  }

  // ── TAB 4: Compare & Calibrate ──────────────────────────────────────────
  function pinCurrent(labelOverride) {
    if (!state.result) { toast('Run a simulation before pinning.'); return; }
    const domTag = state.simDomain === 'micro_rve' ? 'RVE' : 'Full';
    const label = labelOverride || `${state.structure?.source_label || 'Run'} · Δx=${state.simVoxelUm}µm ${domTag} (#${state.pinned.length + 1})`;
    state.pinned.push({
      id: 'pin_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6),
      label,
      payload: JSON.parse(JSON.stringify(buildPayload())),
      result: JSON.parse(JSON.stringify(state.result)),
    });
    $('tab-pin-count').textContent = String(state.pinned.length);
    saveSessionState();
    renderCompareTable();
    renderResults();
    toast(`Pinned "${label}"`);
  }

  async function runCompareBenchmark() {
    const btn = $('btn-cmp-benchmark');
    if (btn) { btn.disabled = true; btn.textContent = 'Running 3D benchmark…'; }
    try {
      const specs = [
        { id: 'bm_scan_a', label: 'Scan A (25% laser · baseline)', payload: { exemplar_id: 'exemplar_scan_a', structure: { sim_voxel_um: 25 } } },
        { id: 'bm_scan_b', label: 'Scan B (40%/55% laser · dense)', payload: { exemplar_id: 'exemplar_scan_b', structure: { sim_voxel_um: 25 } } },
        { id: 'bm_rescued', label: 'Scan A + 4% CCS + 4% KCl (rescued)', payload: { exemplar_id: 'exemplar_scan_a', structure: { sim_voxel_um: 25 }, params: { whatif_ccs_pct: 4.0, whatif_salt_pct: 4.0 } } },
      ];
      // Preserve existing user-pinned runs; only replace prior benchmark rows
      const keptUserPins = state.pinned.filter((p) => !String(p.id || '').startsWith('bm_'));
      const bmRows = [];
      for (const s of specs) {
        const resp = await fetch('/api/asd/simulate', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(s.payload),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const res = await resp.json();
        bmRows.push({ id: s.id, label: s.label, payload: s.payload, result: res });
      }
      state.pinned = [...keptUserPins, ...bmRows];
      $('tab-pin-count').textContent = String(state.pinned.length);
      saveSessionState();
      renderCompareTable();
      renderResults();
      toast(keptUserPins.length
        ? `Added 3 benchmark runs alongside your ${keptUserPins.length} pinned run(s)`
        : 'Scan A vs Scan B + Rescued benchmark pinned');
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
      const domTxt = r.sim_domain === 'micro_rve' ? 'RVE 1:1' : 'Parcels';
      return `
        <tr class="${idx === 0 ? 'is-base' : ''}">
          <td><strong>${esc(p.label)}</strong>${idx === 0 ? ' <span class="mode-badge">Baseline</span>' : ''}</td>
          <td class="mono">ε_open ${r.structure.open_porosity_pct}% · Δx=${r.structure.sim_voxel_um}µm · ${domTxt}</td>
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
        saveSessionState();
        renderCompareTable();
        renderResults();
      });
    });
    tbody.querySelectorAll('[data-rmpin]').forEach((b) => {
      b.addEventListener('click', () => {
        state.pinned.splice(Number(b.dataset.rmpin), 1);
        saveSessionState();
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
      if (!resp.ok) {
        let msg = `HTTP ${resp.status}`;
        try { const ed = await resp.json(); if (ed?.error) msg = ed.error; } catch (_) {}
        throw new Error(msg);
      }
      const cal = await resp.json();
      state.lastCalibration = cal;
      const box = $('cal-result');
      box.hidden = false;
      const summary = `Fitted k_gel = ${cal.fitted_k_gel_um_s05} µm/s⁰·⁵ → Predicted ${cal.predicted_time_min} min vs Target ${cal.target_time_min} min (residual ${cal.residual_min >= 0 ? '+' : ''}${cal.residual_min} min)`;
      box.innerHTML = cal.saturated && cal.note
        ? `<div>${esc(summary)}</div><div class="cal-warn">⚠ ${esc(cal.note)}</div>`
        : esc(summary);
      $('btn-apply-cal').hidden = false;
    } catch (e) {
      toast(`Calibration failed: ${e.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = 'Fit k_gel to USP data';
    }
  }

  // ── Global Controls Wiring ──────────────────────────────────────────────
  function wireGlobalControls() {
    window.addEventListener('resize', () => {
      resizeViewer(glPreview);
      resizeViewer(glMain);
    });

    document.querySelectorAll('.wf-tab').forEach((b) => {
      b.addEventListener('click', () => setActiveTab(b.dataset.tab));
    });

    $('scan-switch').addEventListener('change', (e) => loadSource(e.target.value, true));

    // Your Completed CT Scans toolbar actions
    $('btn-refresh-ct')?.addEventListener('click', () => refreshCtRuns(null));
    $('btn-toggle-attach')?.addEventListener('click', () => {
      const bar = $('attach-ct-bar');
      if (bar) { bar.hidden = !bar.hidden; if (!bar.hidden) $('attach-ct-path')?.focus(); }
    });
    $('btn-attach-ct-cancel')?.addEventListener('click', () => {
      const bar = $('attach-ct-bar');
      if (bar) bar.hidden = true;
    });
    $('btn-attach-ct-go')?.addEventListener('click', async () => {
      const folder = ($('attach-ct-path')?.value || '').trim();
      if (!folder) { toast('Enter the path to a completed tabpore results folder.'); return; }
      const btn = $('btn-attach-ct-go');
      btn.disabled = true;
      btn.textContent = 'Attaching…';
      try {
        const resp = await fetch('/api/asd/attach_ct_run', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ folder }),
        });
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.error || `HTTP ${resp.status}`);
        $('attach-ct-bar').hidden = true;
        $('attach-ct-path').value = '';
        await refreshCtRuns(body.id);
        toast(`Attached CT scan "${body.sample}"`);
      } catch (err) {
        toast(`Could not attach CT folder: ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.textContent = 'Attach CT scan';
      }
    });
    $('btn-run-demo-ct')?.addEventListener('click', async () => {
      const btn = $('btn-run-demo-ct');
      btn.disabled = true;
      const oldTxt = btn.textContent;
      btn.textContent = 'Segmenting 3D CT…';
      try {
        const resp = await fetch('/api/asd/run_demo_ct', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: '{}',
        });
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.error || `HTTP ${resp.status}`);
        await refreshCtRuns(body.id);
        toast(`Segmented real 3D CT scan "${body.sample}" and loaded into simulator`);
      } catch (err) {
        toast(`Demo CT scan failed: ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.textContent = oldTxt;
      }
    });

    // Voxel size buttons & custom Δx input (0.5 – 100 µm)
    const applyVoxelSize = (valUm) => {
      const clamped = Math.max(0.5, Math.min(100, Math.round((Number(valUm) || 25) * 2) / 2));
      const wasFine = state.simVoxelUm <= 5;
      state.simVoxelUm = clamped;
      // Automatically engage True-Scale CT RVE when stepping down to sub-10 µm (0.5–5 µm)
      // so every voxel literally has physical edge Δx (user can freely toggle back anytime).
      if (clamped <= 5 && !wasFine && state.simDomain !== 'micro_rve') {
        state.simDomain = 'micro_rve';
        toast(`Switched to True-Scale CT RVE for exact Δx = ${clamped} µm spherical voxels`);
      }
      state.stale = true;
      syncHeaderControls();
      renderCtMetricsStrip();
      renderFormulationTable();
      scheduleCtPreview();
      updateRunSummaryText();
    };

    document.querySelectorAll('#voxel-size-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => applyVoxelSize(Number(b.dataset.um)));
    });

    $('cfg-voxel-um')?.addEventListener('change', (e) => applyVoxelSize(e.target.value));
    $('cfg-voxel-um')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); applyVoxelSize(e.target.value); e.target.blur(); }
    });

    document.querySelectorAll('#sim-domain-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.simDomain = b.dataset.dom;
        state.stale = true;
        syncHeaderControls();
        renderCtMetricsStrip();
        renderFormulationTable();
        scheduleCtPreview();
        updateRunSummaryText();
      });
    });

    document.querySelectorAll('#grid-preset-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.gridPreset = b.dataset.gp;
        state.stale = true;
        syncHeaderControls();
        scheduleCtPreview();
        updateRunSummaryText();
      });
    });

    const applySeed = (val) => {
      state.seed = Math.max(1, Number(val) || 42);
      state.stale = true;
      saveSessionState();
      scheduleCtPreview();
    };
    $('cfg-seed').addEventListener('change', (e) => applySeed(e.target.value));
    $('cfg-seed').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); applySeed(e.target.value); e.target.blur(); }
    });

    // Tab 1 right preview controls (3D Full Tablet vs 2D Voxel Probe)
    document.querySelectorAll('#preview-view-tabs .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.pvTab = b.dataset.pv;
        document.querySelectorAll('#preview-view-tabs .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
        $('pv-panel-ct3d').hidden = state.pvTab !== 'ct3d';
        $('pv-panel-blend2d').hidden = state.pvTab !== 'blend2d';
        if (state.pvTab === 'ct3d') { resizeViewer(glPreview); updatePreview3D(); }
        else renderBlend2D();
      });
    });
    document.querySelectorAll('#ct3d-color-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.ct3dColor = b.dataset.c;
        document.querySelectorAll('#ct3d-color-group .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
        updatePreview3D();
      });
    });
    document.querySelectorAll('#ct3d-slice-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.ct3dSlice = b.dataset.s;
        document.querySelectorAll('#ct3d-slice-group .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
        updatePreview3D();
      });
    });

    // PSD Modal Dialog controls
    const setPsdErr = (msg) => {
      const errEl = $('psd-dlg-err');
      if (!errEl) return;
      if (msg) { errEl.textContent = msg; errEl.hidden = false; }
      else { errEl.textContent = ''; errEl.hidden = true; }
    };
    const closePsd = () => { setPsdErr(''); $('psd-dlg').close(); };
    $('psd-dlg-close').addEventListener('click', closePsd);
    $('psd-dlg-cancel').addEventListener('click', closePsd);
    $('psd-text').addEventListener('input', () => setPsdErr(''));
    $('psd-file-inp').addEventListener('change', (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = () => { $('psd-text').value = String(reader.result || ''); setPsdErr(''); };
      reader.readAsText(f);
    });
    $('btn-psd-sample').addEventListener('click', () => {
      setPsdErr('');
      $('psd-text').value = [
        '# Bimodal spray-dried ASD laser-diffraction volume PSD (um, vol%)',
        '8, 3.0',
        '16, 14.5',
        '28, 19.0',
        '48, 9.5',
        '85, 18.0',
        '135, 24.0',
        '210, 12.0',
      ].join('\n');
    });
    $('btn-psd-clear').addEventListener('click', () => {
      const row = state.formulation[state.psdModalIdx];
      if (!row) return;
      delete row.psd_bins;
      $('psd-text').value = '';
      setPsdErr('');
      state.stale = true;
      saveSessionState();
      renderPsdChart(row);
      renderFormulationTable();
      scheduleCtPreview();
      toast('Reverted component to D10/D50/D90 split log-normal PSD');
    });
    $('psd-dlg-apply').addEventListener('click', async () => {
      const row = state.formulation[state.psdModalIdx];
      if (!row) return;
      const txt = $('psd-text').value.trim();
      if (!txt) { closePsd(); return; }
      setPsdErr('');
      try {
        const resp = await fetch('/api/asd/parse_psd', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: txt }),
        });
        if (!resp.ok) {
          let msg = `HTTP ${resp.status}`;
          try { const ed = await resp.json(); if (ed?.error) msg = ed.error; } catch (_) {}
          throw new Error(msg);
        }
        const emp = await resp.json();
        row.psd_bins = emp.bins;
        row.d10_um = emp.d10_um;
        row.d50_um = emp.d50_um;
        row.d90_um = emp.d90_um;
        state.stale = true;
        saveSessionState();
        renderPsdChart(row);
        renderFormulationTable();
        if (state.pvTab === 'blend2d') renderBlend2D();
        scheduleCtPreview();
        toast(`Applied empirical PSD (${emp.bins.length} bins · D50=${emp.d50_um} µm)`);
        closePsd();
      } catch (err) {
        setPsdErr(`Could not apply empirical PSD: ${err.message}`);
      }
    });

    // Add formulation component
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
      saveSessionState();
      renderFormulationTable();
      if (state.pvTab === 'blend2d') renderBlend2D();
      scheduleCtPreview();
      updateRunSummaryText();
      toast(`Added ${p.name}`);
    });

    // Navigation & run
    $('btn-goto-setup2').addEventListener('click', () => setActiveTab('setup2'));
    $('btn-back-setup1').addEventListener('click', () => setActiveTab('setup1'));
    $('btn-res-edit-setup').addEventListener('click', () => setActiveTab('setup2'));
    $('btn-open-all-params').addEventListener('click', () => setActiveTab('setup2'));

    $('btn-run-sim').addEventListener('click', () => runSimulation(true));
    $('btn-top-run').addEventListener('click', () => runSimulation(true));
    $('btn-rerun-top5').addEventListener('click', () => runSimulation(false));

    // Reset buttons (preserve real CT scan's dry_tensile_mpa when a workspace CT run is active)
    const getBaseParamDefault = (k, ex) => {
      if (k === 'dry_tensile_mpa' && state.runId) {
        return state.structure?.dry_tensile_mpa || 1.2;
      }
      if (!state.runId && ex.parameter_overrides && k in ex.parameter_overrides) {
        return ex.parameter_overrides[k];
      }
      return state.paramMap[k]?.default;
    };
    $('btn-reset-all-params').addEventListener('click', () => {
      const ex = state.schema.exemplars.find((e) => e.id === state.exemplarId) || state.schema.exemplars[0];
      for (const p of state.schema.parameters) {
        state.params[p.key] = getBaseParamDefault(p.key, ex);
      }
      state.medium = { ...ex.medium };
      state.endpoint = { ...ex.endpoint };
      state.stale = true;
      saveSessionState();
      renderCtMetricsStrip();
      renderSetup2();
      updateRunSummaryText();
      toast('Reset all parameters, medium & endpoint to defaults');
    });
    $('btn-reset-comp').addEventListener('click', () => {
      const ex = state.schema.exemplars.find((e) => e.id === state.exemplarId) || state.schema.exemplars[0];
      const keys = getParamKeysForItem(state.selectedCompKey);
      for (const k of keys) {
        if (!state.paramMap[k]) continue;
        state.params[k] = getBaseParamDefault(k, ex);
      }
      if (state.selectedCompKey === '_tablet_medium') {
        state.medium = { ...ex.medium };
        state.endpoint = { ...ex.endpoint };
      }
      state.stale = true;
      saveSessionState();
      renderCtMetricsStrip();
      renderSetup2();
      updateRunSummaryText();
      toast('Reset component parameters');
    });

    // Medium & Endpoint inputs (keep Tab 2 left-list subtitle and session state synced)
    $('cfg-med-preset').addEventListener('change', (e) => {
      const m = state.schema.medium_presets.find((x) => x.id === e.target.value);
      if (m) {
        state.medium = { preset_id: m.id, name: m.name, temp_c: m.temp_c, ph: m.ph, ionic_strength_m: m.ionic_strength_m, viscosity_mpas: m.viscosity_mpas };
        $('cfg-temp').value = m.temp_c;
        $('cfg-ph').value = m.ph;
        state.stale = true;
        saveSessionState();
        renderSetup2();
        updateRunSummaryText();
      }
    });
    $('cfg-temp').addEventListener('change', (e) => { state.medium.temp_c = Number(e.target.value) || 37; state.stale = true; saveSessionState(); renderSetup2(); });
    $('cfg-ph').addEventListener('change', (e) => { state.medium.ph = Number(e.target.value) || 1.45; state.stale = true; saveSessionState(); renderSetup2(); updateRunSummaryText(); });
    document.querySelectorAll('input[name="ep-mode"]').forEach((r) => {
      r.addEventListener('change', () => { state.endpoint.mode = r.value; state.stale = true; saveSessionState(); renderSetup2(); updateRunSummaryText(); });
    });
    $('cfg-frag-mm').addEventListener('change', (e) => { state.endpoint.max_fragment_mm = Number(e.target.value) || 2.0; state.stale = true; saveSessionState(); renderSetup2(); });
    $('cfg-det-pct').addEventListener('change', (e) => { state.endpoint.detached_pct = Number(e.target.value) || 90; state.stale = true; saveSessionState(); renderSetup2(); });

    // Tab 3 3D Stage controls
    document.querySelectorAll('#stage-mode-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.stageMode = b.dataset.mode;
        document.querySelectorAll('#stage-mode-group .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
        updateMain3DFrame();
      });
    });
    document.querySelectorAll('#stage-slice-group .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.stageSlice = b.dataset.slice;
        document.querySelectorAll('#stage-slice-group .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
        updateMain3DFrame();
      });
    });
    $('btn-cam-reset').addEventListener('click', () => {
      if (!glMain.inited) return;
      glMain.camera.position.set(2.35, 1.95, 2.55);
      glMain.controls.target.set(0, 0, 0);
      glMain.controls.update();
    });
    $('btn-play').addEventListener('click', () => {
      state.playing = !state.playing;
      $('btn-play').textContent = state.playing ? 'Pause' : 'Play';
    });
    $('time-scrub').addEventListener('input', (e) => {
      state.playing = false;
      $('btn-play').textContent = 'Play';
      state.tFrac = Number(e.target.value) / 1000;
      updateMain3DFrame();
    });

    // Pin, Compare, Export, Calibrate
    $('btn-pin').addEventListener('click', () => pinCurrent());
    $('btn-pin-here').addEventListener('click', () => pinCurrent());
    $('btn-clear-pins').addEventListener('click', () => { state.pinned = []; saveSessionState(); renderCompareTable(); renderResults(); });
    $('btn-cmp-benchmark').addEventListener('click', runCompareBenchmark);
    $('btn-run-calibrate').addEventListener('click', runCalibration);
    $('btn-apply-cal').addEventListener('click', () => {
      if (!state.lastCalibration) return;
      state.params.k_gel_um_s05 = state.lastCalibration.fitted_k_gel_um_s05;
      state.stale = true;
      saveSessionState();
      toast(`Applied fitted k_gel = ${state.params.k_gel_um_s05} µm/s⁰·⁵`);
      runSimulation(true);
    });
    async function export3DBundle(btn) {
      if (!state.result) { toast('Run a 3D simulation first.'); return; }
      const origTxt = btn ? btn.textContent : '';
      if (btn) { btn.disabled = true; btn.textContent = 'Building 3D .zip…'; }
      try {
        const expBody = state.result.sim_id
          ? { sim_id: state.result.sim_id, payload: buildPayload() }
          : { payload: buildPayload() };
        const resp = await fetch('/api/asd/export_3d', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(expBody),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const disp = resp.headers.get('Content-Disposition') || '';
        const m = disp.match(/filename="([^"]+)"/);
        const dxSlug = String(state.simVoxelUm).replace('.', 'p');
        const fname = m ? m[1] : `asd_disintegration_${dxSlug}um_3d.zip`;
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = fname;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        toast(`Exported 3D bundle (${(blob.size / 1024).toFixed(0)} KB · ParaView + ImageJ + NumPy)`);
      } catch (err) {
        toast(`3D export failed: ${err.message}`);
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = origTxt; }
      }
    }

    $('btn-export-3d-top')?.addEventListener('click', (e) => export3DBundle(e.currentTarget));
    $('btn-export-3d-zip')?.addEventListener('click', (e) => export3DBundle(e.currentTarget));

    $('btn-export-3d-png')?.addEventListener('click', () => {
      if (!glMain.inited || !state.result) { toast('Run a 3D simulation first.'); return; }
      glMain.renderer.render(glMain.scene, glMain.camera);
      const url = $('asd-gl').toDataURL('image/png');
      const a = document.createElement('a');
      a.href = url;
      a.download = `asd_3d_${state.stageMode}_${state.stageSlice}_t${Math.round(state.tFrac * (state.result.kinetics.t_horizon_s || 0))}s.png`;
      a.click();
      toast('Saved 3D snapshot (.png)');
    });

    $('btn-export-3d-webm')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      const canvas = $('asd-gl');
      if (!glMain.inited || !state.result || !canvas.captureStream || typeof MediaRecorder === 'undefined') {
        toast('3D video recording requires a browser with MediaRecorder support — use Export 3D Bundle (.zip) instead.');
        return;
      }
      btn.disabled = true;
      btn.textContent = 'Recording…';
      state.playing = false;
      $('btn-play').textContent = 'Play';
      try {
        const chunks = [];
        const stream = canvas.captureStream(30);
        const mime = MediaRecorder.isTypeSupported('video/webm;codecs=vp9')
          ? 'video/webm;codecs=vp9'
          : (MediaRecorder.isTypeSupported('video/webm') ? 'video/webm' : '');
        const recOpts = mime ? { mimeType: mime, videoBitsPerSecond: 3500000 } : { videoBitsPerSecond: 3500000 };
        const rec = new MediaRecorder(stream, recOpts);
        rec.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) chunks.push(ev.data); };
        rec.onstop = () => {
          const blob = new Blob(chunks, { type: mime || 'video/webm' });
          const dxSlug = String(state.simVoxelUm).replace('.', 'p');
          const a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = `asd_3d_disintegration_${dxSlug}um.webm`;
          a.click();
          setTimeout(() => URL.revokeObjectURL(a.href), 5000);
          btn.disabled = false;
          btn.textContent = 'Record 3D Video';
          toast(`Saved 3D animation (${(blob.size / 1024).toFixed(0)} KB .webm)`);
        };
        rec.onerror = () => {
          btn.disabled = false;
          btn.textContent = 'Record 3D Video';
          toast('3D video recording failed — use Export 3D Bundle (.zip) instead.');
        };
        rec.start();
        const totalSteps = 90;
        for (let i = 0; i <= totalSteps; i++) {
          state.tFrac = i / totalSteps;
          updateMain3DFrame();
          glMain.controls.update();
          glMain.renderer.render(glMain.scene, glMain.camera);
          await new Promise((r) => setTimeout(r, 34));
        }
        rec.stop();
      } catch (err) {
        btn.disabled = false;
        btn.textContent = 'Record 3D Video';
        toast(`3D video recording unavailable (${err.message}) — use Export 3D Bundle (.zip).`);
      }
    });

    $('btn-export').addEventListener('click', () => {
      const rawName = String(state.structure?.source_label || state.runId || state.exemplarId || 'asd_disintegration');
      const slug = rawName.replace(/[^A-Za-z0-9._-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 48) || 'asd_disintegration';
      const dxSlug = String(state.simVoxelUm).replace('.', 'p');
      const blob = new Blob([JSON.stringify({ payload: buildPayload(), result: state.result, pinned: state.pinned }, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `${slug}_${dxSlug}um.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      toast(`Exported ${slug}_${dxSlug}um.json`);
    });
  }

  async function init() {
    initTheme();
    initBlendHover();
    initKineticsScrub();
    animateAll();

    try {
      const resp = await fetch('/api/asd/schema', { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.schema = await resp.json();
      for (const p of state.schema.parameters) state.paramMap[p.key] = p;
      $('asd-ver').textContent = `ASD v${state.schema.version}`;

      const sw = $('scan-switch');
      sw.innerHTML = [
        ...(state.schema.ct_runs || []).map((r) => `<option value="run:${esc(r.id)}">Micro-CT · ${esc(r.sample)}</option>`),
        ...state.schema.exemplars.map((e) => `<option value="${esc(e.id)}">${esc(e.short_name)}</option>`),
      ].join('');

      $('preset-add-select').innerHTML = state.schema.excipient_presets
        .map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${(ROLE_META[p.role]||{}).label || p.role})</option>`)
        .join('');

      $('cfg-med-preset').innerHTML = state.schema.medium_presets
        .map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`)
        .join('');

      wireGlobalControls();

      // Restore session state on reload (pinned runs + edits) unless URL explicitly targets a different scan
      const saved = loadSessionState();
      if (saved && Array.isArray(saved.pinned)) {
        state.pinned = saved.pinned;
      }

      const qp = new URLSearchParams(location.search);
      const firstReal = (state.schema.ct_runs || [])[0];
      const hasValidSavedSource = saved?.sourceKey && (
        saved.sourceKey.startsWith('run:')
          ? (state.schema.ct_runs || []).some((r) => 'run:' + r.id === saved.sourceKey)
          : state.schema.exemplars.some((e) => e.id === saved.sourceKey)
      );
      const initialSrc = qp.get('run')
        ? 'run:' + qp.get('run')
        : qp.get('exemplar')
          ? qp.get('exemplar')
          : hasValidSavedSource
            ? saved.sourceKey
            : firstReal
              ? 'run:' + firstReal.id
              : 'exemplar_scan_a';

      loadSource(initialSrc, false);

      // Re-apply user's saved Δx, domain, grid, formulation, medium, endpoint & params if same source
      if (saved && saved.sourceKey === initialSrc) {
        if (Number.isFinite(Number(saved.simVoxelUm))) state.simVoxelUm = Math.max(0.5, Math.min(100, Number(saved.simVoxelUm)));
        if (saved.simDomain === 'micro_rve' || saved.simDomain === 'full_tablet') state.simDomain = saved.simDomain;
        if (['standard', 'fine', 'ultrafine'].includes(saved.gridPreset)) state.gridPreset = saved.gridPreset;
        if (Number.isFinite(Number(saved.seed))) state.seed = Math.max(1, Number(saved.seed));
        if (Array.isArray(saved.formulation) && saved.formulation.length > 0) state.formulation = saved.formulation;
        if (saved.medium && typeof saved.medium === 'object') state.medium = { ...state.medium, ...saved.medium };
        if (saved.endpoint && typeof saved.endpoint === 'object') state.endpoint = { ...state.endpoint, ...saved.endpoint };
        if (saved.params && typeof saved.params === 'object') state.params = { ...state.params, ...saved.params };
        state.selectedCompKey = state.formulation[0]?.id || '_tablet_medium';
        syncHeaderControls();
        renderSetup1();
        renderSetup2();
        scheduleCtPreview();
      }
      renderCompareTable();
      runSimulation(false);
      setActiveTab('setup1');
    } catch (e) {
      $('wb-meta').textContent = `Failed to initialize simulator: ${e.message}`;
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();

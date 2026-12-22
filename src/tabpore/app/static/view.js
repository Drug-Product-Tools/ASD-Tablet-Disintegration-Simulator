'use strict';
// tabpore app: the results viewer (the design of the published artifact, for any scan)
{
const $ = id => document.getElementById(id);
const RID = new URLSearchParams(location.search).get('run') || '';
const D = '/runs/' + encodeURIComponent(RID) + '/viewer/';
let VOX = 20;                                      // µm per display voxel (meta.json display_voxel_um)
let EXT = 10.9;                                    // mm, longest side of the displayed box: scales the 3D camera
const OVL = {open: [230, 159, 0], closed: [86, 180, 233], env: [0, 158, 115]};
const mm = um => (um / 1000).toFixed(2);
const pct = (v, d = 1) => v == null ? '–' : v.toFixed(d) + ' %';
const rnd = (v, d) => v == null || !isFinite(v) ? '–' : d != null ? +(+v).toFixed(d) : Math.abs(v) >= 100 ? Math.round(v) : +(+v).toPrecision(3);
let M, lab, g40, nz, ny, nx, NZ, NY, NX;
const S = {z: 159, y: 268, x: 267, open: true, closed: true, env: true, alpha: 0.75};
const VIEWS = {}, OBS = [];

// ---------------------------------------------------------------- loading
async function getBytes(url, tick) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url + ': HTTP ' + r.status);
  if (!r.body || !r.body.getReader) { const b = new Uint8Array(await r.arrayBuffer()); tick && tick(b.length); return b; }
  const rd = r.body.getReader(), parts = [];
  let n = 0;
  for (;;) { const {done, value} = await rd.read(); if (done) break; parts.push(value); n += value.length; tick && tick(value.length); }
  const out = new Uint8Array(n); let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}
async function decodeViaCanvas(bytes, type) {
  const blob = new Blob([bytes], {type});
  let img;
  if (self.createImageBitmap) img = await createImageBitmap(blob);
  else img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = URL.createObjectURL(blob); });
  const w = img.width, h = img.height, c = document.createElement('canvas');
  c.width = w; c.height = h;
  const g = c.getContext('2d', {willReadFrequently: true});
  g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, w, h).data, out = new Uint8Array(w * h);
  for (let i = 0, j = 0; i < out.length; i++, j += 4) out[i] = d[j];
  if (img.close) img.close();
  c.width = c.height = 0;
  return {w, h, data: out};
}
async function decodePNG(bytes) {          // 8-bit greyscale PNG, exact values, no size limit
  if (!self.DecompressionStream) return decodeViaCanvas(bytes, 'image/png');
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), idat = [];
  let p = 8, w = 0, h = 0;
  while (p < bytes.length) {
    const len = dv.getUint32(p), type = String.fromCharCode(bytes[p + 4], bytes[p + 5], bytes[p + 6], bytes[p + 7]);
    if (type === 'IHDR') {
      w = dv.getUint32(p + 8); h = dv.getUint32(p + 12);
      if (bytes[p + 16] !== 8 || bytes[p + 17] !== 0 || bytes[p + 20] !== 0) return decodeViaCanvas(bytes, 'image/png');
    } else if (type === 'IDAT') idat.push(bytes.subarray(p + 8, p + 8 + len));
    else if (type === 'IEND') break;
    p += 12 + len;
  }
  const raw = new Uint8Array(await new Response(new Blob(idat).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
  const out = new Uint8Array(w * h);
  let prev = new Uint8Array(w);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (w + 1)], row = raw.subarray(y * (w + 1) + 1, (y + 1) * (w + 1)), o = out.subarray(y * w, (y + 1) * w);
    if (f === 0) o.set(row);
    else if (f === 1) for (let x = 0; x < w; x++) o[x] = row[x] + (x ? o[x - 1] : 0);
    else if (f === 2) for (let x = 0; x < w; x++) o[x] = row[x] + prev[x];
    else if (f === 3) for (let x = 0; x < w; x++) o[x] = row[x] + (((x ? o[x - 1] : 0) + prev[x]) >> 1);
    else for (let x = 0; x < w; x++) {
      const a = x ? o[x - 1] : 0, b = prev[x], c = x ? prev[x - 1] : 0;
      const pa = Math.abs(b - c), pb = Math.abs(a - c), pc = Math.abs(a + b - 2 * c);
      o[x] = row[x] + (pa <= pb && pa <= pc ? a : pb <= pc ? b : c);
    }
    prev = o;
  }
  return {w, h, data: out};
}
function placeAtlas(img, vol, a, info, lut) {
  const [vz, vy, vx] = info.shape_zyx, cols = info.cols, per = info.per;
  for (let k = 0; k < per; k++) {
    const z = a * per + k;
    if (z >= vz) break;
    const i = (k / cols) | 0, j = k % cols;
    for (let y = 0; y < vy; y++) {
      const src = (i * vy + y) * img.w + j * vx, dst = (z * vy + y) * vx;
      if (lut) for (let x = 0; x < vx; x++) vol[dst + x] = lut[img.data[src + x]];
      else vol.set(img.data.subarray(src, src + vx), dst);
    }
  }
}

// ---------------------------------------------------------------- 2D views
function makeView(key, w, h) {
  const fig = $('v-' + key), box = fig.querySelector('.cv'), cv = box.querySelector('canvas');
  box.style.aspectRatio = w + ' / ' + h;
  const ov = document.createElement('canvas'), gr = document.createElement('canvas');
  ov.width = w; ov.height = h; gr.width = w >> 1; gr.height = h >> 1;
  const V = {key, box, cv, ctx: cv.getContext('2d'), w, h, ov, ovx: ov.getContext('2d'), gr, grx: gr.getContext('2d'),
             k: 1, cx: w / 2, cy: h / 2, s: 1, ox: 0, oy: 0, sl: new Uint8Array(w * h)};
  V.oimg = V.ovx.createImageData(w, h);
  V.gimg = V.grx.createImageData(w >> 1, h >> 1);
  const ro = new ResizeObserver(() => { const r = cv.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 2);
    cv.width = Math.max(1, Math.round(r.width * dpr)); cv.height = Math.max(1, Math.round(r.height * dpr)); clampView(V); draw(V); });
  ro.observe(box); OBS.push(ro);
  const ptrs = new Map();
  let drag = null, pinch = null;
  const imgAt = e => { const r = cv.getBoundingClientRect(), dpr = cv.width / r.width;
    return [((e.clientX - r.left) * dpr - V.ox) / V.s, ((e.clientY - r.top) * dpr - V.oy) / V.s]; };
  const spread = () => { const p = [...ptrs.values()]; return Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y); };
  cv.addEventListener('pointerdown', e => {
    ptrs.set(e.pointerId, {x: e.clientX, y: e.clientY});
    if (ptrs.size === 1) drag = {x0: e.clientX, y0: e.clientY, cx: V.cx, cy: V.cy, moved: false};
    if (ptrs.size === 2) { pinch = {d0: spread(), k0: V.k}; drag = null; }
    if (e.pointerType === 'mouse' || V.k > 1 || ptrs.size === 2) cv.setPointerCapture(e.pointerId);
  });
  cv.addEventListener('pointermove', e => {
    if (ptrs.has(e.pointerId)) {
      ptrs.set(e.pointerId, {x: e.clientX, y: e.clientY});
      if (pinch && ptrs.size === 2) { V.k = Math.min(10, Math.max(1, pinch.k0 * spread() / pinch.d0)); clampView(V); draw(V); }
      else if (drag) {
        const dx = e.clientX - drag.x0, dy = e.clientY - drag.y0;
        if (Math.hypot(dx, dy) > 5) drag.moved = true;
        if (drag.moved && V.k > 1) { const dpr = cv.width / cv.getBoundingClientRect().width;
          V.cx = drag.cx - dx * dpr / V.s; V.cy = drag.cy - dy * dpr / V.s; clampView(V); draw(V); }
      }
    }
    if (e.pointerType === 'mouse' && lab) readout(V, ...imgAt(e));
  });
  const end = e => {
    if (e.type === 'pointerup' && drag && !drag.moved && ptrs.size === 1 && lab) { const [u, v] = imgAt(e); pickPoint(V, u, v); readout(V, u, v); }
    ptrs.delete(e.pointerId);
    if (ptrs.size < 2) pinch = null;
    if (!ptrs.size) drag = null;
  };
  cv.addEventListener('pointerup', end);
  cv.addEventListener('pointercancel', end);
  cv.addEventListener('wheel', e => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    const [u, v] = imgAt(e), k0 = V.k;
    V.k = Math.min(10, Math.max(1, V.k * Math.exp(-e.deltaY * 0.01)));
    V.cx = u - (u - V.cx) * k0 / V.k; V.cy = v - (v - V.cy) * k0 / V.k;
    clampView(V); draw(V);
  }, {passive: false});
  for (const b of box.querySelectorAll('.zm button')) b.addEventListener('click', () => {
    const z = b.dataset.z;
    V.k = z === 'fit' ? 1 : Math.min(10, Math.max(1, V.k * (z === 'in' ? 1.6 : 1 / 1.6)));
    if (z === 'in' && V.k > 1) { const c = cross(V); V.cx = c[0] + 0.5; V.cy = c[1] + 0.5; }
    clampView(V); draw(V);
  });
  return V;
}
function clampView(V) {
  if (V.k <= 1.0001) { V.k = 1; V.cx = V.w / 2; V.cy = V.h / 2; }
  else {
    const hw = V.w / (2 * V.k), hh = V.h / (2 * V.k);
    V.cx = Math.min(V.w - hw, Math.max(hw, V.cx)); V.cy = Math.min(V.h - hh, Math.max(hh, V.cy));
  }
  V.cv.style.touchAction = V.k > 1 ? 'none' : 'pan-y';
}
const cross = V => V.key === 'xy' ? [S.x, S.y] : V.key === 'xz' ? [S.x, nz - 1 - S.z] : [S.y, nz - 1 - S.z];
function toVol(V, u, v) {
  u = Math.floor(u); v = Math.floor(v);
  if (u < 0 || v < 0 || u >= V.w || v >= V.h) return null;
  return V.key === 'xy' ? {x: u, y: v, z: S.z} : V.key === 'xz' ? {x: u, y: S.y, z: nz - 1 - v} : {x: S.x, y: u, z: nz - 1 - v};
}
function fillSlice(V) {
  const sl = V.sl, w = V.w, h = V.h;
  if (V.key === 'xy') sl.set(lab.subarray(S.z * ny * nx, (S.z + 1) * ny * nx));
  else if (V.key === 'xz') for (let v = 0; v < h; v++) { const z = nz - 1 - v, b = (z * ny + S.y) * nx; sl.set(lab.subarray(b, b + nx), v * w); }
  else for (let v = 0; v < h; v++) { const z = nz - 1 - v, b = z * ny * nx + S.x; for (let u = 0; u < w; u++) sl[v * w + u] = lab[b + u * nx]; }
}
function fillGrey(V) {
  const d = V.gimg.data, W = V.w >> 1, H = V.h >> 1;
  let i = 0;
  const put = g => { d[i] = d[i + 1] = d[i + 2] = g; d[i + 3] = 255; i += 4; };
  if (V.key === 'xy') { const Z = Math.min(S.z >> 1, NZ - 1); for (let Y = 0; Y < H; Y++) for (let X = 0; X < W; X++) put(g40[(Z * NY + Y) * NX + X]); }
  else if (V.key === 'xz') { const Y = Math.min(S.y >> 1, NY - 1); for (let r = 0; r < H; r++) { const Z = NZ - 1 - r; for (let X = 0; X < W; X++) put(g40[(Z * NY + Y) * NX + X]); } }
  else { const X = Math.min(S.x >> 1, NX - 1); for (let r = 0; r < H; r++) { const Z = NZ - 1 - r; for (let Y = 0; Y < W; Y++) put(g40[(Z * NY + Y) * NX + X]); } }
  V.grx.putImageData(V.gimg, 0, 0);
}
function fillOverlay(V) {
  const sl = V.sl, w = V.w, h = V.h, d = V.oimg.data, a = Math.round(S.alpha * 255);
  d.fill(0);
  for (let v = 0; v < h; v++) for (let u = 0; u < w; u++) {
    const i = v * w + u, L = sl[i];
    let c = null, al = a;
    if (L === 2 && S.open) c = OVL.open; else if (L === 3 && S.closed) c = OVL.closed;
    if (S.env && L && ((u && !sl[i - 1]) || (u < w - 1 && !sl[i + 1]) || (v && !sl[i - w]) || (v < h - 1 && !sl[i + w]))) { c = OVL.env; al = 255; }
    if (c) { const j = i * 4; d[j] = c[0]; d[j + 1] = c[1]; d[j + 2] = c[2]; d[j + 3] = al; }
  }
  V.ovx.putImageData(V.oimg, 0, 0);
}
function draw(V) {
  const c = V.cv, g = V.ctx, W = c.width, H = c.height;
  if (!W || !H) return;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.fillStyle = '#04161e'; g.fillRect(0, 0, W, H);
  if (!lab) return;
  const s = W / V.w * V.k, ox = W / 2 - V.cx * s, oy = H / 2 - V.cy * s, dpr = W / (c.getBoundingClientRect().width || W);
  V.s = s; V.ox = ox; V.oy = oy;
  g.setTransform(s, 0, 0, s, ox, oy);
  g.imageSmoothingEnabled = true;
  g.drawImage(V.gr, 0, 0, V.w, V.h);
  g.imageSmoothingEnabled = s < 3;
  g.drawImage(V.ov, 0, 0);
  g.setTransform(1, 0, 0, 1, 0, 0);
  const [cu, cvv] = cross(V), X = ox + (cu + 0.5) * s, Y = oy + (cvv + 0.5) * s;
  g.strokeStyle = 'rgba(255,79,143,.95)'; g.lineWidth = Math.max(1, dpr); g.setLineDash([6 * dpr, 5 * dpr]);
  g.beginPath(); g.moveTo(X, 0); g.lineTo(X, H); g.moveTo(0, Y); g.lineTo(W, Y); g.stroke(); g.setLineDash([]);
  const pxmm = s * 1000 / VOX, want = W * 0.22 / pxmm;
  const L = [0.05, 0.1, 0.2, 0.5, 1, 2, 5].reduce((b, x) => x <= want ? x : b, 0.05), bw = L * pxmm, bx = 12 * dpr, by = H - 12 * dpr;
  g.fillStyle = 'rgba(4,22,30,.7)'; g.fillRect(bx - 6 * dpr, by - 24 * dpr, Math.max(bw, 44 * dpr) + 12 * dpr, 32 * dpr);
  g.fillStyle = '#ffffff'; g.fillRect(bx, by - 3 * dpr, bw, 3 * dpr);
  g.font = (13 * dpr) + 'px Inter, system-ui, sans-serif'; g.textBaseline = 'bottom';
  g.fillText(L >= 1 ? L + ' mm' : Math.round(L * 1000) + ' µm', bx, by - 6 * dpr);
}
function rebuild(keys) {
  for (const k of keys) { const V = VIEWS[k]; fillSlice(V); fillGrey(V); fillOverlay(V); }
  for (const V of Object.values(VIEWS)) draw(V);
  $('o-xy').textContent = 'height ' + mm((S.z + 0.5) * VOX) + ' mm';
  $('o-xz').textContent = 'at ' + mm((S.y + 0.5) * VOX) + ' mm';
  $('o-yz').textContent = 'at ' + mm((S.x + 0.5) * VOX) + ' mm';
  $('r-z').value = S.z; $('r-y').value = S.y; $('r-x').value = S.x;
  const o = M.slice_open_pct[S.z], cl = M.slice_closed_pct[S.z];
  $('sl-stat').textContent = o == null ? 'this slice is outside the tablet' :
    'slice at ' + mm((S.z + 0.5) * VOX) + ' mm: ' + pct(o + cl) + ' (' + pct(o) + ' open, ' + pct(cl) + ' closed)';
  drawZprof();
}
function pickPoint(V, u, v) {
  const p = toVol(V, u, v);
  if (!p) return;
  const keys = [];
  if (p.z !== S.z) keys.push('xy');
  if (p.y !== S.y) keys.push('xz');
  if (p.x !== S.x) keys.push('yz');
  Object.assign(S, p);
  rebuild(keys);
}
function readout(V, u, v) {
  const p = toVol(V, u, v);
  if (!p) return;
  const L = lab[(p.z * ny + p.y) * nx + p.x];
  $('readout').textContent = 'x ' + mm((p.x + 0.5) * VOX) + ' mm · y ' + mm((p.y + 0.5) * VOX) + ' mm · height ' +
    mm((p.z + 0.5) * VOX) + ' mm — ' + ['outside the tablet', 'solid', 'open pore', 'closed pore'][L];
}

// ---------------------------------------------------------------- SVG charts
function ticks(a, b, n) {
  const st0 = (b - a) / n, mag = 10 ** Math.floor(Math.log10(st0)), e = st0 / mag;
  const st = (e >= 7.5 ? 10 : e >= 3.5 ? 5 : e >= 1.5 ? 2 : 1) * mag, out = [];
  for (let t = Math.ceil(a / st - 1e-9) * st; t <= b + 1e-9; t += st) out.push(+t.toFixed(10));
  return out;
}
function frame(svg, o) {
  const W = svg.clientWidth || 300, H = svg.clientHeight || 200;
  svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
  const m = {l: 46, r: o.r ?? 14, t: 10, b: 40};
  const X = v => m.l + (v - o.x0) / (o.x1 - o.x0) * (W - m.l - m.r);
  const Y = v => H - m.b - (v - o.y0) / (o.y1 - o.y0) * (H - m.t - m.b);
  let s = '';
  for (const t of ticks(o.y0, o.y1, o.yn || 4)) s += `<line class="grid" x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${m.l - 6}" y="${Y(t) + 4}" text-anchor="end">${t}</text>`;
  for (const t of ticks(o.x0, o.x1, Math.max(2, Math.min(o.xn || 5, Math.floor((W - m.l - m.r) / 60))))) s += `<line class="axis" x1="${X(t)}" x2="${X(t)}" y1="${H - m.b}" y2="${H - m.b + 4}"/><text x="${X(t)}" y="${H - m.b + 18}" text-anchor="middle">${o.xt ? o.xt(t) : t}</text>`;
  s += `<line class="axis" x1="${m.l}" x2="${W - m.r}" y1="${H - m.b}" y2="${H - m.b}"/>`;
  s += `<text x="${(m.l + W - m.r) / 2}" y="${H - 4}" text-anchor="middle">${o.xl}</text><text transform="translate(12 ${(m.t + H - m.b) / 2}) rotate(-90)" text-anchor="middle">${o.yl}</text>`;
  return {W, H, m, X, Y, s};
}
const path = (xs, ys, X, Y) => { let d = '', pen = false; for (let i = 0; i < xs.length; i++) { if (ys[i] == null) { pen = false; continue; } d += (pen ? 'L' : 'M') + X(xs[i]).toFixed(1) + ' ' + Y(ys[i]).toFixed(1); pen = true; } return d; };
function hover(svg, fr, xs, text, onPick) {
  const tip = svg.parentElement.querySelector('.tip');
  let line = svg.querySelector('.hov');
  const at = e => { const r = svg.getBoundingClientRect(), px = (e.clientX - r.left) * fr.W / r.width;
    let best = 0, bd = 1e9; for (let i = 0; i < xs.length; i++) { const d = Math.abs(fr.X(xs[i]) - px); if (d < bd) { bd = d; best = i; } } return best; };
  svg.onpointermove = e => {
    const i = at(e), r = svg.getBoundingClientRect(), t = text(i);
    if (!t) { tip.style.display = 'none'; return; }
    if (!line) { line = document.createElementNS('http://www.w3.org/2000/svg', 'line'); line.setAttribute('class', 'hov'); line.setAttribute('style', 'stroke:var(--mute)'); svg.appendChild(line); }
    const x = fr.X(xs[i]);
    line.setAttribute('x1', x); line.setAttribute('x2', x); line.setAttribute('y1', fr.m.t); line.setAttribute('y2', fr.H - fr.m.b);
    tip.textContent = t; tip.style.display = 'block';
    tip.style.left = (svg.offsetLeft + x * r.width / fr.W) + 'px'; tip.style.top = (svg.offsetTop + 8) + 'px';
    if (onPick && e.buttons) onPick(i);
  };
  svg.onpointerleave = () => { tip.style.display = 'none'; if (line) { line.remove(); line = null; } };
  if (onPick) svg.onpointerdown = e => onPick(at(e));
}
function drawZprof() {
  const svg = $('zprof');
  if (!M || !svg.clientWidth) return;
  const n = M.slice_open_pct.length, xs = Array.from({length: n}, (_, z) => (z + 0.5) * VOX / 1000);
  const o = M.slice_open_pct, c = M.slice_closed_pct, tot = o.map((v, i) => v == null ? null : v + c[i]);
  const ymax = Math.max(...tot.filter(v => v != null));
  const fr = frame(svg, {x0: 0, x1: n * VOX / 1000, y0: 0, y1: Math.max(10, Math.ceil(ymax / 10) * 10), xl: 'height, mm', yl: 'porosity, %', yn: 3});
  const area = (lo, hi, col) => { let d = ''; const idx = []; for (let i = 0; i < n; i++) if (hi[i] != null) idx.push(i);
    if (!idx.length) return ''; d = 'M' + idx.map(i => fr.X(xs[i]).toFixed(1) + ' ' + fr.Y(hi[i]).toFixed(1)).join('L');
    d += 'L' + idx.slice().reverse().map(i => fr.X(xs[i]).toFixed(1) + ' ' + fr.Y(lo[i] ?? 0).toFixed(1)).join('L') + 'Z';
    return `<path d="${d}" style="fill:${col}"/>`; };
  const zero = o.map(() => 0);
  let s = fr.s + area(zero, o, 'var(--o)') + area(o, tot, 'var(--c)');
  const xm = fr.X((S.z + 0.5) * VOX / 1000);
  s += `<line x1="${xm}" x2="${xm}" y1="${fr.m.t}" y2="${fr.H - fr.m.b}" style="stroke:var(--acc)" stroke-width="2"/>`;
  svg.innerHTML = s;
  hover(svg, fr, xs, i => o[i] == null ? '' : 'height ' + xs[i].toFixed(2) + ' mm: ' + pct(tot[i]) + ' (' + pct(o[i]) + ' open, ' + pct(c[i]) + ' closed)',
        i => { if (i !== S.z) { S.z = i; rebuild(['xy']); } });
}
function lineChart(id, xs, ys, o) {
  const svg = $(id);
  const draw1 = () => {
    if (!svg.clientWidth) return;
    const fr = frame(svg, o);
    let s = fr.s + (o.under ? o.under(fr) : '') + `<path d="${path(xs, ys, fr.X, fr.Y)}" fill="none" style="stroke:var(--ink)" stroke-width="2" stroke-linejoin="round"/>`;
    if (o.extra) s += o.extra(fr);
    svg.innerHTML = s;
    hover(svg, fr, xs, i => o.tip(i));
  };
  const ro = new ResizeObserver(draw1); ro.observe(svg); OBS.push(ro);
  return draw1;
}
function hbars(id, rows, fmtv) {
  const max = Math.max(...rows.map(r => r[1]));
  $(id).innerHTML = rows.map(r => `<div class="r"><span>${r[0]}</span><i style="width:${(100 * r[1] / max).toFixed(2)}%"></i><span>${fmtv(r[1])}</span></div>`).join('');
}

// ---------------------------------------------------------------- 3D
const T = {mode: 'net', color: 'open', detail: 0.1, axis: 2, cut: 1, closed: true, shell: true, time: 1, play: false};
let R, scene, cam, ctl, segs, segMat, pts, ptMat, shell, shellMat, vol = null, volMat = null, NET = null, needs = true, inView = false, moving = false;
let ctr = [0, 0, 0];                                  // centre of the data box, mm (x, y, z)
const clipPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 100);
const world = (x, y, z) => [x - ctr[0], z - ctr[2], -(y - ctr[1])];     // data mm -> world (height up)
const VIR = [[59, 82, 139], [44, 114, 142], [33, 145, 140], [39, 173, 129], [94, 201, 98], [170, 220, 50], [253, 231, 37]];
function ramp(t) { t = Math.min(1, Math.max(0, t)) * (VIR.length - 1); const i = Math.min(VIR.length - 2, Math.floor(t)), f = t - i;
  return VIR[i].map((v, k) => (v + (VIR[i + 1][k] - v) * f) / 255); }
const rampCss = () => 'linear-gradient(90deg,' + VIR.map(c => `rgb(${c})`).join(',') + ')';
const OPEN_C = [230 / 255, 159 / 255, 0], CLOSED_C = [86 / 255, 180 / 255, 233 / 255];
let R_LO = Math.log(10), R_HI = Math.log(150);      // channel radius colour range, log µm (from the data)
const fmtT = s => s >= 1 ? s.toFixed(s >= 10 ? 0 : 1) + ' s' : s >= 1e-3 ? (s * 1e3).toFixed(s >= 0.01 ? 0 : 1) + ' ms' : s >= 1e-6 ? (s * 1e6).toFixed(s >= 1e-5 ? 0 : 1) + ' µs' : (s * 1e9).toFixed(0) + ' ns';

function init3d() {
  const cv = $('gl');
  R = new THREE.WebGLRenderer({canvas: cv, antialias: true});
  R.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  R.setClearColor(0x061e29, 1);
  R.localClippingEnabled = true;
  scene = new THREE.Scene();
  cam = new THREE.PerspectiveCamera(35, 1, 0.05, 300);
  ctl = new THREE.OrbitControls(cam, cv);
  ctl.enableDamping = true; ctl.dampingFactor = 0.12;
  ctl.addEventListener('change', () => { needs = true; });
  ctl.addEventListener('start', () => { moving = true; quality(); });
  ctl.addEventListener('end', () => { moving = false; quality(); });
  scene.add(new THREE.AmbientLight(0xffffff, 0.55));
  const dl = new THREE.DirectionalLight(0xffffff, 0.75); dl.position.set(4, 10, 6); scene.add(dl);
  resetView();
  const ro3 = new ResizeObserver(size3d); ro3.observe(cv); OBS.push(ro3);
  const io3 = new IntersectionObserver(es => { inView = es[0].isIntersecting; needs = true; }); io3.observe(cv); OBS.push(io3);
  let down = null;
  cv.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
  cv.addEventListener('pointerup', e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 5 && T.mode === 'net') pickChannel(e); down = null; });
  requestAnimationFrame(loop);
}
function resetView() { const k = EXT / 10.9; cam.position.set(9.5 * k, 8.5 * k, 13.5 * k); cam.near = 0.05 * k; cam.far = 300 * k; ctl.target.set(0, 0, 0); cam.updateProjectionMatrix(); ctl.update(); needs = true; }
function quality() {
  const full = Math.min(devicePixelRatio || 1, 2), low = moving && (T.mode !== 'net' || NET && NET.heavy);
  R.setPixelRatio(low ? Math.max(0.5, full * 0.5) : full);
  if (volMat) volMat.uniforms.stepSize.value = low ? 1.0 : 0.5;
  size3d();
}
function size3d() {
  const cv = $('gl'), w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  R.setSize(w, h, false);
  cam.aspect = w / h; cam.updateProjectionMatrix();
  const px = R.getDrawingBufferSize(new THREE.Vector2()).y / (2 * Math.tan(cam.fov * Math.PI / 360));
  if (ptMat) ptMat.uniforms.uScale.value = px;
  if (segMat) { segMat.uniforms.uPx.value = px; segMat.uniforms.uProj.value.copy(cam.projectionMatrix); }
  needs = true;
}
let lastT = 0;
function loop(now) {
  requestAnimationFrame(loop);
  if (T.play && segMat) {
    const dt = lastT ? Math.min(0.1, (now - lastT) / 1000) : 0;
    T.time = Math.min(1, T.time + dt / 7);
    setTime(T.time, true);
    if (T.time >= 1) stopPlay();
  }
  lastT = now;
  if (!inView) return;
  const moved = ctl.update();
  if (moved || needs) {
    if (volMat) volMat.uniforms.cameraPos.value.copy(cam.position);
    R.render(scene, cam); needs = false;
  }
}

// One capsule per centreline segment, ray-traced in the fragment shader so every channel is a
// round tube at its own width and tubes hide each other correctly.
const SEG_VS = `
attribute vec2 corner; attribute vec4 aA; attribute vec4 aTA; attribute vec4 aB; attribute vec4 aTB;
uniform float uMinRank; uniform float uClosed; uniform vec4 uCut; uniform float uPx;
varying vec3 vPos; varying vec3 vA; varying vec3 vB; varying float vR; varying vec2 vT; varying float vOpen; varying float vRum; varying float vSup;
void main(){
  float f = aTA.y;
  float last = mod(floor(f / 2.0 + 0.25), 2.0);
  float open = mod(f, 2.0);
  bool cut = dot(aA.xyz, uCut.xyz) > uCut.w && dot(aB.xyz, uCut.xyz) > uCut.w;
  if (last > 0.5 || aTA.z < uMinRank || (open < 0.5 && uClosed < 0.5) || cut) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  vec3 a = (modelViewMatrix * vec4(aA.xyz, 1.0)).xyz;
  vec3 b = (modelViewMatrix * vec4(aB.xyz, 1.0)).xyz;
  vec3 mid = 0.5 * (a + b);
  float r = max(0.5 * (aA.w + aB.w), 0.75 * (-mid.z) / uPx);   // at least ~1.5 px wide
  vec3 toCam = normalize(-mid);
  vec3 ax = b - a;
  vec3 dp = ax - dot(ax, toCam) * toCam;
  float lp = length(dp);
  vec3 u = lp > 1e-7 ? dp / lp : normalize(cross(toCam, vec3(0.31, 0.83, 0.47)));
  vec3 v = normalize(cross(toCam, u));
  float m = 1.3 * r;
  vec3 p = mid + toCam * r + u * corner.x * (0.5 * lp + m) + v * corner.y * m;
  vPos = p; vA = a; vB = b; vR = r; vT = vec2(aTA.x, aTB.x); vOpen = open; vRum = 500.0 * (aA.w + aB.w); vSup = aTA.w;
  gl_Position = projectionMatrix * vec4(p, 1.0);
}`;
const SEG_FS = `
uniform mat4 uProj; uniform float uMode; uniform float uTime; uniform vec3 uOpenC; uniform vec3 uClosedC;
uniform float uRlo; uniform float uRhi;
varying vec3 vPos; varying vec3 vA; varying vec3 vB; varying float vR; varying vec2 vT; varying float vOpen; varying float vRum; varying float vSup;
vec3 ramp(float t){
  t = clamp(t, 0.0, 1.0) * 6.0;
  vec3 c0 = vec3(59.,82.,139.)/255., c1 = vec3(44.,114.,142.)/255., c2 = vec3(33.,145.,140.)/255., c3 = vec3(39.,173.,129.)/255.,
       c4 = vec3(94.,201.,98.)/255., c5 = vec3(170.,220.,50.)/255., c6 = vec3(253.,231.,37.)/255.;
  if (t < 1.0) return mix(c0, c1, t); if (t < 2.0) return mix(c1, c2, t - 1.0); if (t < 3.0) return mix(c2, c3, t - 2.0);
  if (t < 4.0) return mix(c3, c4, t - 3.0); if (t < 5.0) return mix(c4, c5, t - 4.0); return mix(c5, c6, t - 5.0);
}
void main(){
  vec3 rd = normalize(vPos);
  vec3 ba = vB - vA, oa = -vA;
  float baba = dot(ba, ba), bard = dot(ba, rd), baoa = dot(ba, oa), rdoa = dot(rd, oa), oaoa = dot(oa, oa);
  float t = -1.0, s = 0.0; vec3 n = vec3(0.0, 0.0, 1.0);
  float qa = baba - bard * bard, qb = baba * rdoa - baoa * bard, qc = baba * oaoa - baoa * baoa - vR * vR * baba;
  float h = qb * qb - qa * qc;
  if (baba > 1e-14 && h >= 0.0 && qa > 1e-14) {
    t = (-qb - sqrt(h)) / qa;
    float y = baoa + t * bard;
    if (y > 0.0 && y < baba) { s = y / baba; n = (t * rd - vA - ba * s) / vR; }
    else t = -1.0;
  }
  if (t < 0.0) {                      // end caps (or a zero-length segment): spheres at both ends
    for (int k = 0; k < 2; k++) {
      vec3 c = k == 0 ? vA : vB;
      float b2 = dot(rd, -c), c2 = dot(c, c) - vR * vR, h2 = b2 * b2 - c2;
      if (h2 > 0.0) { float tt = -b2 - sqrt(h2); if (tt > 0.0 && (t < 0.0 || tt < t)) { t = tt; s = float(k); n = (tt * rd - c) / vR; } }
    }
  }
  if (t < 0.0) discard;
  vec3 p = t * rd;
  vec4 clip = uProj * vec4(p, 1.0);
  gl_FragDepthEXT = 0.5 * clip.z / clip.w + 0.5;
  float tf = mix(vT.x, vT.y, s);
  vec3 col;
  if (uMode < 0.5) col = vOpen > 0.5 ? uOpenC : uClosedC;
  else if (uMode < 1.5) {
    if (vOpen < 0.5 || tf > 1.5) col = uClosedC * 0.32 + vec3(0.03);
    else if (tf <= uTime) col = ramp(tf / max(uTime, 1e-4));
    else col = vec3(0.42, 0.49, 0.52);
  } else if (uMode < 2.5) col = ramp((log(max(vRum, 1.0)) - uRlo) / (uRhi - uRlo));
  else col = vOpen > 0.5 ? ramp(vSup) : uClosedC * 0.32 + vec3(0.03);
  vec3 L = normalize(vec3(0.35, 0.6, 0.72));
  float l = max(dot(n, L), 0.0);
  float sp = pow(max(dot(reflect(-L, n), -rd), 0.0), 24.0);
  gl_FragColor = vec4(col * (0.34 + 0.76 * l) + vec3(0.16) * sp, 1.0);
}`;

async function loadNetwork(tick) {
  const [nb, mj] = await Promise.all([getBytes(D + 'channels.b64.txt', tick), getBytes(D + 'envelope_mesh.json', tick)]);
  const bin = atob(new TextDecoder().decode(nb)), u8 = new Uint8Array(bin.length);   // binary arrays, sent as base64 text
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  const buf = u8.buffer, Ly = M.net.layout;
  const TA = {uint32: Uint32Array, float32: Float32Array, uint16: Uint16Array, uint8: Uint8Array};
  const A = {};
  for (const [k, v] of Object.entries(Ly)) A[k] = new TA[v.dtype](buf, v.offset, v.length);
  return {A, mesh: JSON.parse(new TextDecoder().decode(mj))};
}
function buildNetwork(net) {
  const A = net.A, nv = M.net.nv, nc = M.net.nc, ru = M.net.radius_unit_um / 1000, pu = M.net.pos_unit_um / 1000;
  const vb = new Float32Array(nv * 8), cid = new Uint32Array(nv);
  for (let c = 0; c < nc; c++) {
    const a = A.cstart[c], b = A.cstart[c + 1], open = A.cinfo[c] & 1, rk = A.crank[c] / 255, sp = A.csup[c] / 255;
    for (let i = a; i < b; i++) {
      const w = world(A.vpos[3 * i] * pu, A.vpos[3 * i + 1] * pu, A.vpos[3 * i + 2] * pu), q = A.vt[i];
      vb.set([w[0], w[1], w[2], A.vr[i] * ru, q === 65535 ? 2 : q / 65534, open + (i === b - 1 ? 2 : 0), rk, sp], 8 * i);
      cid[i] = c;
    }
  }
  NET = {A, nv, nc, vb, cid, heavy: nv > 250000};
  const geo = new THREE.InstancedBufferGeometry();
  geo.setAttribute('corner', new THREE.BufferAttribute(new Float32Array([-1, -1, 1, -1, 1, 1, -1, 1]), 2));
  geo.setIndex([0, 1, 2, 0, 2, 3]);
  const ib = new THREE.InstancedInterleavedBuffer(vb, 8, 1);
  geo.setAttribute('aA', new THREE.InterleavedBufferAttribute(ib, 4, 0));
  geo.setAttribute('aTA', new THREE.InterleavedBufferAttribute(ib, 4, 4));
  geo.setAttribute('aB', new THREE.InterleavedBufferAttribute(ib, 4, 8));
  geo.setAttribute('aTB', new THREE.InterleavedBufferAttribute(ib, 4, 12));
  geo.instanceCount = Math.max(0, nv - 1);
  segMat = new THREE.ShaderMaterial({
    vertexShader: SEG_VS, fragmentShader: SEG_FS, extensions: {fragDepth: true},
    uniforms: {uMinRank: {value: 0}, uClosed: {value: 1}, uCut: {value: new THREE.Vector4(0, 1, 0, 1e9)}, uPx: {value: 600},
               uProj: {value: new THREE.Matrix4()}, uMode: {value: 0}, uTime: {value: 1},
               uOpenC: {value: new THREE.Vector3(...OPEN_C)}, uClosedC: {value: new THREE.Vector3(...CLOSED_C)},
               uRlo: {value: R_LO}, uRhi: {value: R_HI}}});
  segs = new THREE.Mesh(geo, segMat); segs.frustumCulled = false; scene.add(segs);
  { // colour range of the widths: the middle 90 % of the drawn channels' mean radius
    const r = Array.from(A.crmean, v => v * M.net.radius_unit_um).sort((a, b) => a - b);
    if (r.length) { const lo = Math.max(0.5 * M.net.pos_unit_um, r[Math.floor(0.05 * (r.length - 1))]), hi = Math.max(lo * 3, r[Math.floor(0.98 * (r.length - 1))]);
      R_LO = Math.log(lo); R_HI = Math.log(hi); segMat.uniforms.uRlo.value = R_LO; segMat.uniforms.uRhi.value = R_HI; }
  }
  // closed pockets without a channel: dots at their inscribed size
  const np = M.net.npk, pp = new Float32Array(3 * np), ps = new Float32Array(np), pc = new Float32Array(3 * np);
  for (let i = 0; i < np; i++) { pp.set(world(A.pkpos[3 * i] * pu, A.pkpos[3 * i + 1] * pu, A.pkpos[3 * i + 2] * pu), 3 * i); ps[i] = 2 * A.pkr[i] * ru; pc.set(A.pkopen[i] ? OPEN_C : CLOSED_C, 3 * i); }
  const pg = new THREE.BufferGeometry();
  pg.setAttribute('position', new THREE.BufferAttribute(pp, 3)); pg.setAttribute('aSize', new THREE.BufferAttribute(ps, 1)); pg.setAttribute('aColor', new THREE.BufferAttribute(pc, 3));
  const gl = R.getContext(), maxPt = gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1];
  ptMat = new THREE.ShaderMaterial({
    uniforms: {uScale: {value: 600}, uMax: {value: maxPt}, uDim: {value: 1}},
    vertexShader: `attribute float aSize; attribute vec3 aColor; uniform float uScale; uniform float uMax; varying vec3 vC;
      void main(){ vC = aColor; vec4 mv = modelViewMatrix * vec4(position, 1.0); gl_Position = projectionMatrix * mv;
        gl_PointSize = clamp(aSize * uScale / -mv.z, 1.5, uMax); }`,
    fragmentShader: `varying vec3 vC; uniform float uDim; void main(){ vec2 c = gl_PointCoord * 2.0 - 1.0; float r2 = dot(c, c); if (r2 > 1.0) discard;
        vec3 n = vec3(c.x, -c.y, sqrt(1.0 - r2)); float l = max(dot(n, normalize(vec3(0.35, 0.55, 0.75))), 0.0);
        gl_FragColor = vec4(uDim * (vC * (0.32 + 0.78 * l) + vec3(0.18) * pow(l, 18.0)), 1.0); }`,
});
  pts = new THREE.Points(pg, ptMat); pts.frustumCulled = false; scene.add(pts);
  NET.pk = pp;
  const mp = net.mesh.positions_xyz_um, sp = new Float32Array(mp.length);
  for (let i = 0; i < mp.length; i += 3) sp.set(world(mp[i] / 1000, mp[i + 1] / 1000, mp[i + 2] / 1000), i);
  const sg = new THREE.BufferGeometry(); sg.setAttribute('position', new THREE.BufferAttribute(sp, 3)); sg.setIndex(net.mesh.triangles); sg.computeVertexNormals();
  shellMat = new THREE.MeshPhongMaterial({color: 0xcfe9f2, transparent: true, opacity: 0.1, depthWrite: false, side: THREE.DoubleSide, clippingPlanes: [clipPlane]});
  shell = new THREE.Mesh(sg, shellMat); shell.renderOrder = 2; scene.add(shell);
  size3d(); recolor(); refilter(); setTime(1); detailLabel();
  const N = M.net, fmtn = v => v.toLocaleString('en-US'), fl = N.fluid || {};
  $('d3-note').textContent = 'Shown: the ' + fmtn(N.n_open_shown) + ' open channels that ' + (N.timed ? 'carry the most water' : 'hold the most pore volume') + ', of ' + fmtn(N.n_open_total) +
    ', and the ' + fmtn(N.n_closed_shown) + ' largest closed channels, of ' + fmtn(N.n_closed_total) + ', with the ' + fmtn(N.npk) +
    ' largest pores too small to have a channel (dots), of ' + fmtn(N.n_pockets_all) + '; Detail brings in smaller ones. ' +
    (N.timed ? 'Arrival times are model times from an illustrative capillary model: a liquid with a surface tension of ' + rnd(1000 * fl.surface_tension_n_m, 1) + ' mN/m and a viscosity of ' +
    rnd(1000 * fl.viscosity_pa_s, 3) + ' mPa·s at a contact angle of ' + rnd(fl.contact_angle_deg, 1) + '°, flowing only through the pores the scan resolves, which stay rigid and dry. ' +
    'They are not wetting or disintegration times: see the box above for what the model assumes and leaves out.' : 'The water model was not run for this analysis.');
}
function cutValue(ax) {                       // data-space limit (mm) along the chosen axis
  const ext = [nx, ny, nz][ax] * VOX / 1000;
  return -VOX / 2000 + T.cut * ext;
}
function refilter() {
  if (volMat) { const c = volMat.uniforms.cutHi.value; c.set(NX, NY, NZ); c.setComponent(T.axis, Math.max(1, T.cut * [NX, NY, NZ][T.axis])); }
  if (!NET) { needs = true; return; }
  const lim = cutValue(T.axis);
  const w = T.axis === 0 ? lim - ctr[0] : T.axis === 1 ? lim - ctr[1] : lim - ctr[2];
  // keep world points with n . p <= d (x right, y up = height, z = -data y)
  if (T.axis === 0) { clipPlane.set(new THREE.Vector3(-1, 0, 0), w + 0.003 * EXT); segMat.uniforms.uCut.value.set(1, 0, 0, w); }
  else if (T.axis === 1) { clipPlane.set(new THREE.Vector3(0, 0, 1), w + 0.003 * EXT); segMat.uniforms.uCut.value.set(0, 0, -1, w); }
  else { clipPlane.set(new THREE.Vector3(0, -1, 0), w + 0.003 * EXT); segMat.uniforms.uCut.value.set(0, 1, 0, w); }
  segMat.uniforms.uMinRank.value = 1 - T.detail;
  segMat.uniforms.uClosed.value = T.closed ? 1 : 0;
  // pockets: same cut and the same share by size
  const c = segMat.uniforms.uCut.value, pp = NET.pk, rk = NET.A.pkrank, lim255 = 255 * (1 - T.detail), idx = [];
  for (let i = 0; i < rk.length; i++) if (rk[i] >= lim255 && pp[3 * i] * c.x + pp[3 * i + 1] * c.y + pp[3 * i + 2] * c.z <= c.w) idx.push(i);
  pts.geometry.setIndex(idx);
  pts.visible = T.mode === 'net' && T.closed;
  needs = true;
}
function recolor() {
  if (!segMat) return;
  segMat.uniforms.uMode.value = {open: 0, time: 1, width: 2, supply: 3}[T.color];
  ptMat.uniforms.uDim.value = T.color === 'open' || T.color === 'width' ? 1 : 0.32;
  for (const el of document.querySelectorAll('.time-only')) el.hidden = !(T.mode === 'net' && T.color === 'time');
  if (T.color !== 'time') stopPlay();
  needs = true; legend();
}
function setTime(u, fromPlay) {
  T.time = u;
  if (segMat) segMat.uniforms.uTime.value = u;
  if (!fromPlay) $('t-time').value = Math.round(u * 1000);
  else $('t-time').value = Math.round(u * 1000);
  const ts = M.net.t_ref_s * u * u, up = M.uptake;
  let k = 0; while (k < up.time_s.length - 1 && up.time_s[k + 1] <= ts) k++;
  const frac = ts < up.time_s[0] ? 0 : up.fraction[k];
  $('o-time').textContent = fmtT(ts) + ' of model time, ' + Math.round(100 * frac) + ' % reached';
  needs = true;
}
function stopPlay() { T.play = false; const b = $('t-play'); if (b) { b.textContent = 'Play'; b.setAttribute('aria-pressed', 'false'); } }
function legend() {
  const L = $('legend');
  if (T.mode === 'net') {
    if (T.color === 'open') L.innerHTML = '<div><i class="sw" style="background:#e69f00"></i> open: reaches the surface, water can enter</div><div><i class="sw" style="background:#56b4e9"></i> closed: sealed inside (dots: pockets with no channel)</div>';
    else if (T.color === 'time') L.innerHTML = '<div>Illustrative water model: reached by the model time shown</div><div class="grad" style="background:' + rampCss() + '"></div><div class="ends"><span>first, at the surface</span><span>the front now</span></div>' +
      '<div><i class="sw" style="background:#6b7d85"></i> not reached yet <i class="sw" style="background:#1f3d4b;margin-left:10px"></i> closed, never reached</div>';
    else if (T.color === 'supply') L.innerHTML = '<div>Water carried: pore volume each channel supplies</div><div class="grad" style="background:' + rampCss() + '"></div><div class="ends"><span>1/100,000</span><span>of the most a channel carries</span><span>all</span></div>';
    else L.innerHTML = '<div>Channel width (twice the inscribed radius)</div><div class="grad" style="background:' + rampCss() + '"></div><div class="ends"><span>≤ ' + rnd(2 * Math.exp(R_LO)) + ' µm</span><span>' + rnd(2 * Math.exp((R_LO + R_HI) / 2)) + ' µm</span><span>≥ ' + rnd(2 * Math.exp(R_HI)) + ' µm</span></div>';
  } else if (T.mode === 'vol') L.innerHTML = '<div><i class="sw" style="background:#e69f00"></i> open pores <i class="sw" style="background:#56b4e9;margin-left:10px"></i> closed pores</div><div class="note" style="color:#a6c8d4">faint shell: tablet surface</div>';
  else L.innerHTML = '<div>Tablet material, cut open</div><div><i class="sw" style="background:#e69f00"></i> walls of open pores <i class="sw" style="background:#56b4e9;margin-left:10px"></i> closed</div>';
}
const KIND = ['between two junctions', 'ends at a dead end or the surface', 'a channel on its own', 'a loop'];
function detailLabel() {
  if (!M) return;
  const no = Math.round(T.detail * M.net.n_open_shown), nc = Math.round(T.detail * (M.net.n_closed_shown + M.net.npk));
  $('o-min').textContent = no.toLocaleString('en-US') + ' open, ' + nc.toLocaleString('en-US') + ' closed';
}
function pickChannel(e) {
  if (!NET) return;
  const r = $('gl').getBoundingClientRect(), ndc = new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
  const rc = new THREE.Raycaster(); rc.setFromCamera(ndc, cam);
  const o = rc.ray.origin, d = rc.ray.direction, vb = NET.vb, cut = segMat.uniforms.uCut.value, minRank = 1 - T.detail;
  const pxw = 2 * Math.tan(cam.fov * Math.PI / 360) / r.height;
  let best = -1, bt = Infinity;
  for (let i = 0; i < NET.nv - 1; i++) {
    const k = 8 * i, f = vb[k + 5];
    if (f >= 2 || vb[k + 6] < minRank || (!(f % 2) && !T.closed)) continue;
    const ax = vb[k], ay = vb[k + 1], az = vb[k + 2], bx = vb[k + 8], by = vb[k + 9], bz = vb[k + 10];
    if (ax * cut.x + ay * cut.y + az * cut.z > cut.w && bx * cut.x + by * cut.y + bz * cut.z > cut.w) continue;
    // closest points between the ray and the segment
    const ux = bx - ax, uy = by - ay, uz = bz - az, wx = o.x - ax, wy = o.y - ay, wz = o.z - az;
    const aa = ux * ux + uy * uy + uz * uz, bb = ux * d.x + uy * d.y + uz * d.z, dd = ux * wx + uy * wy + uz * wz, ee = d.x * wx + d.y * wy + d.z * wz;
    const den = aa - bb * bb;
    let sc = den > 1e-12 ? Math.min(1, Math.max(0, (dd - bb * ee) / den)) : 0;
    const px = ax + ux * sc, py = ay + uy * sc, pz = az + uz * sc;
    const tr = (px - o.x) * d.x + (py - o.y) * d.y + (pz - o.z) * d.z;
    if (tr <= 0 || tr >= bt) continue;
    const qx = o.x + d.x * tr - px, qy = o.y + d.y * tr - py, qz = o.z + d.z * tr - pz;
    const rad = Math.max(vb[k + 3], 4 * pxw * tr);
    if (qx * qx + qy * qy + qz * qz <= rad * rad) { bt = tr; best = i; }
  }
  const box = $('pick');
  if (best < 0) { box.hidden = true; return; }
  const c = NET.cid[best], A = NET.A, info = A.cinfo[c], ru = M.net.radius_unit_um;
  let t0 = Infinity, t1 = -Infinity;
  for (let i = A.cstart[c]; i < A.cstart[c + 1]; i++) { const q = A.vt[i]; if (q !== 65535) { const ts = M.net.t_ref_s * (q / 65534) ** 2; t0 = Math.min(t0, ts); t1 = Math.max(t1, ts); } }
  box.hidden = false; box.textContent = '';
  const add = (t, b) => { const dv = document.createElement('div'); if (b) { const s = document.createElement('b'); s.textContent = t; dv.append(s); } else dv.textContent = t; box.append(dv); };
  add((info & 1 ? 'Open' : 'Closed') + ' channel, ' + KIND[(info >> 1) & 3], true);
  add(Math.round(A.clen[c]) + ' µm long' + (isFinite(A.ctort[c]) ? ', tortuosity ' + A.ctort[c].toFixed(2) : ''));
  add(2 * A.crmean[c] * ru + ' µm wide on average, ' + 2 * A.crmin[c] * ru + ' µm at its narrowest');
  if (info & 1) { const f = 10 ** ((A.csup[c] / 255 - 1) * 5) * M.net.max_supply_um3 / M.net.open_volume_um3; add('Supplies ' + (f >= 0.01 ? Math.round(100 * f) + ' %' : f >= 1e-4 ? (100 * f).toFixed(2) + ' %' : 'under 0.01 %') + ' of the open pore volume'); }
  add(info & 1 ? (isFinite(t0) ? 'Water arrives after ' + fmtT(t0) + (t1 > t0 * 1.02 ? ' and fills it by ' + fmtT(t1) : '') + (info & 8 ? '; it opens to the surface' : '') : 'Not reached') : 'Never reached by water');
  const pu = M.net.pos_unit_um, i0 = best;
  const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Show in the slices';
  b.onclick = () => { if (!lab) return; S.x = Math.min(nx - 1, Math.round(A.vpos[3 * i0] * pu / VOX)); S.y = Math.min(ny - 1, Math.round(A.vpos[3 * i0 + 1] * pu / VOX)); S.z = Math.min(nz - 1, Math.round(A.vpos[3 * i0 + 2] * pu / VOX));
    rebuild(['xy', 'xz', 'yz']); $('slices').scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'}); };
  box.append(b);
}
async function buildVolume() {
  if (vol) return;
  if (!R.capabilities.isWebGL2) throw new Error('This browser has no WebGL 2, which the pore-space views need.');
  const data = new Uint8Array(NX * NY * NZ * 4);
  for (let Z = 0; Z < NZ; Z++) {
    for (let Y = 0; Y < NY; Y++) for (let X = 0; X < NX; X++) {
      let o = 0, c = 0, e = 0;
      for (let dz = 0; dz < 2; dz++) for (let dy = 0; dy < 2; dy++) {
        const b = ((2 * Z + dz) * ny + 2 * Y + dy) * nx + 2 * X;
        for (let dx = 0; dx < 2; dx++) { const L = lab[b + dx]; if (L) { e++; if (L === 2) o++; else if (L === 3) c++; } }
      }
      const i = 4 * ((Z * NY + Y) * NX + X);
      data[i] = o * 31.875; data[i + 1] = c * 31.875; data[i + 2] = e * 31.875; data[i + 3] = 255;
    }
    if (Z % 16 === 15) await new Promise(r => setTimeout(r));
  }
  const tex = new THREE.Data3DTexture(data, NX, NY, NZ);
  tex.format = THREE.RGBAFormat; tex.type = THREE.UnsignedByteType;
  tex.minFilter = tex.magFilter = THREE.LinearFilter; tex.unpackAlignment = 1; tex.needsUpdate = true;
  volMat = new THREE.RawShaderMaterial({
    glslVersion: THREE.GLSL3, transparent: true, side: THREE.BackSide, depthWrite: false,
    uniforms: {map: {value: tex}, dims: {value: new THREE.Vector3(NX, NY, NZ)}, cutHi: {value: new THREE.Vector3(NX, NY, NZ)},
      cameraPos: {value: new THREE.Vector3()}, style: {value: 0}, stepSize: {value: 0.5},
      cOpen: {value: new THREE.Color(0xe69f00)}, cClosed: {value: new THREE.Color(0x56b4e9)}, cSolid: {value: new THREE.Color(0xe4dccb)}},
    vertexShader: `in vec3 position; uniform mat4 modelMatrix; uniform mat4 modelViewMatrix; uniform mat4 projectionMatrix; uniform vec3 cameraPos;
      out vec3 vOrigin; out vec3 vDirection;
      void main(){ vOrigin = vec3(inverse(modelMatrix) * vec4(cameraPos, 1.0)); vDirection = position - vOrigin; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `precision highp float; precision highp sampler3D;
      in vec3 vOrigin; in vec3 vDirection; out vec4 color;
      uniform sampler3D map; uniform vec3 dims; uniform vec3 cutHi; uniform int style; uniform float stepSize; uniform vec3 cOpen; uniform vec3 cClosed; uniform vec3 cSolid;
      vec2 hitBox(vec3 o, vec3 d, vec3 lo, vec3 hi){ vec3 inv = 1.0 / d; vec3 t0 = (lo - o) * inv, t1 = (hi - o) * inv; vec3 a = min(t0, t1), b = max(t0, t1);
        return vec2(max(max(a.x, a.y), a.z), min(min(b.x, b.y), b.z)); }
      vec4 S(vec3 p){ return texture(map, p / dims); }
      float phase(vec4 s){ return style == 0 ? s.r + s.g : s.b - s.r - s.g; }
      float F(vec3 p){ return phase(S(p)); }
      void main(){
        vec3 d = normalize(vDirection);
        vec2 b = hitBox(vOrigin, d, vec3(0.0), cutHi);
        if (b.x > b.y) discard;
        float t0 = max(b.x, 0.0), th = t0, glass = 0.0;
        vec3 p = vOrigin + t0 * d, hp = p, n = vec3(0.0, 0.0, 1.0);
        vec4 s = S(p);
        bool hit = false, face = false;
        float prevE = s.b;
        if (phase(s) > 0.5) {
          hit = true; face = true;
          vec3 inv = 1.0 / d, ta = (vec3(0.0) - vOrigin) * inv, tb = (cutHi - vOrigin) * inv, a = min(ta, tb);
          if (a.x >= a.y && a.x >= a.z) n = vec3(-sign(d.x), 0.0, 0.0); else if (a.y >= a.z) n = vec3(0.0, -sign(d.y), 0.0); else n = vec3(0.0, 0.0, -sign(d.z));
        } else {
          float t = t0;
          for (int i = 0; i < 2400; i++) {
            t += stepSize; if (t > b.y) break;
            p = vOrigin + t * d; s = S(p);
            if (style == 0 && prevE < 0.5 && s.b >= 0.5) glass += (1.0 - glass) * 0.12;
            prevE = s.b;
            if (phase(s) > 0.5) {
              float ta = t - stepSize, tb = t;
              for (int k = 0; k < 5; k++) { float tm = 0.5 * (ta + tb); if (F(vOrigin + tm * d) > 0.5) tb = tm; else ta = tm; }
              th = tb; hp = vOrigin + tb * d; hit = true; break;
            }
          }
        }
        if (!hit) { if (glass <= 0.0) discard; color = vec4(0.80, 0.92, 0.97, glass * 0.8); return; }
        if (!face) { float e = 0.8; vec3 g = vec3(F(hp + vec3(e, 0, 0)) - F(hp - vec3(e, 0, 0)), F(hp + vec3(0, e, 0)) - F(hp - vec3(0, e, 0)), F(hp + vec3(0, 0, e)) - F(hp - vec3(0, 0, e)));
          n = -normalize(g + vec3(1e-6)); }
        vec3 base;
        if (style == 0) { vec4 si = S(hp - n * 0.6); base = si.r >= si.g ? cOpen : cClosed; }
        else { base = cSolid; if (!face) { vec4 so = S(hp + n * 1.2); if (so.r > 0.2 && so.r >= so.g) base = mix(cSolid, cOpen, 0.7); else if (so.g > 0.2) base = mix(cSolid, cClosed, 0.7); } }
        vec3 L2 = normalize(vec3(0.35, -0.45, 1.0));
        float dif = max(dot(n, -d), 0.0), key = max(dot(n, L2), 0.0), depth = exp(-(th - t0) / 30.0);
        vec3 c = base * (0.26 + 0.55 * dif + 0.32 * key) * mix(0.5, 1.0, depth) + vec3(0.10) * pow(max(dot(reflect(d, n), -d), 0.0), 24.0);
        color = vec4(mix(c, vec3(0.80, 0.92, 0.97), glass * 0.45), 1.0);
      }`});
  const g = new THREE.BoxGeometry(NX, NY, NZ); g.translate(NX / 2, NY / 2, NZ / 2);
  vol = new THREE.Mesh(g, volMat);
  vol.matrixAutoUpdate = false;
  const s = 2 * VOX / 1000, o = -VOX / 2000;      // 40 µm voxels; voxel-space p -> data mm = s * p + o
  vol.matrix.set(s, 0, 0, o - ctr[0], 0, 0, s, o - ctr[2], 0, -s, 0, -(o - ctr[1]), 0, 0, 0, 1);
  vol.frustumCulled = false; vol.visible = false; scene.add(vol);
  refilter();
}
const DESC = {
  net: 'The pores as channels for water: each tube follows the centre line of a pore at its own width, the diameter of the largest sphere that fits there. Drag to turn, scroll or pinch to zoom, right-drag or drag with two fingers to pan. Click a channel for its numbers.',
  vol: 'The pore space itself, rendered from the segmentation: open pores in orange, closed pores in blue, inside a faint tablet shell. Move the cut to look inside.',
  mat: 'The tablet material, cut open: pores show as cavities, their walls tinted by whether the pore is open or closed. Move the cut to slice through the tablet.'};
async function setMode(m) {
  T.mode = m;
  for (const [id, k] of [['m-net', 'net'], ['m-vol', 'vol'], ['m-mat', 'mat']]) $(id).setAttribute('aria-pressed', String(k === m));
  for (const el of document.querySelectorAll('.net-only')) el.hidden = m !== 'net';
  for (const el of document.querySelectorAll('.time-only')) el.hidden = !(m === 'net' && T.color === 'time');
  $('pick').hidden = true;
  $('d3-desc').textContent = DESC[m];
  if (m !== 'net') stopPlay();
  if (m !== 'net' && !vol) {
    const st = $('st-3d'); st.hidden = false;
    if (!lab) { st.textContent = 'The pore-space views need the slices, which are still loading.'; await LAB_READY; }
    st.textContent = 'Building the 3D pore volume…';
    try { await buildVolume(); } catch (err) { st.textContent = err.message; return; }
    st.hidden = true;
  }
  if (segs) { segs.visible = m === 'net'; pts.visible = m === 'net' && T.closed; shell.visible = m === 'net' && T.shell; }
  if (vol) { vol.visible = m !== 'net'; volMat.uniforms.style.value = m === 'vol' ? 0 : 1; }
  legend(); quality(); needs = true;
}

// ---------------------------------------------------------------- page text from the results
let LAB_OK, RUN = null;
const LAB_READY = new Promise(r => { LAB_OK = r; });
const nf = (v, d = 0) => v == null || !isFinite(v) ? '–' : (+v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
const pc = (v, d = 1) => v == null || !isFinite(v) ? '–' : (+v).toFixed(d) + ' %';
function fmtBytes(b) { const u = ['bytes', 'kB', 'MB', 'GB', 'TB']; let i = 0; while (b >= 1000 && i < u.length - 1) { b /= 1000; i++; } return (i ? b.toFixed(b < 10 ? 1 : 0) : b) + ' ' + u[i]; }
function el(tag, attrs = {}, ...kids) { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) { if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v; else if (v != null) e.setAttribute(k, v); } for (const c of kids) if (c != null) e.append(c); return e; }
const lenTxt = mmv => mmv >= 1000 ? nf(mmv / 1000, mmv >= 10000 ? 1 : 2) + ' m' : nf(mmv, mmv >= 10 ? 0 : 1) + ' mm';

function header() {
  const s = M.summary, P = s.porosity, Tb = s.tablet || {}, cfg = s.config || {}, net = M.net && M.net.stats;
  const roi = cfg.envelope_mode === 'full', what = roi ? 'this part of the tablet' : 'this tablet';
  const of = P.open_fraction_of_pores != null ? P.open_fraction_of_pores : P.open_percent / Math.max(P.total_percent, 1e-9);
  $('h1').textContent = pc(P.total_percent) + ' of ' + what + ' is pore space, and ' +
    (of >= 0.5 ? Math.round(100 * of) + ' % of that opens to the surface' : Math.round(100 * (1 - of)) + ' % of that is sealed inside');
  const inp = s.input || {}, date = s.created_utc ? new Date(s.created_utc).toLocaleDateString(undefined, {dateStyle: 'medium'}) : '';
  const low = s.memory && String(s.memory.mode || '').startsWith('low');
  $('lede').textContent = M.sample + ': micro-CT with ' + rnd(M.voxel_size_um) + ' µm voxels' + (inp.bin_factor > 1 ? ' (' + inp.bin_factor + ' × ' + inp.bin_factor + ' × ' + inp.bin_factor + ' averaged)' : '') +
    ', analysed by tabpore ' + s.tabpore_version + (date ? ' on ' + date : '') + (low ? ' in low-memory mode' : '') + '.' +
    (M.net && M.net.nv ? ' In 3D, the pores are drawn as channels, along which a simple model illustrates how water could travel in from the surface.' : '') +
    (M.voxel_size_known ? '' : ' The voxel size was unknown, so 1 voxel is shown as 1 µm.');
  const figs = [
    ['Total porosity', pc(P.total_percent), '', roi ? 'of the analysed region' : 'core ' + pc(P.core_percent) + ', deeper than ' + rnd(P.shell_excluded_um) + ' µm'],
    ['Open, reaches the surface', pc(P.open_percent), 'o', Math.round(100 * of) + ' % of the pore volume'],
    ['Closed, sealed inside', pc(P.closed_percent), 'c', P.n_closed_pores != null ? nf(P.n_closed_pores) + ' separate pores' : ''],
    ['Tablet volume', nf(Tb.envelope_volume_mm3, Tb.envelope_volume_mm3 >= 100 ? 1 : 2) + ' mm³', '', roi || Tb.diameter_mm == null ? '' : nf(Tb.diameter_mm, 2) + ' mm across, ' + nf(Tb.thickness_mm, 2) + ' mm thick'],
  ];
  if (net && net.total_length_mm != null) {
    const t50 = net.ingress && net.ingress.t50_s;
    figs.push(['Water channels', lenTxt(net.total_length_mm), '', 'of pore centre line, ' + Math.round(net.open_length_percent || 0) + ' % of it open' +
      (t50 ? '; an illustrative water model runs on the open channels' : '')]);
  }
  const psd = s.pore_size_local_thickness;
  if (psd && psd.d50_um != null) figs.push(['Median pore thickness', nf(psd.d50_um, 0) + ' µm', '', 'half the pore volume is in thinner pores; 90 % in pores under ' + nf(psd.d90_um, 0) + ' µm']);
  const dp = s.density_porosity;
  if (dp && dp.total_porosity_percent != null) figs.push(['Porosity from density', pc(dp.total_porosity_percent), '', 'from the tablet mass and true density']);
  $('figs').replaceChildren(...figs.map(([t, v, c, sub]) => el('div', {}, el('dt', {text: t}), el('dd', {class: c + (v.length > 7 ? ' long' : ''), text: v}), sub ? el('small', {text: sub}) : null)));
  const w = s.warnings || [];
  if (w.length) { $('warns').hidden = false; $('warns').replaceChildren(el('b', {text: 'Warnings'}), el('ul', {style: 'margin:6px 0 0;padding-left:1.2em'}, ...w.map(x => el('li', {text: x})))); }
  $('sl-desc').textContent = 'Drag a slider, or click or tap a view to move the other two planes to that point. ' +
    (M.display_factor > 1 ? 'Pores are drawn at every ' + (M.display_factor === 2 ? 'second' : M.display_factor === 3 ? 'third' : M.display_factor + 'th') + ' voxel (' + rnd(VOX) + ' µm apart) of the ' + rnd(M.voxel_size_um) + ' µm segmentation' : 'Pores are drawn at every voxel of the segmentation') +
    (M.grey_atlas ? ', over the CT averaged to ' + rnd(2 * VOX) + ' µm' : '') + '. Use the buttons, or Ctrl and the scroll wheel, to zoom; drag to pan once zoomed.';
}

function filterTxt(pp) {
  if (!pp || !pp.filter) return 'none';
  const f = pp.filter === 'gaussian' ? 'Gaussian' + (pp.sigma != null ? ', σ ' + pp.sigma + ' voxel' : '') : pp.filter === 'median' ? 'median' + (pp.size != null ? ', ' + pp.size + ' voxels wide' : '') : pp.filter;
  return f + (pp.selected && String(pp.selected).startsWith('auto') ? ' (chosen from the measured contrast-to-noise ratio of ' + nf(pp.raw_contrast_to_noise, 1) + ')' : '');
}
function check() {
  const th = M.summary.threshold || {}, pp = M.summary.preprocessing || {}, cfg = M.summary.config || {};
  const meth = {otsu: 'Otsu', multiotsu: 'multi-Otsu', iso50: 'halfway between the peaks', manual: 'given by hand'}[th.method] || th.method;
  let t = 'Noise filter: ' + filterTxt(pp) + '. Threshold: ' + meth + ', grey value ' + nf(th.value, 1);
  if (th.air_peak != null && th.solid_peak != null) t += ', between the air peak at ' + nf(th.air_peak, 0) + ' and the solid peak at ' + nf(th.solid_peak, 0);
  t += '.';
  if (th.contrast_to_noise != null) t += ' Contrast-to-noise ratio after filtering: ' + nf(th.contrast_to_noise, 1) + '.';
  if (cfg.pores_are_bright) t += ' Pores were taken as the brighter phase.';
  for (const n of th.notes || []) t += ' ' + n;
  $('thr-text').textContent = t;
  const se = M.sensitivity || [];
  if (se.length) {
    $('sens').replaceChildren(el('tr', {}, el('th', {text: 'Threshold shift'}), el('th', {text: 'Grey value'}), el('th', {text: 'Porosity'})),
      ...se.map(r => el('tr', {class: r.step === 0 ? 'ref' : ''}, el('td', {text: (r.step > 0 ? '+' : r.step < 0 ? '−' : '±') + nf(Math.abs(100 * r.step), 0) + ' %'}),
        el('td', {text: nf(r.threshold, 1)}), el('td', {text: pc(r.porosity_pct, 2)}))));
  } else $('sens').replaceWith(el('p', {class: 'note', text: 'No histogram peaks to shift the threshold between.'}));
  const have = new Set((RUN.files || []).map(f => f.path)), base = '/runs/' + encodeURIComponent(RID) + '/';
  for (const [id, f] of [['qc-hist', 'figures/qc_histogram.png'], ['qc-slices', 'figures/qc_slices.png']])
    if (have.has(f)) { $(id).hidden = false; $(id).querySelector('img').src = base + f; }
}

const FDESC = {'summary.json': 'every number of the analysis', 'report.md': 'short report with the figures', 'profiles.csv': 'porosity with height, radius and depth',
  'pore_size_distribution.csv': 'pore thickness distribution', 'threshold_sensitivity.csv': 'porosity at shifted thresholds', 'log.txt': 'what the analysis did',
  'job.json': 'the scan and settings used', 'network/channels.csv': 'one row per channel', 'network/nodes.csv': 'junctions, dead ends and pockets',
  'network/channels.vtk': 'centre lines with widths, for ParaView', 'network/channel_paths.npz': 'centre-line voxels (NumPy)', 'network/network_openpnm.npz': 'for OpenPNM',
  'network/ingress_uptake.csv': 'uptake curve of the capillary model', 'network/network_summary.json': 'network statistics', 'network/network_3d.html': 'stand-alone 3D view',
  'masks/envelope.tif': 'tablet mask (TIFF stack)', 'masks/pores.tif': 'pore mask (TIFF stack)', 'masks/open_pores.tif': 'open-pore mask (TIFF stack)'};
function files(list) {
  const groups = [['Summary and report', p => /^(summary\.json|report\.md|log\.txt|job\.json)$/.test(p)], ['Tables', p => /\.csv$/.test(p) && !p.includes('/')],
    ['Figures', p => p.startsWith('figures/')], ['Channel network', p => p.startsWith('network/')], ['Masks', p => p.startsWith('masks/')], ['Other', () => true]];
  const used = new Set(), box = $('file-groups'), base = '/runs/' + encodeURIComponent(RID) + '/';
  box.replaceChildren();
  for (const [title, test] of groups) {
    const fs = list.filter(f => !used.has(f.path) && test(f.path));
    if (!fs.length) continue;
    fs.forEach(f => used.add(f.path));
    box.append(el('div', {}, el('h3', {text: title}), el('ul', {}, ...fs.map(f => el('li', {},
      el('a', {href: base + f.path.split('/').map(encodeURIComponent).join('/') + '?download', title: f.path, text: f.path.split('/').pop()}),
      el('span', {text: fmtBytes(f.bytes)}), FDESC[f.path] ? el('small', {text: FDESC[f.path]}) : null)))));
  }
  if (!list.length) box.append(el('p', {class: 'note', text: 'No files.'}));
}

function inertialTime() {                    // rho r^2 / (8 mu) for the median open channel: before it, inertia limits flow
  const st = (M.net && M.net.stats) || {}, ing = st.ingress || {};
  if (ing.inertial_time_s_median_open_channel) return ing.inertial_time_s_median_open_channel;
  const r = (st.channel_radius_um_open_length_weighted || {}).median, mu = ((M.net && M.net.fluid) || {}).viscosity_pa_s;
  return r && mu ? 993.3 * (r * 1e-6) ** 2 / (8 * mu) : null;
}
function citeNodes(text, refs) {               // text with {cite:a,b} -> text and links to the papers
  const out = [], re = /\{cite:([a-z0-9_,]+)\}/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    out.push(text.slice(last, m.index), '(');
    m[1].split(',').forEach((k, i) => { if (i) out.push('; '); const r = refs[k]; out.push(r ? el('a', {href: r.url, target: '_blank', rel: 'noopener', text: r.label}) : k); });
    out.push(')'); last = re.lastIndex;
  }
  out.push(text.slice(last));
  return out;
}
async function ingressNotes() {
  const box = $('ingress-notes');
  if (!(M.net && M.net.timed)) { box.hidden = true; return; }
  let N = null;
  try { const r = await fetch('/api/ingress-notes', {credentials: 'same-origin'}); if (r.ok) N = await r.json(); } catch (err) { N = null; }
  box.hidden = false;
  const st = M.net.stats || {}, ing = st.ingress || {}, ti = inertialTime(), r = (st.channel_radius_um_open_length_weighted || {}).median, up = M.uptake;
  if (ing.t50_s) {
    let fr = null;
    if (ti && up && up.time_s.length) { let k = 0; while (k < up.time_s.length - 1 && up.time_s[k + 1] <= ti) k++; fr = ti < up.time_s[0] ? 0 : up.fraction[k]; }
    $('in-run').textContent = 'In this analysis the model reaches half of the resolved open pore volume after ' + fmtT(ing.t50_s) + ' of model time.' +
      (ti && r ? ' In the median open channel (radius ' + rnd(r) + ' µm), the liquid’s inertia, which the model leaves out, dominates the first ' + fmtT(ti) +
        (fr != null ? ', within which the model already reaches ' + Math.round(100 * fr) + ' %.' : '.') : '');
    $('in-run').hidden = false;
  }
  if (!N) {
    $('in-summary').textContent = 'It shows how water would travel through the pores the scan resolves, assuming they stay rigid and dry and the liquid keeps its properties. Real tablets also take up water through pores far smaller than micro-CT can see, and swell, dissolve, gel or crack in ways that depend on their materials. Do not read its times as wetting or disintegration times.';
    $('in-more').hidden = true; return;
  }
  const refs = Object.fromEntries(N.references.map(x => [x.key, x]));
  $('in-title').textContent = N.title;
  $('in-summary').replaceChildren(...citeNodes(N.summary, refs));
  $('in-not').textContent = 'Not modelled: ' + N.not_modelled.join(' · ') + '.';
  $('in-assume').replaceChildren(...N.assumptions.map(a => el('li', {}, ...citeNodes(a, refs))));
  $('in-sections').replaceChildren(...N.sections.flatMap(sec => [el('h4', {text: sec.title}), ...sec.blocks.map(b => b.p ? el('p', {}, ...citeNodes(b.p, refs)) :
    el('ul', {}, ...b.ul.map(item => { const k = item.indexOf('. '); return el('li', {}, el('b', {text: item.slice(0, k + 1)}), ' ', ...citeNodes(item.slice(k + 2), refs)); })))]));
  $('in-refs').replaceChildren(...N.references.map(x => el('li', {}, x.text + ' ', el('a', {href: x.url, target: '_blank', rel: 'noopener', text: 'doi:' + x.doi}))));
}

function methods() {
  const s = M.summary, inp = s.input || {}, cfg = s.config || {}, P = s.porosity, tb = s.tablet || {}, net = M.net;
  const rows = [];
  const shp = inp.source_shape ? inp.source_shape.slice().reverse().join(' × ') : '';
  rows.push(['Scan', (inp.source || '') + (shp ? ' · ' + shp + ' voxels (x × y × z)' : '') + (inp.dtype ? ', ' + inp.dtype : '') + '. Voxel size ' + rnd(M.voxel_size_um) + ' µm (' + (!inp.voxel_size_source || inp.voxel_size_source === 'user' ? 'as given' : inp.voxel_size_source) + ').' +
    (inp.crop ? ' Analysed slices ' + inp.crop[0] + '–' + (inp.crop[1] - 1) + (inp.crop[2] || inp.crop[4] || inp.crop[3] != (inp.source_shape || [])[1] ? ' (cropped)' : '') + '.' : '') +
    (inp.bin_factor > 1 ? ' Averaged ' + inp.bin_factor + ' × ' + inp.bin_factor + ' × ' + inp.bin_factor + ' while loading.' : '')]);
  const th = s.threshold || {};
  const roi = cfg.envelope_mode === 'full';
  rows.push(['Segmentation', 'Noise filter: ' + filterTxt(s.preprocessing) + '. Threshold ' + nf(th.value, 1) + ' (' + th.method + '). ' +
    (roi ? 'The whole volume is the sample (a region inside a tablet). ' : 'Tablet outline: the largest solid part, closed with a ' + rnd(tb.envelope_closing_radius_um ?? cfg.closing_radius_um) + ' µm ball and hole-filled. ') +
    'Pores: inside the outline and below the threshold, dropping clusters under ' + cfg.min_pore_voxels + ' voxels.']);
  rows.push(['Open and closed', 'Open pores connect to the air outside the tablet through pore voxels that share a ' + (P.connectivity === 26 ? 'face, edge or corner' : P.connectivity === 18 ? 'face or edge' : 'face') +
    '; the rest are closed. Core porosity leaves out the outer ' + rnd(P.shell_excluded_um) + ' µm.']);
  if (net) {
    rows.push(['Water channels', 'Open and closed pores thinned separately to their centre lines (Lee et al. 1994, doi:10.1006/cgip.1994.1042) and split into channels at junctions and dead ends, as in medial-axis pore networks (Lindquist et al. 1996, doi:10.1029/95JB03039). Width is twice the distance from the centre line to the nearest solid voxel. Spurs no longer than ' +
      rnd(cfg.stream_prune) + ' × the radius of their junction are bumps of the pore wall and are removed, unless they reach the surface. The 3D view shows the channels that carry the most water and the largest closed ones; the full network is in the files.']);
    if (net.timed) {
      const fl = net.fluid || {};
      rows.push(['Water arrival (illustration)', 'An illustrative capillary model, not a prediction: liquid enters wherever an open channel meets the tablet surface; each step along a centre line is a tube of the local width, and the front advances by Lucas–Washburn flow (Washburn 1921, doi:10.1103/PhysRev.17.273) through the tubes behind it, taking the fastest path and ignoring how flow divides between branches. Surface tension ' +
        rnd(1000 * fl.surface_tension_n_m, 1) + ' mN/m, viscosity ' + rnd(1000 * fl.viscosity_pa_s, 3) + ' mPa·s, contact angle ' + rnd(fl.contact_angle_deg, 1) + '°; times scale with viscosity over surface tension × cos(contact angle). ' +
        'It leaves out pores below the scan resolution, through which much of a tablet’s water can travel, and swelling, dissolution, gelling, cracking, air and inertia, which depend on the materials: see “What the model assumes, and what the literature says it leaves out” in the Water channels section. “Water carried” is the pore volume each channel supplies along the model’s flow paths.']);
    }
  }
  const mem = s.memory || {};
  rows.push(['Run', 'Finished ' + (s.created_utc ? new Date(s.created_utc).toLocaleString() : '') + ' after ' + nf(s.runtime_s, 0) + ' s of analysis, ' + (mem.mode || '') +
    (mem.peak_gb != null ? ', peak memory ' + nf(mem.peak_gb, 1) + ' GB' : '') + '. The 3D views are drawn with three.js.']);
  rows.push(['Software', 'tabpore ' + s.tabpore_version + ', with NumPy, SciPy, scikit-image, PoreSpy, numba and edt. Every setting is in summary.json and job.json.']);
  $('methods').replaceChildren(...rows.flatMap(([k, v]) => [el('dt', {text: k}), el('dd', {text: v})]));
}

const PRO = {axial: ['With height', n => n + ' slabs along the tablet axis', 'height, mm', 'height'], radial: ['From the axis outwards', n => n + ' rings around the axis', 'distance from the axis, mm', 'distance'],
  depth: ['With depth below the surface', n => n + ' layers by distance to the nearest outer surface', 'depth below the surface, mm', 'depth']};
const svgEl = (attrs) => { const e = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
function charts() {
  const pr = M.profiles || {}, keys = ['axial', 'radial', 'depth'].filter(k => pr[k] && pr[k].pos_um.length), box = $('profiles');
  const sx = k => pr[k].pos_um.map(v => v / 1000);
  const ymax = Math.max(10, Math.ceil(Math.max(...keys.flatMap(k => pr[k].porosity_pct.filter(v => v != null))) / 10) * 10);
  box.replaceChildren();
  for (const k of keys) {
    const [t, sub, xl, lbl] = PRO[k], id = 'c-' + k;
    box.append(el('figure', {class: 'chart'}, el('figcaption', {}, el('b', {text: t}), el('small', {text: sub(pr[k].pos_um.length)})), svgEl({id, role: 'img', 'aria-label': 'Porosity, ' + t.toLowerCase()}), el('div', {class: 'tip'})));
    lineChart(id, sx(k), pr[k].porosity_pct, {x0: 0, x1: Math.max(...sx(k)) * 1.02, y0: 0, y1: ymax, xl, yl: 'porosity, %', tip: i => lbl + ' ' + sx(k)[i].toFixed(2) + ' mm: ' + pc(pr[k].porosity_pct[i])});
  }
  if (M.psd && M.psd.diameter_um.length) hbars('c-psd', M.psd.diameter_um.map((d, i) => [Math.round(d) + ' µm', M.psd.volume_fraction[i]]).filter(r => r[1] > 0.0005), v => (100 * v).toFixed(1) + ' %');
  else $('f-psd').hidden = true;
  if (M.uptake && M.uptake.time_s.length > 1) {
    const up = M.uptake, ux = up.time_s.map(t => Math.log10(Math.max(t, 1e-12))), uy = up.fraction.map(f => 100 * f);
    const x0 = Math.floor(ux[0]), x1 = Math.ceil(ux[ux.length - 1]), ti = inertialTime();
    const band = ti && Math.log10(ti) > x0 ? Math.min(Math.log10(ti), x1) : null;
    $('up-band').hidden = band == null;
    lineChart('c-uptake', ux, uy, {x0, x1, y0: 0, y1: 100, yn: 4, r: 30,
      xl: 'model time after first contact (log scale)', yl: 'reached, %', xt: t => fmtT(10 ** t), tip: i => fmtT(up.time_s[i]) + ' of model time: ' + pc(uy[i]) + ' of the resolved open pore volume',
      under: band == null ? null : fr => `<rect x="${fr.X(x0)}" y="${fr.m.t}" width="${Math.max(0, fr.X(band) - fr.X(x0))}" height="${fr.H - fr.m.t - fr.m.b}" style="fill:var(--mute);fill-opacity:.16"/>` +
        `<text x="${fr.X(x0) + 6}" y="${fr.m.t + 14}" style="fill:var(--mute);font-size:12px">inertia left out</text>`});
  } else $('f-uptake').hidden = true;
  if (M.net && M.net.open_length_by_radius_um) {
    const wl = M.net.open_length_by_radius_um, wsum = wl.length_um.reduce((a, b) => a + b, 0), we = wl.edges_um.map(r => 2 * r);
    if (wsum > 0) hbars('c-width', wl.length_um.map((L, i) => [i === 0 ? '< ' + rnd(we[1]) + ' µm' : i === we.length - 1 ? '≥ ' + rnd(we[i]) + ' µm' : rnd(we[i]) + '–' + rnd(we[i + 1]), L / wsum]), v => (100 * v).toFixed(1) + ' %');
    else $('f-width').hidden = true;
  } else $('f-width').hidden = true;
  const psd = M.summary.pore_size_local_thickness;
  $('h-charts').textContent = psd && psd.d50_um != null ? 'Where the pores are, and how thick: half the pore volume is in pores under ' + nf(psd.d50_um, 0) + ' µm' : 'Where the pores are';
}

function noViewer(info) {
  $('h1').textContent = info.sample;
  $('lede').textContent = info.state === 'done' ? 'This analysis has no data for the viewer (it was made without --viewer-data). Its files are below.' : 'This analysis has not finished.';
  for (const id of ['slices', 'view-3d', 'charts', 'check', 'data']) $(id).hidden = true;
  for (const a of document.querySelectorAll('.links a')) if (a.getAttribute('href') !== '#files') a.hidden = true;
}

// ---------------------------------------------------------------- boot
async function boot() {
  if (!RID) throw new Error('No analysis was chosen. Go back to the list of analyses.');
  const ri = await fetch('/api/runs/' + encodeURIComponent(RID), {credentials: 'same-origin'});
  const info = await ri.json();
  if (!ri.ok) throw new Error(info.error || 'HTTP ' + ri.status);
  RUN = info;
  $('tb-name').textContent = info.sample; document.title = info.sample + ' · tabpore';
  $('tb-zip').href = $('zip2').href = '/api/runs/' + encodeURIComponent(RID) + '/zip';
  if (info.external) $('tb-again').hidden = true; else $('tb-again').href = '/#new?from=' + encodeURIComponent(RID);
  files(info.files || []);
  const r = await fetch(D + 'meta.json', {credentials: 'same-origin'});
  if (!r.ok) { noViewer(info); return; }
  M = await r.json();
  VOX = M.display_voxel_um;
  [nz, ny, nx] = M.labels_atlas.shape_zyx;
  const G = M.grey_atlas;
  [NZ, NY, NX] = G ? G.shape_zyx : [Math.max(1, nz >> 1), Math.max(1, ny >> 1), Math.max(1, nx >> 1)];
  EXT = Math.max(nx, ny, nz) * VOX / 1000;
  header(); check(); methods(); ingressNotes();
  ctr = [(nx * VOX / 2 - VOX / 2) / 1000, (ny * VOX / 2 - VOX / 2) / 1000, (nz * VOX / 2 - VOX / 2) / 1000];
  S.z = nz >> 1; S.y = ny >> 1; S.x = nx >> 1;
  $('r-z').max = nz - 1; $('r-y').max = ny - 1; $('r-x').max = nx - 1;
  VIEWS.xy = makeView('xy', nx, ny); VIEWS.xz = makeView('xz', nx, nz); VIEWS.yz = makeView('yz', ny, nz);
  const roz = new ResizeObserver(drawZprof); roz.observe($('zprof')); OBS.push(roz);
  charts();

  // 2D data
  const files2d = [...M.labels_atlas.files, ...(G ? G.files : [])], tot2d = files2d.reduce((a, f) => a + (M.file_bytes[f] || 0), 0);
  let got2d = 0;
  const tick2d = n => { got2d += n; $('st-2d').textContent = 'Loading slices: ' + (got2d / 1e6).toFixed(1) + ' of ' + (tot2d / 1e6).toFixed(1) + ' MB'; };
  const lut = new Uint8Array(256).map((_, v) => Math.min(3, Math.round(v / 85)));
  const L = new Uint8Array(nz * ny * nx), Gv = new Uint8Array(NZ * NY * NX);
  const twoD = (async () => {
    await Promise.all([
      ...M.labels_atlas.files.map(async (f, a) => placeAtlas(await decodePNG(await getBytes(D + f, tick2d)), L, a, M.labels_atlas, lut)),
      ...(G ? G.files.map(async (f, a) => placeAtlas(await decodeViaCanvas(await getBytes(D + f, tick2d), 'image/jpeg'), Gv, a, G, null)) : []),
    ]);
    lab = L; g40 = Gv; LAB_OK();
    rebuild(['xy', 'xz', 'yz']);
    $('st-2d').hidden = true;
  })().catch(err => { $('st-2d').textContent = 'The slices could not be loaded: ' + err.message; });

  // 3D
  if (!self.THREE || !THREE.OrbitControls) { $('st-3d').textContent = 'The 3D library could not be loaded.'; }
  else {
    try { init3d(); } catch (err) { $('st-3d').textContent = 'This browser cannot draw WebGL: ' + err.message; await twoD; return; }
    if (M.net && M.net.nv > 0) {
      if (M.net.nc + M.net.npk <= 4000) { T.detail = 1; $('t-min').value = 100; }
      if (!M.net.timed) for (const v of ['time', 'supply']) { const o = $('t-color').querySelector('option[value=' + v + ']'); if (o) o.remove(); }
      const files3d = ['channels.b64.txt', 'envelope_mesh.json'], tot3d = files3d.reduce((a, f) => a + (M.file_bytes[f] || 0), 0);
      let got3d = 0;
      const tick3d = n => { got3d += n; $('st-3d').textContent = 'Loading the water channels: ' + (got3d / 1e6).toFixed(1) + ' of ' + (tot3d / 1e6).toFixed(1) + ' MB'; };
      try { buildNetwork(await loadNetwork(tick3d)); $('st-3d').hidden = true; setMode(T.mode); }
      catch (err) { $('st-3d').textContent = 'The water channels could not be loaded: ' + err.message; }
    } else {
      $('m-net').hidden = true; $('h-3d').textContent = 'The pore space in 3D'; $('nav-3d').textContent = '3D';
      $('d3-note').textContent = M.net ? 'No channels were found in the pores.' : 'The channel network was not traced for this analysis.';
      T.mode = 'vol'; setMode('vol');
    }
  }
  await twoD;
}
boot().catch(err => { $('h1').textContent = 'The results could not be shown'; $('lede').textContent = err.message; $('st-2d').textContent = ''; });

// ---------------------------------------------------------------- controls
const on = (id, ev, f) => $(id).addEventListener(ev, f);
on('r-z', 'input', e => { S.z = +e.target.value; if (lab) rebuild(['xy']); });
on('r-y', 'input', e => { S.y = +e.target.value; if (lab) rebuild(['xz']); });
on('r-x', 'input', e => { S.x = +e.target.value; if (lab) rebuild(['yz']); });
const ovl = () => { S.open = $('s-open').checked; S.closed = $('s-closed').checked; S.env = $('s-env').checked; S.alpha = $('s-alpha').value / 100;
  if (lab) { for (const V of Object.values(VIEWS)) { fillOverlay(V); draw(V); } } };
for (const id of ['s-open', 's-closed', 's-env']) on(id, 'change', ovl);
on('s-alpha', 'input', ovl);
on('m-net', 'click', () => setMode('net'));
on('m-vol', 'click', () => setMode('vol'));
on('m-mat', 'click', () => setMode('mat'));
on('t-color', 'change', e => { T.color = e.target.value; recolor(); });
on('t-min', 'input', e => { T.detail = e.target.value / 100; detailLabel(); refilter(); });
on('t-time', 'input', e => { stopPlay(); setTime(e.target.value / 1000); });
on('t-play', 'click', () => { if (T.play) { stopPlay(); return; } if (T.time >= 0.999) T.time = 0; T.play = true; lastT = 0;
  $('t-play').textContent = 'Pause'; $('t-play').setAttribute('aria-pressed', 'true'); needs = true; });
on('t-axis', 'change', e => { T.axis = +e.target.value; refilter(); });
on('t-cut', 'input', e => { T.cut = e.target.value / 100; $('o-cut').textContent = e.target.value + ' %'; refilter(); });
on('t-closed', 'change', e => { T.closed = e.target.checked; refilter(); });
on('t-shell', 'change', e => { T.shell = e.target.checked; if (shell) shell.visible = T.mode === 'net' && T.shell; needs = true; });
on('t-reset', 'click', () => { if (cam) resetView(); });
}

/* CEEzeMacro Data: shared chart engine for every country page.

   A country page provides window.PAGE = {
     data:   'data_xx.json',                  // the file its pipeline writes
     charts: { key: cfg, ... },               // one entry per <article class="card" data-c="key">
     setup:  (D, H) => { ... }                // fills the key-figure tiles and the data-driven headlines
   }
   and loads this file. Each chart cfg:
     src      which dataset in the JSON ('ca', 'res', ...)
     type     'bars' (stacked, can be one series), 'area' (stacked) or 'line'
     series   [[key, label, colour], ...], or (mode) => [...] for cards with mode buttons (data-m)
     overlay  [key, label]: a line drawn over bars (e.g. a total)
     dp       decimals shown; unit: '%' adds a % sign; q: quarterly dates; zero: line axis includes 0
     bands    [[from, to, label]]: shaded periods
*/
(async () => {
const PAGE = window.PAGE;
let D;
try {
  const r = await fetch(PAGE.data, {cache: 'no-store'});
  if (!r.ok) throw new Error(r.status);
  D = await r.json();
} catch (err) {
  document.getElementById('tiles').outerHTML = '<p class="err">The data could not be loaded right now. Please try again later.</p>';
  return;
}

const MON = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmtDate = (d, q) => { const y = +d.slice(0,4), m = +d.slice(5,7); return q ? `${Math.ceil(m/3)}Q${String(y).slice(2)}` : `${MON[m-1]} ${y}`; };
const num = (v, dp) => v == null ? '–' : (v < 0 ? '−' : '') + Math.abs(v).toLocaleString('en-US', {minimumFractionDigits: dp, maximumFractionDigits: dp});
const signed = (v, dp) => (v > 0 ? '+' : '') + num(v, dp);
const last = (a, back = 0) => a[a.length - 1 - back];
const setText = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };
const tilesHTML = tiles => { document.getElementById('tiles').innerHTML = tiles.map(([l,v,u,d]) => `<div class="tile"><div class="l">${l}</div><div class="v">${v}<small>${u}</small></div><div class="d">${d}</div></div>`).join(''); };
const H = {num, signed, last, fmtDate, setText, tilesHTML};

PAGE.setup(D, H);
if (D.updated) {
  const up = new Date(D.updated + 'T12:00:00Z').toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric'});
  const el = document.getElementById('upd');
  if (el && el.dataset.auto !== 'off') el.textContent = (el.dataset.prefix || 'Data last checked') + ` ${up}.`;
}

let range = 10;
const CFG = PAGE.charts;

function nice(lo, hi, n) {
  if (lo === hi) hi = lo + 1;
  const raw = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(raw)), e = raw / mag;
  const step = (e >= 7.5 ? 10 : e >= 3.5 ? 5 : e >= 1.5 ? 2 : 1) * mag;
  const t = [];
  for (let v = Math.floor(lo / step) * step; v <= Math.ceil(hi / step) * step + step / 2; v += step) t.push(+v.toFixed(10));
  return {t, step};
}

const cards = [...document.querySelectorAll('.card')].map(el => {
  const pressed = el.querySelector('[data-m][aria-pressed=true]');
  return {el, cfg: CFG[el.dataset.c], svg: el.querySelector('svg'), tt: el.querySelector('.tt'), hi: null, mode: pressed ? pressed.dataset.m : null};
});
const seriesOf = cd => typeof cd.cfg.series === 'function' ? cd.cfg.series(cd.mode) : cd.cfg.series;

function slice(c) {
  const src = D[c.src], all = src.dates;
  let i0 = 0;
  if (range) { const l = last(all), cut = (+l.slice(0,4) - range) + l.slice(4); const j = all.findIndex(d => d > cut); i0 = j < 0 ? 0 : j; }
  return {src, i0, dates: all.slice(i0)};
}

function legend(cd) {
  const c = cd.cfg, ser = seriesOf(cd), lg = cd.el.querySelector('.lg');
  if (c.type === 'line' && ser.length === 1 && !c.overlay) { lg.innerHTML = ''; return; }
  const key = c.type === 'line' ? 'ln' : '';
  lg.innerHTML = (c.overlay ? `<span><i class="ln" style="background:var(--ink)"></i>${c.overlay[1]}</span>` : '') +
    ser.map(([, l, col]) => `<span><i class="${key}" style="background:var(--${col})"></i>${l}</span>`).join('');
}

// path through the points, with a gap wherever a value is missing
function path(n, X, Y, val) {
  let d = '', pen = false;
  for (let i = 0; i < n; i++) {
    const v = val(i);
    if (v == null || Number.isNaN(v)) { pen = false; continue; }
    d += (pen ? 'L' : 'M') + X(i).toFixed(1) + ',' + Y(v).toFixed(1);
    pen = true;
  }
  return d;
}

function draw(cd) {
  const c = cd.cfg, s = cd.svg, W = s.clientWidth, H = s.clientHeight;
  if (!W || !H) return;
  const {src, i0, dates} = slice(c), n = dates.length, ser = seriesOf(cd);
  const g = (k, i) => src[k][i0 + i];
  let lo = 0, hi = 0;
  if (c.type === 'line' && !c.zero) { lo = Infinity; hi = -Infinity; }
  for (let i = 0; i < n; i++) {
    if (c.type === 'bars') {
      let p = 0, m = 0;
      for (const [k] of ser) { const v = g(k, i) || 0; if (v > 0) p += v; else m += v; }
      lo = Math.min(lo, m); hi = Math.max(hi, p);
      if (c.overlay) { const o = g(c.overlay[0], i); if (o != null) { lo = Math.min(lo, o); hi = Math.max(hi, o); } }
    } else if (c.type === 'area') {
      let t = 0; for (const [k] of ser) t += g(k, i) || 0; hi = Math.max(hi, t);
    } else for (const [k] of ser) { const v = g(k, i); if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
  }
  if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
  const narrow = W < 520, {t: tk, step} = nice(lo, hi, narrow ? 4 : 5), y0 = tk[0], y1 = last(tk);
  const tdp = step < 1 ? (step < 0.1 ? 2 : 1) : 0;
  const tl = tk.map(v => num(v, tdp) + (c.unit === '%' ? '%' : ''));
  const single = c.type === 'line' && ser.length === 1;
  const L = Math.max(...tl.map(t => t.length)) * 7.4 + 12, R = single ? 58 : 8, T = 12, B = 26;
  const pw = W - L - R, ph = H - T - B, bw = pw / n;
  const X = i => L + (i + 0.5) * bw, Y = v => T + (y1 - v) / (y1 - y0) * ph;
  let o = '';
  for (const [a, b, lab] of c.bands || []) {
    let ia = dates.findIndex(d => d >= a), ib = dates.findIndex(d => d > b);
    if (ia < 0 || (ib === 0)) continue; if (ib < 0) ib = n;
    o += `<rect x="${L + ia * bw}" y="${T}" width="${(ib - ia) * bw}" height="${ph}" fill="var(--shade)"/>`;
    if ((ib - ia) * bw > 120) o += `<text x="${L + ia * bw + 8}" y="${T + 18}">${lab}</text>`;
  }
  tk.forEach((v, j) => { o += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end">${tl[j]}</text>`; });
  const per = c.q ? 4 : 12, fm = c.q ? '03' : '01';
  const stepY = [1, 2, 5, 10].find(k => k * bw * per >= (narrow ? 40 : 52)) || 10;
  dates.forEach((d, i) => {
    if (d.slice(5) === fm && +d.slice(0, 4) % stepY === 0) {
      const x = L + i * bw;
      o += `<line x1="${x}" x2="${x}" y1="${T + ph}" y2="${T + ph + 5}" stroke="var(--axis)"/><text x="${x}" y="${H - 6}" text-anchor="middle">${narrow && stepY === 1 ? "'" + d.slice(2, 4) : d.slice(0, 4)}</text>`;
    }
  });
  if (c.type === 'bars') {
    const w = Math.min(24, bw > 4 ? bw - 1 : bw);
    for (let i = 0; i < n; i++) {
      let p = 0, m = 0;
      for (const [k, , col] of ser) {
        const v = g(k, i) || 0; if (!v) continue;
        const a = v > 0 ? p : m, b = a + v; if (v > 0) p = b; else m = b;
        const yt = Y(Math.max(a, b)), yb = Y(Math.min(a, b));
        o += `<rect x="${X(i) - w / 2}" y="${yt}" width="${w}" height="${Math.max(0.6, yb - yt)}" fill="var(--${col})"/>`;
      }
    }
    if (c.overlay) {
      const d = path(n, X, Y, i => g(c.overlay[0], i));
      o += `<path d="${d}" fill="none" stroke="var(--bg)" stroke-width="5" stroke-linejoin="round"/>`;
      o += `<path d="${d}" fill="none" stroke="var(--ink)" stroke-width="2" stroke-linejoin="round"/>`;
    }
  } else if (c.type === 'area') {
    const base = new Array(n).fill(0);
    for (const [k, , col] of ser) {
      const top = base.map((b, i) => b + (g(k, i) || 0));
      let d = top.map((v, i) => (i ? 'L' : 'M') + X(i).toFixed(1) + ',' + Y(v).toFixed(1)).join('');
      for (let i = n - 1; i >= 0; i--) d += 'L' + X(i).toFixed(1) + ',' + Y(base[i]).toFixed(1);
      o += `<path d="${d}Z" fill="var(--${col})" stroke="var(--bg)" stroke-width="1" stroke-linejoin="round"/>`;
      top.forEach((v, i) => base[i] = v);
    }
  } else {
    for (const [k, , col] of ser) {
      o += `<path d="${path(n, X, Y, i => g(k, i))}" fill="none" stroke="var(--${col})" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
      const v = g(k, n - 1);
      if (single && v != null)
        o += `<circle cx="${X(n - 1)}" cy="${Y(v)}" r="4" fill="var(--${col})" stroke="var(--bg)" stroke-width="2"/><text class="end" x="${X(n - 1) + 8}" y="${Y(v) + 4}">${num(v, c.dp)}${c.unit === '%' ? '%' : ''}</text>`;
    }
  }
  if (y0 < 0) o += `<line x1="${L}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--axis)"/>`;
  o += `<line class="xh" y1="${T}" y2="${T + ph}" stroke="var(--mut)" stroke-width="1" visibility="hidden"/>`;
  s.innerHTML = o;
  cd.geo = {L, bw, n, i0, dates, ser, X, W, src};
  cd.xh = s.querySelector('.xh');
  if (cd.hi != null) show(cd, cd.hi);
}

function show(cd, i) {
  const {n, i0, dates, ser, X, W, src} = cd.geo, c = cd.cfg;
  i = Math.max(0, Math.min(n - 1, i)); cd.hi = i;
  const x = X(i);
  cd.xh.setAttribute('x1', x); cd.xh.setAttribute('x2', x); cd.xh.setAttribute('visibility', 'visible');
  const tt = cd.tt; tt.replaceChildren();
  const h = document.createElement('b'); h.textContent = fmtDate(dates[i], c.q); tt.append(h);
  const rows = (c.overlay ? [[c.overlay[0], c.overlay[1], 'ink']] : []).concat(ser);
  for (const [k, l, col] of rows) {
    const r = document.createElement('div'), key = document.createElement('i'), v = document.createElement('strong'), lab = document.createElement('span');
    key.style.background = `var(--${col})`;
    const val = src[k][i0 + i];
    v.textContent = num(val, c.dp) + (c.unit === '%' && val != null ? '%' : '');
    lab.textContent = l;
    r.append(key, v, lab); tt.append(r);
  }
  tt.hidden = false;
  const w = tt.offsetWidth;
  tt.style.left = (x + 14 + w > W ? Math.max(0, x - 14 - w) : x + 14) + 'px';
}
function hide(cd) { cd.hi = null; cd.tt.hidden = true; if (cd.xh) cd.xh.setAttribute('visibility', 'hidden'); }

function table(cd) {
  const c = cd.cfg, {src, i0, dates} = slice(c), ser = seriesOf(cd);
  const cols = (c.overlay ? [[c.overlay[0], c.overlay[1]]] : []).concat(ser);
  const unit = c.unit === '%' ? '%' : (c.unitLabel || c.unit || '').trim();
  let h = `<table><thead><tr><th>Date</th>${cols.map(([, l]) => `<th>${l}</th>`).join('')}</tr></thead><tbody>`;
  for (let i = dates.length - 1; i >= Math.max(0, dates.length - 24); i--)
    h += `<tr><td>${fmtDate(dates[i], c.q)}</td>${cols.map(([k]) => `<td>${num(src[k][i0 + i], c.dp)}</td>`).join('')}</tr>`;
  cd.el.querySelector('.tv .scroll').innerHTML = h + `</tbody></table><p class="src">Latest 24 observations in the selected range${unit ? ', ' + unit : ''}. Copy CSV gives the full history.</p>`;
}

function csv(cd) {
  const c = cd.cfg, src = D[c.src], ser = seriesOf(cd);
  const cols = (c.overlay ? [[c.overlay[0], c.overlay[1]]] : []).concat(ser);
  return ['Date,' + cols.map(([, l]) => `"${l}"`).join(',')].concat(src.dates.map((d, i) => d + ',' + cols.map(([k]) => src[k][i] ?? '').join(','))).join('\n');
}

for (const cd of cards) {
  if (!cd.cfg) { console.warn('No chart config for', cd.el.dataset.c); continue; }
  legend(cd); table(cd);
  const s = cd.svg;
  s.addEventListener('pointermove', e => { if (!cd.geo) return; const r = s.getBoundingClientRect(); show(cd, Math.floor((e.clientX - r.left - cd.geo.L) / cd.geo.bw)); });
  s.addEventListener('pointerleave', () => hide(cd));
  s.addEventListener('focus', () => { if (cd.geo) show(cd, cd.geo.n - 1); });
  s.addEventListener('blur', () => hide(cd));
  s.addEventListener('keydown', e => {
    if (!cd.geo || cd.hi == null) return;
    const step = e.shiftKey ? 12 : 1;
    if (e.key === 'ArrowLeft') { show(cd, cd.hi - step); e.preventDefault(); }
    if (e.key === 'ArrowRight') { show(cd, cd.hi + step); e.preventDefault(); }
  });
  const cp = cd.el.querySelector('.cp');
  if (cp) cp.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(csv(cd)); cp.textContent = 'Copied'; }
    catch (err) { cp.textContent = 'Copy blocked'; }
    setTimeout(() => { cp.textContent = 'Copy CSV'; }, 1600);
  });
  for (const b of cd.el.querySelectorAll('[data-m]')) b.addEventListener('click', () => {
    cd.mode = b.dataset.m;
    cd.el.querySelectorAll('[data-m]').forEach(x => x.setAttribute('aria-pressed', x === b));
    legend(cd); table(cd); draw(cd);
  });
  const ro = new ResizeObserver(() => draw(cd)); ro.observe(s);
}

for (const b of document.querySelectorAll('#range button')) b.addEventListener('click', () => {
  range = +b.dataset.r;
  document.querySelectorAll('#range button').forEach(x => x.setAttribute('aria-pressed', x === b));
  for (const cd of cards) if (cd.cfg) { hide(cd); table(cd); draw(cd); }
});
})();

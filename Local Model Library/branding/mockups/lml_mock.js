/* Fake data for the Local Model Library mock-ups (make_mockup.py). */
const SEP = "\\";
const R1 = "D:\\3D Prints", R2 = "E:\\CAD";
const now = Date.now() / 1000;
const ITEMS = [
  ["Phone stand.stl", R1 + "\\Workshop", 2.1e6, "stand"],
  ["Gear 32T M1.step", R2 + "\\Gearbox", 0.9e6, "gear"],
  ["Spool holder arm.3mf", R1 + "\\Workshop", 3.4e6, "arm"],
  ["Cable clip 6 mm.stl", R1 + "\\Workshop", 0.2e6, "clip"],
  ["Planter low-poly.obj", R1 + "\\Garden", 5.8e6, "pot"],
  ["Bearing cap 608.step", R2 + "\\Gearbox", 1.3e6, "cap"],
  ["Hex bin 60 mm.3mf", R1 + "\\BinGlow", 1.1e6, "hex"],
  ["Knob 40 mm.stl", R1 + "\\Workshop", 0.6e6, "knob"],
  ["Torus test.obj", R1 + "\\Calibration", 0.4e6, "torus"],
  ["Motor mount NEMA17.step", R2 + "\\Brackets", 2.2e6, "bracket"],
  ["Dragon bust.stl", R1 + "\\Minis\\Dragons.zip", 14.2e6, "bust"],
  ["Lid snap-fit.3mf", R1 + "\\BinGlow", 0.8e6, "lid"],
].map((a, i) => {
  const ext = a[0].slice(a[0].lastIndexOf(".")).toLowerCase();
  return { id: i + 1, name: a[0], ext, size: a[2], folder: a[1], path: a[1] + SEP + a[0],
    favorite: [1, 3, 7].includes(i + 1) ? 1 : 0, archive: a[1].endsWith(".zip") ? a[1] : null,
    member: a[0], cloud: i === 9, shape: a[3] };
});
const FOLDERS = {};
ITEMS.forEach(it => FOLDERS[it.folder] = (FOLDERS[it.folder] || 0) + 1);
[[R1 + "\\Calibration", 40], [R1 + "\\Workshop", 212], [R1 + "\\Garden", 31], [R1 + "\\BinGlow", 58],
 [R1 + "\\Minis\\Dragons.zip", 17], [R1 + "\\Minis\\Terrain", 96], [R2 + "\\Gearbox", 23], [R2 + "\\Brackets", 44]]
  .forEach(([f, n]) => FOLDERS[f] = n);
const COUNTS = { total: 1284, favorites: 3, recent: 9 };

/* ---- tiny mesh builder: parametric surfaces -> quantised triangles ---- */
function surf(fn, nu, nv, out) {
  for (let i = 0; i < nu; i++) for (let j = 0; j < nv; j++) {
    const a = fn(i / nu, j / nv), b = fn((i + 1) / nu, j / nv), c = fn((i + 1) / nu, (j + 1) / nv), d = fn(i / nu, (j + 1) / nv);
    out.push(a, b, c, a, c, d);
  }
}
const T = Math.PI * 2;
function rev(prof, n, out) { // surface of revolution, prof(t)->[r,z]
  surf((u, v) => { const [r, z] = prof(v); return [r * Math.cos(u * T), r * Math.sin(u * T), z]; }, n, 40, out);
}
function box(x0, y0, z0, x1, y1, z1, out) {
  const P = (x, y, z) => [x ? x1 : x0, y ? y1 : y0, z ? z1 : z0];
  const f = [[0,0,0, 1,0,0, 1,1,0, 0,1,0], [0,0,1, 0,1,1, 1,1,1, 1,0,1], [0,0,0, 0,0,1, 1,0,1, 1,0,0],
             [0,1,0, 1,1,0, 1,1,1, 0,1,1], [0,0,0, 0,1,0, 0,1,1, 0,0,1], [1,0,0, 1,0,1, 1,1,1, 1,1,0]];
  for (const q of f) { const v = [0, 3, 6, 9].map(k => P(q[k], q[k + 1], q[k + 2])); out.push(v[0], v[1], v[2], v[0], v[2], v[3]); }
}
const SHAPES = {
  gear: o => { const n = 32; surf((u, v) => { const a = u * T, r = 30 + 3.2 * Math.tanh(4 * Math.sin(a * n)); return [r * Math.cos(a), r * Math.sin(a), v * 10]; }, 256, 1, o);
    rev(t => [6 + t * 26, 10], 128, o); rev(t => [6 + t * 26, 0], 128, o); rev(t => [6, t * 10], 64, o); },
  torus: o => surf((u, v) => { const a = u * T, b = v * T, r = 22 + 9 * Math.cos(b); return [r * Math.cos(a), r * Math.sin(a), 9 * Math.sin(b)]; }, 64, 32, o),
  knob: o => { rev(t => [t < .85 ? 20 + 1.6 * Math.sin(t * 60) * 0 : 20 * (1 - (t - .85) * 2), t * 22], 48, o);
    surf((u, v) => { const a = u * T, r = 20 + 1.4 * Math.max(0, Math.sin(a * 18)); return [r * Math.cos(a), r * Math.sin(a), v * 18]; }, 216, 6, o); rev(t => [t * 17, 22], 48, o); },
  pot: o => rev(t => [18 + 14 * t + (t > .9 ? 3 : 0), t * 40], 9, o),
  cap: o => { rev(t => [11 + t * 13, 8], 96, o); rev(t => [24, t * 8], 96, o); rev(t => [11, t * 8], 96, o); rev(t => [11 + t * 13, 0], 96, o); rev(t => [24 - t * 2, 8 + t * 3], 96, o); },
  hex: o => { surf((u, v) => { const k = Math.floor(u * 6), f = u * 6 - k, a0 = k * T / 6, a1 = (k + 1) * T / 6;
      const x = 30 * ((1 - f) * Math.cos(a0) + f * Math.cos(a1)), y = 30 * ((1 - f) * Math.sin(a0) + f * Math.sin(a1)); return [x, y, v * 34]; }, 6, 1, o);
    surf((u, v) => { const k = Math.floor(u * 6), f = u * 6 - k, a0 = k * T / 6, a1 = (k + 1) * T / 6;
      const x = 27 * ((1 - f) * Math.cos(a0) + f * Math.cos(a1)), y = 27 * ((1 - f) * Math.sin(a0) + f * Math.sin(a1)); return [x * v, y * v, 3]; }, 6, 1, o); },
  lid: o => { rev(t => [32 * Math.sqrt(1 - t * t * .15), 4 + t * 3], 6, o); rev(t => [32, t * 4], 6, o); rev(t => [t * 30, 7], 6, o); },
  clip: o => surf((u, v) => { const a = -0.3 * Math.PI + u * 1.6 * Math.PI, r = 7 + v * 2.5; return [r * Math.cos(a), r * Math.sin(a), 0]; }, 40, 1, o) ||
    surf((u, v) => { const a = -0.3 * Math.PI + u * 1.6 * Math.PI; return [9.5 * Math.cos(a), 9.5 * Math.sin(a), v * 8]; }, 40, 1, o),
  arm: o => { box(0, 0, 0, 90, 14, 10, o); box(0, -8, 0, 12, 22, 40, o); rev(t => [11, 10 + t * 4], 40, o); },
  bracket: o => { box(0, 0, 0, 52, 52, 5, o); box(0, 0, 0, 52, 5, 48, o); box(0, 0, 0, 5, 52, 48, o); },
  boat: o => { surf((u, v) => { const x = (u - .5) * 60, w = 15 * Math.cos((u - .5) * 2.6), y = (v - .5) * 2 * w, z = 10 * Math.pow(Math.abs(v - .5) * 2, 2) * 1.2 + 6 * Math.pow(u - .5, 2) * 4; return [x, y, z]; }, 40, 24, o);
    box(-12, -9, 10, 10, 9, 28, o); },
  stand: o => { box(0, 0, 0, 70, 60, 6, o); box(0, 44, 0, 70, 52, 62, o); box(0, 0, 0, 70, 8, 14, o); },
  bust: o => { surf((u, v) => { const a = u * T, b = v * Math.PI, w = 1 + .25 * Math.sin(a * 3) * Math.sin(b * 2) + .1 * Math.sin(a * 11 + b * 7);
      return [22 * w * Math.sin(b) * Math.cos(a), 16 * w * Math.sin(b) * Math.sin(a), 40 - 40 * Math.cos(b) * .5 - 20]; }, 96, 64, o); },
};
function meshFor(shape) {
  const v = []; (SHAPES[shape] || SHAPES.torus)(v);
  let mn = [1e9, 1e9, 1e9], mx = [-1e9, -1e9, -1e9];
  for (const p of v) for (let k = 0; k < 3; k++) { mn[k] = Math.min(mn[k], p[k]); mx[k] = Math.max(mx[k], p[k]); }
  const dims = mx.map((m, k) => Math.max(1e-3, m - mn[k]));
  const q = new Uint16Array(v.length * 3);
  v.forEach((p, i) => { for (let k = 0; k < 3; k++) q[i * 3 + k] = Math.round((p[k] - mn[k]) / dims[k] * 65535); });
  const u8 = new Uint8Array(q.buffer); let s = "";
  for (let i = 0; i < u8.length; i += 8192) s += String.fromCharCode.apply(null, u8.subarray(i, i + 8192));
  return { mesh: btoa(s), dims, tris: v.length / 3 };
}

window.LML_EMPTY = false;
MOCK.onSend = m => {
  const st = { type: "state", sep: SEP, scanning: false, drives: ["C:\\", "D:\\", "E:\\"],
    storage: "C:\\Users\\you\\AppData\\Roaming\\OrcaSlicer\\plugin_data\\local_model_library", version: "1.5.0",
    settings: { mode: "folders", excludes: ["node_modules", "*\\Steam\\*"], scan_zips: true, skip_hidden: true, skip_programs: true,
      auto_refresh_min: 30, step_max_mb: 100, last_scan_end: now - 720, last_scan_stats: {} },
    counts: LML_EMPTY ? { total: 0, favorites: 0, recent: 0 } : COUNTS,
    roots: LML_EMPTY ? [] : [{ path: R1, last_scan: now - 720 }, { path: R2, last_scan: now - 720 }],
    tree_roots: LML_EMPTY ? [] : [R1, R2] };
  if (m.action === "ready" || m.action === "ready_state") emit(st);
  if (m.action === "ready" || m.action === "get_tree")
    emit({ type: "tree", roots: st.tree_roots, folders: LML_EMPTY ? [] : Object.entries(FOLDERS), counts: st.counts });
  if (m.action === "query") {
    if (m.q.offset > 0) return;
    let items = LML_EMPTY ? [] : ITEMS;
    if (m.q.exts && m.q.exts.length) items = items.filter(i => m.q.exts.includes(i.ext));
    if (m.q.search) items = items.filter(i => i.name.toLowerCase().includes(m.q.search.toLowerCase()));
    emit({ type: "results", req: m.req, offset: 0, total: items.length === ITEMS.length ? 1284 : items.length, items });
  }
  if (m.action === "thumbs") for (const id of m.ids) {
    const it = ITEMS[id - 1]; emit(Object.assign({ type: "thumb", id }, meshFor(it.shape)));
  }
};

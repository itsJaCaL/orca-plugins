/* Shared helpers for mock-ups: fake "photo" covers drawn on a canvas. */
function cover(kind, col, opt) {
  opt = opt || {};
  const W = opt.w || 400, H = opt.h || 300, c = document.createElement("canvas");
  c.width = W; c.height = H; const g = c.getContext("2d");
  const bg = g.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, opt.bg1 || "#e9edf2"); bg.addColorStop(1, opt.bg2 || "#c5ccd6");
  g.fillStyle = bg; g.fillRect(0, 0, W, H);
  const cx = W / 2, cy = H * 0.56, s = Math.min(W, H) * 0.32;
  g.fillStyle = "rgba(0,0,0,.18)"; g.beginPath(); g.ellipse(cx, cy + s * 0.9, s * 1.25, s * 0.28, 0, 0, 7); g.fill();
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const sh = (k) => { const [r, gg, b] = rgb(col); const f = x => Math.max(0, Math.min(255, Math.round(x * k))); return `rgb(${f(r)},${f(gg)},${f(b)})`; };
  const rad = (x, y, r) => { const q = g.createRadialGradient(x - r * .35, y - r * .4, r * .1, x, y, r * 1.1); q.addColorStop(0, sh(1.45)); q.addColorStop(.6, sh(1)); q.addColorStop(1, sh(.45)); return q; };
  const poly = (pts, fill) => { g.fillStyle = fill; g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.fill(); };
  const cyl = (rw, h, y0) => {
    const lg = g.createLinearGradient(cx - rw, 0, cx + rw, 0); lg.addColorStop(0, sh(.55)); lg.addColorStop(.35, sh(1.25)); lg.addColorStop(1, sh(.5));
    g.fillStyle = lg; g.beginPath(); g.ellipse(cx, y0, rw, rw * .3, 0, 0, Math.PI); g.lineTo(cx - rw, y0 - h); g.ellipse(cx, y0 - h, rw, rw * .3, 0, Math.PI, 0, true); g.closePath(); g.fill();
    g.fillStyle = sh(1.3); g.beginPath(); g.ellipse(cx, y0 - h, rw, rw * .3, 0, 0, 7); g.fill();
  };
  if (kind === "sphere") { g.fillStyle = rad(cx, cy, s); g.beginPath(); g.arc(cx, cy, s, 0, 7); g.fill(); }
  else if (kind === "box") {
    const a = s * .95, b = s * .55;
    poly([[cx, cy - b * 1.6], [cx + a, cy - b * 2.1], [cx, cy - b * 2.6], [cx - a, cy - b * 2.1]].map(p => [p[0], p[1] + s * .9]), sh(1.3));
    poly([[cx - a, cy - b * 2.1 + s * .9], [cx, cy - b * 1.6 + s * .9], [cx, cy + s * .9], [cx - a, cy - b * .5 + s * .9]], sh(.95));
    poly([[cx + a, cy - b * 2.1 + s * .9], [cx, cy - b * 1.6 + s * .9], [cx, cy + s * .9], [cx + a, cy - b * .5 + s * .9]], sh(.65));
  }
  else if (kind === "vase") { cyl(s * .75, s * 1.6, cy + s * .85); g.fillStyle = sh(.35); g.beginPath(); g.ellipse(cx, cy - s * .75, s * .6, s * .17, 0, 0, 7); g.fill(); }
  else if (kind === "torus") {
    g.lineWidth = s * .5; const lg = g.createLinearGradient(0, cy - s, 0, cy + s); lg.addColorStop(0, sh(1.4)); lg.addColorStop(1, sh(.5));
    g.strokeStyle = lg; g.beginPath(); g.ellipse(cx, cy + s * .2, s * .95, s * .5, 0, 0, 7); g.stroke();
  }
  else if (kind === "gear") {
    cyl(s * .95, s * .35, cy + s * .6);
    g.fillStyle = sh(1.3); g.beginPath();
    for (let i = 0; i <= 64; i++) { const a = i / 64 * Math.PI * 2, r = s * (i % 4 < 2 ? 1.08 : .95); g.lineTo(cx + r * Math.cos(a), cy + s * .25 + r * .3 * Math.sin(a)); }
    g.fill(); g.fillStyle = sh(.4); g.beginPath(); g.ellipse(cx, cy + s * .25, s * .25, s * .08, 0, 0, 7); g.fill();
  }
  else if (kind === "figure") {
    cyl(s * .55, s * .25, cy + s * .9);
    g.fillStyle = rad(cx, cy + s * .1, s * .6); g.beginPath(); g.ellipse(cx, cy + s * .15, s * .42, s * .62, 0, 0, 7); g.fill();
    g.fillStyle = rad(cx, cy - s * .7, s * .34); g.beginPath(); g.arc(cx, cy - s * .7, s * .34, 0, 7); g.fill();
  }
  else if (kind === "dragon") {
    g.fillStyle = rad(cx, cy, s); g.beginPath(); g.moveTo(cx - s * 1.1, cy + s * .8);
    g.bezierCurveTo(cx - s * .9, cy - s * .4, cx - s * .2, cy - s * .2, cx + s * .1, cy - s * .9);
    g.bezierCurveTo(cx + s * .4, cy - s * 1.2, cx + s * .9, cy - s * .9, cx + s * .7, cy - s * .6);
    g.bezierCurveTo(cx + s * .3, cy - s * .5, cx + s * .6, cy + s * .2, cx + s * 1.1, cy + s * .8); g.closePath(); g.fill();
    poly([[cx - s * .2, cy - s * .2], [cx - s * 1.0, cy - s * 1.0], [cx - s * .7, cy - s * .3]], sh(.7));
  }
  else { cyl(s * .9, s * .5, cy + s * .7); }
  return c.toDataURL("image/jpeg", .85);
}

// Hit (warp) markers on audio clips (warp.py has the model): each pins a moment of the audio file to a beat in
// the clip, and the audio between two of them is stretched or squeezed, pitch kept, so both land where they are.
// They sit along the bottom edge of an audio clip. Drag one to move its hit (on the grid; Alt: anywhere), click the
// edge where there is none to add one, Shift-click or double-click one to remove it. Quantize puts them on hits.
// The waveform follows a drag at once; the sound is stretched again when the marker is let go.
(() => {
  const MIN_BEATS = 1 / 64, BAND = 11;
  const rate = (c) => (c.bpm ? c.bpm / 60 : 1);
  // a beat in the clip on its own clock: beats when it follows the tempo, else song seconds from its start
  const clock = (c, b) => (c.bpm ? b : beatToSec(c.start + b) - beatToSec(c.start));
  const unclock = (c, u) => (c.bpm ? u : secToBeat(beatToSec(c.start) + u) - c.start);
  // the markers a clip is drawn with: the ones being dragged, else its own
  const marks = (c) => (S.drag && S.drag.kind === "warp" && S.drag.clip === c ? S.drag.marks : c.warp || []);
  function anchors(c, m = marks(c)) {
    const pts = [[c.offset || 0, 0], ...m.map(([s, b]) => [s, clock(c, b)])], ue = clock(c, c.length), [s, u] = pts[pts.length - 1];
    if (ue > u + 1e-12) pts.push([s + (ue - u) / rate(c), ue]);
    return pts;
  }
  // the file second the clip plays b beats in
  function srcAt(c, b, m = marks(c), pts = anchors(c, m)) {
    const u = clock(c, b);
    if (u <= 0) return (c.offset || 0) + u / rate(c);
    for (let i = 1; i < pts.length; i++) {
      const [s0, u0] = pts[i - 1], [s1, u1] = pts[i];
      if (u <= u1) return s0 + (s1 - s0) * (u - u0) / (u1 - u0);
    }
    const [s, u0] = pts[pts.length - 1];
    return s + (u - u0) / rate(c);
  }
  // the beat in the clip where it plays a file second
  function beatOf(c, src, m = marks(c)) {
    const pts = anchors(c, m);
    let u = null;
    if (src <= (c.offset || 0)) u = (src - (c.offset || 0)) * rate(c);
    else for (let i = 1; i < pts.length && u === null; i++) {
      const [s0, u0] = pts[i - 1], [s1, u1] = pts[i];
      if (src <= s1) u = u0 + (u1 - u0) * (src - s0) / (s1 - s0);
    }
    if (u === null) { const [s, u0] = pts[pts.length - 1]; u = u0 + (src - s) * rate(c); }
    return unclock(c, u);
  }
  // A function from song beat to file second for drawing a clip's waveform (null: the clip has no markers)
  function fileSec(c) {
    const m = marks(c); if (!m.length) return null;
    const pts = anchors(c, m);
    return (b) => srcAt(c, b - c.start, m, pts);
  }
  // the marker near pixel x on a clip, or -1
  function near(c, x, zoom = S.zoom) {
    const m = c.warp || []; let best = -1, dist = 6;
    m.forEach(([, b], i) => { const d = Math.abs((c.start + b) * zoom - x); if (d < dist) { dist = d; best = i; } });
    return best;
  }
  const inBand = (c, y, cy, ch, w) => c.kind === "audio" && w > 24 && ch >= 22 && y > cy + ch - BAND;

  // How far each stretch between pins is from the audio's own speed, along the bottom edge; each marker a line
  // through the clip with a tab on that edge. A stretch past ±15% is amber, past ±40% red (it will be heard).
  // zoom and hover: the waveform editor's own (desk.js); without them the arrangement's.
  function draw(g, c, x, w, cy, ch, sel, top = cy + 2, zoom = S.zoom, hover = S.hover) {
    const m = marks(c), hv = hover && hover.clip === c.id && hover.zone === "warp" ? hover : null;
    const d = S.drag && S.drag.kind === "warp" && S.drag.clip === c ? S.drag : null;
    if (!m.length && !hv) return;
    const pts = anchors(c, m), bot = cy + ch, X = (u) => (c.start + unclock(c, u)) * zoom;
    for (let i = 1; i < pts.length; i++) {
      const [s0, u0] = pts[i - 1], [s1, u1] = pts[i], x0 = X(u0), x1 = X(u1);
      const songSec = c.bpm ? beatToSec(c.start + u1) - beatToSec(c.start + u0) : u1 - u0, f = (s1 - s0) / Math.max(1e-9, songSec);
      const k = Math.abs(Math.log(f));
      g.fillStyle = k > Math.log(1.4) ? "rgba(255,85,69,.75)" : k > Math.log(1.15) ? "rgba(255,178,36,.7)" : k > 0.002 ? "rgba(92,200,255,.35)" : "rgba(255,255,255,.08)";
      g.fillRect(x0, bot - 3, Math.max(1, x1 - x0), 2);
    }
    m.forEach(([, b], i) => {
      const mx = Math.round((c.start + b) * zoom) + 0.5, on = (d && d.idx === i) || (hv && hv.mark === i);
      g.strokeStyle = on ? CV.marker : "rgba(92,200,255,.75)"; g.globalAlpha = on || sel ? 1 : 0.6;
      g.beginPath(); g.moveTo(mx, top); g.lineTo(mx, bot - 2); g.stroke();
      g.fillStyle = on ? CV.marker : "#5cc8ff";
      g.beginPath(); g.moveTo(mx - 4, bot - 1); g.lineTo(mx + 4, bot - 1); g.lineTo(mx, bot - 8); g.closePath(); g.fill();
      g.globalAlpha = 1;
    });
    if (hv && hv.mark < 0 && !d && (S.tool === "object" || hover !== S.hover)) {  // where a click would add one
      const ax = Math.round(hv.at * zoom) + 0.5;
      g.strokeStyle = "rgba(92,200,255,.45)"; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(ax, top); g.lineTo(ax, bot - 2); g.stroke(); g.setLineDash([]);
    }
    if (d && d.moved) {  // how far the hit moved and how much the audio either side is stretched
      const b = m[d.idx][1], mx = (c.start + b) * zoom, ms = (beatToSec(c.start + b) - beatToSec(c.start + d.b0)) * 1000;
      const pct = (i) => { const [s0, u0] = pts[i], [s1, u1] = pts[i + 1], ss = c.bpm ? beatToSec(c.start + u1) - beatToSec(c.start + u0) : u1 - u0; return Math.round(ss / (s1 - s0) * 100); };
      const txt = `${ms >= 0 ? "+" : "−"}${Math.abs(ms).toFixed(1)} ms · ${pct(d.idx)}% | ${pct(d.idx + 1)}%`;
      g.font = `600 11px ${MONO}`; const tw = g.measureText(txt).width, tx = Math.min(x + w - tw - 8, Math.max(x + 4, mx - tw / 2));
      g.fillStyle = "rgba(5,8,11,.85)"; g.fillRect(tx - 4, cy + 10, tw + 8, 16); g.fillStyle = CV.marker; g.fillText(txt, tx, cy + 22);
    }
  }

  const save = (c, m, msg) => quiet(act("clip_edit", { clip: c.id, op: "warp", markers: m.map(([s, b]) => [+s.toFixed(6), +b.toFixed(6)]) }, msg));
  function remove(c, i) {
    if (i < 0 || !(c.warp || [])[i]) return;
    save(c, c.warp.filter((_, k) => k !== i));
  }
  // mousedown on a clip's bottom edge: Shift on a marker removes it; else drag it, or add one here and drag that
  function down(e, h) {
    const c = h.clip; S.sel.clip = c.id;
    if (e.shiftKey && h.mark >= 0) { remove(c, h.mark); return; }
    const m = (c.warp || []).map((p) => [...p]);
    let idx = h.mark;
    if (idx < 0) {
      const b = h.beat - c.start, s = srcAt(c, b, m);
      if (b < MIN_BEATS || b > c.length - MIN_BEATS) return;
      idx = m.filter(([, mb]) => mb < b).length;
      m.splice(idx, 0, [s, b]);
    }
    S.drag = { kind: "warp", clip: c, marks: m, idx, b0: m[idx][1], x0: h.x, added: h.mark < 0, moved: false, hit: h.hit };
    renderAll();
  }
  function move(e) {
    const d = S.drag, c = d.clip, h = d.hit ? d.hit(e) : laneHit(e), m = d.marks, i = d.idx;
    if (Math.abs(h.x - d.x0) > 2) d.moved = true;
    if (!d.moved) return;
    const raw = h.beat - c.start, b = e.altKey ? raw : snapB(h.beat) - c.start;
    // stay between the neighbours, in the clip and in the file
    const lo = (i > 0 ? m[i - 1][1] : 0) + MIN_BEATS, hi = i + 1 < m.length ? m[i + 1][1] - MIN_BEATS : c.length;
    m[i][1] = Math.max(lo, Math.min(hi, b));
    drawArrangement(); drawRoll();
  }
  async function up(d) {
    if (!d.moved && !d.added) { drawArrangement(); drawRoll(); return; }
    await save(d.clip, d.marks);
  }
  function menu(c, h) {
    const items = [];
    if (h && h.zone === "warp" && h.mark >= 0) items.push(["Remove this hit marker", () => remove(c, h.mark)]);
    return items;
  }
  window.Warp = { srcAt, beatOf, fileSec, near, inBand, draw, down, move, up, remove, menu, marks };
})();

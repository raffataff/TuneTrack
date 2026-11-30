// The Desk's edit tools: the tool palettes (arrangement and piano roll), quantize and its settings, the roll's note
// functions, copy and paste, and the keys for all of them. app.js does the pointer work on the canvases (it reads
// S.tool / S.rollTool); this file says which tool is in hand and does what the keys and the toolbars ask for.
// The number keys are Cubase's: 1 pointer, 3 scissors, 4 glue, 5 eraser, 7 mute, 8 pencil.
"use strict";
window.Tools = (() => {
  const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { /* no storage */ } return null; };
  const typing = () => { const a = document.activeElement; return !!a && (["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName) || a.isContentEditable); };

  // ------------------------------------------------------------ tools and cursors
  const ARR = { 1: "object", 3: "split", 4: "glue", 5: "erase", 7: "mute", 8: "draw" };
  const ROLL = { 1: "select", 3: "split", 4: "glue", 5: "erase", 8: "draw" };
  function setTool(t) {
    S.tool = t; S.hover = null;
    document.querySelectorAll("#arrTools [data-tool]").forEach((b) => b.classList.toggle("on", b.dataset.tool === t));
    drawArrangement();
  }
  function setRollTool(t) {
    S.rollTool = t;
    document.querySelectorAll("#rollTools [data-rtool]").forEach((b) => b.classList.toggle("on", b.dataset.rtool === t));
  }
  document.querySelectorAll("#arrTools [data-tool]").forEach((b) => b.onclick = () => { S.area = "arr"; setTool(b.dataset.tool); });
  document.querySelectorAll("#rollTools [data-rtool]").forEach((b) => b.onclick = () => { S.area = "roll"; setRollTool(b.dataset.rtool); });
  // each tool's pointer: the toolbar's icon, white with a dark edge so it shows on any clip
  const ICON = {
    split: ["<circle cx='4.6' cy='11.6' r='2.1'/><circle cx='11.4' cy='11.6' r='2.1'/><path d='M5.9 9.9 11.6 2M10.1 9.9 4.4 2'/>", 12, 10],
    glue: ["<path d='M5.5 7h5v6.2a1.3 1.3 0 0 1-1.3 1.3H6.8a1.3 1.3 0 0 1-1.3-1.3zM6.8 7V5.2L8 1.8l1.2 3.4V7M5.5 10h5'/>", 12, 3],
    erase: ["<path d='M2.6 10.4 8.7 4.3l3.9 3.9-4.6 4.6H5zM5.6 7.4l3.9 3.9'/>", 4, 16],
    mute: ["<path d='M2.2 6h2.6l3.4-3v10L4.8 10H2.2zM10.4 6l3.6 4M14 6l-3.6 4'/>", 12, 12],
    draw: ["<path d='m2.6 13.4.8-3.3 7.3-7.3 2.5 2.5-7.3 7.3zM9.4 4.1l2.5 2.5'/>", 4, 20],
  };
  const CUR = {};
  for (const [k, [d, x, y]] of Object.entries(ICON)) {
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 16 16' fill='none' stroke-linejoin='round' stroke-linecap='round'>`
      + `<g stroke='#05080b' stroke-width='3'>${d}</g><g stroke='#fff' stroke-width='1.3'>${d}</g></svg>`;
    CUR[k] = `url("data:image/svg+xml,${encodeURIComponent(svg)}") ${x} ${y}, crosshair`;
  }
  function cursor(h) {
    if (S.tool === "object" || (S.tool === "draw" && h.clip)) {
      if (!h.clip) return "";
      if (h.zone === "warp") return S.tool === "object" ? (h.mark >= 0 ? "ew-resize" : "copy") : "default";
      return { L: "ew-resize", R: "ew-resize", fin: "ew-resize", fout: "ew-resize", gain: "ns-resize" }[h.zone] || "default";
    }
    if (S.tool === "draw") return h.t && h.t.kind === "midi" ? CUR.draw : h.t ? "not-allowed" : "";
    return h.clip ? CUR[S.tool] : "";
  }
  function rollCursor(h) {
    if (S.rollTool === "select") return h.idx >= 0 ? (h.edge ? "ew-resize" : "move") : "";
    if (S.rollTool === "draw") return h.idx >= 0 ? (h.edge ? "ew-resize" : "move") : CUR.draw;
    return CUR[S.rollTool];
  }

  // ------------------------------------------------------------ quantize settings (the pop under Q's caret)
  const Q = { grid: "snap", str: 100, swing: 0, ends: false, sens: 50 };
  try { Object.assign(Q, JSON.parse(store("tt.q") || "{}")); } catch { /* defaults */ }
  const saveQ = () => store("tt.q", JSON.stringify(Q));
  const qGrid = () => (Q.grid === "snap" ? S.snap || 0.25 : +Q.grid);
  const pop = $("#qPop"), opt = $("#qOpt");
  const bind = (id, key, num, show) => {
    const el = $(id), out = show && $(show);
    if (el.type === "checkbox") el.checked = !!Q[key]; else el.value = String(Q[key]);
    const paint = () => { if (out) out.textContent = el.value + "%"; };
    el.oninput = el.onchange = () => { Q[key] = el.type === "checkbox" ? el.checked : num ? +el.value : el.value; paint(); saveQ(); };
    paint();
  };
  bind("#qGrid", "grid", false); bind("#qStr", "str", true, "#qStrV"); bind("#qSwing", "swing", true, "#qSwingV");
  bind("#qEnds", "ends", false); bind("#qSens", "sens", true, "#qSensV");
  const place = () => { const r = opt.getBoundingClientRect(); pop.style.left = Math.max(8, Math.min(r.left - 200, innerWidth - 292)) + "px"; pop.style.top = r.bottom + 6 + "px"; };
  const closePop = () => { pop.classList.add("hidden"); opt.classList.remove("on"); };
  opt.onclick = (e) => { e.stopPropagation(); if (pop.classList.contains("hidden")) { place(); pop.classList.remove("hidden"); opt.classList.add("on"); } else closePop(); };
  document.addEventListener("mousedown", (e) => { if (!pop.classList.contains("hidden") && !pop.contains(e.target) && !opt.contains(e.target)) closePop(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !pop.classList.contains("hidden")) closePop(); });
  addEventListener("resize", () => { if (!pop.classList.contains("hidden")) place(); });

  // ------------------------------------------------------------ quantize and slice clips (the server does it)
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  function told(r) {
    if (!r) return "Quantized.";
    if (r.markers != null) {
      const on = r.on_grid ?? r.markers;
      if (!on) return "No hits found: try a higher HIT SENSE under Q.";
      const left = (r.hits || 0) - on;  // two hits that wanted one grid line: the later one gets no marker
      return `${plural(on, "hit")} on the grid: the audio stretches between them, nothing is cut.`
        + (left > 0 ? ` ${plural(left, "hit")} wanted the same grid line as the hit before and got no marker: try a finer grid.` : "");
    }
    if (r.moved != null) return `${plural(r.moved, "note")} moved onto the grid.`;
    return "Quantized.";
  }
  async function quantizeClips() {
    const ids = pickedClips();
    if (!ids.length) { toast("Pick the clips to quantize first: click one; Ctrl-click or drag a box for more.", true); return; }
    const args = { clip: one(ids), op: "quantize", grid: qGrid(), strength: Q.str / 100, swing: Q.swing / 100, ends: !!Q.ends };
    if (ids.some((id) => findClip(id)[1].kind === "audio")) args.sensitivity = Q.sens / 100;
    const r = await act("clip_edit", args, "Quantizing…").catch(() => null);
    if (r) toast(told(r), true);
  }
  async function slice(ids) {
    const audio = ids.filter((id) => findClip(id)[1]?.kind === "audio");
    if (!audio.length) return;
    const r = await act("clip_edit", { clip: one(audio), op: "slice", sensitivity: Q.sens / 100 }, "Finding the hits…").catch(() => null);
    if (r) toast(r.hits ? `Cut at ${plural(r.hits, "hit")}.` : "No hits found to cut at: try a higher HIT SENSE under Q.", true);
  }
  $("#qBtn").onclick = () => (S.area === "roll" && rollClip() ? quantizeNotes() : quantizeClips());

  // ------------------------------------------------------------ the piano roll's notes (edited here, saved by app.js)
  const rollClip = () => { const [, c] = selClip(); return S.tab === "roll" && c && c.kind === "midi" ? c : null; };
  const targets = (c) => (S.sel.notes.size ? [...S.sel.notes].filter((i) => c.notes[i]) : c.notes.map((_, i) => i));
  function edit(fn, say) {
    const c = rollClip(); if (!c) { toast("Open a MIDI clip in the piano roll first.", true); return; }
    const ids = targets(c); if (!ids.length) return;
    const msg = fn(c, ids);
    scheduleSave(); drawRoll();
    if (say !== false && (msg || say)) toast(msg || say, true);
  }
  // on the song's grid (a clip that starts off the grid still lands its notes on it)
  function quantizeNotes(lengthsOnly = false) {
    edit((c, ids) => {
      const g = qGrid(), st = Q.str / 100, sw = Q.swing / 100;
      for (const i of ids) {
        const n = c.notes[i], a = c.start + n[1], end = a + n[2];
        if (!lengthsOnly) { const k = Math.round(a / g), to = k * g + (sw && k % 2 === 1 ? sw * g / 3 : 0); n[1] = Math.max(0, n[1] + (to - a) * st); }
        if (lengthsOnly || Q.ends) n[2] = Math.max(g / 2, Math.round(end / g) * g - (c.start + n[1]));
      }
      return `${plural(ids.length, "note")} ${lengthsOnly ? "with lengths on" : "moved onto"} the grid.`;
    });
  }
  const byStart = (c, ids) => [...ids].sort((a, b) => c.notes[a][1] - c.notes[b][1]);
  const FN = {
    legato: () => edit((c, ids) => {
      const starts = [...new Set(ids.map((i) => c.notes[i][1]))].sort((a, b) => a - b);
      for (const i of ids) { const n = c.notes[i], nx = starts.find((s) => s > n[1] + 1e-6); if (nx !== undefined) n[2] = nx - n[1]; }
    }, "Each note now lasts until the next one starts."),
    fixed: () => edit((c, ids) => { for (const i of ids) c.notes[i][2] = qGrid(); }, false),
    overlaps: () => edit((c, ids) => {
      const by = {}; for (const i of ids) (by[c.notes[i][0]] ||= []).push(c.notes[i]);
      let cut = 0;
      for (const list of Object.values(by)) {
        list.sort((a, b) => a[1] - b[1]);
        for (let k = 0; k + 1 < list.length; k++) if (list[k][1] + list[k][2] > list[k + 1][1] + 1e-6) { list[k][2] = Math.max(1 / 64, list[k + 1][1] - list[k][1]); cut++; }
      }
      return cut ? `${plural(cut, "overlap")} trimmed.` : "No notes of the same pitch overlap.";
    }),
    humanize: () => edit((c, ids) => {
      const beats = 0.012 * tempoAt(c.start) / 60;  // about ±12 ms
      for (const i of ids) { const n = c.notes[i]; n[1] = Math.max(0, n[1] + (Math.random() * 2 - 1) * beats); n[3] = Math.max(1, Math.min(127, Math.round(n[3] + (Math.random() * 2 - 1) * 8))); }
    }, false),
    vel: (d) => edit((c, ids) => { for (const i of ids) c.notes[i][3] = Math.max(1, Math.min(127, c.notes[i][3] + d)); }, false),
    velSet: () => {
      const v = prompt("Velocity for the notes (1-127)", "90"); if (v === null) return;
      const n = Math.round(+v); if (!(n >= 1 && n <= 127)) { toast("A velocity from 1 to 127", true); return; }
      edit((c, ids) => { for (const i of ids) c.notes[i][3] = n; }, false);
    },
    ramp: (up) => edit((c, ids) => {
      const order = byStart(c, ids), vs = ids.map((i) => c.notes[i][3]);
      let lo = Math.min(...vs), hi = Math.max(...vs); if (hi - lo < 20) { lo = Math.max(1, hi - 30); hi = Math.min(127, lo + 40); }
      const t0 = c.notes[order[0]][1], t1 = c.notes[order[order.length - 1]][1] || t0 + 1;
      for (const i of order) { const f = t1 > t0 ? (c.notes[i][1] - t0) / (t1 - t0) : 1; c.notes[i][3] = Math.round(up ? lo + (hi - lo) * f : hi - (hi - lo) * f); }
    }, up ? "Crescendo across the notes." : "Diminuendo across the notes."),
    transpose: (st) => edit((c, ids) => { for (const i of ids) c.notes[i][0] = Math.max(0, Math.min(127, c.notes[i][0] + st)); }, false),
    transposeAsk: () => {
      const v = prompt("Transpose by how many semitones (−48 to 48)?", "12"); if (v === null) return;
      const st = Math.round(+v); if (!(Math.abs(st) <= 48)) { toast("A number of semitones from −48 to 48", true); return; }
      FN.transpose(st);
    },
    reverse: () => edit((c, ids) => {
      const a = Math.min(...ids.map((i) => c.notes[i][1])), b = Math.max(...ids.map((i) => c.notes[i][1] + c.notes[i][2]));
      for (const i of ids) { const n = c.notes[i]; n[1] = a + b - n[1] - n[2]; }
    }, false),
  };
  function select(how) {
    const c = rollClip(); if (!c) return;
    if (how === "all") S.sel.notes = new Set(c.notes.map((_, i) => i));
    else if (how === "none") S.sel.notes = new Set();
    else if (how === "invert") S.sel.notes = new Set(c.notes.map((_, i) => i).filter((i) => !S.sel.notes.has(i)));
    else if (how === "pitch") { const ps = new Set([...S.sel.notes].map((i) => c.notes[i]?.[0])); S.sel.notes = new Set(c.notes.map((n, i) => (ps.has(n[0]) ? i : -1)).filter((i) => i >= 0)); }
    drawRoll();
  }
  $("#rollQ").onclick = () => { S.area = "roll"; quantizeNotes(); };
  $("#rollFn").onclick = (e) => {
    e.stopPropagation(); S.area = "roll";
    const r = e.currentTarget.getBoundingClientRect(), some = rollClip() && S.sel.notes.size ? "the picked notes" : "every note";
    menu({ clientX: r.left, clientY: r.bottom + 4 }, [
      [`TIMING · ${some}`, null],
      ["Quantize starts  (Q)", () => quantizeNotes()], ["Quantize lengths", () => quantizeNotes(true)],
      ["Legato: each until the next", FN.legato], ["Fixed length: one grid step", FN.fixed],
      ["Trim overlaps (same pitch)", FN.overlaps], ["Humanize (±12 ms, ±8 velocity)", FN.humanize], ["Reverse", FN.reverse],
      ["VELOCITY", null],
      ["Louder (+10)", () => FN.vel(10)], ["Softer (−10)", () => FN.vel(-10)], ["Crescendo", () => FN.ramp(true)], ["Diminuendo", () => FN.ramp(false)], ["Set…", FN.velSet],
      ["PITCH", null],
      ["Up an octave  (Shift+↑)", () => FN.transpose(12)], ["Down an octave  (Shift+↓)", () => FN.transpose(-12)], ["Transpose…", FN.transposeAsk],
      ["SELECT", null],
      ["All  (Ctrl+A)", () => select("all")], ["Same pitch as the picked", () => select("pitch")], ["Invert", () => select("invert")], ["None", () => select("none")],
    ]);
  };

  // ------------------------------------------------------------ copy and paste
  let noteClip = null, clipClip = null;
  function copy(cut) {
    const c = rollClip();
    if (S.area === "roll" && c && S.sel.notes.size) {
      const ns = [...S.sel.notes].map((i) => c.notes[i]).filter(Boolean), from = Math.min(...ns.map((n) => n[1]));
      noteClip = { notes: ns.map((n) => [n[0], n[1] - from, n[2], n[3]]), from, span: Math.max(...ns.map((n) => n[1] + n[2])) - from };
      if (cut) { const gone = new Set(S.sel.notes); c.notes = c.notes.filter((_, i) => !gone.has(i)); S.sel.notes.clear(); scheduleSave(); drawRoll(); }
      toast(`${cut ? "Cut" : "Copied"} ${plural(ns.length, "note")}. Ctrl+V pastes them at the playhead.`, true); return;
    }
    if (cut) return;  // clips are cut with Delete; a copy is what Ctrl+V needs
    const ids = pickedClips(); if (!ids.length) return;
    clipClip = { ids, start: Math.min(...ids.map((id) => findClip(id)[1].start)) };
    toast(`Copied ${plural(ids.length, "clip")}. Move the playhead and Ctrl+V pastes them there.`, true);
  }
  async function paste() {
    const c = rollClip();
    if (S.area === "roll" && c && noteClip) {
      const inside = S.playhead >= c.start && S.playhead < c.start + c.length;
      const at = inside ? S.playhead - c.start : noteClip.from + noteClip.span;
      S.sel.notes.clear();
      for (const n of noteClip.notes) { c.notes.push([n[0], n[1] + at, n[2], n[3]]); S.sel.notes.add(c.notes.length - 1); }
      const end = at + noteClip.span; if (end > c.length) c.length = Math.ceil(end / bpb() - 1e-9) * bpb();  // the clip grows to hold them
      scheduleSave(); drawRoll(); return;
    }
    if (!clipClip) return;
    const ids = clipClip.ids.filter((id) => findClip(id)[1]);
    if (!ids.length) { toast("The copied clips are gone.", true); return; }
    const by = S.playhead - clipClip.start;
    if (Math.abs(by) < 1e-6) { toast("Move the playhead to where the copies go, then paste.", true); return; }
    const r = await act("clip_edit", { clip: one(ids), op: "copy", by }).catch(() => null);
    const made = r && (r.created || []).map((x) => (typeof x === "string" ? x : x.clip)).filter(Boolean);
    if (made && made.length) { S.sel.clip = made[made.length - 1]; S.sel.clips = new Set(made); renderAll(); }
  }

  // ------------------------------------------------------------ keys
  function splitAtPlayhead() {
    const at = S.playhead, under = (id) => { const c = findClip(id)[1]; return c && at > c.start + 1e-6 && at < c.start + c.length - 1e-6; };
    let ids = pickedClips().filter(under);
    if (!ids.length && !pickedClips().length) ids = S.doc.tracks.filter((t) => S.sel.tracks.has(t.id)).flatMap((t) => t.clips.map((c) => c.id)).filter(under);
    if (!ids.length) { toast("No picked clip crosses the playhead.", true); return; }
    quiet(act("clip_edit", { clip: one(ids), op: "split", at }));
  }
  document.addEventListener("keydown", (e) => {
    if (document.body.dataset.room !== "desk" || !S.doc || typing() || e.defaultPrevented || !$("#modal").classList.contains("hidden")) return;
    const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey, plain = !mod && !e.altKey && !e.shiftKey;
    const inRoll = S.area === "roll" && S.tab === "roll";
    if (plain && (ARR[e.key] || ROLL[e.key])) {
      if (inRoll) { if (ROLL[e.key]) setRollTool(ROLL[e.key]); } else if (ARR[e.key]) setTool(ARR[e.key]);
      e.preventDefault(); return;
    }
    if (plain && k === "q") { e.preventDefault(); inRoll && rollClip() ? quantizeNotes() : quantizeClips(); return; }
    if (e.altKey && !mod && k === "x") { e.preventDefault(); splitAtPlayhead(); return; }
    if (plain && (k === "g" || k === "m")) {
      const ids = pickedClips(); if (!ids.length) return;
      e.preventDefault();
      if (k === "g") quiet(act("clip_edit", { clip: one(ids), op: "glue" }, "Gluing…"));
      else quiet(act("clip_edit", { clip: one(ids), op: findClip(ids[ids.length - 1])[1].muted ? "unmute" : "mute" }));
      return;
    }
    if (plain && (k === "i" || k === "o")) { e.preventDefault(); setPunch(k === "i" ? "start" : "end"); return; }
    if (mod && !e.altKey && (k === "c" || k === "x")) { if (getSelection()?.toString()) return; e.preventDefault(); copy(k === "x"); return; }
    if (mod && !e.altKey && k === "v") { e.preventDefault(); paste(); }
  });

  return { cursor, rollCursor, quantizeClips, quantizeNotes, slice, setTool, setRollTool, sens: () => Q.sens };
})();

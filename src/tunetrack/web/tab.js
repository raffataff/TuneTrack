// The Desk's Tab panel: MIDI parts as guitar (or bass) tab, lined up with the song and following the playhead, so a
// part can be played or recorded on a real guitar. The fretting is the server's (api.guitar_tab / tab.py); this
// draws it. Parts come from a clip's or a track's right-click menu, or the panel's own + PART. Picking an
// empty audio track brings the tab up when a part is on it (that track is where the guitar gets recorded).
(() => {
  const panel = $("#panel-tab"), bar = $("#tabBar"), wrap = $("#tabWrap"), cv = $("#tabCv"), spacer = $("#tabSpace");
  const TUNINGS = { standard: "Standard E", drop_d: "Drop D", half_down: "E♭ standard", d_standard: "D standard", drop_c: "Drop C",
    dadgad: "DADGAD", open_g: "Open G", open_d: "Open D", seven: "7-string", bass: "Bass (4)", bass5: "Bass (5)" };
  const GUTTER = 30, TOP = 30, STR_H = 13, NAME_H = 17, GAP = 12;
  const T = { data: null, key: "", busy: false, zoom: 48, auto: false, err: "" };

  // what the panel shows, per project (kept in the browser, not in the song)
  const storeKey = () => "tt.tab:" + (S.path || "");
  function cfg() {
    let c = {};
    try { c = JSON.parse(localStorage.getItem(storeKey()) || "{}"); } catch { /* no storage */ }
    return { tracks: [], tuning: "standard", capo: 0, combine: false, follow: true, oct: {}, ...c };
  }
  function save(c) { try { localStorage.setItem(storeKey(), JSON.stringify(c)); } catch { /* no storage */ } T.key = ""; refresh(); }
  const midiTracks = () => (S.doc ? S.doc.tracks.filter((t) => t.kind === "midi") : []);
  const chosen = (c = cfg()) => c.tracks.filter((id) => midiTracks().some((t) => t.id === id));

  function add(id) {
    const c = cfg(); if (!c.tracks.includes(id)) c.tracks.push(id);
    save(c); show();
  }
  function show() { if (S.tab !== "tab") document.querySelector('#tabs button[data-tab="tab"]').click(); T.auto = false; }

  // ---- the bar above the tab
  function drawBar() {
    const c = cfg(), ids = chosen(c), parts = T.data?.parts || [];
    const info = (id) => {
      const p = parts.find((x) => x.track === id); if (!p) return "";
      const bits = [];
      if (p.octave) bits.push(`${p.octave > 0 ? "+" : ""}${p.octave} oct`);
      if (p.moved) bits.push(`${p.moved} folded`);
      if (p.dropped) bits.push(`${p.dropped} left out`);
      return bits.length ? ` <i>${bits.join(" · ")}</i>` : "";
    };
    const chip = (id) => {
      const t = S.doc.tracks.find((x) => x.id === id);
      return `<span class="tabChip" data-id="${esc(id)}" title="Click: octave and other choices for this part">${esc(t.name)}${c.combine ? "" : info(id)}<b data-x="${esc(id)}" title="Take this part off the tab">×</b></span>`;
    };
    const comb = c.combine && parts[0] ? info("combined") : "";
    bar.innerHTML = `<span class="legend">TAB</span>${ids.map(chip).join("")}${comb}
      <button class="mini" id="tabAdd" title="Add a MIDI part to the tab">+ PART</button>
      <span class="spacer"></span>
      <label class="field" title="How the instrument is tuned">TUNING <select id="tabTun">${Object.entries(TUNINGS).map(([k, v]) => `<option value="${k}"${k === c.tuning ? " selected" : ""}>${v}</option>`).join("")}</select></label>
      <label class="field" title="Capo: frets count from it">CAPO <select id="tabCapo">${Array.from({ length: 13 }, (_, i) => `<option value="${i}"${i === +c.capo ? " selected" : ""}>${i || "—"}</option>`).join("")}</select></label>
      <button class="mini${c.combine ? " on" : ""}" id="tabComb" title="Play the chosen parts together on one guitar: one tab with all their notes">COMBINE</button>
      <button class="mini${c.follow ? " on" : ""}" id="tabFollow" title="Scroll with the playhead while the song plays">FOLLOW</button>
      <button class="mini" id="tabCopy" title="Copy the tab as plain text (to print or paste)">COPY TEXT</button>`;
    bar.querySelectorAll(".tabChip").forEach((el) => el.onclick = (e) => {
      const id = el.dataset.id;
      if (e.target.dataset.x) { const c2 = cfg(); c2.tracks = c2.tracks.filter((x) => x !== id); save(c2); return; }
      partMenu(e, id);
    });
    bar.querySelector("#tabAdd").onclick = (e) => {
      const left = midiTracks().filter((t) => !ids.includes(t.id));
      menu(e, left.length ? left.map((t) => [t.name, () => add(t.id)]) : [["Every MIDI part is on the tab", null]]);
    };
    bar.querySelector("#tabTun").onchange = (e) => { const c2 = cfg(); c2.tuning = e.target.value; c2.oct = {}; save(c2); };
    bar.querySelector("#tabCapo").onchange = (e) => { const c2 = cfg(); c2.capo = +e.target.value; save(c2); };
    bar.querySelector("#tabComb").onclick = () => { const c2 = cfg(); c2.combine = !c2.combine; save(c2); };
    bar.querySelector("#tabFollow").onclick = () => { const c2 = cfg(); c2.follow = !c2.follow; save(c2); };
    bar.querySelector("#tabCopy").onclick = copyText;
  }
  function partMenu(e, id) {
    const c = cfg(), key = c.combine ? "combined" : id, cur = c.oct[key];
    const set = (v) => { const c2 = cfg(); if (v == null) delete c2.oct[key]; else c2.oct[key] = v; save(c2); };
    const p = (T.data?.parts || []).find((x) => x.track === key), now = p ? p.octave : 0;
    menu(e, [
      [`Octave: ${cur == null ? "fit (" + (now > 0 ? "+" : "") + now + ")" : (cur > 0 ? "+" : "") + cur}`, null],
      ["Octave up", () => set(now + 1)],
      ["Octave down", () => set(now - 1)],
      ["Fit the octave for me", () => set(null)],
      ["Show in piano roll", () => { const t = S.doc.tracks.find((x) => x.id === id); if (t) deskShow("roll", t.id); }],
    ]);
  }
  async function copyText() {
    try {
      const c = cfg(), ids = chosen(c);
      if (!ids.length) { toast("Add a part to the tab first."); return; }
      const r = await api("guitar_tab", args(c, true));
      await navigator.clipboard.writeText(r.text);
      toast("The tab is on the clipboard as text.", true);
    } catch (e) { toast(e.message); }
  }
  const args = (c, text = false) => ({ tracks: chosen(c), tuning: c.tuning, capo: +c.capo || 0, combine: !!c.combine, octaves: c.oct, text });

  // ---- data
  async function refresh() {
    if (S.tab !== "tab" || !S.doc) return;
    const c = cfg(), ids = chosen(c);
    const key = JSON.stringify([S.path, S.take, S.version, args(c)]);
    if (!ids.length) { T.data = null; T.key = key; drawBar(); draw(); return; }
    if (key === T.key || T.busy) { drawBar(); draw(); return; }
    T.busy = true;
    try { T.data = await api("guitar_tab", args(c)); T.err = ""; T.key = key; }
    catch (e) { T.err = e.message; T.key = key; }
    finally { T.busy = false; }
    drawBar(); draw();
    if (JSON.stringify([S.path, S.take, S.version, args(cfg())]) !== T.key) refresh();  // changed while it ran
  }

  // ---- drawing
  function layout(sy = 0) {
    const parts = T.data?.parts || [], n = T.data?.labels?.length || 6;
    let y = TOP + 4 - sy;
    return parts.map((p) => { const top = y + NAME_H; y = top + (n - 1) * STR_H + GAP + 8; return { p, top, n, bottom: top + (n - 1) * STR_H }; });
  }
  const strY = (L, s) => L.top + (L.n - 1 - s) * STR_H;  // the high string on top
  function contentW() {
    let e = S.doc ? songEnd() : 0;
    for (const p of T.data?.parts || []) for (const ev of p.events) for (const n of ev.notes) e = Math.max(e, ev.at + n.dur);
    return GUTTER + (Math.ceil(e / bpb()) + 2) * bpb() * T.zoom;
  }
  function draw() {
    if (S.tab !== "tab") return;
    // the canvas is the visible window (sticky in the scroller); the spacer under it gives the scrollbars their size
    const W = wrap.clientWidth, H = Math.max(40, wrap.clientHeight);
    const full = layout(0), contentH = full.length ? full[full.length - 1].bottom + GAP + 8 : H;
    spacer.style.width = contentW() + "px"; spacer.style.height = contentH + "px"; spacer.style.marginTop = -H + "px";
    const L = layout(wrap.scrollTop), sx = wrap.scrollLeft;
    const g = fitCanvas(cv, W, H);
    g.fillStyle = CV.bg; g.fillRect(0, 0, W, H);
    if (!S.doc) return;
    const X = (b) => GUTTER + b * T.zoom - sx, B = (x) => (x + sx - GUTTER) / T.zoom;
    const b0 = Math.max(0, B(GUTTER)), b1 = B(W), per = bpb();
    // bar numbers and chords, over the parts (drawn last, so the strings scroll under it)
    const ruler = () => {
      g.fillStyle = CV.bg; g.fillRect(0, 0, W, TOP);
      g.fillStyle = CV.ruler; g.fillRect(0, 0, W, TOP - 6);
      g.font = `10px ${MONO}`; g.textBaseline = "middle"; g.textAlign = "left";
      for (let bb = Math.floor(b0 / per) * per; bb <= b1; bb += per) {
        const x = X(bb); if (x < GUTTER - 1) continue;
        g.fillStyle = CV.tick; g.fillRect(x, 0, 1, TOP - 6);
        g.fillStyle = CV.rulerTxt; g.fillText(String(Math.round(bb / per) + 1), x + 3, 7);
      }
      g.font = `bold 10.5px ${UI_FONT}`;
      for (const ch of S.doc.chord_track || []) {
        const x = X(ch.at); if (x < GUTTER - 40 || x > W) continue;
        g.fillStyle = CV.vfd; g.fillText(ch.chord, Math.max(GUTTER + 2, x + 3), 18);
      }
    };
    if (!L.length) {
      ruler();
      g.fillStyle = "#9a978f"; g.font = `12px ${UI_FONT}`;
      g.fillText(T.err || (midiTracks().length ? "Right-click a MIDI clip or track and pick Guitar tab, or use + PART." : "There are no MIDI parts to make a tab from."), GUTTER + 10, TOP + 30);
      return;
    }
    const ph = S.playhead, labels = T.data.labels;
    for (const l of L) {
      const { p } = l;
      // bar and beat lines
      for (let bb = Math.floor(b0); bb <= b1; bb++) {
        const x = X(bb); if (x < GUTTER) continue;
        const isBar = Math.abs(bb / per - Math.round(bb / per)) < 1e-6;
        g.fillStyle = isBar ? "#55636f" : CV.beat;
        g.fillRect(x, l.top, 1, l.bottom - l.top);
      }
      g.fillStyle = "#3a4650";
      for (let s = 0; s < l.n; s++) g.fillRect(GUTTER, strY(l, s), W - GUTTER, 1);
      g.textBaseline = "middle"; g.textAlign = "center";
      let lastPos = null;
      for (const ev of p.events) {
        const x = X(ev.at), xe = Math.max(...ev.notes.map((n) => X(ev.at + n.dur)));
        if (ev.notes.some((n) => n.f > 0)) {
          if (ev.pos !== lastPos && x >= GUTTER - 4 && x < W) {
            g.font = `9px ${MONO}`; g.fillStyle = "#6f7b85"; g.textAlign = "left";
            g.fillText(`${ev.pos}fr`, x - 2, l.top - 9); g.textAlign = "center";
          }
          lastPos = ev.pos;
        }
        if (xe < GUTTER || x > W) continue;
        const on = ph >= ev.at - 1e-6;
        for (const n of ev.notes) {
          const y = strY(l, n.s), txt = String(n.f), tw = txt.length * 6.5 + 4;
          const sounding = on && ph < ev.at + n.dur;
          const col = n.moved ? "#c59cf0" : (sounding ? CV.marker : "#ebe8e1");
          // how long it rings
          g.fillStyle = sounding ? "rgba(255,178,36,.55)" : (n.moved ? "rgba(197,156,240,.3)" : "rgba(124,240,214,.22)");
          g.fillRect(x + tw / 2, y - 1, Math.max(0, X(ev.at + n.dur) - x - tw / 2 - 2), 3);
          g.fillStyle = sounding ? "#3b2a08" : CV.bg; g.fillRect(x - tw / 2 + 4, y - 6, tw, 12);
          g.fillStyle = col; g.font = `${sounding ? "bold " : ""}11px ${MONO}`;
          g.fillText(txt, x + 4, y + 0.5);
        }
        if (ev.dropped) { g.fillStyle = "#ec785e"; g.font = `9px ${MONO}`; g.fillText("+" + ev.dropped, x + 4, l.bottom + 9); }
      }
      g.textAlign = "left";
      // left gutter: the part and its strings
      g.fillStyle = CV.bg; g.fillRect(0, l.top - NAME_H, GUTTER, l.bottom - l.top + NAME_H + 8);
      g.font = `bold 10px ${UI_FONT}`; g.fillStyle = "#c8c5bd";
      g.fillText(p.name, 6, l.top - NAME_H + 5);
      g.font = `10px ${MONO}`; g.fillStyle = "#9a978f";
      for (let s = 0; s < l.n; s++) g.fillText(labels[s] || "", 8, strY(l, s) + 0.5);
      g.fillStyle = "#55636f"; g.fillRect(GUTTER - 3, l.top, 2, l.bottom - l.top + 1);
    }
    ruler();
    const x = X(ph);
    if (x >= GUTTER && x <= W) { g.fillStyle = CV.play; g.fillRect(x, 0, 1.5, H); }
  }
  // the playhead moved: follow it while playing
  function playhead() {
    if (S.tab !== "tab") return;
    if (cfg().follow && isPlaying()) {
      const x = GUTTER + S.playhead * T.zoom, W = wrap.clientWidth;
      if (x < wrap.scrollLeft + GUTTER || x > wrap.scrollLeft + W * 0.7) wrap.scrollLeft = Math.max(0, x - W * 0.25);
    }
    draw();
  }

  wrap.addEventListener("scroll", () => draw());
  wrap.addEventListener("wheel", (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    const r = wrap.getBoundingClientRect(), mx = e.clientX - r.left, b = (mx + wrap.scrollLeft - GUTTER) / T.zoom;
    T.zoom = Math.max(20, Math.min(160, T.zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
    spacer.style.width = contentW() + "px";
    wrap.scrollLeft = Math.max(0, GUTTER + b * T.zoom - mx); draw();
  }, { passive: false });
  cv.addEventListener("mousedown", (e) => {
    if (e.button !== 0 || !S.doc) return;
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left;
    if (x < GUTTER) return;
    setPlayhead(snapB((x + wrap.scrollLeft - GUTTER) / T.zoom, S.snap || 0.25));
    draw();
  });
  new ResizeObserver(() => draw()).observe(wrap);

  // Hooks from app.js
  window.TTTab = {
    render: refresh,
    playhead,
    // the "Guitar tab" item for a MIDI clip's or track's right-click menu
    menuItem: (t) => (t && t.kind === "midi" ? [["Guitar tab", () => add(t.id)]] : []),
    // the picked track changed: an audio track with nothing on it yet brings the tab up, when a part is on the tab to
    // play from (there is no waveform to show); any other track puts the editor back
    picked() {
      const t = S.sel.track && S.doc && S.doc.tracks.find((x) => x.id === S.sel.track);
      if (!t || S.sel.tracks.size > 1) return;
      const empty = t.kind === "audio" && !t.clips.length;
      if (empty && S.tab === "roll" && chosen().length) { show(); T.auto = true; }
      else if (!empty && S.tab === "tab" && T.auto) { document.querySelector('#tabs button[data-tab="roll"]').click(); T.auto = false; }
    },
    leftByHand() { T.auto = false; },
  };
})();

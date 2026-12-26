// The Desk's fittings around the tracks and the piano roll (which app.js draws): the panel under the tracks (its
// height, giving it the whole room, folding it away), the strip that shows the whole song, the wheel over the track
// headers, the header meters, what the editor says about itself, and the waveform editor for audio clips.
// Loaded after app.js and shares its globals (S, $, act, selClip, setZoom, drawArrangement, drawRoll, ...).
"use strict";

window.Desk = (() => {
  const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { /* no storage */ } return null; };
  const still = () => document.documentElement.dataset.motion === "off" || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const here = () => document.body.dataset.room === "desk";
  const desk = $("#desk"), bottom = $("#bottom"), grip = $("#deskGrip");
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  // ------------------------------------------------------------ the panel's height
  // Kept as a share of the room, so it stays in proportion when the window changes size. mode: "" (shared with the
  // tracks), "max" (the panel has the room) or "fold" (only its keys show).
  const USUAL = 0.44, LEAST = 180, TRACKS = 190;  // the least height either of them keeps
  const P = { share: clamp(+store("tt.deskBot") || USUAL, 0.1, 0.9), mode: "" };
  function room() {  // the height the tracks and the panel share
    const cs = getComputedStyle(desk), px = (k) => parseFloat(cs[k]) || 0;
    return desk.clientHeight - px("paddingTop") - px("paddingBottom") - 4 * px("rowGap") - $("#takeBar").offsetHeight - grip.offsetHeight - $("#keys").offsetHeight;
  }
  const most = (all) => Math.max(LEAST, all - TRACKS);
  function place() {
    const all = room(); if (all < 40) return;  // the room is not showing
    desk.style.setProperty("--bot", Math.round(clamp(P.share * all, LEAST, most(all))) + "px");
    desk.dataset.panel = P.mode;
    const max = $("#panelMax"), fold = $("#panelFold");
    max.classList.toggle("on", P.mode === "max"); max.setAttribute("aria-pressed", P.mode === "max");
    fold.classList.toggle("on", P.mode === "fold"); fold.setAttribute("aria-pressed", P.mode === "fold");
    max.querySelector("use").setAttribute("href", P.mode === "max" ? "#i-restore" : "#i-max");
    grip.setAttribute("aria-valuenow", P.mode === "max" ? 100 : P.mode === "fold" ? 0 : Math.round(P.share * 100));
  }
  function setMode(m) { P.mode = P.mode === m ? "" : m; place(); }
  const open = () => { if (P.mode === "fold") { P.mode = ""; place(); } };
  const setHeight = (h, all = room()) => { P.share = clamp(h, LEAST, most(all)) / all; P.mode = ""; place(); };
  const keep = () => store("tt.deskBot", P.share.toFixed(4));
  $("#panelMax").onclick = () => setMode("max");
  $("#panelFold").onclick = () => setMode("fold");
  $("#tabs").addEventListener("dblclick", (e) => { if (!e.target.closest("button, .seg")) setMode("max"); });
  grip.addEventListener("pointerdown", (e) => {
    if (e.button) return;
    e.preventDefault(); grip.focus({ preventScroll: true }); grip.setPointerCapture(e.pointerId); grip.classList.add("held");
    const y0 = e.clientY, h0 = bottom.offsetHeight, all = room(); let went = false;
    grip.onpointermove = (ev) => {
      if (!went && Math.abs(ev.clientY - y0) < 3) return;
      went = true; const h = h0 + y0 - ev.clientY;  // pushed most of the way, it folds or takes the room
      if (h < LEAST * 0.6) { P.mode = "fold"; place(); } else if (all - h < TRACKS * 0.5) { P.mode = "max"; place(); } else setHeight(h, all);
    };
    grip.onpointerup = grip.onpointercancel = () => { grip.onpointermove = grip.onpointerup = grip.onpointercancel = null; grip.classList.remove("held"); if (went) keep(); };
  });
  grip.addEventListener("dblclick", () => { P.share = USUAL; P.mode = ""; place(); keep(); });
  grip.addEventListener("keydown", (e) => {
    const by = { ArrowUp: 24, ArrowDown: -24, PageUp: 120, PageDown: -120 }[e.key];
    if (!by && e.key !== "Home") return;
    e.preventDefault(); e.stopPropagation();  // the desk's own arrow keys move notes
    if (by) setHeight(bottom.offsetHeight + by); else { P.share = USUAL; P.mode = ""; place(); }
    keep();
  });

  // ------------------------------------------------------------ what the editor shows
  const info = $("#rollInfo"), empty = $("#edEmpty"), panel = $("#panel-roll");
  let headKey = null;
  const many = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const bars = (beats) => { const n = beats / bpb(); return many(+n.toFixed(n < 10 && n % 1 ? 2 : 0), "bar"); };
  const inFront = () => S.doc && S.sel.track ? S.doc.tracks.find((t) => t.id === S.sel.track) : null;
  function readout(t, c) {
    if (!S.doc) return [];
    if (S.tab === "roll") {
      if (!c) return t ? [t.name] : [];
      const nm = c.name && c.name !== t.name ? c.name : null;
      if (c.kind === "midi") return [t.name, nm, bars(c.length), S.sel.notes.size ? `${S.sel.notes.size} of ${many(c.notes.length, "note")} picked` : many(c.notes.length, "note")];
      const k = clipLook(c), sec = beatToSec(c.start + c.length) - beatToSec(c.start);
      return [t.name, nm || (c.file || "").split("/").pop(), `${sec.toFixed(sec < 10 ? 2 : 1)} s`, Math.abs(k.gain) >= 0.05 ? fmtDb(k.gain) : null,
        (c.warp || []).length ? many(c.warp.length, "hit marker") : null, c.muted ? "muted" : null];
    }
    if (S.tab === "mixer") { const b = S.doc.tracks.filter(isBus).length; return [many(S.doc.tracks.length - b, "track"), b ? `${b} bus${b === 1 ? "" : "es"}` : null]; }
    if (S.tab === "inspector" && t) return [t.name, t.instrument ? soundName(t.instrument) : isBus(t) ? feedsOf(t) : null];
    return [S.doc.name];
  }
  function head() {
    const got = S.doc ? selClip() : [null, null], c = got[1], t = c ? got[0] : inFront();
    const ed = !c ? "none" : c.kind === "audio" ? "wave" : "roll", roll = S.tab === "roll";
    const read = readout(t, c).filter(Boolean), why = ed === "none" ? emptyFor(t) : "";
    const key = [S.tab, ed, t && t.kind, read.join("|"), why].join("\n"); if (key === headKey) return;
    headKey = key;
    $("#edTab").textContent = (t && t.kind === "audio") ? "Waveform" : "Piano roll";
    info.innerHTML = read.map((x, i) => i ? `<i>${esc(x)}</i>` : `<b>${esc(x)}</b>`).join(""); info.title = read.join(" · ");
    $("#rollTools").classList.toggle("hidden", !roll || ed !== "roll");
    $("#waveTools").classList.toggle("hidden", !roll || ed !== "wave");
    $("#edZoom").classList.toggle("hidden", !roll || ed === "none");
    panel.dataset.ed = ed; if (empty.innerHTML !== why) empty.innerHTML = why;
  }
  // with no clip to show: what this track is, and the next thing to do with it
  function emptyFor(t) {
    const say = (title, text, keys = "") => `<div class="edCard"><b>${title}</b><p>${text}</p>${keys ? `<div class="edKeys">${keys}</div>` : ""}</div>`;
    const key = (what, label, id = "") => `<button class="key" data-ed-do="${what}" data-id="${esc(id)}">${label}</button>`;
    if (!S.doc) return say("No project open", "Open one from its name at the top.");
    if (S.sel.tracks.size > 1) return say(`${S.sel.tracks.size} tracks picked`, "Click one of them to open its notes or its waveform here.");
    if (!t) return say("Nothing picked", "Click a track or a clip: its notes, or its waveform, open here.");
    const name = esc(t.name), i = S.doc.tracks.indexOf(t);
    if (isBus(t)) {
      const at = (x) => x === t.id || x === t.name;
      const from = S.doc.tracks.filter((x) => x.id !== t.id && (at(x.output_id || x.output) || (x.sends || []).some((s) => at(s.id || s.to))));
      return say(`${name} is a bus`, from.length ? "It has no clips of its own: these play through it." : "It has no clips, and nothing plays through it yet. Send a track to it from the mixer.",
        from.map((x) => `<button class="edFeed" data-ed-do="track" data-id="${esc(x.id)}" style="--c:${trackColor(x, S.doc.tracks.indexOf(x))}">${esc(x.name)}</button>`).join("") + key("inspector", "Its effects") + key("mix", "Open in Mix", t.id));
    }
    if (t.kind === "output") {
      const kit = S.doc.tracks.find((k) => k.id === (t.feed?.id || t.feed?.track));
      return say(`${name} plays one part of ${kit ? esc(kit.name) : "a drum kit"}`, "Its notes are on the kit's own track.", (kit ? key("track", `Show ${esc(kit.name)}`, kit.id) : "") + key("mix", "Open in Mix", t.id));
    }
    if (t.kind === "audio") return say(`Nothing recorded on ${name} yet`, "Choose its input on the track, switch LIVE on, press R on it and record. The waveform shows here.");
    return `<div class="edCard" style="--c:${trackColor(t, i)}"><b>No notes on ${name} yet</b><p>Start a clip at the playhead, or drag one out on its lane with the pencil.</p><div class="edKeys">${key("clip", "New 4-bar clip", t.id)}</div></div>`;
  }
  empty.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-ed-do]"); if (!b) return;
    const id = b.dataset.id, what = b.dataset.edDo;
    if (what === "track") { pickTrack(id); revealLane(id); }
    else if (what === "inspector") document.querySelector('#tabs button[data-tab="inspector"]').click();
    else if (what === "mix") window.Studio?.room("mix");
    else if (what === "clip") {
      const r = await act("clip_create", { track: id, start: floorB(S.playhead, bpb()), length: 4 * bpb() }).catch(() => null);
      if (r) { S.sel.clip = r.clip; focusRoll(); renderAll(); }
    }
  });
  document.querySelectorAll("#edZoom [data-ez]").forEach((b) => b.onclick = () => {
    const wave = selClip()[1]?.kind === "audio", how = b.dataset.ez, k = how === "in" ? 1.4 : 1 / 1.4;
    if (how === "fit") fitClip(); else if (wave) Wave.setZoom(Wave.zoom() * k); else setRollZoom(S.rollZoom * k);
  });
  const fitClip = () => { if (selClip()[1]?.kind === "audio") Wave.fit(); else fitRoll(); };

  // ------------------------------------------------------------ the header meters
  // Two columns a track, from the engine's peaks while LIVE plays; dark without it.
  const LV = new Map(); let mTimer = 0;
  function meters() {
    clearTimeout(mTimer);
    if (!here()) return;
    const st = S.eng.st || {}, now = performance.now(), on = liveMode() && !!st.on && !st.audition && now - S.eng.at < 500;
    let lit = false;
    document.querySelectorAll("#trackHeaders .tm").forEach((m) => {
      let s = LV.get(m.dataset.m); if (!s) LV.set(m.dataset.m, s = { v: [0, 0], at: now });
      const pk = on && st.peaks ? st.peaks[m.dataset.m] : 0, a = Array.isArray(pk) ? pk : [pk, pk], fall = Math.min(0.25, (now - s.at) / 1000) * 70; s.at = now;
      for (let k = 0; k < 2; k++) {
        s.v[k] = Math.max(peakPct(a[k] ?? a[0] ?? 0), s.v[k] - fall); if (s.v[k] > 0.5) lit = true;
        m.children[k].style.setProperty("--v", s.v[k].toFixed(1) + "%");
      }
    });
    if (lit) mTimer = setTimeout(meters, 90);  // let them fall when the frames stop
  }

  // ------------------------------------------------------------ the whole song
  // Every track as thin lines of its colour, the sections, the loop and the playhead; the lit window is what the lanes
  // above show. What does not move is kept on a canvas of its own, drawn again when the song or the size changes.
  const over = $("#overview"), overCv = $("#overCv"), still0 = document.createElement("canvas");
  const O = { key: "", doc: null, span: 1, drag: null, back: null };
  const zoomedOut = () => S.zoom <= fitZoom() * 1.01 && lanesWrap.scrollLeft < 2;
  function overview() {
    const W = over.clientWidth, H = over.clientHeight; if (W < 10 || H < 10) return;
    const g = fitCanvas(overCv, W, H);
    if (!S.doc) { g.clearRect(0, 0, W, H); return; }
    const vw = lanesWrap.clientWidth, b0 = lanesWrap.scrollLeft / S.zoom, b1 = b0 + vw / S.zoom;
    if (!O.drag) O.span = Math.max(songEnd(), bpb(), b1);  // it holds still under a drag
    const k = W / O.span, sel = [...S.sel.tracks].join();
    const key = [W, H, O.span, devicePixelRatio, sel, LEGEND].join("|");
    if (key !== O.key || O.doc !== S.doc) { O.key = key; O.doc = S.doc; song(fitCanvas(still0, W, H), W, H, k); }
    g.drawImage(still0, 0, 0, W, H);
    let x0 = b0 * k, x1 = Math.min(W, b1 * k); if (x1 - x0 < 16) { const m = (x0 + x1) / 2; x0 = clamp(m - 8, 0, W - 16); x1 = x0 + 16; }
    O.win = [x0, x1];
    g.fillStyle = "rgba(4,8,12,.46)"; g.fillRect(0, 0, x0, H); g.fillRect(x1, 0, W - x1, H);
    g.fillStyle = "rgba(255,196,92,.07)"; g.fillRect(x0, 0, x1 - x0, H);
    g.strokeStyle = CV.marker; g.globalAlpha = O.drag ? 1 : 0.75; g.lineWidth = 1; rrect(g, x0 + 0.5, 0.5, x1 - x0 - 1, H - 1, 3); g.stroke();
    g.fillStyle = CV.marker; for (const x of [x0, x1 - 3]) { rrect(g, x, H / 2 - 7, 3, 14, 1.5); g.fill(); } g.globalAlpha = 1;
    const px = S.playhead * k; g.fillStyle = "rgba(255,85,69,.25)"; g.fillRect(px - 1.5, 0, 4, H); g.fillStyle = CV.play; g.fillRect(px, 0, 1.25, H);
    over.setAttribute("aria-valuenow", Math.round(b0 / O.span * 100));
    const fit = $("#zFit"), all = zoomedOut(); if (fit.classList.contains("on") !== all) { fit.classList.toggle("on", all); fit.setAttribute("aria-pressed", all); }
  }
  function song(g, W, H, k) {
    g.fillStyle = "#060b10"; g.fillRect(0, 0, W, H);
    const ms = [...S.doc.markers].sort((a, b) => a.at - b.at), top = ms.length ? 12 : 3, end = songEnd();
    if (S.doc.loop) { g.fillStyle = "rgba(79,220,132,.5)"; g.fillRect(S.doc.loop.start * k, H - 2, (S.doc.loop.end - S.doc.loop.start) * k, 2); }
    g.font = `600 8.5px ${LEGEND}`; g.textBaseline = "middle";
    ms.forEach((m, i) => {
      const x = Math.round(m.at * k), w = ((ms[i + 1] ? ms[i + 1].at : end) - m.at) * k;
      if (i % 2 === 0) { g.fillStyle = "rgba(173,199,220,.045)"; g.fillRect(x, 0, w, H); }
      g.fillStyle = "rgba(255,178,36,.55)"; g.fillRect(x, 0, 1, H);
      const s = String(m.name).toUpperCase();
      if (w > 20) { g.save(); g.beginPath(); g.rect(x, 0, w - 2, 12); g.clip(); g.fillStyle = "#c99a48"; g.fillText(s, x + 4, 6.5); g.restore(); }
    });
    const ts = rowOrder().filter((i) => !isBus(S.doc.tracks[i]) && S.doc.tracks[i].clips.length), rowH = (H - top - 4) / Math.max(1, ts.length), h = clamp(rowH - 0.6, 1, 6);
    ts.forEach((i, r) => {
      const t = S.doc.tracks[i], picked = S.sel.tracks.has(t.id);
      g.fillStyle = trackColor(t, i);
      for (const c of t.clips) { g.globalAlpha = c.muted || t.mute ? 0.22 : picked || !S.sel.tracks.size ? 1 : 0.62; g.fillRect(c.start * k, top + r * rowH, Math.max(1.5, c.length * k - 1), h); }
    });
    g.globalAlpha = 1; g.textBaseline = "alphabetic";
  }
  // the whole song in the window; again: back to where it was
  function fit() {
    if (!S.doc) return;
    if (zoomedOut()) { const b = O.back || { zoom: 22, beat: Math.max(0, S.playhead - 4 * bpb()) }; setZoom(b.zoom, b.beat, 0); }
    else { O.back = { zoom: S.zoom, beat: lanesWrap.scrollLeft / S.zoom }; setZoom(fitZoom(), 0, 0); }
  }
  $("#zFit").onclick = fit; $("#zIn").onclick = () => setZoom(S.zoom * 1.5); $("#zOut").onclick = () => setZoom(S.zoom / 1.5);
  const overPart = (x) => { const [a, b] = O.win || [0, 0]; return Math.abs(x - a) <= 6 ? "l" : Math.abs(x - b) <= 6 ? "r" : x > a && x < b ? "body" : null; };
  over.addEventListener("pointerdown", (e) => {
    if (e.button || !S.doc) return;
    e.preventDefault(); over.focus({ preventScroll: true }); over.setPointerCapture(e.pointerId); halt();
    const r = over.getBoundingClientRect(), k = r.width / O.span, vw = lanesWrap.clientWidth, x0 = e.clientX - r.left;
    let part = overPart(x0); O.drag = true;
    if (!part) { part = "body"; lanesWrap.scrollLeft = (x0 / k) * S.zoom - vw / 2; }  // elsewhere: the window comes here
    const from = lanesWrap.scrollLeft / S.zoom, to = from + vw / S.zoom;
    over.onpointermove = (ev) => {
      const by = (ev.clientX - r.left - x0) / k;
      if (part === "body") lanesWrap.scrollLeft = (from + by) * S.zoom;
      else if (part === "r") setZoom(vw / Math.max(0.5, to + by - from), from, 0);
      else setZoom(vw / Math.max(0.5, to - Math.max(0, from + by)), to, vw);
    };
    over.onpointerup = over.onpointercancel = () => { over.onpointerup = over.onpointercancel = over.onpointermove = null; O.drag = null; overview(); };
    overview();
  });
  over.addEventListener("pointermove", (e) => { if (!O.drag) over.style.cursor = { l: "ew-resize", r: "ew-resize", body: "grab" }[overPart(e.offsetX)] || "pointer"; });
  over.addEventListener("dblclick", fit);
  over.addEventListener("keydown", (e) => {
    const w = lanesWrap.clientWidth, to = { ArrowLeft: -w / 4, ArrowRight: w / 4, PageUp: -w, PageDown: w }[e.key];
    if (to) lanesWrap.scrollLeft += to; else if (e.key === "Home") lanesWrap.scrollLeft = 0; else if (e.key === "End") lanesWrap.scrollLeft = songEnd() * S.zoom - w * 0.8;
    else if (e.key === "+" || e.key === "=") setZoom(S.zoom * 1.25); else if (e.key === "-") setZoom(S.zoom / 1.25); else return;
    e.preventDefault(); e.stopPropagation();
  });

  // ------------------------------------------------------------ the wheel beside the lanes
  // Over the headers it scrolls the tracks as it does over the lanes; over the ruler, the chords, the picture and the
  // whole-song strip it goes along the song. Shift swaps them, Ctrl zooms. A mouse wheel's steps are eased.
  const G = { x: 0, y: 0, raf: 0 };
  const halt = () => { cancelAnimationFrame(G.raf); G.raf = 0; };
  function glide(dx, dy) {
    const W = lanesWrap, mx = W.scrollWidth - W.clientWidth, my = W.scrollHeight - W.clientHeight;
    if (still() || Math.max(Math.abs(dx), Math.abs(dy)) < 40) { halt(); W.scrollLeft += dx; W.scrollTop += dy; return; }  // a touchpad glides by itself
    if (!G.raf) { G.x = W.scrollLeft; G.y = W.scrollTop; }
    G.x = clamp(G.x + dx, 0, mx); G.y = clamp(G.y + dy, 0, my);
    if (G.raf) return;
    const go = () => {
      const ex = G.x - W.scrollLeft, ey = G.y - W.scrollTop;
      if (Math.abs(ex) < 1.5 && Math.abs(ey) < 1.5) { W.scrollLeft = G.x; W.scrollTop = G.y; G.raf = 0; return; }
      const part = (d) => (Math.abs(d) < 1.5 ? d : Math.sign(d) * Math.max(1, Math.abs(d) * 0.28));
      if (ex) W.scrollLeft += part(ex); if (ey) W.scrollTop += part(ey);
      G.raf = requestAnimationFrame(go);
    };
    G.raf = requestAnimationFrame(go);
  }
  function wheel(el, along) {
    el.addEventListener("wheel", (e) => {
      if (!S.doc) return; e.preventDefault();
      if (e.ctrlKey) {
        const px = along && el !== over ? e.clientX - el.getBoundingClientRect().left : null;
        setZoom(S.zoom * wheelZoom(e), px === null ? null : (lanesWrap.scrollLeft + px) / S.zoom, px); return;
      }
      const u = e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? lanesWrap.clientHeight : 1; let dx = e.deltaX * u, dy = e.deltaY * u;
      if (along !== e.shiftKey && !dx) { dx = dy; dy = 0; } else if (along && e.shiftKey && !dy) { dy = dx; dx = 0; }
      glide(dx, dy);
    }, { passive: false });
  }
  wheel($("#headers"), false); wheel($("#ruler"), true); wheel($("#chordLane"), true); wheel($("#picLane"), true); wheel(over, true);
  lanesWrap.addEventListener("wheel", halt, { passive: true }); lanesWrap.addEventListener("pointerdown", halt);
  // the Mixer tab: the wheel goes along the strips
  $("#mixer").addEventListener("wheel", (e) => {
    const chs = $("#mixer .chs"); if (!chs || e.ctrlKey || e.deltaX || chs.scrollWidth <= chs.clientWidth) return;
    e.preventDefault(); chs.scrollLeft += e.deltaY * (e.deltaMode ? 33 : 1);
  }, { passive: false });

  // ------------------------------------------------------------ keys, and drawing again when a size changes
  document.addEventListener("keydown", (e) => {
    const a = document.activeElement;
    if (!here() || !S.doc || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || !$("#modal").classList.contains("hidden")
      || (a && (["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName) || a.isContentEditable))) return;
    const k = e.key.toLowerCase(); if (k !== "f" && k !== "b") return;
    e.preventDefault();
    if (k === "b") setMode(e.shiftKey ? "fold" : "max"); else if (!e.shiftKey) fit(); else if (S.tab === "roll") { open(); fitClip(); }
  });
  const seen = new ResizeObserver((all) => {
    if (!here()) return;
    if (all.some((x) => x.target === desk || x.target.id === "takeBar" || x.target.id === "keys")) place();
    if (all.some((x) => x.target === lanesWrap || x.target === over)) { drawArrangement(); overview(); }
    if (all.some((x) => x.target.id === "rollWrap" || x.target.id === "waveWrap")) {
      const h = rollWrap.clientHeight, c = selClip()[1];  // the notes in the middle of the roll stay in the middle
      if (h && c?.kind === "midi" && h !== rolled.h) { if (c.id !== rolled.id) centreRoll(c); else { sizeRoll(c); rollWrap.scrollTop = rolled.top + (rolled.h - h) / 2; } }
      drawRoll(); roll0();
    }
  });
  const rolled = { id: null, h: 0, top: 0 };  // the roll as it was before the size changed
  function roll0() { const h = rollWrap.clientHeight; if (h) Object.assign(rolled, { id: selClip()[1]?.id, h, top: rollWrap.scrollTop }); }
  $("#rollWrap").addEventListener("scroll", () => { if (rollWrap.clientHeight === rolled.h || selClip()[1]?.id !== rolled.id) roll0(); });
  [desk, $("#takeBar"), $("#keys"), lanesWrap, over, $("#rollWrap"), $("#waveWrap")].forEach((x) => seen.observe(x));

  return { open, head, meters, overview, fit, setMode };
})();

// ---------------------------------------------------------------- the waveform editor
// An audio clip in the panel, where a MIDI clip has its piano roll: the waveform at any zoom with a dB scale, the
// fades (the squares along the top), the volume (the readout in the middle of the top: drag it up or down) and the hit
// markers along the bottom edge (warp.js). A click or drag in it moves the playhead. The clip's x is its beat times
// the zoom, as on the lanes, so the lanes' own drawing and drags (warp.js, tracking.js, app.js) serve here too.
window.Wave = (() => {
  const wrap = $("#waveWrap"), cv = $("#waveCv"), space = $("#waveSpace");
  const V = { zoom: 40, amp: 1, shown: null, hover: null, pill: null };
  const TOP = 20, FOOT = 13, Y = 4;  // the strip the handles have, the strip the markers have, the edge round the clip
  const clip = () => { const [t, c] = S.doc ? selClip() : [null, null]; return c?.kind === "audio" ? [t, c] : [null, null]; };
  const room = () => wrap.clientWidth - KEYW;
  const least = (c) => Math.max(0.01, (room() - 12) / Math.max(1e-6, c.length));
  function size(c) { space.style.width = Math.max(wrap.clientWidth, Math.ceil(KEYW + c.length * V.zoom + 12)) + "px"; }
  function setZoom(z, px = KEYW + room() / 2) {
    const [, c] = clip(); if (!c) return;
    const beat = (wrap.scrollLeft + px - KEYW) / V.zoom;
    V.zoom = Math.max(least(c), Math.min(4000, z)); size(c); wrap.scrollLeft = beat * V.zoom - (px - KEYW); drawRoll();
  }
  function fit() { const [, c] = clip(); if (!c) return; V.zoom = least(c); V.amp = 1; size(c); wrap.scrollLeft = 0; drawRoll(); }
  const pillText = (c) => { const v = clipLook(c).gain; return Math.abs(v) < 0.05 ? "0.0 dB" : fmtDb(v); };

  function draw() {
    if (S.tab !== "roll") return;
    const [t, c] = clip(); if (!c) return;
    const vw = wrap.clientWidth, vh = wrap.clientHeight; if (vw < KEYW + 20 || vh < 30) return;
    if (V.shown !== c.id) { V.shown = c.id; V.zoom = least(c); V.amp = 1; size(c); wrap.scrollLeft = 0; V.hover = null; }
    if (V.zoom < least(c)) V.zoom = least(c);
    size(c);
    if (isPlaying() && !S.drag) {  // a page further when the playhead runs off the right edge
      const x = (S.playhead - c.start) * V.zoom - wrap.scrollLeft; if (x > room() - 24 && x < room() + 40) wrap.scrollLeft += x - 40;
    }
    const g = fitCanvas(cv, vw, vh), sx = wrap.scrollLeft, z = V.zoom, col = trackColor(t, S.doc.tracks.indexOf(t)), look = clipLook(c);
    const x = c.start * z, w = c.length * z, from = x + sx, W = from + room(), ch = vh - 2 * Y, top = Y + TOP, h = Math.max(4, ch - TOP - FOOT), mid = top + h / 2;
    g.fillStyle = CV.bg; g.fillRect(0, 0, vw, vh);
    g.save(); g.beginPath(); g.rect(KEYW, 0, vw - KEYW, vh); g.clip(); g.translate(KEYW - from, 0);
    // the clip's own ground, then the grid over it
    rrect(g, x, Y, w, ch, 4); g.fillStyle = "#070c11"; g.fill(); g.fillStyle = col; g.globalAlpha = 0.07; g.fill();
    g.globalAlpha = 0.2; rrect(g, x, Y, w, TOP - 4, [4, 4, 0, 0]); g.fill(); g.globalAlpha = 1;
    let step = S.snap > 0 && S.snap * z >= 7 ? S.snap : 1; while (step * z < 7) step *= 2;
    for (let b = Math.ceil(Math.max(c.start, from / z) / step) * step; b <= Math.min(c.start + c.length, W / z); b += step) {
      const bar = Math.abs(b / bpb() - Math.round(b / bpb())) < 1e-6, beat = Math.abs(b - Math.round(b)) < 1e-6;
      g.fillStyle = bar ? "rgba(173,199,220,.2)" : beat ? "rgba(173,199,220,.1)" : "rgba(173,199,220,.045)"; g.fillRect(Math.round(b * z), Y + TOP - 4, 1, ch - TOP + 4);
    }
    const lines = [0, -6, -12, -24].map((db) => [db, h / 2 * Math.pow(10, db / 20) * V.amp]).filter(([, a]) => a <= h / 2 + 0.5);
    for (const [, a] of lines) { g.fillStyle = "rgba(173,199,220,.07)"; g.fillRect(from, Math.round(mid - a), room(), 1); g.fillRect(from, Math.round(mid + a), room(), 1); }
    // the waveform, brighter toward its middle; turned up or down as the clip's volume is
    const shade = g.createLinearGradient(0, top, 0, top + h);
    [[0, "62%, #0b1219"], [0.5, "80%, white"], [1, "62%, #0b1219"]].forEach(([at, mix]) => shade.addColorStop(at, `color-mix(in srgb, ${col} ${mix})`));
    g.globalAlpha = c.muted ? 0.35 : 1;
    const drawn = window.Tracking?.wave(g, c, x, w, top, h, col, { zoom: z, sx: from, vw: room(), gain: Math.pow(10, look.gain / 20) * V.amp, fill: shade });
    g.globalAlpha = 1; g.fillStyle = "rgba(255,255,255,.14)"; g.fillRect(Math.max(x, from), Math.round(mid), Math.min(x + w, W) - Math.max(x, from), 1);
    if (!drawn) { g.fillStyle = "#7b8893"; g.font = `12px ${UI_FONT}`; g.textAlign = "center"; g.fillText("Reading the sound…", from + room() / 2, mid - 8); g.textAlign = "left"; }
    const [fi, fo] = fadeBeats(c, look.fi, look.fo), bot = top + h, fx = x + fi * z, ox = x + w - fo * z;
    g.fillStyle = "rgba(4,7,10,.6)"; g.strokeStyle = "#eef6ff"; g.lineWidth = 1.25;
    if (fi > 0) { g.beginPath(); g.moveTo(x, top); g.lineTo(fx, top); g.lineTo(x, bot); g.closePath(); g.fill(); g.beginPath(); g.moveTo(x, bot); g.lineTo(fx, top); g.stroke(); }
    if (fo > 0) { g.beginPath(); g.moveTo(x + w, top); g.lineTo(ox, top); g.lineTo(x + w, bot); g.closePath(); g.fill(); g.beginPath(); g.moveTo(ox, top); g.lineTo(x + w, bot); g.stroke(); }
    g.lineWidth = 1; window.Warp?.draw(g, c, x, w, Y, ch, true, top, z, V.hover);
    rrect(g, x + 0.5, Y + 0.5, w - 1, ch - 1, 4); g.strokeStyle = col; g.globalAlpha = 0.8; g.stroke(); g.globalAlpha = 1;
    // the handles: the two fades, and the volume in the middle of what shows
    const hot = (zone, on) => (S.drag ? on : V.hover?.zone === zone), d = S.drag && S.drag.clip === c ? S.drag : null;
    const knob = (kx, on) => { rrect(g, kx - 4.5, Y + 4, 9, 9, 2); g.fillStyle = on ? CV.marker : "#eef6ff"; g.fill(); g.strokeStyle = "#05080b"; g.stroke(); };
    knob(Math.max(x + 7, fx), hot("fin", d?.kind === "fade" && d.which === "in")); knob(Math.min(x + w - 7, ox), hot("fout", d?.kind === "fade" && d.which === "out"));
    const txt = pillText(c), on = hot("gain", d?.kind === "gain"); g.font = `600 10px ${MONO}`; const tw = g.measureText(txt).width + 26;
    const l = Math.max(x, from), r = Math.min(x + w, W), cx = (l + r) / 2; V.pill = null;
    if (r - l > tw + 40) {
      V.pill = [cx - tw / 2, cx + tw / 2];
      rrect(g, cx - tw / 2, Y + 1.5, tw, 14, 3); g.fillStyle = "#04080b"; g.fill(); g.strokeStyle = on ? CV.marker : "rgba(238,246,255,.35)"; g.stroke();
      g.fillStyle = on ? CV.marker : "#eef6ff"; g.fillText(txt, cx - tw / 2 + 18, Y + 12);
      g.beginPath(); g.moveTo(cx - tw / 2 + 9, Y + 4); g.lineTo(cx - tw / 2 + 12.5, Y + 7.5); g.lineTo(cx - tw / 2 + 5.5, Y + 7.5); g.closePath(); g.moveTo(cx - tw / 2 + 9, Y + 13); g.lineTo(cx - tw / 2 + 12.5, Y + 9.5); g.lineTo(cx - tw / 2 + 5.5, Y + 9.5); g.closePath(); g.fill();
    }
    if (d?.kind === "fade") {
      const s = `${Math.round(d.val * 1000)} ms`, at = d.which === "in" ? fx : ox, sw = g.measureText(s).width + 10, tx = Math.max(l + 2, Math.min(r - sw - 2, d.which === "in" ? at + 10 : at - sw - 10));
      rrect(g, tx, Y + 1.5, sw, 14, 3); g.fillStyle = "#04080b"; g.fill(); g.fillStyle = CV.marker; g.fillText(s, tx + 5, Y + 12);
    }
    const ph = Math.round(S.playhead * z);
    if (S.playhead >= c.start && S.playhead <= c.start + c.length) { g.fillStyle = "rgba(255,85,69,.2)"; g.fillRect(ph - 1.5, 0, 4, vh); g.fillStyle = CV.play; g.fillRect(ph, 0, 1.25, vh); }
    g.restore();
    // the dB scale
    g.fillStyle = "#0b1117"; g.fillRect(0, 0, KEYW, vh); g.fillStyle = CV.phrase; g.fillRect(KEYW - 1, 0, 1, vh);
    g.font = `9px ${MONO}`; g.textAlign = "right"; g.textBaseline = "middle"; let last = -99;
    for (const [db, a] of lines) for (const y of a > 8 ? [mid - a, mid + a] : []) {
      if (y < mid && y - last < 11) continue; if (y < mid) last = y;
      if (y > mid && lines.some(([o, b]) => o > db && b > a && b - a < 11)) continue;
      g.fillStyle = "#93a0ab"; g.fillText(db ? "−" + -db : "0", KEYW - 12, y); g.fillStyle = CV.tick; g.fillRect(KEYW - 8, Math.round(y), 7, 1);
    }
    g.fillStyle = "#5f6d78"; g.fillText("dB", KEYW - 12, mid); g.textAlign = "left"; g.textBaseline = "alphabetic";
    drawRollRuler(c, z, sx, vw);
  }

  // What is under the pointer, as laneHit says it of the lanes: fin/fout the fades, gain the volume, warp the markers.
  function hit(e) {
    const [t, c] = clip(); if (!c) return null;
    const b = wrap.getBoundingClientRect(), px = e.clientX - b.left, y = e.clientY - b.top, z = V.zoom, x = px - KEYW + wrap.scrollLeft + c.start * z, beat = x / z;
    let zone = px < KEYW ? "scale" : "body", mark = -1; const x0 = c.start * z, x1 = x0 + c.length * z;
    if (zone === "body" && y < Y + TOP - 2) {
      const [fi, fo] = fadeBeats(c), fx = Math.max(x0 + 7, x0 + fi * z), ox = Math.min(x1 - 7, x1 - fo * z);
      if (Math.abs(x - fx) <= 8) zone = "fin"; else if (Math.abs(x - ox) <= 8) zone = "fout"; else if (V.pill && x >= V.pill[0] && x <= V.pill[1]) zone = "gain";
    } else if (zone === "body" && y > wrap.clientHeight - Y - FOOT && x > x0 && x < x1) { zone = "warp"; mark = Warp.near(c, x, z); }
    return { t, clip: c, x, y, beat, zone, mark, hit };
  }
  const seek = (e) => { const h = hit(e); if (!h) return; const c = h.clip; setPlayhead(Math.max(c.start, Math.min(c.start + c.length, e.altKey ? h.beat : snapB(h.beat)))); };
  cv.addEventListener("mousedown", (e) => {
    const h = hit(e); if (!h || e.button || h.zone === "scale") return;
    S.area = "roll"; const c = h.clip;
    if (S.sel.clip !== c.id) { S.sel.clip = c.id; S.sel.track = h.t.id; renderAll(); }  // what Q, M and the rest act on
    if (h.zone === "warp") { Warp.down(e, h); return; }
    if (h.zone === "gain") { const v = c.gain_db || 0; S.drag = { kind: "gain", clip: c, y0: e.clientY, g0: v, val: v, moved: false }; drawRoll(); return; }
    if (h.zone === "body") { S.drag = { kind: "wave" }; seek(e); return; }
    const [fi, fo] = fadeBeats(c), inn = h.zone === "fin";
    S.drag = { kind: "fade", which: inn ? "in" : "out", clip: c, val: (inn ? c.fade_in : c.fade_out) || 0, grab: h.beat - (inn ? c.start + fi : c.start + c.length - fo), moved: false, hit }; drawRoll();
  });
  cv.addEventListener("mousemove", (e) => {
    if (S.drag) return;
    const h = hit(e); if (!h) return;
    cv.style.cursor = { fin: "ew-resize", fout: "ew-resize", gain: "ns-resize", warp: h.mark >= 0 ? "ew-resize" : "copy", scale: "default" }[h.zone] || "text";
    const was = V.hover, hv = { clip: h.clip.id, zone: h.zone, mark: h.mark, at: h.beat };
    V.hover = hv; if (!was || was.zone !== hv.zone || was.mark !== hv.mark || hv.zone === "warp") draw();
  });
  cv.addEventListener("mouseleave", () => { if (V.hover) { V.hover = null; if (!S.drag) draw(); } });
  cv.addEventListener("dblclick", (e) => {  // a marker: take it away; a fade or the volume: back to none
    const h = hit(e); if (!h) return; const id = h.clip.id;
    if (h.zone === "warp" && h.mark >= 0) Warp.remove(h.clip, h.mark);
    else if (h.zone === "gain") quiet(act("clip_edit", { clip: id, op: "gain", gain_db: 0 }));
    else if (h.zone === "fin" || h.zone === "fout") quiet(act("clip_edit", { clip: id, op: "fade", [h.zone === "fin" ? "fade_in" : "fade_out"]: 0 }));
  });
  const findHits = (c) => quiet(act("clip_edit", { clip: c.id, op: "warp", markers: "hits", sensitivity: (window.Tools?.sens?.() ?? 50) / 100 }, "Finding the hits…"));
  cv.addEventListener("contextmenu", (e) => {
    e.preventDefault(); const h = hit(e); if (!h) return; const c = h.clip;
    if (S.sel.clip !== c.id) { S.sel.clip = c.id; renderAll(); }
    menu(e, [...Warp.menu(c, h), ["Find hit markers", () => findHits(c)],
      ...((c.warp || []).length ? [["Clear hit markers (play as recorded)", () => quiet(act("clip_edit", { clip: c.id, op: "warp", markers: [] }))]] : []),
      ["Quantize  (Q)", () => Tools.quantizeClips()], ["Cut at hits (slice)", () => Tools.slice([c.id])],
      ["Split at playhead  (Alt+X)", () => quiet(act("clip_edit", { clip: c.id, op: "split", at: S.playhead }))],
      ["Clear fades", () => quiet(act("clip_edit", { clip: c.id, op: "fade", fade_in: 0, fade_out: 0 }))],
      ["Volume back to 0 dB", () => quiet(act("clip_edit", { clip: c.id, op: "gain", gain_db: 0 }))]]);
  });
  document.querySelectorAll("#waveTools [data-wave]").forEach((b) => b.onclick = () => {
    const [, c] = clip(); if (!c) return;
    S.sel.clip = c.id;
    if (b.dataset.wave === "hits") findHits(c); else if (b.dataset.wave === "q") Tools.quantizeClips(); else Tools.slice([c.id]);
  });
  wrap.addEventListener("scroll", () => draw());
  wrap.addEventListener("wheel", (e) => {  // along the clip; Ctrl: closer or further; Ctrl+Shift: a taller waveform
    e.preventDefault(); const d = e.deltaY || e.deltaX;
    if (e.ctrlKey && e.shiftKey) { V.amp = Math.max(1, Math.min(16, V.amp * Math.exp(-d * 0.0014))); draw(); }
    else if (e.ctrlKey) setZoom(V.zoom * wheelZoom(e), Math.max(KEYW, e.clientX - wrap.getBoundingClientRect().left));
    else wrap.scrollLeft += d * (e.deltaMode ? 33 : 1);
  }, { passive: false });

  return { draw, drag: seek, zoom: () => V.zoom, left: () => wrap.scrollLeft, setZoom, fit };
})();

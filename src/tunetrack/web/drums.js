// The drum kit sheet: choose a whole kit, or one piece at a time from any sound or any other kit, and turn its dials.
// Pieces down the left, what they can be on the right (pickList), a loop along the bottom that keeps playing while you
// try things. What is highlighted is only tried; Enter, a double-click or USE puts it in the track (one undo each).
// drumkits.py is the server's side: the settings are the instrument's params ("snare": "kit:909", "kick.tune": -2).
// Loaded after app.js and sheet.js; uses S, api, act, toast, esc, MON.
"use strict";
const DrumKit = (() => {
  // sixteen steps a bar: X loud, x normal, o soft. Two bars where the second one turns round.
  const LOOPS = {
    "Four on the floor": { kick: "X...X...X...X...", clap: "....X.......X...", hat: "o.o.o.o.o.o.o.o.", open: "..x...x...x...x." },
    "Techno": { kick: "X...X...X...X...", hat: "oxoxoxoxoxoxoxox", open: "..x...x...x...x.", clap: "............X...", tom: "...o..o....o..o." },
    "Rock": { kick: "X......xX.x.....X......xX.....x.", snare: "....X.......X.......X.......X..x", hat: "x.o.x.o.x.o.x.o.x.o.x.o.x.o.x...", open: "..............................x.", crash: "x..............................." },
    "Boom bap": { kick: "X......x..x.....X.x.......x.....", snare: "....X.......X..o....X..o....X...", hat: "x.o.x.o.x.o.x.o.x.o.x.o.x.o.x.o.", open: "..............................x.", swing: .14 },
    "Trap": { kick: "X.........x.....X......x..x.....", kick2: "X.........x.....X.........x.....", snare: "........X...............X.......", hat: "x.x.x.x.x.xxx.x.x.x.x.x.xoxoxxxx", open: "..............x................." },
    "Drum & bass": { kick: "X.........x.....X.........x.....", snare: "....X.......X.......X..o....X..o", hat: "x.x.x.x.x.x.x.x.x.x.x.x.x.x.x.x.", ride: "x...x...x...x...x...x...x...x..." },
    "Half time": { kick: "X.....x...x.....X..x......x.....", snare: "........X...............X.......", hat: "x...x.o.x...x.o.x...x.o.x.o.xxx.", crash: "x..............................." },
    "Latin": { kick: "X..xX..xX..xX..x", rim: "x..x..x...x.x...", conga: "..o...xo..o...xx", shaker: "xoxoxoxoxoxoxoxo", cowbell: "x...x...x...x..." },
    "Every drum": { kick: "X...............", snare: "..X.............", rim: "....x...........", clap: "......X.........", hat: "........x.......", open: "..........x.....", tom: "............x...", crash: "..............x." },
  };
  const FOR = { House: "Four on the floor", Techno: "Techno", "Hard dance": "Four on the floor", "Bass music": "Drum & bass", "Hip-hop": "Boom bap",
    Pop: "Rock", Machines: "Four on the floor", Chip: "Rock", Acoustic: "Rock", Cinematic: "Half time" };
  const BY_KIT = { trap: "Trap", drill: "Trap", dubstep: "Half time", "big-beat": "Rock", disco: "Four on the floor", "afro-house": "Latin" };
  let C = null, K = null;
  const bufs = new Map();
  const dialOf = (id) => C.dials.find((d) => d.id === id);
  const kitOf = (id) => C.kits.find((k) => k.id === id);
  const track = () => S.doc && S.doc.tracks.find((t) => t.id === K.id);
  const soundOf = (id) => K.sounds.get(id);

  async function open(id) {
    try { C = await api("drum_catalog", {}, null); } catch (e) { toast(e.message); return; }
    K = { id, slot: "", view: "sounds", trial: null, rows: [], loop: "", on: false, timer: 0, step: 0, next: 0, open: null, sounds: new Map(C.sounds.map((s) => [s.id, s])) };
    const t = track(); if (!t) return;
    K.el = Sheet.open({ title: "Drum kit", sub: esc(t.name), size: "full", body: `<div class="dk">
        <nav class="dkPieces" aria-label="Pieces of the kit"></nav>
        <div class="dkMain"><div class="dkDials"></div><div class="dkList"></div></div></div>`,
      foot: `<button class="key" id="dkPlay" title="Loops a beat on this kit while you try sounds">▶ LOOP</button>
        <select id="dkLoop" title="The beat it loops"></select>
        <span class="vfd small" id="dkBusy"></span><span class="spacer"></span>
        <form id="dkSave" class="hidden"><input id="dkName" spellcheck="false" placeholder="Name this kit"><button class="key go">SAVE</button></form>
        <button class="key" id="dkKeep" title="Keep this mix as a kit of your own, for any song">SAVE AS MY KIT…</button>
        <button class="key" id="dkReset" title="Every piece back as the kit was made">RESET KIT</button>
        <button class="key go" id="dkDone">DONE</button>` });
    const mine = K, $k = (q) => K.el.querySelector(q);
    K.el._stop = () => { clearInterval(mine.timer); mine.on = false; mute(mine); if (K === mine) K = null; };
    $k("#dkDone").onclick = () => Sheet.close();
    $k("#dkPlay").onclick = () => (K.on ? stop() : play());
    $k("#dkLoop").innerHTML = Object.keys(LOOPS).map((l) => `<option>${esc(l)}</option>`).join("");
    $k("#dkLoop").onchange = (e) => { K.loop = e.target.value; K.step = 0; warm(); };
    $k("#dkKeep").onclick = () => { $k("#dkSave").classList.toggle("hidden"); $k("#dkName").focus(); };
    $k("#dkReset").onclick = () => set({ type: "kit", name: now().kit }, true);
    $k("#dkSave").onsubmit = async (e) => {
      e.preventDefault(); const name = $k("#dkName").value.trim(); if (!name) return;
      try {
        const n = now(); await api("drum_save", { name, kit: n.kit, params: n.params }, null);
        await set(`kit:${name}`, true); C = await api("drum_catalog", {}, null); list(); $k("#dkSave").classList.add("hidden"); toast(`Saved. "${name}" is at the top of the kits`, true);
      } catch (x) { toast(x.message); }
    };
    K.seen = JSON.stringify(t.instrument || null);
    await refresh(); pick("");
  }

  // the kit as the track has it, and as it would be with what is highlighted
  function now() {
    const i = (track() || {}).instrument;
    return i && i.type === "kit" ? { kit: i.name, params: { ...(i.params || {}) } } : { kit: null, params: {} };
  }
  function tried() {
    const n = now(), t = K.trial;
    if (!t) return n.kit ? n : { kit: C.default, params: {} };
    if (!K.slot) return { kit: t, params: {} };
    return { kit: n.kit || C.default, params: { ...n.params, [K.slot]: t } };
  }
  const current = () => { const n = now(), own = n.params.title && C.kits.find((k) => k.yours && k.name === n.params.title); return own ? own.id : n.kit; };

  async function refresh() {
    const n = now(), k = K;
    const r = n.kit ? (await api("drum_layout", { kit: n.kit, params: n.params }, null)).slots : [];
    if (K !== k) return;
    K.rows = r;
    if (!K.loop) { const kit = kitOf(n.kit || C.default); loopFor(kit); }
    pieces(); dials();
    const any = Object.keys(n.params).some((p) => p !== "title");
    K.el.querySelector("#dkReset").disabled = !any; K.el.querySelector("#dkKeep").disabled = !n.kit;
  }
  function loopFor(kit) { K.loop = BY_KIT[kit.id] || FOR[kit.style] || "Rock"; K.el.querySelector("#dkLoop").value = K.loop; }

  async function set(instrument, whole) {
    try { await act("track_update", whole ? { track: K.id, instrument } : { track: K.id, instrument_params: instrument }); }
    catch { return; }
    if (!K) return;
    K.seen = JSON.stringify(track().instrument); await refresh(); warm();
  }
  // someone else (an agent, Undo, another window) changed the track while the sheet is open
  async function sync() {
    if (!K) return;
    const t = track(); if (!t) { Sheet.close(); return; }
    const s = JSON.stringify(t.instrument || null); if (s === K.seen) return;
    K.seen = s; await refresh(); if (K) { list(); warm(); }
  }

  // ------------------------------------------------------------ pieces and dials
  function pieces() {
    const n = now(), kit = n.kit && kitOf(current());
    K.el.querySelector(".dkPieces").innerHTML = `<button class="dkP whole ${K.slot ? "" : "on"}" data-slot=""><span class="lamp ${n.kit ? "green" : ""}"></span><b>Whole kit</b><i>${esc(kit ? kit.name : "Choose one")}</i></button>
      ${K.rows.map((r) => `<button class="dkP ${K.slot === r.slot ? "on" : ""} ${r.sound ? "" : "off"}" data-slot="${r.slot}" title="${r.changed ? "Changed from the kit" : "As the kit was made"}">
        <span class="lamp ${r.changed ? "amber" : ""}"></span><b>${esc(r.label)}</b><i>${esc(r.name)}</i></button>`).join("")}`;
    K.el.querySelectorAll(".dkP").forEach((b) => b.onclick = () => { pick(b.dataset.slot); if (b.dataset.slot && !K.on) hit(b.dataset.slot); });
  }
  function pick(slot) { K.slot = slot; K.trial = null; pieces(); dials(); list(); }
  function dials() {
    const n = now(), at = K.slot || "all", row = K.rows.find((r) => r.slot === K.slot), box = K.el.querySelector(".dkDials");
    const say = { tune: (v) => `${v > 0 ? "+" : ""}${v} st`, decay: (v) => `×${v.toFixed(2)}`, level: (v) => `${v > 0 ? "+" : ""}${v.toFixed(1)} dB`,
      pan: (v) => (v ? `${v < 0 ? "L" : "R"} ${Math.round(Math.abs(v) * 100)}` : "C") };
    const fmt = (d, v) => (say[d] || ((x) => `${x > 0 && dialOf(d).min < 0 ? "+" : ""}${Math.round(x * 100)}`))(v);
    box.innerHTML = `<b class="dkAt">${esc(K.slot ? row ? row.label : "" : "Whole kit")}</b>${C.dials.map((d) => {
      const v = n.params[`${at}.${d.id}`] ?? d.default;
      return `<label class="dkD ${v === d.default ? "" : "set"}" title="${esc(d.about)}. Double-click puts it back."><span>${d.id}</span>
        <input type="range" min="${d.min}" max="${d.max}" step="${d.id === "tune" || d.id === "level" ? .5 : .05}" value="${v}" data-d="${d.id}" ${n.kit ? "" : "disabled"}><output>${fmt(d.id, v)}</output></label>`;
    }).join("")}`;
    box.querySelectorAll("[data-d]").forEach((r) => {
      const d = dialOf(r.dataset.d), key = `${at}.${d.id}`;
      const send = async (v) => { await set({ [key]: v === d.default ? "" : v }); if (K && K.slot && !K.on) hit(K.slot); };
      r.oninput = () => { r.nextElementSibling.textContent = fmt(d.id, +r.value); };
      r.onchange = () => send(+r.value);
      r.ondblclick = () => send(d.default);
    });
  }

  // ------------------------------------------------------------ what it can be
  function list() {
    const host = K.el.querySelector(".dkList"), slot = K.slot, n = now();
    const row = K.rows.find((r) => r.slot === slot);
    if (slot && !row) { pick(""); return; }
    const kits = !slot || K.view === "kits";
    host.innerHTML = `${slot ? `<div class="dkView"><div class="seg"><button data-v="sounds" class="${kits ? "" : "on"}">SOUNDS</button><button data-v="kits" class="${kits ? "on" : ""}">FROM ANOTHER KIT</button></div></div>` : ""}<div class="dkPick"></div>`;
    host.classList.toggle("withView", !!slot);
    host.querySelectorAll("[data-v]").forEach((b) => b.onclick = () => { K.view = b.dataset.v; K.trial = null; list(); });
    const hay = (...a) => a.flat().join(" ").toLowerCase();
    let items;
    if (kits) {
      items = C.kits.map((k) => {
        const s = slot && soundOf(k.pieces[slot]);
        return { ...k, piece: s, dim: slot && !s, f: { style: k.style }, hay: hay(k.name, k.style, k.about, s ? [s.name, s.about] : "") };
      });
    } else {
      const d = C.slots.find((x) => x.slot === slot);
      items = [{ id: "off", name: "Off", family: "None", about: "This piece stays silent", tags: [], f: {}, hay: "off none silent" },
        ...C.sounds.filter((s) => s.piece === d.piece).map((s) => ({ ...s, f: { family: s.family }, hay: hay(s.name, s.family, s.about, s.tags) }))];
    }
    const cur = !slot ? current() : kits ? (n.params[slot] || `kit:${n.kit}`).replace(/^kit:/, "") : row.sound || "off";
    const styles = [...new Set(C.kits.map((k) => k.style))];
    let first = true;
    pickList(host.querySelector(".dkPick"), {
      items, current: cur, placeholder: kits ? "SEARCH KITS" : "SEARCH SOUNDS, STYLES", tip: "Double-click or Enter uses it",
      groups: [kits ? { key: "style", label: "Style", order: styles } : { key: "family", label: "Made for" }],
      cols: "minmax(0,1fr) minmax(0,1fr) minmax(0,1.6fr)", head: [kits ? "Kit" : "Sound", slot && kits ? row.label : kits ? "Style" : "Made for", "What it is"],
      row: (i) => `<span class="dpN">${i.id === cur ? `<span class="lamp amber" title="In use"></span>` : ""}<b>${esc(i.name)}</b></span>
        <span class="muted">${esc(slot && kits ? (i.piece ? i.piece.name : "none") : kits ? i.style : i.family)}</span><span class="muted">${esc(slot && kits ? (i.piece ? i.piece.about : "") : i.about)}</span>`,
      detail: (i, box) => {
        const was = K.trial; K.trial = i.id === cur ? null : slot && kits ? `kit:${i.id}` : i.id;
        box.innerHTML = `<div class="legend">${esc(kits ? i.style : i.family)}</div><h3>${esc(i.name)}</h3><p class="about">${esc(i.about)}</p>${slot && kits && i.piece ? `<dl class="facts"><dt>${esc(row.label)}</dt><dd>${esc(i.piece.name)}<br><span class="muted">${esc(i.piece.about)}</span></dd></dl>` : ""}
          ${(i.tags || []).length ? `<div class="chips">${i.tags.map((t) => `<em>${esc(t)}</em>`).join("")}</div>` : ""}
          ${!slot ? `<dl class="facts">${["kick", "snare", "clap", "hat", "tom", "crash", "ride"].map((p) => { const s = soundOf(i.pieces[p]); return s ? `<dt>${p}</dt><dd>${esc(s.name)}</dd>` : ""; }).join("")}</dl>` : ""}
          <div class="keys"><button type="button" class="key" data-k="hear">▶ HEAR</button><button type="button" class="key go" data-k="use" ${i.dim || i.id === cur ? "disabled" : ""}>${i.id === cur ? "IN USE" : "USE"}</button></div>
          ${slot && !kits && i.id !== "off" ? `<button type="button" class="mini dkKeys" data-k="keys" title="A new track with this one sound tuned over the whole keyboard: an 808 as the bass line, toms as a tune">PLAY IT ACROSS THE KEYS…</button>` : ""}
          ${i.yours ? `<button type="button" class="mini danger dkKeys" data-k="del">DELETE THIS KIT</button>` : ""}`;
        const on = (k, fn) => { const b = box.querySelector(`[data-k="${k}"]`); if (b) b.onclick = fn; };
        on("hear", () => (slot ? hit(slot) : play()));
        on("use", () => use(i));
        on("keys", async () => { const r = await act("track_add", { name: `${i.name} ${row.label}`, instrument: `drum:${i.id}` }).catch(() => null); if (r) toast(`Added the track "${r.name}"`, true); });
        on("del", async () => { await api("drum_delete", { name: i.id }, null).catch((e) => toast(e.message)); C = await api("drum_catalog", {}, null); list(); });
        if (!first && was !== K.trial) { warm(); if (slot && !K.on && !i.dim) hit(slot); }
        first = false;
      },
      onPick: use,
    });
    async function use(i) {
      if (i.dim || i.id === cur) return;
      K.trial = null;
      if (!slot) { loopFor(i); await set(`kit:${i.id}`, true); }
      else await set({ [slot]: kits ? `kit:${i.id}` : i.id });
      if (K && K.slot === slot) list();
    }
  }

  // ------------------------------------------------------------ hearing it
  // One recorded hit per piece, fetched once. Level and pan are not in the recording: they are set here.
  function key(slot, note) {
    const t = tried(), p = {}, lead = { kick2: "kick", snare2: "snare", crash2: "crash" }[slot];
    let db = 0, pan = 0;
    for (const [k, v] of Object.entries(t.params)) {
      const [s, d] = k.split(".");
      if (s !== slot && s !== "all" && k !== lead) continue;
      if (d === "level") db += v; else if (d === "pan") pan += v; else p[k] = v;
    }
    return { url: `/api/drum?kit=${encodeURIComponent(t.kit)}&slot=${slot}${note ? `&note=${note}` : ""}&params=${encodeURIComponent(JSON.stringify(p))}`, db, pan };
  }
  function load(url, ctx) {
    if (!bufs.has(url)) {
      if (bufs.size > 400) bufs.clear();
      busy(1);
      bufs.set(url, fetch(url).then(async (r) => {
        if (r.status === 204) return null;
        if (!r.ok) throw new Error((await r.json()).error);
        const h = { db: +r.headers.get("X-Level") || 0, pan: +r.headers.get("X-Pan") || 0 };
        return { ...h, buf: await ctx.decodeAudioData(await r.arrayBuffer()) };
      }).catch((e) => { bufs.delete(url); toast(e.message); return null; }).finally(() => busy(-1)));
    }
    return bufs.get(url);
  }
  let loading = 0;
  function busy(n) { loading += n; const b = K && K.el.querySelector("#dkBusy"); if (b) b.textContent = loading ? "MAKING THE SOUND…" : ""; }
  function context() { S.audio.ctx = S.audio.ctx || new AudioContext(); if (S.audio.ctx.state === "suspended") S.audio.ctx.resume(); return S.audio.ctx; }
  function sound(ctx, s, k, vel, at) {
    if (!s) return null;
    const src = ctx.createBufferSource(), g = ctx.createGain(), p = ctx.createStereoPanner();
    src.buffer = s.buf; g.gain.value = 10 ** ((s.db + k.db) / 20) * vel; p.pan.value = Math.max(-1, Math.min(1, s.pan + k.pan));
    src.connect(g).connect(p).connect(MON.into(ctx)); src.start(at);
    return { src, g };
  }
  async function hit(slot) {
    const ctx = context(), k = key(slot), mine = K, s = await load(k.url, ctx);
    if (K !== mine) return;
    if (K.last) try { K.last.src.stop(); } catch { /* over already */ }
    K.last = sound(ctx, s, k, .8, 0);
  }
  const LANE = { open: ["hat", 46] }, VEL = { X: .9, x: .62, o: .3 };
  const lanes = () => Object.entries(LOOPS[K.loop]).filter(([l]) => l !== "swing").map(([l, steps]) => {
    const [slot, note] = LANE[l] || [l, l === "tom" ? 45 : 0]; return { l, steps, k: key(slot, note) };
  });
  const warm = () => (K && K.on ? Promise.all(lanes().map((x) => load(x.k.url, context()))) : null);
  const ready = new Map();
  async function play() {
    if (K.on) return;
    const ctx = context(), mine = K; K.on = true; K.step = 0;
    K.el.querySelector("#dkPlay").textContent = "■ STOP";
    await warm(); if (K !== mine || !K.on) return;
    K.next = ctx.currentTime + .06;
    K.timer = setInterval(() => tick(ctx), 25);
  }
  function tick(ctx) {
    if (!K || !K.on) return;
    const len = 15 / Math.max(40, Math.min(240, S.doc.tempo || 120)), swing = LOOPS[K.loop].swing || 0;
    if (K.next < ctx.currentTime) K.next = ctx.currentTime + .02;  // the page slept
    while (K.next < ctx.currentTime + .12) {
      const at = K.next + (K.step % 2 ? swing * len * 2 : 0);
      for (const { l, steps, k } of lanes()) {
        const v = VEL[steps[K.step % steps.length]]; if (!v) continue;
        const p = load(k.url, ctx); if (!ready.has(k.url)) { p.then((s) => ready.set(k.url, s)); continue; }  // still being made: silent until it is
        const s = ready.get(k.url);
        if (l === "hat" && K.open) K.open.g.gain.setTargetAtTime(0, at, .008);
        const n = sound(ctx, s, k, v, at);
        if (n) { (K.notes = K.notes || new Set()).add(n); n.src.onended = () => n.set && n.set.delete(n); n.set = K.notes; }
        if (l === "open") K.open = n; else if (l === "hat") K.open = null;
      }
      K.step++; K.next += len;
    }
  }
  function mute(k) { for (const n of k.notes || []) try { n.src.stop(); } catch { /* over already */ } k.notes = null; }
  function stop() { K.on = false; clearInterval(K.timer); mute(K); K.el.querySelector("#dkPlay").textContent = "▶ LOOP"; }

  return { open, sync, get isOpen() { return !!K; } };
})();
window.DrumKit = DrumKit;

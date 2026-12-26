// The mixing console: one component for every place a mix is shown. The MIX room (every section of every strip, and
// the centre section: meters, scenes, control room, or the picked CHANNEL with its graphs), the Desk's Mixer tab
// (compact: levels, pan, mute and solo) and the Mix seat's bench in the Studio (what the seat's take moved, next to
// where it was). It draws what seat_bench("mix") answers and every control edits through the API, one undo step per
// gesture. consolefx.js draws curves and dials, consolecentre.js the centre section.
// A strip, top to bottom, is the way the sound goes: screen, INPUT (trim, polarity, filters: a builtin:input effect,
// made when one is first touched), INSERTS, SENDS, output and group, pan, fader and meter, mute and solo, name.
// Controls: drag a fader, knob or send (relative: a stray click moves nothing; Shift is fine), double-click to
// reset, click a readout to type a value, arrow keys nudge. Drag an insert to another slot to change the order the
// sound runs through, or onto another strip to move it there (Ctrl or Alt: a copy); Alt+Up/Down does it from the
// keyboard. Click a strip to pick it (Ctrl adds, Shift picks a run, Escape lets go). Strips in a group (A to H) move
// together, Alt moves one alone; without a group, Alt moves every picked strip. Right-click a strip, an insert, a
// send or S for the rest. While LIVE plays, the meters show the engine's peaks with a hold and a clip lamp (click it
// to clear) and the dynamics how much they turn down; otherwise the last render's level and peak.
"use strict";
const TTConsole = (() => {
  const faderPos = (db) => { const v = Math.max(-60, Math.min(12, +db || 0)); return v >= -20 ? 30 + (v + 20) / 32 * 70 : (v + 60) / 40 * 30; };  // % up the slot
  const dbAt = (pct) => pct >= 30 ? -20 + (pct - 30) / 70 * 32 : -60 + pct / 30 * 40;  // faderPos, the other way
  const panName = (p) => Math.abs(p) < 0.005 ? "C" : (p < 0 ? "L" : "R") + Math.round(Math.abs(p) * 100);
  const dbName = (v) => (v > 0 ? "+" : "") + (+v).toFixed(1);
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v)), step = (v, by) => Math.round(v / by) * by;
  const SCALE = [12, 6, 0, -6, -12, -20, -30, -40, -60], GROUPS = "ABCDEFGH".split("");
  const mk = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
  const SHORT = { Compressor: "Comp", Saturator: "Saturate" };
  const KIND = { midi: "INST", audio: "AUDIO", bus: "BUS", output: "KIT OUT" };

  // built-in effect settings: where a value sits along its travel (log for frequencies), and how it reads
  const knobPos = (k, v) => clamp(k.log ? Math.log(v / k.lo) / Math.log(k.hi / k.lo) : (v - k.lo) / (k.hi - k.lo), 0, 1);
  const knobAt = (k, x) => { const v = k.log ? k.lo * Math.pow(k.hi / k.lo, x) : k.lo + x * (k.hi - k.lo); return +clamp(Math.round(v / k.step) * k.step, k.lo, k.hi).toFixed(6); };
  const knobName = (k, v) => {
    if (k.unit === "LP/HP") return v >= 0.5 ? "HP" : "LP";
    if (k.unit === "+/-") return v >= 0.5 ? "Ø" : "+";
    if (k.unit.includes("|")) { const w = k.unit.split("|"), i = Math.floor(+v + 0.15), t = +v - i; return t > 0.15 && w[i + 1] ? `${w[i]}›${w[i + 1]}` : w[Math.min(i, w.length - 1)]; }  // words for 0, 1, 2 ...
    if (k.unit === "MIDI") { const n = Math.round(v); return `${["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"][n % 12]}${Math.floor(n / 12) - 1}`; }
    if (k.unit === "beats") return `${+(+v).toFixed(3)} bt`;
    if (k.unit === "Hz" && v >= 1000) return `${+(v / 1000).toFixed(2)} kHz`;
    if (k.unit === "s" && v < 0.1) return `${+(v * 1000).toFixed(1)} ms`;
    const dp = k.step >= 1 ? 0 : k.step >= 0.1 ? 1 : k.step >= 0.01 ? 2 : 4;
    return `${(+v).toFixed(dp)}${k.unit ? (k.unit === ":1" ? ":1" : " " + k.unit) : ""}`;
  };
  // the ring lights from the middle for a cut or boost, else from the low end
  const knobFrom = (k) => k.lo < 0 && k.hi > 0 ? knobPos(k, 0) : 0;
  // the strip's INPUT section edits this effect; these are its settings before there is one
  const INPUT = [{ name: "trim", default: 0, lo: -24, hi: 24, step: 0.1, unit: "dB", log: false }, { name: "phase", default: 0, lo: 0, hi: 1, step: 1, unit: "+/-", log: false },
    { name: "hpf", default: 20, lo: 20, hi: 1000, step: 1, unit: "Hz", log: true }, { name: "lpf", default: 20000, lo: 1000, hi: 20000, step: 1, unit: "Hz", log: true }];
  const inputAt = (fx) => fx.findIndex(TTFx.isInput);

  // A plugin effect's settings as that effect has them (its saved state and settings, or the live engine's instance
  // with whatever was turned in its window), read once per revision of the project and per window edit.
  const FXP = new Map(), FXLAST = new Map();
  const fxParams = (take, ch, k, key, fresh = false) => {
    if (fresh) FXP.delete(key);
    if (!FXP.has(key)) {
      if (FXP.size > 40) FXP.clear();
      FXP.set(key, api("fx_params", { track: ch, slot: k, take }).then((r) => { FXLAST.set(`${take}|${ch}:${k}`, r); return r; })
        .catch((e) => { FXP.delete(key); throw e; }));
    }
    return FXP.get(key);
  };
  // the open plugin effect, read again when its window is used (the engine counts its edits: live state `edits`)
  const FXLIVE = { at: null, gen: null, refill: null, tm: 0 };
  if (typeof liveES !== "undefined") liveES.addEventListener("message", () => {
    const L = FXLIVE; if (!L.refill) return;
    const g = (((typeof S !== "undefined" && S.eng.st) || {}).edits || {})[L.at];
    if (g == null || g === L.gen) return;
    L.gen = g; clearTimeout(L.tm); L.tm = setTimeout(() => L.refill && L.refill(), 250);
  });

  // ---------------------------------------------------------------- meters
  // Live: the engine's peak per channel (a number, or one per channel), with a fall, a peak hold and a clip lamp.
  // Without LIVE: the last render's level (rms) as the bar and its peak as the hold line; while a render plays in the
  // page, the master's meter moves with it.
  const MS = new Map();
  const levelPos = (lin) => lin > 0 ? faderPos(20 * Math.log10(lin)) : 0;
  function meters() {
    const st = (typeof S !== "undefined" && S.eng.st) || {}, on = liveMode() && !!st.on && !st.audition;  // a gear audition is not this mix
    const now = performance.now(), here = on ? null : MON.levels();
    document.querySelectorAll(".console").forEach((c) => {
      if (!c.offsetParent) return;
      c.classList.toggle("live", on);
      c.querySelectorAll(".mtr[data-m]").forEach((m) => {
        const id = m.dataset.m, bars = m.querySelectorAll(".mb"), moves = on || (here && id === "master");
        let s = MS.get(id); if (!s) MS.set(id, s = { v: [0, 0], h: [0, 0], ht: [0, 0], at: now, clip: false });
        const dt = Math.min(0.25, (now - s.at) / 1000); s.at = now;
        m.classList.toggle("hot", !!moves);
        if (moves) {
          const pk = on ? (st.peaks ? st.peaks[id] : 0) : here.pk, arr = Array.isArray(pk) ? pk : [pk, pk];
          let want = [arr[0] || 0, arr.length > 1 ? arr[1] || 0 : arr[0] || 0];
          if (want.some((x) => x >= 0.999)) s.clip = true;
          want = want.map(levelPos);
          for (let k = 0; k < 2; k++) {
            s.v[k] = Math.max(want[k], s.v[k] - dt * 55);
            if (s.v[k] >= s.h[k]) { s.h[k] = s.v[k]; s.ht[k] = now; } else if (now - s.ht[k] > 1400) s.h[k] = Math.max(s.v[k], s.h[k] - dt * 35);
          }
        } else {
          const r = +m.dataset.rms || 0, p = +m.dataset.pk || 0;
          s.v = [r, r]; s.h = [p, p];
        }
        bars.forEach((b, k) => { b.firstElementChild.style.height = (100 - s.v[k]) + "%"; b.lastElementChild.style.bottom = s.h[k] + "%"; b.lastElementChild.style.opacity = s.h[k] > 0.5 ? 1 : 0; });
        const lamp = m.querySelector(".clip"); if (lamp) lamp.classList.toggle("on", s.clip);
        const pr = m.closest(".ch")?.querySelector(".pk");
        if (pr && moves) { const pk = Math.max(...s.h); pr.textContent = pk > 0.5 ? dbName(+dbAt(pk).toFixed(1)) : "−∞"; }
      });
    });
    // gain reduction: under each dynamics insert, on the strip's screen, and in the open effect's graph
    const gr = (on && st.playing && st.gr) || {}, most = {};
    for (const at in gr) { const id = at.slice(0, at.lastIndexOf(":")); most[id] = Math.max(most[id] || 0, gr[at]); }
    document.querySelectorAll("[data-gr]").forEach((e) => { const v = gr[e.dataset.gr] || 0; e.style.setProperty("--g", clamp(v / 20, 0, 1)); e.classList.toggle("on", v > 0.05); });
    document.querySelectorAll("[data-grs]").forEach((e) => { const v = most[e.dataset.grs] || 0; e.firstElementChild.style.height = `${clamp(v / 20, 0, 1) * 100}%`; });
    document.querySelectorAll("[data-grp]").forEach((e) => { const v = gr[e.dataset.grp] || 0; e.querySelector("i").style.height = `${clamp(v / 20, 0, 1) * 100}%`; e.querySelector(".grv").textContent = v > 0.05 ? `−${v.toFixed(1)}` : "0.0"; });
  }
  if (typeof liveES !== "undefined") liveES.addEventListener("message", () => meters());
  const clearClips = () => { for (const s of MS.values()) s.clip = false; meters(); };

  // ---------------------------------------------------------------- drawing and wiring
  // host: { take (where edits go: null = the session), compact, fill, hide: {scr, in, ins, snd, io, ctr}, narrow,
  //         reload() (read again and redraw), redraw() (redraw what is held), active(), edited(), select(id), toMix(id), selected }
  // B (kept by the host between redraws): hold, focus, fxOpen {ch, k, label}, and in the MIX room tab ("master" or
  // "channel"), ch (the channel shown), store (the next scene slot stores), copied (a strip whose settings to paste)
  function render(box, d, B, host) {
    const r = d.render, was = (t, k) => t.was && k in t.was, on = host.take || null, hide = host.hide || {}, full = !!host.fill && !host.compact;
    const tracks = d.tracks.map((t, i) => ({ t, i })), buses = d.tracks.filter((t) => t.kind === "bus"), byId = new Map(d.tracks.map((t) => [t.id, t]));
    const hushed = window.soloSilenced ? window.soloSilenced(d.tracks) : new Set();  // silent while another track is soloed
    const m = d.master, chainOf = (chId) => chId === "master" ? m.fx : (byId.get(chId) || {}).fx;
    const nameOf = (chId) => chId === "master" ? "Master" : (byId.get(chId) || {}).name || "?";
    const colorOf = (chId) => { const i = d.tracks.findIndex((x) => x.id === chId); return i < 0 ? "var(--amber)" : trackColor(d.tracks[i], i); };
    // the input stage has its own section, so the rack leaves it out (its places in the chain still count)
    const showIn = full && !hide.in, inRack = (fx) => { const at = showIn ? inputAt(fx) : -1; return fx.map((f, k) => ({ f, k })).filter((x) => x.k !== at); };
    // what feeds a bus: the strips sending to it or routed into it
    const feeds = (b) => { const n = d.tracks.filter((x) => x.id !== b.id && ((x.output_id || x.output) === b.id || x.sends.some((s) => (s.id || s.to) === b.id || s.to === b.name))).length; return n ? `${n} strip${n === 1 ? "" : "s"}` : "nothing yet"; };
    // the insert and send sections are as tall on every strip, so the faders line up across the console
    const insRows = clamp(Math.max(0, ...d.tracks.map((t) => inRack(t.fx).length), full ? inRack(m.fx).length : m.fx.length) + 1, full ? 5 : 2, full ? 8 : 7);
    const sndRows = clamp(Math.max(0, ...d.tracks.filter((t) => t.kind !== "bus").map((t) => t.sends.length)) + 1, full ? 2 : 1, 5);
    const sendsTo = (t, b) => t.sends.some((x) => x.id ? x.id === b.id : x.to === b.name);  // a bench read before sends carried ids has names only
    const rmKey = (attr, k, what) => `<button class="rm" ${attr}="${k}" title="Remove ${what}" aria-label="Remove ${what}">×</button>`;
    const isOpen = (chId, k) => !!B.fxOpen && B.fxOpen.ch === chId && B.fxOpen.k === k;
    const fxName = (f) => f.type === "builtin" ? ({ eq: "EQ", bitcrush: "Bitcrush" }[f.name] || f.name.charAt(0).toUpperCase() + f.name.slice(1)) : f.label;
    const slotTip = (f) => `${esc(f.label)}${f.bypass ? " (bypassed)" : ""}${f.key ? `. Keyed by ${esc(f.key)}` : ""}${f.auto ? `. Automated: ${esc(f.auto.join(", "))}` : ""}. Click for its settings, drag it to another slot or strip (Ctrl: copy), right-click for more.`;
    const slotKey = (f, chId, k, n, fresh) => `<button class="slot fam-${TTFx.family(f)} ${fresh ? "new" : ""} ${isOpen(chId, k) ? "open" : ""}" data-fx="${k}" aria-expanded="${isOpen(chId, k)}" title="${slotTip(f)}">${n ? `<u>${n}</u>` : ""}<span>${esc(n && chId !== "master" ? SHORT[fxName(f)] || fxName(f) : fxName(f))}</span>${f.key ? `<i class="ky">◂</i>` : ""}${f.auto ? "<i>~</i>" : ""}${TTFx.meters(f) ? `<em class="gr" data-gr="${esc(chId)}:${k}"></em>` : ""}</button>`;
    const inserts = (list, fresh, chId) => list.map(({ f, k }, n) => `<span class="slotRow ${f.bypass ? "byp" : ""} ${B.landed === `${chId}:${k}` ? "landed" : ""}" data-ix="${k}">
        <button class="pw" data-byp="${k}" aria-pressed="${!f.bypass}" title="${f.bypass ? "Bypassed: click to switch it in" : "In: click to bypass it"}"></button>${slotKey(f, chId, k, full ? n + 1 : 0, fresh && fresh(f))}${rmKey("data-fxrm", k, esc(f.label))}</span>`).join("");
    const rack = (fx, fresh, chId, what) => {
      const list = inRack(fx), free = full ? Math.max(1, insRows - list.length) : 1, byp = list.length && list.every((x) => x.f.bypass);
      return `<div class="sec ins ${hide.ins ? "hidden" : ""}"><div class="secH">INSERTS${full && list.length ? `<button class="all ${byp ? "off" : ""}" data-allbyp title="${byp ? "All bypassed: click to switch them in" : "Bypass every insert on this strip, to compare"}">${byp ? "BYPASSED" : "IN"}</button>` : ""}</div>
        <div class="slots">${inserts(list, fresh, chId)}${Array.from({ length: free }, (_, i) => `<button class="slot add" data-add="fx" ${i ? 'tabindex="-1"' : ""} title="Add an effect to the end of ${what}">${full ? `<u>${list.length + i + 1}</u>` : ""}<b>+</b></button>`).join("")}</div></div>`;
    };
    const fader = (name, db, ghost, lo) => `<div class="scale" aria-hidden="true">${SCALE.map((v) => `<span class="${v ? "" : "z"}" style="bottom:${faderPos(v)}%">${v > 0 ? "+" + v : v || "0"}</span>`).join("")}</div>
      <div class="slotway" data-lo="${lo}" title="Drag to set the level (Shift: fine), double-click for 0 dB. A group moves together: Alt moves this one alone. Without a group, Alt moves every picked strip.">${SCALE.map((v) => `<b style="bottom:${faderPos(v)}%"></b>`).join("")}${ghost != null ? `<i class="cap ghost" style="bottom:${faderPos(ghost)}%"></i>` : ""}<i class="cap now" role="slider" tabindex="0" aria-label="${esc(name)} level" aria-valuemin="${lo}" aria-valuemax="12" aria-valuenow="${+db || 0}" style="bottom:${faderPos(db)}%"></i></div>`;
    const meter = (id, lv) => `<div class="mtr" data-m="${esc(id)}" data-rms="${lv && lv.rms_dbfs != null ? faderPos(lv.rms_dbfs) : 0}" data-pk="${lv && lv.peak_dbfs != null ? faderPos(lv.peak_dbfs) : 0}" title="${lv ? `Last render: peak ${lv.peak_dbfs} dBFS, rms ${lv.rms_dbfs} dBFS. ` : ""}While LIVE plays: the live peak. The lamp lights at 0 dBFS: click it to clear.">
        <button class="clip" data-clip tabindex="-1" aria-label="Clip lamp"></button><div class="mb"><i></i><u></u></div><div class="mb"><i></i><u></u></div></div>`;
    // the input section: three small dials and the polarity key
    const inputSec = (fx, name) => {
      const at = inputAt(fx), f = at < 0 ? null : fx[at], set = (k) => (f && f.settings.find((s) => s.name === k.name)) || { ...k, value: k.default };
      const one = (k, lab, cls) => { const s = set(k), x = knobPos(s, s.value), rest = s.value === s.default; return `<div class="ik ${cls} ${rest ? "rest" : ""}" data-in="${k.name}" role="slider" tabindex="0" aria-label="${esc(name)} ${lab}" aria-valuetext="${knobName(s, s.value)}" title="${lab}: ${rest && k.name !== "trim" ? "out" : knobName(s, s.value)}. Drag up or down (Shift: fine), double-click to reset.">${TTFx.dial(x, k.name === "trim" ? 0.5 : k.name === "lpf" ? 1 : 0)}<em>${{ trim: "TRIM", hpf: "HP", lpf: "LP" }[k.name]}</em></div>`; };
      const ph = f && f.settings.find((s) => s.name === "phase").value >= 0.5;
      return `<div class="sec inp ${f && f.bypass ? "byp" : ""}">${one(INPUT[0], "Trim", "trim")}${one(INPUT[2], "High-pass", "flt")}${one(INPUT[3], "Low-pass", "flt")}<button class="ph ${ph ? "on" : ""}" data-in="phase" aria-pressed="${!!ph}" title="Polarity: ${ph ? "flipped" : "normal"}. Click to flip it.">Ø</button></div>`;
    };
    const num = new Map(tracks.map(({ t }) => [t.id, 0])); tracks.filter((x) => x.t.kind !== "bus").forEach((x, n) => num.set(x.t.id, n + 1)); buses.forEach((b, n) => num.set(b.id, `B${n + 1}`));
    const anyWas = d.tracks.some((t) => t.new || (t.was && Object.keys(t.was).length));
    const strip = ({ t, i }) => {
      const moved = [], w = t.was || {};
      if ("volume_db" in w) moved.push(`was ${dbName(w.volume_db)}`);
      if ("pan" in w) moved.push(`pan was ${panName(w.pan)}`);
      if ("mute" in w) moved.push(w.mute ? "was muted" : "was unmuted");
      if ("solo" in w) moved.push(w.solo ? "was solo" : "solo now");
      const chain = (l) => l.map((f) => f.label).join(", "), sorted = (l) => l.map((f) => f.label).sort().join(", ");
      if ("fx" in w) moved.push(chain(w.fx) !== chain(t.fx) ? (sorted(w.fx) === sorted(t.fx) ? `order was ${chain(w.fx)}` : `fx was ${chain(w.fx) || "none"}`) : w.fx.some((f, k) => !f.bypass !== !t.fx[k].bypass) ? "fx switched in or out" : "fx settings changed");
      if ("sends" in w) moved.push("sends changed"); if ("output" in w) moved.push(`out was ${w.output}`); if ("automation" in w) moved.push("automation changed");
      if ("group" in w) moved.push(w.group ? `was in group ${w.group}` : "now in a group"); if ("solo_safe" in w) moved.push(w.solo_safe ? "was solo safe" : "solo safe now");
      if (t.new) moved.push("new track");
      const oldFx = new Set(((w.fx || t.fx).map((f) => f.label)));
      const free = buses.filter((b) => b.id !== t.id && !sendsTo(t, b)), isBus = t.kind === "bus";
      const inst = t.instrument ? soundName(t.instrument) : isBus ? (t.fx[0] ? t.fx[0].label : "shared effects") : t.feed ? t.feed.track : t.kind;
      const piece = t.feed && t.name === `${t.feed.track} ${t.feed.group}` ? t.feed.group : t.name;  // the kit's name is at the top of the strip
      return `<div class="ch ${isBus ? "bus" : ""} ${moved.length ? "moved" : ""} ${t.mute || hushed.has(t.id) ? "muted" : ""} ${host.isSel && host.isSel(t.id) ? "sel" : ""} ${full && B.tab === "channel" && B.ch === t.id ? "shown" : ""}" style="--c:${trackColor(t, i)}" data-ch="${esc(t.id)}"${hushed.has(t.id) && !t.mute ? ' title="Silent: another track is soloed"' : ""}>
        <div class="chTop"><span class="kind">${KIND[t.kind] || ""}${t.automation.length ? ` <b class="au" title="Automated: ${esc(t.automation.join(", "))}">AUTO</b>` : ""}</span><span class="inst" title="${esc(inst)}">${esc(inst)}</span></div>
        ${host.compact ? `<button class="sum" data-tomix title="Open this strip in the MIX room">${t.fx.length} FX${isBus ? "" : ` · ${t.sends.length} SND`}${t.output !== "master" ? ` · → ${esc(t.output)}` : ""}</button>` : `
        ${full && !hide.scr ? `<button class="scr" data-screen title="Its EQ and dynamics. Click to open the channel.">${TTFx.screen(t.id, t.fx)}</button>` : ""}
        ${showIn ? inputSec(t.fx, t.name) : ""}
        ${rack(t.fx, (f) => was(t, "fx") && !oldFx.has(f.label), t.id, "this chain")}
        ${isBus ? `<div class="sec snd ${hide.snd ? "hidden" : ""}"><div class="secH">SENDS</div><div class="slots"><span class="none">fed by ${feeds(t)}</span></div></div>` : `<div class="sec snd ${hide.snd ? "hidden" : ""}"><div class="secH">SENDS</div><div class="slots">${t.sends.map((x, k) => `<span class="slotRow ${x.pre ? "isPre" : ""}"><button class="slot send" data-send="${k}" role="slider" aria-label="Send to ${esc(x.to)}" aria-valuenow="${x.db}" title="Send to ${esc(x.to)} at ${dbName(x.db)} dB, ${x.pre ? "from before the fader" : "after the fader"}. Drag sideways to set it, click to type a level, right-click for more."><i style="width:${faderPos(x.db)}%"></i><span>${esc(x.to)}</span><b>${dbName(x.db)}</b></button><button class="pre" data-pre="${k}" aria-pressed="${!!x.pre}" title="${x.pre ? "Before the fader: it keeps its level when the fader moves. Click for after the fader." : "After the fader: it follows the fader. Click for before the fader."}">PRE</button>${rmKey("data-sendrm", k, `the send to ${esc(x.to)}`)}</span>`).join("")}<button class="slot add" data-add="send" ${free.length ? "" : "disabled"} title="${free.length ? "Send to a bus" : buses.length ? "Already sends to every bus" : "No buses yet: add one on the Desk"}"><b>+</b></button></div></div>`}
        <div class="sec io ${hide.io ? "hidden" : ""}"><button class="slot out" data-add="out" title="Output: ${esc(t.output)}. Click to route it.">${esc(t.output === "master" ? "Master" : t.output)}</button>${full ? `<button class="grpK ${t.group ? "on g" + t.group : ""}" data-grpk title="${t.group ? `Fader group ${t.group}: its strips move together (Alt: this one alone)` : "Put this strip in a fader group"}">${t.group || "GRP"}</button>` : ""}</div>`}
        <div class="pan" role="slider" tabindex="0" aria-label="${esc(t.name)} pan" aria-valuemin="-1" aria-valuemax="1" aria-valuenow="${t.pan}" title="Pan ${panName(t.pan)}. Drag up or right to move it (Shift: fine; Alt: every picked strip with it), double-click to centre.">${TTFx.dial((t.pan + 1) / 2, 0.5, was(t, "pan") ? (w.pan + 1) / 2 : null)}<span class="pv">${panName(t.pan)}</span></div>
        <div class="fad">${fader(t.name, t.volume_db, was(t, "volume_db") ? w.volume_db : null, -60)}${meter(t.id, t.level)}</div>
        <div class="reads"><button class="db" title="Fader level. Click to type a level in dB">${dbName(t.volume_db)}</button><span class="pk" title="Peak">${t.level && t.level.peak_dbfs != null ? dbName(t.level.peak_dbfs) : "−∞"}</span></div>
        <div class="ms"><button class="m ${t.mute ? "on" : ""}" aria-pressed="${!!t.mute}" title="Mute (its group goes too; Alt: every picked strip)">M</button><button class="s ${t.solo ? "on" : ""} ${t.solo_safe ? "safe" : ""}" aria-pressed="${!!t.solo}" title="Solo (its group goes too; Alt: every picked strip).${t.solo_safe ? " Solo safe: it keeps playing while others are soloed." : ""} Right-click: solo safe on or off.">S</button></div>
        ${moved.length ? `<div class="was" title="${esc(moved.join(" · "))}">${esc(moved[0])}${moved.length > 1 ? ` +${moved.length - 1}` : ""}</div>` : anyWas && !host.compact ? `<div class="was" aria-hidden="true">&nbsp;</div>` : ""}
        <div class="plate" title="${esc(t.name)} · ${esc(inst)}${host.select ? ". Click to pick it (Ctrl adds, Shift picks a run), drag to move it, right-click for more" : ""}">${full ? `<u>${num.get(t.id)}</u>` : ""}<span>${esc(piece)}</span></div></div>`;
    };
    const mw = m.was || {}, bands = r ? Object.entries(r.bands_pct) : [], top = Math.max(1, ...bands.map((b) => b[1])), ctr = full && !hide.ctr;
    // what the last render's checks found, the ceiling first: the strip counts them, a click on the count lists them
    const over = !!r && r.true_peak_dbtp != null && r.true_peak_dbtp > +m.ceiling_db + 0.05;
    const found = r ? [...(over ? [`The true peak is ${r.true_peak_dbtp} dBTP, over your ceiling of ${m.ceiling_db} dB. Render again to bring it under.`] : []), ...r.warnings] : [];
    const masterNote = () => {
      const more = r ? r.warnings.length : 0, text = esc([over ? "peak over the ceiling" : "", r && r.stale ? "render is older than the mix" : "", r ? (more ? `${more} warning${more === 1 ? "" : "s"}` : "") : "not rendered", "volume_db" in mw ? `level was ${dbName(mw.volume_db || 0)}` : "", Object.keys(mw).some((k) => k !== "volume_db") ? "master changed" : ""].filter(Boolean).join(" · "));
      return found.length ? `<button class="was ${over ? "bad" : "warn"}" data-found title="Click to read what the last render's checks found">${text}</button>`
        : `<div class="was ${r && r.stale ? "warn" : ""}">${text}</div>`;
    };
    const showFound = () => {
      modal(`<h2>What the last render's checks found</h2>${r.stale ? `<p class="hint">That render is older than the mix, so some of this may be out of date.</p>` : ""}
        <ul class="tight">${found.map((x) => `<li class="warn">${esc(x)}</li>`).join("")}</ul>
        <div class="row">${host.fill ? `<button class="ghost" id="fdReport">Open the render report</button>` : ""}<button class="ghost" id="fdClose">Close</button></div>`);
      document.querySelector("#fdClose").onclick = closeModal; document.querySelector("#fdClose").focus();
      document.querySelector("#modalBox .row").onkeydown = (e) => { if (e.key === "Escape") { e.stopPropagation(); closeModal(); } };
      const rep = document.querySelector("#fdReport"); if (rep) rep.onclick = () => { closeModal(); deskShow("report"); };
    };
    const masterStrip = () => `<div class="ch master ${m.was ? "moved" : ""} ${full && B.tab === "channel" && B.ch === "master" ? "shown" : ""}" data-ch="master" style="--c:var(--amber)">
        <div class="chTop"><span class="kind">MAIN</span><span class="inst" title="The loudness and the highest peak a render is brought to">${esc(m.target_lufs)} LUFS · ${esc(m.ceiling_db)} dB</span></div>
        ${host.compact ? `<button class="sum" data-tomix title="Open the master in the MIX room">${m.fx.length} FX</button>` : `
        ${full && !hide.scr ? `<button class="scr" data-screen title="The master chain's EQ and dynamics. Click to open it.">${TTFx.screen("master", m.fx)}</button>` : ""}
        ${rack(m.fx, null, "master", "the master chain")}
        ${ctr ? "" : `<div class="bands" title="Band balance of the last render">${bands.map(([k, v]) => `<div title="${esc(k.replace("_", " "))}: ${v}%"><i style="height:${v / top * 100}%"></i><span>${esc(k.replace("_", " ").replace(/^(\w)\w*\s?(\w?).*/, "$1$2"))}</span></div>`).join("") || `<span class="meta">not rendered yet</span>`}</div>`}`}
        <div class="fad">${fader("Master", m.volume_db || 0, "volume_db" in mw ? mw.volume_db || 0 : null, -24)}${meter("master", r && r.lufs != null ? { rms_dbfs: r.lufs, peak_dbfs: r.true_peak_dbtp } : null)}</div>
        <div class="reads"><button class="db" title="Master level. Click to type a level in dB">${dbName(m.volume_db || 0)}</button><span class="pk" title="Peak">−∞</span></div>
        <div class="loud"><span title="Loudness of the last render">${r && r.lufs != null ? `${r.lufs} <i>LUFS</i>` : "— <i>LUFS</i>"}</span><span class="${over ? "over" : ""}" title="True peak of the last render${over ? `: over your ${esc(m.ceiling_db)} dB ceiling` : ""}">${r && r.true_peak_dbtp != null ? `${r.true_peak_dbtp} <i>dBTP</i>` : "— <i>dBTP</i>"}</span></div>
        ${masterNote()}
        <div class="plate"><span>MASTER</span></div></div>`;

    // ---- the open effect, and in the MIX room the whole channel. They stay open through redraws while the effect
    // is still in its place.
    const opened = (() => {
      const o = B.fxOpen, f = o && (chainOf(o.ch) || [])[o.k];
      if (!f || f.label !== o.label) { B.fxOpen = null; return null; }
      return f;
    })();
    if (B.tab === "channel" && !chainOf(B.ch)) { B.tab = "master"; B.ch = null; }
    const whole = opened ? chainOf(B.fxOpen.ch) : [], graph = opened && !host.compact ? TTFx.graph(opened, whole, `${B.fxOpen.ch}:${B.fxOpen.k}`) : null;
    const fxEditor = () => {
      const f = opened, auto = new Set(f.auto || []);
      const knobs = f.type === "builtin" ? (f.settings || []).map((k) => {
        const v = typeof k.value === "number" ? k.value : k.default, sw = k.hi - k.lo === k.step;
        const tip = `${esc(k.name.replace(/_/g, " "))}${auto.has(k.name) ? ": automated, so the lane decides what plays and this value is used only where the lane has no points" : ""}. ${sw ? "Click to switch it" : `Drag up or down (Shift: fine, arrow keys nudge), double-click for the default (${esc(knobName(k, k.default))})`}.`;
        return `<div class="rk ${auto.has(k.name) ? "auto" : ""} ${sw ? "sw" : ""}" title="${tip}"><div class="kb" role="slider" tabindex="0" data-k="${esc(k.name)}" aria-label="${esc(k.name)}" aria-valuetext="${esc(knobName(k, v))}">${TTFx.dial(knobPos(k, v), knobFrom(k))}</div>
          <button class="v" title="Click to type a value">${esc(knobName(k, v))}</button><span class="kn">${esc(k.name.replace(/_/g, " ").replace(/ db$/, ""))}${auto.has(k.name) ? " ~" : ""}</span></div>`;
      }).join("") : "";
      const body = f.type === "builtin" ? `${graph ? graph.html : ""}${knobs ? `<div class="rks">${knobs}</div>` : `<span class="meta">This effect has no settings.</span>`}`
        : f.type === "vst3" ? `<input class="fxq" type="search" placeholder="Search the settings…" value="${esc(B.fxQuery || "")}" aria-label="Search the plugin's settings" hidden><div class="fxks"><span class="meta">Loading the plugin's settings…</span></div>`
          : `<span class="meta">${esc(f.type)} effects have no settings here.</span>`;
      return `<div class="fxHead"><span class="nm">${full ? "" : `${esc(nameOf(B.fxOpen.ch))} · `}${esc(full ? fxName(f) : f.label)}</span><span class="meta">${f.type === "vst3" ? "plugin" : f.engine ? esc(String(f.engine).toUpperCase()) : "built-in"}${f.bypass ? " · bypassed" : ""}</span><span class="spacer"></span>
          ${canSidechain(f) ? `<button class="mini ${f.key ? "on" : ""}" data-fxp-key title="${f.key ? `It listens to ${esc(f.key)} and works on this strip` : "Sidechain: let another track work this effect"}">${f.key ? `KEY ◂ ${esc(f.key)}` : "KEY"}</button>` : ""}
          <button class="mini ${f.bypass ? "" : "on"}" data-fxp-byp aria-pressed="${!f.bypass}" title="${f.bypass ? "Bypassed: click to switch it in" : "In: click to bypass it"}">${f.bypass ? "BYPASSED" : "IN"}</button>
          ${f.type === "vst3" ? `<button class="mini" data-fxp-win title="Open this plugin's window in the live engine" ${liveMode() ? "" : "hidden"}>WINDOW</button>` : ""}
          <button class="mini" data-fxp-rm title="Remove this effect">REMOVE</button>${full ? "" : `<button class="mini" data-fxp-x title="Close the settings" aria-label="Close">×</button>`}</div>
        <div class="fxBody">${body}</div>`;
    };
    const fxPanel = () => !opened || host.compact ? "" : `<div class="fxPanel" data-fxp="${esc(opened.device)}" style="--c:${colorOf(B.fxOpen.ch)}">${fxEditor()}</div>`;
    // the CHANNEL page: the way the sound goes as a row of keys (drag them, like the slots), then the open effect
    const QUICK = [["eq", "EQ"], ["compressor", "COMP"], ["gate", "GATE"], ["limiter", "LIMIT"], ["saturator", "SAT"]];
    const channelPage = () => {
      const id = B.ch, fx = chainOf(id);
      return `<div class="fxChain" data-chain="${esc(id)}"><span class="end">IN</span>${fx.map((f, k) => `<span class="fxChip ${f.bypass ? "byp" : ""} ${B.landed === `${id}:${k}` ? "landed" : ""}" data-ix="${k}">${slotKey(f, id, k, 0, false)}</span>`).join("")}<span class="end">FADER</span></div>
        <div class="quick"><span>ADD</span>${QUICK.map(([n, l]) => `<button class="mini" data-quick="${n}">${l}</button>`).join("")}<button class="mini" data-quick="">MORE…</button></div>
        ${opened ? `<div class="fxPanel" data-fxp="${esc(opened.device)}">${fxEditor()}</div>` : `<div class="noFx">${fx.length ? "Click an effect above to see its settings." : "No effects on this strip yet. Add an EQ to shape it, or a compressor to steady it."}</div>`}`;
    };
    const centre = () => {
      if (!ctr && B.tab !== "channel") return "";
      const c = B.tab === "channel";
      return `<aside class="ctr ${c ? "chan" : ""}" style="--c:${c ? colorOf(B.ch) : "var(--amber)"}">${ctr ? TTCentre.vus() : ""}
        <div class="ctabs"><button data-ct="master" class="${c ? "" : "on"}">MASTER</button><button data-ct="channel" class="${c ? "on" : ""}" title="The picked strip: its chain, graphs and settings">CHANNEL</button>${c ? `<span class="who"><button class="mini" data-cn="-1" title="The strip before" aria-label="The strip before">‹</button><b>${esc(nameOf(B.ch))}</b><button class="mini" data-cn="1" title="The next strip" aria-label="The next strip">›</button></span>` : `<span class="who dim">${plain.length} STRIPS${busStrips.length ? ` · ${busStrips.length} BUS${busStrips.length === 1 ? "" : "ES"}` : ""}</span>`}</div>
        <div class="ctrBody">${c ? channelPage() : TTCentre.html(d, B)}</div></aside>`;
    };
    const cls = ["console", host.compact ? "compact" : "", host.narrow ? "narrow" : "", host.fill ? "fill" : "", full ? "full" : ""].join(" ");
    const plain = tracks.filter((x) => x.t.kind !== "bus"), busStrips = tracks.filter((x) => x.t.kind === "bus");
    // a redraw keeps where the strips and the open effect's settings were scrolled to
    const scr = [".chs", ".fxBody", ".ctrBody"], kept = scr.map((s) => { const e = box.querySelector(s); return e ? [e.scrollLeft, e.scrollTop] : null; });
    box.innerHTML = `<div class="conWrap ${host.fill ? "fill" : ""}"><div class="${cls}" style="--insRows:${insRows};--sndRows:${sndRows}">
        <div class="chs">${plain.length ? plain.map(strip).join("") : `<div class="empty">No tracks to mix yet.</div>`}${busStrips.length ? `<div class="grpSep" aria-hidden="true"><span>BUSES</span></div>${busStrips.map(strip).join("")}` : ""}${full ? `<div class="blank" aria-hidden="true"></div>` : ""}</div>
        <div class="mst">${masterStrip()}</div>${full ? centre() : ""}</div>${full ? "" : fxPanel()}</div>
      ${r && r.warnings.length && !host.compact && !host.fill ? `<ul class="changes">${r.warnings.slice(0, 6).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}`;
    const chsEl = box.querySelector(".chs");
    scr.forEach((s, i) => { const e = box.querySelector(s); if (e && kept[i]) [e.scrollLeft, e.scrollTop] = kept[i]; });
    if (B.landed) { clearTimeout(B.landTm); B.landTm = setTimeout(() => { B.landed = null; box.querySelectorAll(".landed").forEach((x) => x.classList.remove("landed")); }, 900); }

    // One edit, sent to what the console shows. It is not redrawn under a control in use (B.hold counts the drags,
    // key runs and edits in flight); the answer is, so the strip shows what was stored and where it was. Answers what
    // the API said, or null when it refused; then: run once it is stored, before the redraw.
    const send = async (fn, args, rev = null, then = null) => {
      let res = null;
      B.hold++;
      try { res = await api(fn, args, on, rev) || {}; if (then) then(res); host.edited && host.edited(); }
      catch (e) {  // refused because it moved on since the console read it: say so plainly, the redraw shows it as it is
        toast(e.conflict && rev != null && /changed since you loaded/.test(e.message) ? `${on ? on.toUpperCase() : "The session"} changed while you were looking at it, so that edit was not made. The console now shows it as it is: try again.` : e.message);
      }
      B.hold--; await host.reload(); return res;
    };
    const set = (id, args) => send(id === "master" ? "project_set" : "track_update", id === "master" ? { master_volume_db: args.volume_db } : { track: id, ...args });
    // A drag is relative: pressing anywhere on a control takes hold of it where it is, so a stray click moves nothing.
    const drag = (el, ev, onMove, onDone) => {
      if (ev.button) return;
      ev.preventDefault(); try { el.setPointerCapture(ev.pointerId); } catch { /* a pointer that is already gone */ } B.hold++;
      const box0 = el.getBoundingClientRect(); let went = false;
      el.onpointermove = (e) => { if (!went && Math.abs(e.clientX - ev.clientX) + Math.abs(e.clientY - ev.clientY) < 2) return; went = true; onMove(e, box0); };
      el.onpointerup = el.onpointercancel = (e) => { el.onpointermove = el.onpointerup = el.onpointercancel = null; B.hold--; onDone(went && e.type === "pointerup"); };
    };
    // Arrow keys nudge; the edit is sent once the keys rest, and the control keeps the focus through the redraw.
    const nudger = (key, commit) => { let tm = null; return () => { if (tm == null) B.hold++; B.focus = key; clearTimeout(tm); tm = setTimeout(() => { tm = null; B.hold--; commit(); }, 450); }; };
    // A readout that is clicked becomes a box to type a number in: Enter or leaving it sets it, Escape leaves it be.
    const typeIn = (el, value, label, onValue) => {
      const inp = mk(`<input class="db" type="text" inputmode="decimal" value="${value}" aria-label="${label}">`); let done = false;
      const end = (keep) => { if (done) return; done = true; const x = parseFloat(inp.value.replace(",", ".").replace("−", "-")); inp.replaceWith(el); if (keep && isFinite(x) && x !== value) onValue(x); };
      inp.onkeydown = (e) => { if (e.key === "Enter") end(true); else if (e.key === "Escape") { e.stopPropagation(); end(false); } };
      inp.onblur = () => end(true);
      el.replaceWith(inp); inp.select();
    };
    // The same for a value in a plugin's own words ("-1 dB", "On"): the text as typed.
    const typeText = (el, value, label, onText) => {
      const inp = mk(`<input class="db" type="text" value="${esc(value)}" aria-label="${esc(label)}">`); let done = false;
      const end = (keep) => { if (done) return; done = true; const x = inp.value.trim(); inp.replaceWith(el); if (keep && x && x !== value) onText(x); };
      inp.onkeydown = (e) => { if (e.key === "Enter") end(true); else if (e.key === "Escape") { e.stopPropagation(); end(false); } };
      inp.onblur = () => end(true);
      el.replaceWith(inp); inp.select();
    };
    const sendAll = async (calls) => {  // several edits, then one redraw
      if (!calls.length) return;
      B.hold++;
      try { for (const [fn, args] of calls) await api(fn, args, on); host.edited && host.edited(); } catch (e) { toast(e.message); }
      B.hold--; await host.reload();
    };
    // ---- the chain: opening, removing, adding and moving effects. They are named by their place, so every such edit
    // carries the revision the console read, and the open effect is followed to where it went.
    const rev = d.source.rev;
    const openFx = (id, k) => { const f = k == null ? null : chainOf(id)[k]; if (full) { B.tab = "channel"; B.ch = id; } B.fxOpen = f ? { ch: id, k, label: f.label } : null; B.fxQuery = ""; };
    const openChannel = (id) => {  // on its EQ when it has one, else its first effect
      const fx = chainOf(id), eq = fx.findIndex((f) => f.type === "builtin" && f.name === "eq"), first = eq >= 0 ? eq : fx.findIndex((f) => !TTFx.isInput(f));
      openFx(id, first >= 0 ? first : null); host.redraw();
    };
    const fxGone = (chId, k) => { const o = B.fxOpen; if (!o || o.ch !== chId) return; if (o.k === k) B.fxOpen = null; else if (o.k > k) o.k--; };
    const fxCame = (chId, k) => { const o = B.fxOpen; if (o && o.ch === chId && o.k >= k) o.k++; };
    const fxDrop = (id, k) => send("fx_remove", { track: id, index: k }, rev, () => fxGone(id, k));
    const fxByp = (id, k) => send("fx_update", { track: id, index: k, bypass: !chainOf(id)[k].bypass }, rev);
    const fxNew = (id, device, open = false) => send("fx_add", { track: id, device }, rev, () => { B.landed = `${id}:${chainOf(id).length}`; if (open) B.openLast = id; });
    // at: the place it goes in front of, counted before the move (the chain's length: the end)
    const fxMove = (id, k, target, at, copy) => {
      const to = !copy && target === id && at > k ? at - 1 : at; if (!copy && target === id && to === k) return;
      return send("fx_move", { track: id, index: k, to_index: to, ...(target !== id ? { to_track: target } : {}), ...(copy ? { copy: true } : {}) }, rev, () => {
        const o = B.fxOpen, mine = o && !copy && o.ch === id && o.k === k;
        if (mine) { o.ch = target; o.k = to; if (B.tab === "channel") B.ch = target; }
        else { if (!copy && o && o.ch === id && o.k > k) o.k--; fxCame(target, to); }
        B.landed = `${target}:${to}`;
        if (target !== id) toast(`${fxName(chainOf(id)[k])} ${copy ? "copied" : "moved"} to ${nameOf(target)}.`, true);
      });
    };
    // Drag an insert: a line shows where it lands. Slots stack down a strip, keys run along the channel's chain.
    const landing = (x, y) => {
      const el = document.elementFromPoint(x, y); if (!el || !box.contains(el)) return null;
      const row = el.closest("[data-chain]"), ch = row ? null : el.closest("[data-ch]"); if (!row && !ch) return null;
      const id = row ? row.dataset.chain : ch.dataset.ch, list = row || ch.querySelector(".sec.ins .slots"), n = chainOf(id).length;
      if (!list || !list.offsetParent) return { id, at: n, ch };  // its inserts are hidden: the end of the chain
      const items = [...list.querySelectorAll("[data-ix]")], rects = items.map((i) => i.getBoundingClientRect());
      let i = items.length;
      if (row) { let best = 1e9; rects.forEach((b, j) => { const far = Math.hypot(Math.max(b.top - y, 0, y - b.bottom) * 4, x - (b.left + b.width / 2)); if (far < best) { best = far; i = x > b.left + b.width / 2 ? j + 1 : j; } }); }
      else { i = rects.findIndex((b) => y < b.top + b.height / 2); if (i < 0) i = items.length; }
      return { id, at: i < items.length ? +items[i].dataset.ix : n, ch, list, mark: items[i] || null, last: items[items.length - 1] || null, across: !!row };
    };
    const rackDrag = (e, key, id, k) => {
      if (e.button || host.compact) return;
      const x0 = e.clientX, y0 = e.clientY, f = chainOf(id)[k]; let ghost = null, drop = null, off = false;
      const line = mk(`<i class="dropLine"></i>`), clear = () => { line.remove(); box.querySelectorAll(".into").forEach((x) => x.classList.remove("into")); };
      const show = (ev) => {
        const copy = ev.ctrlKey || ev.altKey || ev.metaKey;
        ghost.style.transform = `translate(${ev.clientX + 12}px, ${ev.clientY - 10}px)`; ghost.classList.toggle("copy", copy); ghost.classList.toggle("no", !drop);
        ghost.querySelector("em").textContent = !drop ? "" : `${copy ? "COPY" : ""}${drop.id !== id ? ` → ${nameOf(drop.id)}` : ""}`;
      };
      const move = (ev) => {
        if (!ghost) {
          if (off || Math.hypot(ev.clientX - x0, ev.clientY - y0) < 5) return;
          ghost = mk(`<div class="fxGhost" style="--c:${colorOf(id)}"><b>${esc(fxName(f))}</b><em></em></div>`); document.body.appendChild(ghost); document.body.classList.add("fxDrag");
          B.hold++; B.dragged = true; key.classList.add("lifted");
        }
        const a = chsEl && chsEl.getBoundingClientRect();
        if (a && ev.clientY > a.top && ev.clientY < a.bottom) { if (ev.clientX > a.left && ev.clientX < a.left + 30) chsEl.scrollLeft -= 14; else if (ev.clientX > a.right - 30 && ev.clientX < a.right) chsEl.scrollLeft += 14; }
        clear(); drop = landing(ev.clientX, ev.clientY);
        if (drop) {
          if (drop.ch) drop.ch.classList.add("into");
          if (drop.list) {
            drop.list.appendChild(line); line.classList.toggle("across", drop.across);
            const el = drop.mark || drop.last, end = !drop.mark;
            if (drop.across) { line.style.left = `${el ? el.offsetLeft + (end ? el.offsetWidth + 3 : -4) : 28}px`; line.style.top = `${el ? el.offsetTop : 0}px`; line.style.height = `${el ? el.offsetHeight : 22}px`; }
            else line.style.top = `${el ? el.offsetTop + (end ? el.offsetHeight : 0) - 1 : 0}px`;
          }
        }
        show(ev);
      };
      const stop = (ev, done) => {
        off = true; removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", lost); removeEventListener("keydown", esc2, true); removeEventListener("keyup", esc2, true);
        if (!ghost) return;
        ghost.remove(); clear(); key.classList.remove("lifted"); document.body.classList.remove("fxDrag"); B.hold--;
        setTimeout(() => { B.dragged = false; }, 0);  // the click that ends a drag opens nothing
        if (done && drop) fxMove(id, k, drop.id, drop.at, ev.ctrlKey || ev.altKey || ev.metaKey); else host.reload();
      };
      const up = (ev) => stop(ev, true), lost = (ev) => stop(ev, false);
      const esc2 = (ev) => { if (!ghost) return; if (ev.key === "Escape" && ev.type === "keydown") { ev.preventDefault(); ev.stopPropagation(); stop(ev, false); } else if (["Control", "Alt", "Meta"].includes(ev.key)) { ev.preventDefault(); ghost.classList.toggle("copy", ev.type === "keydown"); } };
      addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", lost); addEventListener("keydown", esc2, true); addEventListener("keyup", esc2, true);
    };
    const keyMenu = (e, id, k) => {
      const f = chainOf(id)[k], from = d.tracks.filter((t) => t.kind !== "bus" && t.id !== id);
      menu(e, [["Work it from (sidechain)"], ...(f.key ? [[`Disconnect ${f.key}`, () => send("fx_update", { track: id, index: k, sidechain: "" }, rev)]] : []),
        ...from.map((t) => [`${t.id === f.key_id ? "• " : ""}${t.name}`, () => send("fx_update", { track: id, index: k, sidechain: t.id }, rev)])]);
    };
    const picked = (id) => host.group && host.isSel && host.isSel(id) ? host.group() : [id];  // a picked strip speaks for all of them
    const fxMenu = (e, id, k) => {
      const f = chainOf(id)[k], n = chainOf(id).length, others = picked(id).filter((x) => x !== id);
      menu(e, [[f.label], ["Settings", () => { openFx(id, k); host.redraw(); }], ...(f.type === "vst3" && liveMode() ? [["Open the plugin's window", () => fxWindow(id, k)]] : []),
        [f.bypass ? "Switch it in" : "Bypass it", () => fxByp(id, k)], ["Replace it…", () => openDevicePicker(false, (dev) => send("fx_update", { track: id, index: k, replace: dev }, rev, () => { if (isOpen(id, k)) B.fxOpen = null; }))],
        ...(canSidechain(f) ? [[f.key ? `Sidechain (${f.key})…` : "Sidechain…", () => keyMenu(e, id, k)]] : []),
        ["Move it"], ...(k > 0 ? [["Up a slot (Alt+↑)", () => fxMove(id, k, id, k - 1)]] : []), ...(k < n - 1 ? [["Down a slot (Alt+↓)", () => fxMove(id, k, id, k + 2)]] : []),
        ["Make a copy below it", () => fxMove(id, k, id, k + 1, true)], ...(others.length ? [[`Copy it to the ${others.length} other picked strip${others.length === 1 ? "" : "s"}`, () => sendAll(others.map((x) => ["fx_move", { track: id, index: k, to_track: x, copy: true }]))]] : []),
        ...(id !== "master" ? [["Move it to the master", () => fxMove(id, k, "master", m.fx.length)]] : []), ["Remove it", () => fxDrop(id, k)]]);
    };
    const fxWindow = async (id, k) => {
      status("opening the plugin window…", "busy");
      try { const res = await api("live_window", { track: id, slot: k, take: on }, on); status(""); if (res && res.opened === false) toast("The plugin window did not open."); }
      catch (e) { status(""); toast(e.message); }
    };
    const stripMenu = (e, id) => {
      const t = byId.get(id), to = picked(id), many = to.length > 1 ? ` (${to.length} strips)` : "", c = B.copied;
      if (!t) return menu(e, [["Master"], ["Open the channel", () => openChannel(id)], ["Level to 0 dB", () => set(id, { volume_db: 0 })]]);
      const all = (args) => sendAll(to.map((x) => ["track_update", { track: x, ...args }])), paste = (what) => send("mix_copy", { track: c.id, to: to.filter((x) => x !== c.id), what });
      menu(e, [[t.name], ...(full ? [["Open the channel", () => openChannel(id)]] : []), ["Copy this strip's settings", () => { B.copied = { id, name: t.name }; toast(`${t.name}'s settings are copied. Right-click another strip to paste them.`, true); }],
        ...(c && byId.has(c.id) && to.some((x) => x !== c.id) ? [[`Paste from ${c.name}${many}`], ["Inserts, sends and pan", () => paste(["inserts", "sends", "pan"])], ["Only the inserts", () => paste(["inserts"])], ["Only the sends", () => paste(["sends"])], ["Everything, with level and output", () => paste(["level", "pan", "inserts", "sends", "output"])]] : []),
        [`This strip${many}`], [t.group ? `Fader group ${t.group}…` : "Fader group…", () => groupMenu(e, id)], [t.solo_safe ? "Solo safe: off" : "Solo safe: keep playing when others solo", () => all({ solo_safe: !t.solo_safe })],
        ["Level to 0 dB, pan to the middle", () => all({ volume_db: 0, pan: 0 })],
        ...(full && S.doc ? [["Rename…", () => { const x = S.doc.tracks.find((y) => y.id === id); if (x) renameTrack(x); }]] : [])]);
    };
    const groupMenu = (e, id) => {
      const t = byId.get(id), to = picked(id), put = (g) => sendAll(to.map((x) => ["track_update", { track: x, group: g }]));
      menu(e, [[to.length > 1 ? `Fader group for ${to.length} strips` : `Fader group for ${t.name}`], ...(t.group ? [["Out of its group", () => put("")]] : []),
        ...GROUPS.map((g) => { const n = d.tracks.filter((x) => x.group === g).map((x) => x.name); return [`${t.group === g ? "• " : ""}${g}${n.length ? ` · ${n.slice(0, 2).join(", ")}${n.length > 2 ? ` +${n.length - 2}` : ""}` : ""}`, () => put(g)]; })]);
    };

    // A setting edit: one fx_update per gesture. A knob is heard as it turns (liveMix) and saved when the hand lets go
    // (or the arrow keys rest); edits to other settings of the same effect within that moment go in the same call.
    const fxFire = async () => {
      const p = B.fxPend; if (!p) return;
      clearTimeout(B.fxTm); B.fxPend = null; B.hold--;
      const a = document.activeElement, k = a && a.closest && a.closest(".fxPanel") && a.dataset.k;
      await send("fx_update", { track: p.ch, index: p.k, params: p.params }, rev);
      if (k) B.focus = "fxp:" + k;
      if (host.active()) host.redraw();  // a slider still has the focus, which holds an ordinary redraw back
    };
    const fxEdit = (params, flush = false) => {
      const o = B.fxOpen; if (!o) return;
      const key = `${o.ch}:${o.k}`;
      if (B.fxPend && B.fxPend.key !== key) fxFire();  // another effect's edit still waiting: it goes first, on its own
      if (!B.fxPend) { B.fxPend = { key, ch: o.ch, k: o.k, params: {} }; B.hold++; }
      Object.assign(B.fxPend.params, params);
      clearTimeout(B.fxTm); B.fxTm = setTimeout(fxFire, flush ? 0 : 350);
    };
    const P = box.querySelector(".fxPanel");
    if (!host.compact) FXLIVE.refill = null;  // set again below while a plugin's settings are open here
    const focusKnob = () => {
      const k = B.focus.slice(4), el = P && P.querySelector(`[data-k="${CSS.escape(k)}"]`);
      if (el) { B.focus = null; el.focus({ preventScroll: true }); }
    };
    if (P && opened) {
      const o = B.fxOpen, f = opened, pq = (sel) => P.querySelector(sel);
      if (pq("[data-fxp-x]")) pq("[data-fxp-x]").onclick = () => { B.fxOpen = null; host.redraw(); };
      pq("[data-fxp-byp]").onclick = () => fxByp(o.ch, o.k);
      pq("[data-fxp-rm]").onclick = () => fxDrop(o.ch, o.k);
      const kb = pq("[data-fxp-key]"); if (kb) kb.onclick = (e) => keyMenu(under(kb), o.ch, o.k);
      const win = pq("[data-fxp-win]"); if (win) win.onclick = () => fxWindow(o.ch, o.k);
      // a slider row: drag it, nudge it, click the value to type one
      if (f.type === "builtin") {
        const rows = new Map(); let held = false;
        const hear = (params) => liveMix(o.ch, { fx: o.k, params }, on);
        const shown = (params) => { for (const n in params) { const r = rows.get(n); if (r) r(params[n]); } };
        // the graph and the knobs are two hands on the same settings: each moves the other
        const redrawGraph = graph && graph.wire(pq(".glass"), (params, done) => {
          if (done !== "keys" && !done && !held) { held = true; B.hold++; }
          if (params) { shown(params); hear(params); }
          if (done === "keys") { if (params) fxEdit(params); }
          else if (done) { if (held) { held = false; B.hold--; } if (params) fxEdit(params, true); }
        });
        for (const k of f.settings || []) {
          const kn = P.querySelector(`.rk [data-k="${CSS.escape(k.name)}"]`); if (!kn) continue;
          const vb = kn.parentElement.querySelector(".v"), v0 = typeof k.value === "number" ? k.value : k.default, sw = k.hi - k.lo === k.step; let v = v0;
          const paint = (x) => { v = x; TTFx.turn(kn, knobPos(k, v)); vb.textContent = knobName(k, v); kn.setAttribute("aria-valuetext", vb.textContent); };
          rows.set(k.name, paint);
          const to = (x) => { if (x === v) return; paint(x); hear({ [k.name]: x }); if (redrawGraph) redrawGraph({ [k.name]: x }); };
          kn.onpointerdown = (ev) => {
            if (sw) return;
            const y0 = ev.clientY, x0 = ev.clientX, p0 = knobPos(k, v), s0 = v; kn.focus({ preventScroll: true });
            drag(kn, ev, (e) => to(knobAt(k, clamp(p0 + ((y0 - e.clientY) + (e.clientX - x0)) / (e.shiftKey ? 900 : 180), 0, 1))), (ok) => { if (ok && v !== s0) fxEdit({ [k.name]: v }, true); else if (v !== s0) to(s0); });
          };
          if (sw) kn.onclick = () => { to(v > (k.lo + k.hi) / 2 ? k.lo : k.hi); fxEdit({ [k.name]: v }, true); };
          else kn.ondblclick = () => { to(k.default); fxEdit({ [k.name]: k.default }, true); };
          kn.onkeydown = (e) => {
            if (sw && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.stopPropagation(); return kn.onclick(); }
            const by = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 6, PageDown: -6 }[e.key]; if (!by && e.key !== "Home") return;
            e.preventDefault(); const x = e.key === "Home" ? k.default : knobAt(k, clamp(knobPos(k, v) + by * (e.shiftKey ? 0.002 : 0.012), 0, 1));
            to(x === v && by ? clamp(+(v + Math.sign(by) * k.step).toFixed(6), k.lo, k.hi) : x); fxEdit({ [k.name]: v });
          };
          vb.onclick = () => typeIn(vb, v, `${k.name} value`, (x) => { to(x); fxEdit({ [k.name]: x }, true); });
        }
      } else if (f.type === "vst3") {
        // Each setting reads as the plugin shows it ("-0.1 dB"); the slider is its travel, typing takes the plugin's own
        // units. On LIVE the values come from the playing instance, so what is turned in the plugin's window shows here.
        const list = pq(".fxks"), q = pq(".fxq"), auto = new Set(f.auto || []), SHOW = 60, at = `${o.ch}:${o.k}`;
        const live = () => liveMode() && !!S.eng.st && !!S.eng.st.on;
        const gen = () => (((S.eng.st || {}).edits) || {})[at] ?? "-";
        const keyNow = () => `${on}|${at}|${f.label}|${rev}|${live() ? "L" + gen() : "W"}`;
        const ask = (fresh) => fxParams(on, o.ch, o.k, keyNow(), fresh);
        // the text with the plugin's unit, which a VST3 gives apart ("-1.0" and "dB")
        const units = new Map(), shown = (name, text) => { const u = units.get(name); return u && text && !String(text).toLowerCase().endsWith(u.toLowerCase()) ? `${text} ${u}` : String(text ?? ""); };
        const wirePlug = (row, name) => {
          const rg = row.querySelector("input[type=range]"), vb = row.querySelector(".v");
          let tm = null, n = 0;
          rg.oninput = () => {  // the text the plugin would show there, asked of the live instance as the slider moves
            if (!live()) { vb.textContent = "…"; return; }
            clearTimeout(tm); tm = setTimeout(async () => {
              const mine = ++n;
              try {
                const r = await api("live_param_text", { track: o.ch, slot: o.k, name, value: +rg.value, take: on });
                if (mine === n && r.live && r.text != null) { vb.textContent = shown(name, r.text); rg.setAttribute("aria-valuetext", vb.textContent); }
              } catch { /* the next move asks again */ }
            }, 40);
          };
          rg.onchange = () => fxEdit({ [name]: +(+rg.value).toFixed(4) });
          vb.onclick = () => typeText(vb, vb.textContent, `${name} value`, async (txt) => {
            if (live()) {  // the engine finds the travel that shows it, so the setting is kept as a number
              try {
                const r = await api("live_param_text", { track: o.ch, slot: o.k, name, text: txt, take: on });
                if (r.live && typeof r.value === "number") {
                  rg.value = r.value; vb.textContent = r.text ? shown(name, r.text) : txt; if (r.note) toast(r.note);
                  return fxEdit({ [name]: +r.value.toFixed(6) }, true);  // a value right at a step edge stays on its side
                }
              } catch (e) { return toast(e.message); }
            }
            vb.textContent = txt; fxEdit({ [name]: txt }, true);  // kept as text: matched to the plugin when it loads
          });
        };
        const fill = (res) => {
          if (!list.isConnected) return;
          const ql = (B.fxQuery || "").toLowerCase(), hit = res.params.filter((p) => !ql || p.name.toLowerCase().includes(ql));
          q.hidden = res.params.length <= 12;  // a short list needs no search
          for (const p of res.params) if (p.label) units.set(p.name, p.label);
          list.innerHTML = hit.slice(0, SHOW).map((p) => {
            const set = f.params[p.name] != null, step = p.steps > 1 ? 1 / (p.steps - 1) : 0.001, txt = shown(p.name, p.text);
            return `<div class="fxk ${auto.has(p.name) ? "auto" : ""}" title="${esc(p.name)}${auto.has(p.name) ? ": automated" : ""}${set ? ": set here" : ": as the plugin has it"}. Drag the slider, or click the value to type one as the plugin shows it.">
              <span class="kn">${esc(p.name)}${auto.has(p.name) ? " ~" : ""}</span><input type="range" min="0" max="1" step="${step}" value="${p.value}" data-k="${esc(p.name)}" aria-label="${esc(p.name)}" aria-valuetext="${esc(txt)}">
              <button class="v" title="Click to type a value as the plugin shows it (now ${esc(txt)})">${esc(txt)}</button></div>`;
          }).join("") + `<div class="meta">${hit.length > SHOW ? `${SHOW} of ${hit.length} shown: search for the rest. ` : ""}${res.total} setting${res.total === 1 ? "" : "s"}${ql ? `, ${hit.length} match` : ""}${res.live ? " · as the engine plays it" : ""}.</div>`;
          list.querySelectorAll(".fxk").forEach((row) => wirePlug(row, row.querySelector("[data-k]").dataset.k));
          if (B.focus && B.focus.startsWith("fxp:")) focusKnob();
        };
        const failed = (e) => { if (list.isConnected) list.innerHTML = `<span class="meta">${esc(e.message)}</span>`; };
        const last = FXLAST.get(`${on}|${at}`); if (last) fill(last);  // the last reading while this one loads
        ask(false).then(fill, failed);
        if (!host.compact) {
          FXLIVE.at = at; FXLIVE.gen = gen();
          FXLIVE.refill = () => {
            if (!list.isConnected) { FXLIVE.refill = null; return; }
            if (B.hold || list.contains(document.activeElement)) return;  // a hand on a control here: the next edit reads again
            ask(true).then(fill, () => {});
          };
        }
        let qt = null;
        q.oninput = () => { clearTimeout(qt); qt = setTimeout(() => { B.fxQuery = q.value; ask(false).then(fill, () => {}); }, 200); };
      }
    }
    // Drag a strip along the console to move its track (a picked group goes with it); a press that does not travel
    // is a click. B.hold keeps the console from redrawing under the hand.
    const stripDrag = (e, id) => {
      if (e.button || !chsEl) return;
      const x0 = e.clientX; let ids = null, drop = null;
      const clear = () => chsEl.querySelectorAll(".ch.dropL, .ch.dropR").forEach((x) => x.classList.remove("dropL", "dropR"));
      const move = (ev) => {
        if (!ids) { if (Math.abs(ev.clientX - x0) < 5) return; ids = host.dragGroup(id); B.hold++; B.dragged = true; document.body.classList.add("trackDrag"); }
        const a = chsEl.getBoundingClientRect();
        if (ev.clientX < a.left + 30) chsEl.scrollLeft -= 14; else if (ev.clientX > a.right - 30) chsEl.scrollLeft += 14;
        clear(); drop = null;
        for (const s of chsEl.querySelectorAll(".ch[data-ch]")) {
          const r = s.getBoundingClientRect(); if (ev.clientX < r.left - 2 || ev.clientX > r.right + 2) continue;
          if (ids.includes(s.dataset.ch)) break;
          const after = ev.clientX > r.left + r.width / 2; s.classList.add(after ? "dropR" : "dropL"); drop = { id: s.dataset.ch, after }; break;
        }
      };
      const up = () => {
        removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", up);
        if (!ids) return;
        B.hold--; clear(); document.body.classList.remove("trackDrag");
        setTimeout(() => { B.dragged = false; }, 0);  // the click that ends a drag picks nothing
        if (drop) host.move(ids, drop.id, drop.after);
      };
      addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", up);
    };
    // Which strips a gesture takes along. A fader, M or S moves the strip's whole group (Alt: this one alone); without
    // a group, Alt moves every picked strip. Levels and pans go by the same amount from where each was. CTL holds
    // each strip's controls so a gesture on one can move the others.
    const CTL = new Map();
    const mates = (id, e, linked = true) => {
      const t = byId.get(id), g = linked && t && t.group;
      const ids = g ? (e.altKey ? [] : d.tracks.filter((x) => x.group === g).map((x) => x.id)) : e.altKey && host.group && host.isSel && host.isSel(id) ? host.group() : [];
      return ids.filter((x) => x !== id && CTL.has(x)).map((x) => CTL.get(x));
    };
    // the menu opens under the key, so it lands in the same place from the mouse or the keyboard
    const under = (b) => { const rc = b.getBoundingClientRect(); return { clientX: rc.left, clientY: rc.bottom + 2 }; };
    if (chsEl && full) chsEl.addEventListener("wheel", (e) => {  // the wheel runs along the console, or down an insert list too long for its rack
      const list = e.target.closest(".slots"); if (e.deltaX || e.ctrlKey || (list && list.scrollHeight > list.clientHeight + 1)) return;
      if (chsEl.scrollWidth > chsEl.clientWidth) { e.preventDefault(); chsEl.scrollLeft += e.deltaY; }
    }, { passive: false });
    if (chsEl && host.clear) chsEl.addEventListener("click", (e) => { if (e.target === chsEl || e.target.closest(".grpSep, .blank")) host.clear(); });
    // the effects of a strip or of the channel's chain: click for the settings, drag to move, Alt+arrows, Delete
    const wireFx = (el, id) => el.querySelectorAll("[data-fx]").forEach((b) => {
      const k = +b.dataset.fx;
      b.onclick = (e) => {
        if (B.dragged) return;
        if (e.shiftKey) return fxByp(id, k);
        if (isOpen(id, k) && !full) B.fxOpen = null; else openFx(id, k);
        host.redraw();
        const p = B.fxOpen && box.querySelector(".fxPanel"); if (p && !full) p.scrollIntoView({ block: "nearest" });
      };
      b.onpointerdown = (e) => rackDrag(e, b, id, k);
      b.oncontextmenu = (e) => { e.preventDefault(); e.stopPropagation(); fxMenu(e, id, k); };
      b.onkeydown = (e) => {
        if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
          e.preventDefault(); const up = e.key === "ArrowUp", n = chainOf(id).length; if (up ? k === 0 : k === n - 1) return;
          B.focus = `${id}:fx:${up ? k - 1 : k + 1}`; fxMove(id, k, id, up ? k - 1 : k + 2);
        } else if (e.key === "Delete") { e.preventDefault(); e.stopPropagation(); fxDrop(id, k); }
      };
    });
    box.querySelectorAll("[data-ch]").forEach((ch) => {
      const id = ch.dataset.ch, t = byId.get(id), q = (sel) => ch.querySelector(sel);
      const way = q(".slotway"), cap = q(".cap.now"), read = q("button.db"), lo = +way.dataset.lo, v0 = +cap.getAttribute("aria-valuenow");
      let v = v0;
      const show = (x) => { v = +clamp(x, lo, 12).toFixed(1); cap.style.bottom = faderPos(v) + "%"; cap.setAttribute("aria-valuenow", v); read.textContent = dbName(v); liveMix(id, { db: v }, on); };
      const commit = () => { if (v !== v0) set(id, { volume_db: v }); }, nudge = nudger(`${id}:cap`, commit);
      CTL.set(id, { id, t, fader: { show: (x) => show(x), get: () => v, v0 } });
      way.onpointerdown = (ev) => {
        const y0 = ev.clientY, p0 = faderPos(v), s0 = v, gang = mates(id, ev).map((c) => ({ c, f: c.fader, from: c.fader.get() }));
        cap.focus({ preventScroll: true });
        drag(way, ev, (e, bx) => {
          show(step(dbAt(clamp(p0 + (y0 - e.clientY) / bx.height * 100 * (e.shiftKey ? 0.25 : 1), 0, 100)), e.shiftKey ? 0.1 : 0.5));
          gang.forEach((g) => g.f.show(g.from + (v - s0)));
        }, (ok) => {
          if (!gang.length) { if (ok) commit(); else if (v !== v0) show(v0); return; }
          if (!ok) { if (v !== v0) { show(v0); gang.forEach((g) => g.f.show(g.f.v0)); } return; }
          sendAll([[id, v, v0], ...gang.map((g) => [g.c.id, g.f.get(), g.f.v0])].filter(([, a, b]) => a !== b)
            .map(([x, a]) => ["track_update", { track: x, volume_db: a }]));
        });
      };
      way.ondblclick = () => { show(0); commit(); };
      cap.onkeydown = (e) => {
        const by = { ArrowUp: 0.5, ArrowRight: 0.5, ArrowDown: -0.5, ArrowLeft: -0.5, PageUp: 3, PageDown: -3 }[e.key];
        if (!by && e.key !== "Home") return;
        e.preventDefault(); show(e.key === "Home" ? 0 : v + (e.shiftKey && Math.abs(by) < 1 ? by / 5 : by)); nudge();
      };
      read.onclick = () => typeIn(read, v, "Level in dB", (x) => { show(x); commit(); });
      const clipL = q("[data-clip]"); if (clipL) clipL.onclick = () => { const s = MS.get(id); if (s) s.clip = false; meters(); };
      wireFx(ch, id);
      ch.querySelectorAll("[data-byp]").forEach((b) => b.onclick = () => fxByp(id, +b.dataset.byp));
      ch.querySelectorAll("[data-fxrm]").forEach((b) => b.onclick = () => fxDrop(id, +b.dataset.fxrm));
      ch.querySelectorAll('[data-add="fx"]').forEach((b) => b.onclick = () => openDevicePicker(false, (dev) => fxNew(id, dev)));
      const allb = q("[data-allbyp]"); if (allb) allb.onclick = () => {
        const list = inRack(chainOf(id)), off = !list.every((x) => x.f.bypass);
        sendAll(list.filter((x) => !!x.f.bypass !== off).map((x) => ["fx_update", { track: id, index: x.k, bypass: off }]));
      };
      const sc = q("[data-screen]"); if (sc) sc.onclick = () => { if (host.select && t) host.select(id, {}); if (B.tab === "channel" && B.ch === id) { B.tab = "master"; B.fxOpen = null; host.redraw(); } else openChannel(id); };
      ch.oncontextmenu = (e) => { if (e.target.closest("input")) return; e.preventDefault(); stripMenu(e, id); };
      const fd = q("[data-found]"); if (fd) fd.onclick = showFound;
      const sum = q("[data-tomix]"); if (sum && host.toMix) sum.onclick = () => host.toMix(id);
      if (host.select && t) {
        // a click anywhere on the strip that is not a control picks it; the name plate and the top drag it along
        ch.addEventListener("click", (e) => {
          if (B.dragged || e.target.closest("button, input, select, .slotway, .pan, .ik, .fxPanel")) return;
          host.select(id, e);
          if (full && B.tab === "channel" && !e.ctrlKey && !e.shiftKey && !e.metaKey && B.ch !== id) openChannel(id);  // the channel view goes along
        });
        if (host.move) [q(".plate"), q(".chTop")].forEach((h) => h && h.addEventListener("pointerdown", (e) => stripDrag(e, id)));
      }
      if (!t) return;  // the master strip has a level and a chain; the rest is per track
      // the input section: it edits the strip's builtin:input effect, and puts one first in the chain when there is none
      const inp = inputAt(t.fx);
      const inSet = (params) => inp >= 0 ? send("fx_update", { track: id, index: inp, params }, rev) : send("fx_add", { track: id, device: { type: "builtin", name: "input", params }, index: 0 }, rev, () => fxCame(id, 0));
      ch.querySelectorAll(".ik[data-in]").forEach((el) => {
        const def = INPUT.find((x) => x.name === el.dataset.in), k = (inp >= 0 && t.fx[inp].settings.find((s) => s.name === def.name)) || { ...def, value: def.default }, i0 = k.value; let x = i0;
        const em = el.querySelector("em"), lab = em.textContent, show = (y) => { x = y; TTFx.turn(el, knobPos(k, x)); em.textContent = knobName(k, x).replace(" kHz", "k").replace(/ (Hz|dB)/, ""); if (inp >= 0) liveMix(id, { fx: inp, params: { [k.name]: x } }, on); };
        const go = () => { em.textContent = lab; if (x !== i0) inSet({ [k.name]: x }); }, nudge = nudger(`${id}:in:${k.name}`, go);
        el.onpointerdown = (ev) => {
          const y0 = ev.clientY, x0 = ev.clientX, p0 = knobPos(k, x); el.focus({ preventScroll: true });
          drag(el, ev, (e) => show(knobAt(k, clamp(p0 + ((y0 - e.clientY) + (e.clientX - x0)) / (e.shiftKey ? 700 : 140), 0, 1))), (ok) => { if (!ok && x !== i0) show(i0); go(); });
        };
        el.ondblclick = () => { show(k.default); go(); };
        el.onkeydown = (e) => { const by = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 }[e.key]; if (!by && e.key !== "Home") return; e.preventDefault(); show(e.key === "Home" ? k.default : knobAt(k, clamp(knobPos(k, x) + by * (e.shiftKey ? 0.004 : 0.02), 0, 1))); nudge(); };
      });
      const ph = q('.ph[data-in="phase"]'); if (ph) ph.onclick = () => inSet({ phase: ph.classList.contains("on") ? 0 : 1 });
      const pan = q(".pan"), lab = q(".pan .pv"), p0 = t.pan; let p = p0;
      const showPan = (x) => {
        p = clamp(+x.toFixed(2), -1, 1); if (Math.abs(p) < 0.03) p = 0;
        TTFx.turn(pan, (p + 1) / 2); pan.setAttribute("aria-valuenow", p); lab.textContent = panName(p); liveMix(id, { pan: p }, on);
      };
      const commitPan = () => { if (p !== p0) set(id, { pan: p }); }, nudgePan = nudger(`${id}:pan`, commitPan);
      CTL.get(id).pan = { show: (x) => showPan(x), get: () => p, p0 };
      pan.onpointerdown = (ev) => {
        const x0 = ev.clientX, y0 = ev.clientY, start = p, gang = mates(id, ev, false).filter((c) => c.pan).map((c) => ({ c, k: c.pan, from: c.pan.get() }));
        pan.focus({ preventScroll: true });
        drag(pan, ev, (e) => {
          showPan(step(start + ((e.clientX - x0) - (e.clientY - y0)) / (e.shiftKey ? 600 : 120), e.shiftKey ? 0.01 : 0.05));
          gang.forEach((g) => g.k.show(g.from + (p - start)));
        }, (ok) => {
          if (!gang.length) { if (ok) commitPan(); else if (p !== p0) showPan(p0); return; }
          if (!ok) { if (p !== p0) { showPan(p0); gang.forEach((g) => g.k.show(g.k.p0)); } return; }
          sendAll([[id, p, p0], ...gang.map((g) => [g.c.id, g.k.get(), g.k.p0])].filter(([, a, b]) => a !== b)
            .map(([x, a]) => ["track_update", { track: x, pan: a }]));
        });
      };
      pan.ondblclick = () => { showPan(0); commitPan(); };
      pan.onkeydown = (e) => {
        const by = { ArrowRight: 0.05, ArrowUp: 0.05, ArrowLeft: -0.05, ArrowDown: -0.05 }[e.key];
        if (!by && e.key !== "Home") return;
        e.preventDefault(); showPan(e.key === "Home" ? 0 : p + (e.shiftKey ? by / 5 : by)); nudgePan();
      };
      // the send list is stored whole, so every send edit carries the revision the console read
      const sendList = (list) => send("track_update", { track: id, sends: list.map((y) => ({ to: y.id || y.to, db: y.db, ...(y.pre ? { pre: true } : {}) })) }, rev);
      const sendSet = (k, what) => sendList(t.sends.map((y, j) => j === k ? { ...y, ...what } : y));
      ch.querySelectorAll("[data-send]").forEach((b) => {
        const k = +b.dataset.send, x = t.sends[k], bar = b.querySelector("i"), txt = b.querySelector("b"); let s = x.db;
        const show = (y) => { s = +clamp(y, -60, 12).toFixed(1); bar.style.width = faderPos(s) + "%"; txt.textContent = dbName(s); b.setAttribute("aria-valuenow", s); liveMix(id, { to: x.id || x.to, db: s }, on); };
        const type = () => typeIn(b, x.db, `Send to ${esc(x.to)} in dB`, (y) => sendSet(k, { db: +clamp(y, -60, 12).toFixed(1) })), go = () => { if (s !== x.db) sendSet(k, { db: s }); }, nudge = nudger(`${id}:snd:${k}`, go);
        b.onpointerdown = (ev) => {
          const p0 = faderPos(s), x0 = ev.clientX;
          drag(b, ev, (e, bx) => show(step(dbAt(clamp(p0 + (e.clientX - x0) / bx.width * 100 * (e.shiftKey ? 0.25 : 1), 0, 100)), e.shiftKey ? 0.1 : 0.5)), (ok) => { if (ok) go(); else if (s !== x.db) show(x.db); else type(); });
        };
        b.onkeydown = (e) => { const by = { ArrowUp: 0.5, ArrowRight: 0.5, ArrowDown: -0.5, ArrowLeft: -0.5 }[e.key]; if (e.key === "Enter") { e.preventDefault(); type(); } else if (by) { e.preventDefault(); show(s + (e.shiftKey ? by / 5 : by)); nudge(); } else if (e.key === "Delete") { e.stopPropagation(); sendList(t.sends.filter((y, j) => j !== k)); } };
        b.oncontextmenu = (e) => { e.preventDefault(); e.stopPropagation(); menu(e, [[`Send to ${x.to}`], [x.pre ? "After the fader" : "Before the fader", () => sendSet(k, { pre: !x.pre })], ["Level to 0 dB", () => sendSet(k, { db: 0 })], ["Type a level…", type], ...(full && byId.has(x.id) ? [[`Open ${x.to}`, () => openChannel(x.id)]] : []), ["Remove the send", () => sendList(t.sends.filter((y, j) => j !== k))]]); };
      });
      ch.querySelectorAll("[data-pre]").forEach((b) => b.onclick = () => sendSet(+b.dataset.pre, { pre: !t.sends[+b.dataset.pre].pre }));
      ch.querySelectorAll("[data-sendrm]").forEach((b) => b.onclick = () => sendList(t.sends.filter((y, j) => j !== +b.dataset.sendrm)));
      const sk = q('[data-add="send"]');
      if (sk) sk.onclick = () => menu(under(sk), buses.filter((b) => b.id !== id && !sendsTo(t, b))
        .map((b) => [`Send to ${b.name}`, () => sendList([...t.sends, { id: b.id, db: -12 }])]));
      ch.querySelectorAll('[data-add="out"]').forEach((ok) => ok.onclick = () => menu(under(ok), [{ id: "master", name: "Master" }, ...buses.filter((b) => b.id !== id)]
        .map((b) => [`${b.id === (t.output_id || t.output) ? "• " : ""}Out to ${b.name}`, () => { if (b.id !== (t.output_id || t.output)) set(id, { output: b.id }); }])));
      const gk = q("[data-grpk]"); if (gk) gk.onclick = () => groupMenu(under(gk), id);
      // M and S: the group (or, with Alt, every picked strip) goes the way this one goes
      const flip = (k) => (e) => {
        const to = !t[k], gang = mates(id, e).filter((c) => c.t && !c.t[k] !== !to);
        if (!gang.length) return set(id, { [k]: to });
        sendAll([id, ...gang.map((c) => c.id)].map((x) => ["track_update", { track: x, [k]: to }]));
      };
      q(".ms .m").onclick = flip("mute");
      q(".ms .s").onclick = flip("solo");
      q(".ms .s").oncontextmenu = (e) => { e.preventDefault(); e.stopPropagation(); set(id, { solo_safe: !t.solo_safe }); };
    });
    // ---- the centre section and the channel page
    const C = box.querySelector(".ctr");
    if (C) {
      C.querySelectorAll("[data-ct]").forEach((b) => b.onclick = () => {
        if (b.dataset.ct === "master") { B.tab = "master"; return host.redraw(); }
        openChannel(B.ch && chainOf(B.ch) ? B.ch : (host.group && host.group()[0]) || (d.tracks[0] || { id: "master" }).id);
      });
      C.querySelectorAll("[data-cn]").forEach((b) => b.onclick = () => {
        const order = [...plain, ...busStrips].map((x) => x.t.id).concat("master"), id = order[(order.indexOf(B.ch) + +b.dataset.cn + order.length) % order.length];
        if (host.select && id !== "master") host.select(id, {}); openChannel(id); if (window.TTMix) TTMix.marks(true);
      });
      const chain = C.querySelector(".fxChain"); if (chain) wireFx(chain, B.ch);
      C.querySelectorAll("[data-quick]").forEach((b) => b.onclick = () => {
        const id = B.ch;
        if (b.dataset.quick) fxNew(id, `builtin:${b.dataset.quick}`, true); else openDevicePicker(false, (dev) => fxNew(id, dev, true));
      });
      TTCentre.wire(C, { d, B, host, send, sendAll, typeIn, drag, clearClips });
      TTCentre.paint(); TTCentre.wake();
    }
    meters();  // the live peaks, without waiting for the next frame
    if (B.focus && B.focus.startsWith("fxp:")) {  // a setting just sent keeps the focus (a plugin's list fills in later)
      focusKnob(); if (!P || (opened && opened.type !== "vst3")) B.focus = null;
    } else if (B.focus) {  // a control nudged from the keyboard keeps the focus through its own redraw
      const [id, what, n] = B.focus.split(":"), ch = [...box.querySelectorAll("[data-ch]")].find((x) => x.dataset.ch === id);
      B.focus = null; const el = ch && ch.querySelector(what === "pan" ? ".pan" : what === "fx" ? `[data-fx="${n}"]` : what === "in" ? `[data-in="${n}"]` : what === "snd" ? `[data-send="${n}"]` : ".cap.now"); if (el) el.focus({ preventScroll: true });
    }
  }
  return { render, meters, faderPos, panName, dbName };
})();

// ---------------------------------------------------------------- the MIX room and the Desk's Mixer tab
// Both show what the Desk is editing (the session, or the take it has open) and edit it. The MIX room is the full
// console; the Desk's tab is the compact one (levels, pan, M/S; a strip's summary opens it in the MIX room).
const TTMix = (() => {
  const $m = (s) => document.querySelector(s);
  const R = { data: null, version: null, take: undefined, busy: false, again: false, err: null, sig: "", B: { hold: 0, focus: null, fxOpen: null, tab: "master", ch: null } };
  let prefs = { hide: {}, narrow: false };
  try { prefs = { ...prefs, ...JSON.parse(localStorage.getItem("tt.mix") || "{}") }; } catch { /* defaults */ }
  const save = () => { try { localStorage.setItem("tt.mix", JSON.stringify(prefs)); } catch { /* this page only */ } };
  const where = () => document.body.dataset.room === "mix" ? "room" : document.body.dataset.room === "desk" && S.tab === "mixer" ? "tab" : null;
  const boxOf = (w) => w === "room" ? $m("#mixBody") : w === "tab" ? $m("#mixer") : null;
  async function load(force = false) {
    if (!S.doc) { R.data = null; draw(true); return; }
    const take = S.take || "session";
    if (R.take !== take) { R.take = take; R.version = null; R.data = null; Object.assign(R.B, { fxOpen: null, tab: "master", ch: null, store: false, copied: null }); }
    if (R.busy) { R.again = true; return; }
    R.busy = true;
    try {
      const res = await api("seat_bench", { seat: "mix", take, have: force ? null : R.version }, null);
      if (!res.unchanged) { R.data = res; R.version = res.version; }
      R.err = null;
    } catch (e) { R.err = e.message; }
    R.busy = false;
    if (R.again) { R.again = false; return load(); }
    const id = R.B.openLast, t = id && R.data && (id === "master" ? R.data.master : R.data.tracks.find((x) => x.id === id));
    if (t) { R.B.openLast = null; if (t.fx.length) R.B.fxOpen = { ch: id, k: t.fx.length - 1, label: t.fx[t.fx.length - 1].label }; }  // the effect just added from the channel page opens
    draw();
  }
  function draw(force = false) {
    const w = where(), box = boxOf(w); if (!box) return;
    if (!force && (R.B.hold || (box.contains(document.activeElement) && ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)))) return;
    // the picked tracks are not in the signature: a pick only moves the marks (marks()), it does not rebuild
    if (S.doc) loadSoundNames();
    const { fxOpen, tab, ch, store, landed } = R.B, sig = JSON.stringify([w, R.version, R.err, !!S.doc, prefs, fxOpen, tab, ch, !!store, landed, SOUNDS.names.size]);
    if (!force && sig === R.sig && box.firstElementChild) { marks(false); return; }
    R.sig = sig;
    head();
    if (!S.doc) { box.innerHTML = `<div class="empty">Open or create a project to mix it.</div>`; return; }
    if (!R.data) { box.innerHTML = `<div class="empty">${R.err ? esc(R.err) : "Reading the mix…"}</div>`; return; }
    TTConsole.render(box, R.data, R.B, {
      take: S.take || null, compact: w === "tab", fill: true, hide: prefs.hide, narrow: prefs.narrow,
      isSel: (id) => S.sel.tracks.has(id),
      active: () => !!where(), redraw: () => draw(true),
      reload: async () => { R.version = null; await load(); loadState().catch(() => {}); },
      select: (id, e) => pickTrack(id, e, "mix"),
      clear: () => clearTrackSel("mix"),
      dragGroup: (id) => dragGroup(id, "mix"),
      group: () => S.doc ? S.doc.tracks.map((t) => t.id).filter((x) => S.sel.tracks.has(x)) : [],
      move: (ids, target, after) => moveTracks(ids, target, after),
      toMix: (id) => { if (id !== "master") S.sel.track = id; R.reveal = true; window.Studio?.room("mix"); },
    });
    if (R.reveal) { R.reveal = false; marks(true); }
  }
  // Show the picked tracks on the console without redrawing it; scroll: bring the one in front into view.
  function marks(scroll) {
    const box = boxOf(where());
    if (!box) { if (scroll) R.reveal = true; return; }  // the console is hidden: it scrolls when it next shows
    box.querySelectorAll(".chs .ch[data-ch]").forEach((ch) => ch.classList.toggle("sel", S.sel.tracks.has(ch.dataset.ch)));
    const chs = box.querySelector(".chs"), id = S.sel.track;
    const el = scroll && id && chs && [...chs.querySelectorAll(".ch[data-ch]")].find((x) => x.dataset.ch === id);
    if (!el) return;
    const a = chs.getBoundingClientRect(), b = el.getBoundingClientRect();
    const by = b.left < a.left + 8 ? b.left - a.left - 8 : b.right > a.right - 8 ? b.right - a.right + 8 : 0;
    if (by) chs.scrollLeft += by;  // at once: a redraw mid-animation would keep a half-way scroll
  }
  function head() {
    const src = $m("#mixSrc"); if (!src) return;
    src.textContent = !S.doc ? "NO PROJECT" : S.take ? `${S.take.toUpperCase()} · TAKE` : `SESSION · REV ${S.doc.rev ?? "?"}`;
    src.classList.toggle("tk", !!S.take);
    const r = R.data && R.data.render, over = !!r && r.true_peak_dbtp != null && r.true_peak_dbtp > +R.data.master.ceiling_db + 0.05;
    $m("#mixRead").innerHTML = r ? `<span>${r.lufs != null ? r.lufs : "—"}<i>LUFS</i></span><span class="${over ? "over" : ""}">${r.true_peak_dbtp != null ? r.true_peak_dbtp : "—"}<i>dBTP</i></span>${r.stale ? `<span class="warn">RENDER OLDER THAN THE MIX</span>` : ""}` : `<span class="dim">NOT RENDERED YET</span>`;
    document.querySelectorAll("#mixShow button").forEach((b) => { const shown = !prefs.hide[b.dataset.sec]; b.classList.toggle("on", shown); b.setAttribute("aria-pressed", shown); });
    document.querySelectorAll("#mixWidth button").forEach((b) => b.classList.toggle("on", (b.dataset.w === "n") === !!prefs.narrow));
  }
  document.querySelectorAll("#mixShow button").forEach((b) => b.onclick = () => { prefs.hide[b.dataset.sec] = !prefs.hide[b.dataset.sec]; save(); draw(true); });
  document.querySelectorAll("#mixWidth button").forEach((b) => b.onclick = () => { prefs.narrow = b.dataset.w === "n"; save(); draw(true); });
  window.addEventListener("resize", () => { if (where()) draw(true); });
  // In the MIX room M and S work on the picked strips (all of them go the way the one in front goes).
  document.addEventListener("keydown", (e) => {
    if (where() !== "room" || e.ctrlKey || e.altKey || e.metaKey || e.repeat || e.defaultPrevented || !S.doc || !$m("#modal").classList.contains("hidden") || document.querySelector(".sheet:not(.hidden)")) return;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
    const k = { m: "mute", s: "solo" }[e.key.toLowerCase()], ids = S.doc.tracks.filter((t) => S.sel.tracks.has(t.id)); if (!k || !ids.length) return;
    const front = ids.find((t) => t.id === S.sel.track) || ids[0], to = !front[k]; e.preventDefault();
    (async () => { try { for (const t of ids) if (!!t[k] !== to) await api("track_update", { track: t.id, [k]: to }); } catch (x) { toast(x.message); } R.version = null; await load(); loadState().catch(() => {}); })();
  });
  // called by renderAll (the Desk's state reloaded) and when the room or tab opens
  return { refresh: () => { if (where()) load(); }, show: () => { R.reveal = true; return load(true); }, marks };
})();
window.TTConsole = TTConsole; window.TTMix = TTMix;  // app.js reaches them as window.* (a top-level const is not one)

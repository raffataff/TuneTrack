// The console's centre section, right of the master fader in the MIX room: two VU meters and the phase meter, the last
// render's loudness against the target, the stored mixes (scenes A to H) and the control room (level, dim, mono, and
// keys that let every solo, mute and clip lamp go). console.js draws the CHANNEL page in the same place.
// The needles read the mix itself: the live engine's level (state `stereo`), or a render playing in the page (MON).
"use strict";
const TTCentre = (() => {
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const LETTERS = "ABCDEFGH".split("");

  // ---- the VU meters: 0 VU is -18 dBFS (a sine), and the needle takes about 300 ms, as the real ones do
  const VU = { v: [0, 0], c: 0, on: false, raf: 0, at: 0 };
  const swing = (vu) => clamp(Math.pow(10, vu / 20) / Math.pow(10, 3 / 20), 0, 1.06);  // where a reading sits, 0..1
  const needle = (x) => -46 + 92 * x;
  const MARKS = [-20, -10, -7, -5, -3, -2, -1, 0, 1, 2, 3];
  function face(side) {
    const at = (vu, r) => { const a = needle(swing(vu)) * Math.PI / 180; return [70 + r * Math.sin(a), 92 - r * Math.cos(a)]; };
    const arc = (a, b, r) => { const p = at(a, r), q = at(b, r); return `M${p[0].toFixed(1)} ${p[1].toFixed(1)}A${r} ${r} 0 0 1 ${q[0].toFixed(1)} ${q[1].toFixed(1)}`; };
    return `<div class="vu" data-vu="${side}" title="VU meter, ${side ? "right" : "left"}: 0 is −18 dBFS. It follows the mix while LIVE or a render plays.">
      <svg viewBox="0 0 140 84" aria-hidden="true"><path class="va" d="${arc(-40, 0, 66)}"/><path class="vr" d="${arc(0, 3, 66)}"/>
      ${MARKS.map((v) => { const a = at(v, 66), b = at(v, v % 10 && v < 0 ? 70 : 73), t = at(v, 79); return `<path class="${v > 0 ? "vr" : "vm"}" d="M${a[0].toFixed(1)} ${a[1].toFixed(1)}L${b[0].toFixed(1)} ${b[1].toFixed(1)}"/>${[-20, -10, -5, -3, 0, 3].includes(v) ? `<text class="${v > 0 ? "red" : ""}" x="${t[0].toFixed(1)}" y="${(t[1] + 2).toFixed(1)}">${v > 0 ? "+" + v : Math.abs(v)}</text>` : ""}`; }).join("")}
      <text class="vn" x="70" y="52">VU</text><text class="vs" x="70" y="78">${side ? "RIGHT" : "LEFT"}</text><g class="ndl"><path d="M70 92V22"/></g></svg><i class="pklamp"></i></div>`;
  }
  function paintNeedles() {
    document.querySelectorAll(".ctr .vu").forEach((el) => {
      const x = VU.v[+el.dataset.vu]; el.querySelector(".ndl").style.transform = `rotate(${needle(x).toFixed(2)}deg)`;
      el.querySelector(".pklamp").classList.toggle("on", x > swing(1.5));
    });
    document.querySelectorAll(".ctr .corr").forEach((el) => {
      const lit = VU.v[0] + VU.v[1] > 0.02; el.classList.toggle("on", lit); el.classList.toggle("bad", lit && VU.c < -0.05);
      el.querySelector("i").style.left = `${50 + 50 * clamp(VU.c, -1, 1)}%`; el.querySelector("b").textContent = lit ? (VU.c > 0 ? "+" : VU.c < 0 ? "−" : "") + Math.abs(VU.c).toFixed(2) : "";
    });
  }
  const here = () => !document.hidden && !!document.querySelector(".ctr .vu")?.offsetParent;
  function reading() {  // [rms left, rms right, correlation] of what plays now, null when nothing does
    const st = S.eng.st; if (liveMode() && st && st.on && st.playing && !st.audition) return st.stereo || null;
    const m = MON.levels(); return m && m.stereo;
  }
  function run(now) {
    VU.raf = 0; if (!here()) return;
    const dt = Math.min(0.1, (now - (VU.at || now)) / 1000); VU.at = now;
    const st = reading(), k = 1 - Math.exp(-dt / 0.085); let moving = !!st;
    for (let i = 0; i < 2; i++) {
      const want = st && st[i] > 1e-6 ? swing(20 * Math.log10(st[i] * Math.SQRT2) + 18) : 0;
      VU.v[i] += (want - VU.v[i]) * k; if (VU.v[i] > 0.001) moving = true; else VU.v[i] = 0;
    }
    if (st && st[2] != null) VU.c += (st[2] - VU.c) * k;
    paintNeedles(); if (S.audio.playing) TTConsole.meters();  // a render playing here moves the master's meter as well
    if (moving) VU.raf = requestAnimationFrame(run); else { VU.at = 0; TTConsole.meters(); }
  }
  const wake = () => { if (!VU.raf && here() && reading()) { VU.at = 0; VU.raf = requestAnimationFrame(run); } };
  setInterval(wake, 120);

  const vus = () => `<div class="vus">${face(0)}${face(1)}</div>
    <div class="corr" title="Phase: how alike left and right are. +1 is mono, 0 is wide, and below 0 parts of the mix vanish when it is played in mono."><span>−1</span><div><u></u><i></i></div><span>+1</span><b></b></div>`;

  // ---- the master page
  function html(d, B) {
    const r = d.render, m = d.master, scenes = new Map((d.scenes || []).map((s) => [s.slot, s]));
    const over = r && r.lufs != null ? +(r.lufs - m.target_lufs).toFixed(1) : null, tpOver = r && r.true_peak_dbtp != null && r.true_peak_dbtp > +m.ceiling_db + 0.05;
    const bands = r ? Object.entries(r.bands_pct) : [], top = Math.max(1, ...bands.map((b) => b[1]));
    const pos = r && r.lufs != null ? clamp((r.lufs - m.target_lufs + 9) / 18, 0, 1) * 100 : null;
    const solos = d.tracks.filter((t) => t.solo).length, mutes = d.tracks.filter((t) => t.mute).length;
    return `<section class="cs loudS"><h4>LOUDNESS<span>${r ? (r.stale ? "RENDER IS OLDER THAN THE MIX" : "LAST RENDER") : "NOT RENDERED YET"}</span></h4>
        <div class="glass loudG"><div class="big"><b class="${over != null && Math.abs(over) > 1 ? "amb" : ""}">${r && r.lufs != null ? r.lufs : "—"}</b><i>LUFS</i></div>
          <div class="big"><b class="${tpOver ? "bad" : ""}">${r && r.true_peak_dbtp != null ? r.true_peak_dbtp : "—"}</b><i>dBTP PEAK</i></div>
          <div class="goal" title="Where the last render sits around the target: the middle is on it, one mark is 3 LU"><u></u>${pos != null ? `<i style="left:${pos}%"></i>` : ""}</div>
          <div class="set">TARGET <button class="v" data-c="lufs" title="The loudness a render is brought to. Click to type it.">${esc(m.target_lufs)}</button></div><div class="set">CEILING <button class="v" data-c="ceil" title="The highest peak a render may have. Click to type it.">${esc(m.ceiling_db)}</button></div></div>
        ${bands.length ? `<div class="bandsC" title="Band balance of the last render">${bands.map(([k, v]) => `<div title="${esc(k.replace(/_/g, " "))}: ${v}%"><i style="height:${v / top * 100}%"></i></div>`).join("")}</div><div class="bandsL">${bands.map(([k]) => `<span>${esc(k.replace(/_/g, " ").replace(/^low mids?$/i, "lo mid").replace(/^high mids?$/i, "hi mid"))}</span>`).join("")}</div>` : ""}</section>
      <section class="cs"><h4>SCENES<span>${B.store ? "NOW PRESS A SLOT TO STORE THE MIX IN" : scenes.size ? "RIGHT-CLICK: NAME, RECALL A PART" : "STORE, THEN A SLOT"}</span></h4>
        <div class="scenes ${B.store ? "arm" : ""}"><button class="store ${B.store ? "on" : ""}" data-c="store" aria-pressed="${!!B.store}" title="Store the whole mix as it is: press this, then a slot">STORE</button>${LETTERS.map((s) => { const x = scenes.get(s); return `<button data-scene="${s}" class="${x ? "has" : ""} ${x && x.now ? "now" : ""}" title="${x ? `Scene ${s}${x.name ? ` · ${esc(x.name)}` : ""}${x.now ? ": the mix is exactly this" : ". Click to bring this mix back (Ctrl+Z undoes it)"}` : `Slot ${s} is empty. Press STORE, then this, to keep the mix here`}"><b>${s}</b><span>${x ? esc(x.name || "stored") : ""}</span></button>`; }).join("")}</div></section>
      <section class="cs room2"><h4>CONTROL ROOM<span>WHAT YOU HEAR, NEVER THE MIX</span></h4>
        <div class="croom"><div class="bigk" role="slider" tabindex="0" aria-label="Monitor level" aria-valuemin="-60" aria-valuemax="0" title="Monitor level. Drag up or down, double-click for full level. It changes what you hear, not the mix.">${TTFx.dial(1 + MON.db / 60)}<b class="v"></b><em>MONITOR</em></div>
          <div class="ckeys"><button data-c="dim" class="lk amber" title="Dim: 20 dB quieter, to talk over the music">DIM</button><button data-c="mono" class="lk cyan" title="Mono: hear the mix folded to one channel, to check what disappears">MONO</button>
          <button data-c="solos" class="lk green ${solos ? "on" : ""}" ${solos ? "" : "disabled"} title="${solos ? `Let ${solos} solo${solos === 1 ? "" : "s"} go` : "Nothing is soloed"}">SOLO CLEAR</button><button data-c="mutes" class="lk amber ${mutes ? "on" : ""}" ${mutes ? "" : "disabled"} title="${mutes ? `Unmute ${mutes} strip${mutes === 1 ? "" : "s"}` : "Nothing is muted"}">MUTE CLEAR</button>
          <button data-c="clips" class="lk red" title="Clear every clip lamp">CLIP CLEAR</button></div></div></section>
      <div class="badge" aria-hidden="true"><b>TUNETRACK</b><span>MIXING CONSOLE</span></div>`;
  }

  function showMon(el) {
    const k = el.querySelector(".bigk"); if (!k) return;
    TTFx.turn(k, 1 + MON.db / 60); k.setAttribute("aria-valuenow", MON.db); k.querySelector(".v").textContent = MON.db <= -60 ? "OFF" : `${MON.db.toFixed(0).replace("-0", "0")} dB`;
    el.querySelector('[data-c="dim"]').classList.toggle("on", MON.dim); el.querySelector('[data-c="mono"]').classList.toggle("on", MON.mono);
  }

  // x: {d, B, host, send, sendAll, typeIn, drag, clearClips}, console.js's own ways of editing
  function wire(el, x) {
    const { d, B, send, host } = x, q = (s) => el.querySelector(s), key = (k, fn) => { const b = q(`[data-c="${k}"]`); if (b) b.onclick = () => fn(b); };
    if (!q(".croom")) return;
    const scenes = new Map((d.scenes || []).map((s) => [s.slot, s]));
    key("lufs", (b) => x.typeIn(b, d.master.target_lufs, "Target loudness in LUFS", (v) => send("project_set", { target_lufs: v })));
    key("ceil", (b) => x.typeIn(b, d.master.ceiling_db, "Ceiling in dB", (v) => send("project_set", { ceiling_db: v })));
    key("store", () => { B.store = !B.store; host.redraw(); });
    const store = async (s) => { B.store = false; if (await send("mix_scene", { op: "save", slot: s })) toast(`The mix is stored in scene ${s}.`, true); };
    const recall = async (s, what = null) => {
      const r = await send("mix_scene", { op: "recall", slot: s, ...(what ? { what } : {}) });
      if (r) toast([`Scene ${s}${scenes.get(s)?.name ? ` (${scenes.get(s).name})` : ""} is back${what ? `: ${what.join(", ")}` : ""}.`, ...(r.notes || [])].join(" "), true);
    };
    const name = (s) => { const v = prompt(`Name for scene ${s}`, scenes.get(s)?.name || ""); if (v != null) send("mix_scene", { op: "name", slot: s, name: v.trim() }); };
    el.querySelectorAll("[data-scene]").forEach((b) => {
      const s = b.dataset.scene, has = scenes.has(s);
      b.onclick = () => B.store ? store(s) : has ? recall(s) : toast(`Slot ${s} is empty. Press STORE, then ${s}, to keep the mix there.`, true);
      b.oncontextmenu = (e) => {
        e.preventDefault();
        menu(e, has ? [[`Scene ${s}${scenes.get(s).name ? ` · ${scenes.get(s).name}` : ""}`], ["Bring all of it back", () => recall(s)], ["Only the levels", () => recall(s, ["levels"])], ["Only the pans", () => recall(s, ["pans"])], ["Only the inserts", () => recall(s, ["inserts"])], ["Only the sends", () => recall(s, ["sends"])], ["Only mutes and solos", () => recall(s, ["mutes"])],
          ["Change it"], ["Store the mix here", () => store(s)], ["Name it…", () => name(s)], ["Empty this slot", () => send("mix_scene", { op: "delete", slot: s })]]
          : [[`Slot ${s}, empty`], ["Store the mix here", () => store(s)]]);
      };
    });
    key("dim", () => { MON.set({ dim: !MON.dim }); showMon(el); });
    key("mono", () => { MON.set({ mono: !MON.mono }); showMon(el); });
    key("solos", () => x.sendAll(d.tracks.filter((t) => t.solo).map((t) => ["track_update", { track: t.id, solo: false }])));
    key("mutes", () => x.sendAll(d.tracks.filter((t) => t.mute).map((t) => ["track_update", { track: t.id, mute: false }])));
    key("clips", () => x.clearClips());
    const k = q(".bigk"), to = (v) => { MON.set({ db: Math.round(clamp(v, -60, 0)) }); showMon(el); };
    k.onpointerdown = (ev) => { const y0 = ev.clientY, v0 = MON.db; k.focus({ preventScroll: true }); x.drag(k, ev, (e) => to(v0 + (y0 - e.clientY) * (e.shiftKey ? 0.08 : 0.35)), () => {}); };
    k.ondblclick = () => to(0);
    k.onkeydown = (e) => { const by = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 6, PageDown: -6 }[e.key]; if (by) { e.preventDefault(); to(MON.db + by); } };
    showMon(el);
  }
  // the engine told the page about another window's dim or mono
  if (typeof liveES !== "undefined") liveES.addEventListener("message", () => { const el = here() && document.querySelector(".ctr"); if (el) showMon(el); });
  return { vus, html, wire, paint: paintNeedles, wake };
})();

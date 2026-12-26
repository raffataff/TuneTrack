// What the console draws of an effect: the curve a strip's screen shows, the big EQ and dynamics graphs of the channel
// view, and the dials. The curves are worked out from the same filters the built-in effects are made of (synths.py),
// so what is drawn is what plays; a plugin's own curve is not known here and is not guessed.
// An effect is as seat_bench gives it: {type, name, params, settings: [{name, value, default, lo, hi, step, unit, log}]}.
"use strict";
const TTFx = (() => {
  const SR = 48000, F0 = 20, F1 = 20000;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const builtin = (f, ...names) => f.type === "builtin" && names.includes(f.name);
  const val = (f, k) => { const s = (f.settings || []).find((x) => x.name === k); return s ? (typeof s.value === "number" ? s.value : s.default) : +(f.params || {})[k] || 0; };
  const vals = (f) => Object.fromEntries((f.settings || []).map((s) => [s.name, typeof s.value === "number" ? s.value : s.default]));

  // ---- frequency response, in dB. w: how far f is from the filter's own frequency, as its digital filter has it
  const tan = (f) => Math.tan(Math.PI * Math.min(f, SR * 0.4999) / SR), rel = (f, fc) => tan(f) / tan(fc);
  const lin = (db) => Math.pow(10, db / 20), sq = (x) => x * x;
  const hp2 = (f, fc) => { const w = Math.pow(rel(f, fc), 4); return w / (1 + w); };
  const lp2 = (f, fc) => 1 / (1 + Math.pow(rel(f, fc), 4));
  const lowShelf = (f, fc, db) => { const w = Math.pow(rel(f, fc), 6); return (w + sq(lin(db))) / (1 + w); };
  const highShelf = (f, fc, db) => { const w = Math.pow(rel(f, fc), 6); return (1 + w * sq(lin(db))) / (1 + w); };
  const bell = (f, fc, q, db) => {
    const w = rel(f, fc), a = Math.PI * fc / q / SR / Math.sin(2 * Math.PI * fc / SR), g = lin(Math.abs(db)), d = sq(1 - w * w);
    const up = d + sq(g * a * w), dn = d + sq(a * w); return db < 0 ? dn / up : up / dn;
  };
  const reson = (f, fc, q, hp) => { const w = rel(f, fc), d = sq(1 - w * w) + sq(w / q); return (hp ? Math.pow(w, 4) + sq(w / q) : 1) / d; };  // the high-pass is the input less its low-pass
  const shapes = (f) => builtin(f, "eq", "input", "filter");
  function power(f, p, hz) {
    if (f.name === "eq") return hp2(hz, p.hpf) * lowShelf(hz, p.low_freq, p.low_gain) * bell(hz, p.mid_freq, Math.max(0.05, p.mid_q), p.mid_gain) * highShelf(hz, p.high_freq, p.high_gain) * lp2(hz, Math.min(p.lpf, SR * 0.45));
    if (f.name === "input") return (p.hpf > 20.5 ? hp2(hz, p.hpf) : 1) * (p.lpf < 19999 ? lp2(hz, Math.min(p.lpf, SR * 0.45)) : 1);
    if (f.name === "filter") return reson(hz, p.cutoff, Math.max(0.05, p.q), p.mode >= 0.5);
    return 1;
  }
  // the response of several effects together, dB at a frequency
  const response = (list) => { const L = list.map((f) => [f, vals(f)]); return (hz) => 10 * Math.log10(Math.max(1e-12, L.reduce((a, [f, p]) => a * power(f, p, hz), 1))); };
  const xOf = (hz) => Math.log(hz / F0) / Math.log(F1 / F0), hzOf = (x) => F0 * Math.pow(F1 / F0, clamp(x, 0, 1));
  function curve(at, w, h, range, n = 72) {
    let d = "";
    for (let i = 0; i <= n; i++) { const x = i / n, y = h / 2 - clamp(at(hzOf(x)), -range * 1.2, range * 1.2) / range * h / 2; d += `${i ? "L" : "M"}${(x * w).toFixed(1)} ${y.toFixed(1)}`; }
    return d;
  }

  // ---- what an effect is for: the tick beside its name and the lamps on the strip's screen
  const GUESS = [["eq", /\beq|eq\b|equal|nova|pro-?q|filter/i], ["dyn", /comp|limit|gate|dynam|1176|la-?2a|press|glue|maxim/i], ["fx", /verb|delay|echo|hall|plate|room|chorus|flang|phas/i], ["col", /satur|tape|drive|dist|tube|crush|amp\b/i]];
  function family(f) {
    if (f.type === "builtin") return { eq: "eq", input: "eq", filter: "eq", compressor: "dyn", gate: "dyn", limiter: "dyn", reverb: "fx", delay: "fx", chorus: "fx", saturator: "col", bitcrush: "col", throat: "col", origami: "col", shock: "col", prism: "col", matter: "col", imprint: "col" }[f.name] || (["gain", "width"].includes(f.name) ? "util" : "fx");
    return (GUESS.find(([, re]) => re.test(f.name || "")) || ["util"])[0];
  }
  const meters = (f) => builtin(f, "compressor", "gate", "limiter");  // the engine reports how much these turn down

  // ---- a strip's screen: its filters and EQ as one curve, a bar for the gain its dynamics take off, three lamps
  function screen(id, fx) {
    const live = fx.filter((f) => !f.bypass), eqs = live.filter(shapes), has = new Set(live.map(family));
    const at = response(eqs), d = curve(at, 100, 40, 15, 60);
    const plug = !eqs.some((f) => f.name === "eq") && live.some((f) => f.type !== "builtin" && family(f) === "eq");
    return `<svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><path class="sg" d="M0 10H100M0 20H100M0 30H100M23.3 0V40M56.6 0V40M90 0V40"/><path class="sf" d="${d}L100 20L0 20Z"/><path class="sl" d="${d}"/></svg>
      <i class="sgr" data-grs="${esc(id)}"><b></b></i><span class="slamps"><i class="${has.has("eq") && (eqs.some((f) => f.name !== "input" || f.params.hpf > 20.5 || f.params.lpf < 19999) || plug) ? "on" : ""}">EQ</i><i class="${has.has("dyn") ? "on" : ""}">DYN</i><i class="${has.has("fx") ? "on" : ""}">FX</i></span>`;
  }

  // ---- dials: a machined cap in a ring of light. x and from: 0..1 along a 270 degree sweep
  const pt = (deg, r) => { const t = deg * Math.PI / 180; return `${(20 + r * Math.sin(t)).toFixed(2)} ${(20 - r * Math.cos(t)).toFixed(2)}`; };
  const arc = (a0, a1, r) => { if (a0 > a1) [a0, a1] = [a1, a0]; return a1 - a0 < 0.5 ? "" : `M${pt(a0, r)}A${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${pt(a1, r)}`; };
  const deg = (x) => -135 + 270 * clamp(x, 0, 1);
  const dial = (x, from = 0, ghost = null) => `<span class="dial" data-from="${from}"><svg viewBox="0 0 40 40" aria-hidden="true"><path class="dt" d="${arc(-135, 135, 17.5)}"/>${ghost != null && Math.abs(ghost - from) > 0.002 ? `<path class="dg" d="${arc(deg(from), deg(ghost), 14.5)}"/>` : ""}<path class="dv" d="${arc(deg(from), deg(x), 17.5)}"/></svg><i class="dcap" style="transform:rotate(${deg(x).toFixed(1)}deg)"></i></span>`;
  function turn(el, x) {
    const d = el.classList.contains("dial") ? el : el.querySelector(".dial"); if (!d) return;
    d.querySelector(".dv").setAttribute("d", arc(deg(+d.dataset.from), deg(x), 17.5)); d.querySelector(".dcap").style.transform = `rotate(${deg(x).toFixed(1)}deg)`;
  }

  // ---- the channel view's graphs. Each returns {html, wire(el, edit)}: edit(params, done) while a handle moves
  const GW = 340, GH = 176, HZ = [50, 100, 200, 500, 1000, 2000, 5000, 10000];
  const hzName = (v) => v >= 1000 ? `${+(v / 1000).toFixed(v >= 10000 ? 1 : 2)}k` : String(Math.round(v));
  const NODES = [["hp", "hpf", null, "HP"], ["low", "low_freq", "low_gain", "LOW"], ["mid", "mid_freq", "mid_gain", "MID"], ["high", "high_freq", "high_gain", "HIGH"], ["lp", "lpf", null, "LP"]];
  function eqGraph(f, whole) {
    const p = vals(f), gains = ["low_gain", "mid_gain", "high_gain"], auto = new Set(f.auto || []);
    let range = Math.max(...gains.map((k) => Math.abs(p[k]))) > 17 ? 26 : 18;
    const rest = whole.filter((x) => x !== f && !x.bypass && shapes(x)), base = rest.length ? response(rest) : null;
    const one = (hz) => 10 * Math.log10(Math.max(1e-12, power(f, p, hz)));
    const X = (hz) => xOf(hz) * GW, Y = (db) => GH / 2 - clamp(db, -range, range) / range * GH / 2;
    const place = ([, fk, gk]) => [clamp(X(clamp(p[fk], F0, F1)), 9, GW - 9), gk ? Y(p[gk]) : GH / 2];
    const html = `<div class="glass eqg"><svg viewBox="0 0 ${GW} ${GH}" aria-label="EQ curve">
      <path class="gg" d="${HZ.map((v) => `M${X(v).toFixed(1)} 0V${GH}`).join("")}${[-12, -6, 6, 12].map((v) => `M0 ${Y(v).toFixed(1)}H${GW}`).join("")}"/><path class="g0" d="M0 ${GH / 2}H${GW}"/>
      ${HZ.filter((v) => [100, 1000, 10000].includes(v)).map((v) => `<text class="gt" x="${X(v) + 3}" y="${GH - 4}">${hzName(v)}</text>`).join("")}${[12, 6, -6, -12].map((v) => `<text class="gt" x="3" y="${Y(v) - 2}">${v > 0 ? "+" + v : v}</text>`).join("")}
      <path class="gall"/><path class="gf"/><path class="gl"/>
      ${NODES.map((n) => `<g class="nd ${n[2] ? "" : "edge"} ${auto.has(n[1]) || auto.has(n[2]) ? "auto" : ""}" data-n="${n[0]}" data-k="node:${n[0]}" tabindex="0" role="slider" aria-label="${n[3]} ${n[2] ? "frequency and gain" : "filter"}"><circle class="hit" r="15"/><circle class="dot" r="${n[2] ? 6.5 : 5}"/><text y="${n[2] ? -11 : -10}">${n[3]}</text></g>`).join("")}</svg><span class="gread"></span></div>`;
    const wire = (el, edit) => {
      const svg = el.querySelector("svg"), read = el.querySelector(".gread");
      const say = (n) => { read.textContent = n ? `${n[3]}  ${hzName(p[n[1]])} Hz${n[2] ? `  ${p[n[2]] > 0 ? "+" : ""}${p[n[2]].toFixed(1)} dB` : ""}${n[0] === "mid" ? `  Q ${p.mid_q.toFixed(2)}` : ""}` : ""; };
      const paint = () => {
        const d = curve(one, GW, GH, range, 170);
        el.querySelector(".gl").setAttribute("d", d); el.querySelector(".gf").setAttribute("d", `${d}L${GW} ${GH / 2}L0 ${GH / 2}Z`);
        el.querySelector(".gall").setAttribute("d", base ? curve((hz) => one(hz) + base(hz), GW, GH, range, 170) : "");
        for (const n of NODES) { const [x, y] = place(n); el.querySelector(`[data-n="${n[0]}"]`).setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`); }
      };
      const put = (n, hz, db, done) => {
        const out = { [n[1]]: Math.round(clamp(hz, F0, F1)) }; if (n[2] && db != null) out[n[2]] = +clamp(db, -24, 24).toFixed(1);
        Object.assign(p, out); paint(); say(n); edit(out, done);
      };
      NODES.forEach((n) => {
        const g = el.querySelector(`[data-n="${n[0]}"]`);
        g.addEventListener("pointerdown", (e) => {
          if (e.button) return;
          e.preventDefault(); e.stopPropagation(); g.focus({ preventScroll: true }); try { g.setPointerCapture(e.pointerId); } catch { /* gone */ }
          const r = svg.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY, f0 = xOf(clamp(p[n[1]], F0, F1)), g0 = n[2] ? p[n[2]] : 0; let went = false;
          edit(null, false); g.classList.add("held");
          g.onpointermove = (v) => { const k = v.shiftKey ? 0.2 : 1; went = true; put(n, hzOf(f0 + (v.clientX - x0) / r.width * k), g0 - (v.clientY - y0) / r.height * 2 * range * k, false); };
          g.onpointerup = g.onpointercancel = () => { g.onpointermove = g.onpointerup = g.onpointercancel = null; g.classList.remove("held"); edit(went ? { [n[1]]: p[n[1]], ...(n[2] ? { [n[2]]: p[n[2]] } : {}) } : null, true); };
        });
        g.ondblclick = () => { edit(null, false); if (n[2]) put(n, p[n[1]], 0, true); else put(n, n[0] === "hp" ? F0 : F1, null, true); };
        g.onpointerenter = () => say(n);
        g.onkeydown = (e) => {
          const up = { ArrowUp: 0.5, ArrowDown: -0.5 }[e.key], side = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (!up && !side) return;
          e.preventDefault(); e.stopPropagation(); const k = e.shiftKey ? 0.2 : 1;
          put(n, side ? p[n[1]] * Math.pow(2, side * k / 6) : p[n[1]], n[2] ? p[n[2]] + (up || 0) * k : null, "keys");
        };
      });
      // the wheel over the graph makes the middle band narrower or wider
      svg.addEventListener("wheel", (e) => { e.preventDefault(); p.mid_q = +clamp(p.mid_q * Math.pow(1.12, -Math.sign(e.deltaY)), 0.1, 10).toFixed(2); paint(); say(NODES[2]); edit({ mid_q: p.mid_q }, "keys"); }, { passive: false });
      paint();
      return (np) => { Object.assign(p, np); paint(); };
    };
    return { html, wire };
  }

  // the dynamics: what goes in along the bottom, what comes out up the side, and how much is taken off right now
  const DW = 270, DS = 176, D0 = -60;
  function dynGraph(f, at) {
    const p = vals(f), X = (db) => (clamp(db, D0, 0) - D0) / -D0 * DW, Y = (db) => DS - (clamp(db, D0 - 10, 6) - D0) / -D0 * DS;
    const out = (i) => f.name === "gate" ? (i >= p.threshold ? i : i - p.range)
      : f.name === "limiter" ? Math.min(i + p.gain, p.ceiling)
        : 20 * Math.log10((1 - p.mix) * lin(i) + p.mix * lin(i - Math.max(0, i - p.threshold) * (1 - 1 / p.ratio) + p.makeup));
    const knee = () => f.name === "limiter" ? p.ceiling - p.gain : p.threshold;
    const html = `<div class="glass dyng"><svg viewBox="0 0 ${DW} ${DS}" aria-label="Dynamics curve"><path class="gg" d="${[-48, -36, -24, -12].map((v) => `M${X(v)} 0V${DS}M0 ${Y(v)}H${DW}`).join("")}"/><path class="g1" d="M0 ${DS}L${DW} 0"/>
      ${[-48, -24, -12].map((v) => `<text class="gt" x="${X(v) + 2}" y="${DS - 3}">${v}</text>`).join("")}<path class="gf"/><path class="gl"/><path class="gth"/>
      <g class="nd" data-k="node:knee" tabindex="0" role="slider" aria-label="Threshold"><circle class="hit" r="16"/><circle class="dot" r="6.5"/></g></svg>
      <div class="grm" data-grp="${esc(at)}"><b class="grv">0.0</b><div class="grs"><i></i>${[0, 3, 6, 10, 15, 20].map((v) => `<span style="top:${v / 20 * 100}%">${v}</span>`).join("")}</div><em>GR</em></div></div>`;
    const wire = (el, edit) => {
      const svg = el.querySelector("svg"), g = el.querySelector(".nd");
      const paint = () => {
        let d = ""; for (let i = 0; i <= 120; i++) { const v = D0 + i / 120 * -D0; d += `${i ? "L" : "M"}${X(v).toFixed(1)} ${Y(out(v)).toFixed(1)}`; }
        el.querySelector(".gl").setAttribute("d", d); el.querySelector(".gf").setAttribute("d", `${d}L${DW} ${DS}L0 ${DS}Z`);
        el.querySelector(".gth").setAttribute("d", `M${X(knee()).toFixed(1)} 0V${DS}`); g.setAttribute("transform", `translate(${X(knee()).toFixed(1)} ${Y(out(clamp(knee(), D0, 0))).toFixed(1)})`);
      };
      const move = (db) => { const o = f.name === "limiter" ? { ceiling: +clamp(db + p.gain, -24, 0).toFixed(1) } : { threshold: +clamp(db, -60, 0).toFixed(1) }; Object.assign(p, o); paint(); return o; };
      g.addEventListener("pointerdown", (e) => {
        if (e.button) return;
        e.preventDefault(); g.focus({ preventScroll: true }); try { g.setPointerCapture(e.pointerId); } catch { /* gone */ }
        const r = svg.getBoundingClientRect(), x0 = e.clientX, t0 = knee(); let last = null; edit(null, false); g.classList.add("held");
        g.onpointermove = (v) => { last = move(t0 + (v.clientX - x0) / r.width * -D0 * (v.shiftKey ? 0.2 : 1)); edit(last, false); };
        g.onpointerup = g.onpointercancel = () => { g.onpointermove = g.onpointerup = g.onpointercancel = null; g.classList.remove("held"); edit(last, true); };
      });
      g.onkeydown = (e) => { const by = { ArrowRight: 0.5, ArrowUp: 0.5, ArrowLeft: -0.5, ArrowDown: -0.5 }[e.key]; if (!by) return; e.preventDefault(); e.stopPropagation(); edit(move(knee() + by), "keys"); };
      paint();
      return (np) => { Object.assign(p, np); paint(); };
    };
    return { html, wire };
  }

  // the rest: a picture of what the settings do, redrawn as they turn
  const PW = 340, PH = 110;
  const graphOf = (fn, n = 170) => { let d = ""; for (let i = 0; i <= n; i++) d += `${i ? "L" : "M"}${(i / n * PW).toFixed(1)} ${(PH - 4 - clamp(fn(i / n), 0, 1) * (PH - 10)).toFixed(1)}`; return [d, `${d}L${PW} ${PH}L0 ${PH}Z`]; };  // fn: 0..1 -> 0..1
  const PICS = {
    filter: (p) => { const d = curve((hz) => 10 * Math.log10(Math.max(1e-9, reson(hz, p.cutoff, Math.max(0.05, p.q), p.mode >= 0.5))), PW, PH, 24, 140); return [d, `${d}L${PW} ${PH}L0 ${PH}Z`]; },
    input: (p) => { const d = curve((hz) => p.trim + 10 * Math.log10(Math.max(1e-9, power({ name: "input" }, p, hz))), PW, PH, 24, 140); return [d, `${d}L${PW} ${PH / 2}L0 ${PH / 2}Z`]; },
    reverb: (p) => {  // the tail falling away over 6 seconds, the direct sound first
      const x0 = 12, X = (s) => x0 + s / 6 * (PW - x0), s0 = p.predelay / 1000; let d = `M${X(s0)} ${PH}`;
      for (let i = 0; i <= 90; i++) { const s = i / 90 * 6; if (s < s0) continue; d += `L${X(s).toFixed(1)} ${(PH - (PH - 14) * (0.25 + 0.75 * p.mix) * Math.pow(10, -3 * (s - s0) / p.decay)).toFixed(1)}`; }
      return [d + `M${x0} ${PH}V8`, `${d}L${PW} ${PH}Z`];
    },
    delay: (p) => {
      let d = `M12 ${PH}V8`, a = p.mix; for (let i = 1; i <= 24 && a > 0.004; i++, a *= p.feedback) { const x = 12 + i * p.time / 8 * (PW - 12); if (x > PW) break; d += `M${x.toFixed(1)} ${PH}V${(PH - (PH - 14) * Math.sqrt(a)).toFixed(1)}`; }
      return [d, ""];
    },
    saturator: (p) => { let d = ""; const g = lin(p.drive), top = Math.tanh(g); for (let i = 0; i <= 90; i++) { const x = i / 45 - 1, y = (1 - p.mix) * x + p.mix * Math.tanh(x * g) / top; d += `${i ? "L" : "M"}${(i / 90 * PW).toFixed(1)} ${(PH / 2 - y * (PH / 2 - 8)).toFixed(1)}`; } return [d, ""]; },
    // the physics and maths inserts (inserts.py): the same sums as their sound
    sweep: (p) => { const len = Math.min(p.beats, p.every); return graphOf((x) => { const u = (x * p.every - (p.every - len)) / len; if (u < 0) return p.shape > 1 ? 0.04 : 0.96; const t = u + Math.abs(p.curve) * ((p.curve > 0 ? u ** 3 : 1 - (1 - u) ** 3) - u); return xOf(p.start * Math.pow(p.end / p.start, t)); }); },
    riser: (p) => { const len = Math.min(p.beats, p.every); return graphOf((x) => { const at = x * p.every * 1.25, u = (at - (p.every - len)) / len; return at < p.every ? Math.max(0, u) ** 2 * Math.max(p.noise, p.tone) * 0.95 : Math.max(0, 1 - (at - p.every) / p.fall) ** 3 * Math.max(p.boom, p.noise * 0.35) * 0.95; }); },
    penrose: (p) => {
      const over = Math.max(0, lin(p.depth) - 1), trim = 1 / Math.sqrt(1 + 0.8 * over * over / p.q);
      const at = (hz) => { let re = 1, im = 0; for (let i = 0; i < 8; i++) { const c = (i + 0.4) / 8, w = 4 * c * (1 - c), r = hz / (44 * Math.pow(2, 0.4 + i)), x = p.q * (r - 1 / r), g = w * w * (lin(p.depth) - 1) / (1 + x * x); re += g; im -= g * x; } return 20 * Math.log10(Math.max(1e-6, Math.hypot(re, im) * trim)); };
      const d = curve(at, PW, PH, 26, 200); return [d, `${d}L${PW} ${PH / 2}L0 ${PH / 2}Z`];
    },
    orbit: (p) => {  // seen from above: the head at the focus, and where the sound is at every sixteenth of a turn
      const b = Math.sqrt(1 - p.gravity ** 2), k = 150 / (1 + p.gravity), cx = PW / 2 + 40, cy = PH / 2, sy = Math.min(1, 48 / (k * b)); let d = "", dots = "";
      const at = (E) => `${(cx + k * (Math.cos(E) - p.gravity)).toFixed(1)} ${(cy + k * b * sy * Math.sin(E)).toFixed(1)}`;
      for (let i = 0; i <= 80; i++) d += `${i ? "L" : "M"}${at(i / 40 * Math.PI)}`;
      for (let i = 0; i < 16; i++) { const M = i / 8 * Math.PI; let E = M; for (let j = 0; j < 30; j++) E = M + p.gravity * Math.sin(E); dots += `M${at(E)}m-3 0a3 3 0 1 0 6 0a3 3 0 1 0 -6 0`; }
      return [`${d}M${cx - 6} ${cy}a6 6 0 1 0 12 0a6 6 0 1 0 -12 0${dots}`, dots];
    },
    strange: (p) => {
      let x = -8, y = -9, z = 25, d = ""; const h = 0.012;
      for (let i = 0; i < 900; i++) { const a = x + h * 10 * (y - x), b = y + h * (x * (28 - z) - y); z += h * (x * y - 8 / 3 * z); x = a; y = b; d += `${i ? "L" : "M"}${(PW / 2 + x * 7).toFixed(1)} ${(PH / 2 - (z - 25) * (0.5 + 0.4 * p.sweep)).toFixed(1)}`; }
      return [d, ""];
    },
    euclid: (p) => {
      const n = Math.max(1, Math.round(p.steps)), h = Math.min(n, Math.round(p.hits)), w = PW / n; let d = "", a = "";
      for (let i = 0; i < n; i++) { const X = (i + 0.12) * w, on = (((i + Math.round(p.rotate)) % n) * h) % n < h; if (!on) { d += `M${X.toFixed(1)} ${PH}v-4`; continue; } a += `M${X.toFixed(1)} ${PH}V10`; for (let j = 1; j <= 10; j++) a += `L${(X + j / 10 * w * 0.86).toFixed(1)} ${(PH - (PH - 10) * Math.exp(-j / 10 * 0.35 / Math.max(0.05, p.decay))).toFixed(1)}`; a += `V${PH}Z`; d += `M${X.toFixed(1)} ${PH}V10`; }
      return [d, a];
    },
    glitch: (p) => {  // what is heard (up the side) against now (along the bottom): the very pattern that plays
      const n = Math.max(1, Math.min(128, Math.round(p.loop / p.step))), w = PW / n; let d = "", a = "";
      for (let i = 0; i < n; i++) {
        const hash = (k) => (((i + 3) * (Math.trunc(p.seed) * 7 + k) * 31 + i * i * 17 + k * 53) % 1009) * 211 % 997 / 997;
        const md = hash(11) < p.chance ? (p.kind < 0.5 ? 1 + Math.trunc(hash(29) * 3.999) : Math.round(p.kind)) : 0, X = i * w, m = 8;
        const cut = Math.max(1, (1 << Math.trunc(hash(41) * 2)) * Math.trunc(p.slices) / 2), Y = (v) => (PH - m - (PH - 2 * m) * clamp(v, 0, 1)).toFixed(1);
        if (md) a += `M${X.toFixed(1)} 0H${(X + w).toFixed(1)}V${PH}H${X.toFixed(1)}Z`;
        if (md === 1) for (let j = 0; j < cut; j++) d += `M${(X + j * w / cut).toFixed(1)} ${Y(0)}L${(X + (j + 1) * w / cut).toFixed(1)} ${Y(1 / cut)}`;
        else if (md === 2) d += `M${X.toFixed(1)} ${Y(1)}L${(X + w).toFixed(1)} ${Y(0)}`;
        else if (md === 3) { for (let j = 0; j <= 10; j++) d += `${j ? "L" : "M"}${(X + j / 10 * w).toFixed(1)} ${Y(j / 10 - j * j / 200)}`; }
        else if (md === 4) d += hash(53) < 0.5 ? `M${X.toFixed(1)} ${Y(0)}L${(X + w).toFixed(1)} ${Y(0.5)}` : `M${(X + w / 2).toFixed(1)} ${Y(0)}L${(X + w).toFixed(1)} ${Y(1)}`;
        else d += `M${X.toFixed(1)} ${Y(0)}L${(X + w).toFixed(1)} ${Y(1)}`;
      }
      return [d, a];
    },
    spiral: (p) => {  // each echo a rung, higher or lower by the shift
      let d = "", a = p.mix; const up = Math.sign(p.shift) * Math.log2(1 + Math.abs(p.shift)) * 1.6;
      for (let i = 0; i < 28 && a > 0.003; i++, a *= p.feedback) for (const o of [0, 1, 2]) { const x = 12 + i * 11.8, l = 9 * Math.sqrt(a / Math.max(0.01, p.mix)), y = PH / 2 + 26 - o * 26 - i * up / 2; if (y > 2 && y < PH - 2) d += `M${x.toFixed(1)} ${y.toFixed(1)}h${l.toFixed(1)}`; }
      return [d, ""];
    },
    throat: (p) => {  // the two mouths' resonances: a line for the first vowel, the shade for the second
      const F = [[300, 870, 2240], [570, 840, 2410], [730, 1090, 2440], [530, 1840, 2480], [270, 2290, 3010]];
      const of = (v) => { const k = Math.min(3, Math.floor(v)), t = v - k, f = F[k].map((x, i) => (x + t * (F[k + 1][i] - x)) / p.size); return (hz) => { let g = 1; for (const c of f) { const r = hz / c; g *= 1 / Math.hypot(1 - r * r, r * 0.12); } return 20 * Math.log10(g) * (hz > f[2] ? 0.5 : 1); }; };
      return [curve(of(p.vowel), PW, PH, 34, 160), `${curve(of(p.to), PW, PH, 34, 160)}L${PW} ${PH}L0 ${PH}Z`];
    },
    origami: (p) => { let d = ""; const G = 1 + 13 * Math.min(1, p.fold + p.lfo / 2) ** 2, o = p.bias * 1.2; for (let i = 0; i <= 200; i++) d += `${i ? "L" : "M"}${(i / 200 * PW).toFixed(1)} ${(PH / 2 - Math.sin(Math.PI / 2 * G * (i / 100 - 1) + o) * (PH / 2 - 10)).toFixed(1)}`; return [d, ""]; },
    shock: (p) => { let d = "", a = ""; for (let i = 0; i <= 160; i++) { const t = i / 160, y = Math.sin(4 * Math.PI * t), Y = (PH / 2 - y * (PH / 2 - 10)).toFixed(1); a += `${i ? "L" : "M"}${(t * PW).toFixed(1)} ${Y}`; d += `${i ? "L" : "M"}${((t - (y + p.lean * 0.35 * Math.abs(y)) * p.push ** 2 * 0.2) * PW).toFixed(1)} ${Y}`; } return [d, `${a}L${PW} ${PH / 2}L0 ${PH / 2}Z`]; },
    prism: (p) => {  // when each pitch arrives: low notes at the bottom come last
      const q = clamp(1 - p.disperse, 0, 1), a = 0.985 * (q * q - 1); let d = "";
      for (let i = 0; i <= 100; i++) { const w = 2 * Math.PI * hzOf(i / 100) / SR, ms = 32 * (1 - a * a) / (1 + a * a + 2 * a * Math.cos(w)) / SR * 1000; d += `${i ? "L" : "M"}${(12 + Math.min(1, Math.log10(1 + ms) / 2) * (PW - 24)).toFixed(1)} ${(PH - i / 100 * PH).toFixed(1)}`; }
      return [d, `${d}L0 0L0 ${PH}Z`];
    },
    matter: (p) => {
      const K = [[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], [1, 1.593, 2.136, 2.295, 2.653, 2.917, 3.156, 3.5, 3.599, 3.648, 4.059, 4.132], [1, 2.757, 5.404, 8.933, 13.34, 18.64, 24.81, 31.87, 3.9, 6.7, 11.1, 15.9], [1, 2.5, 4, 5, 6.5, 8.5, 9, 10, 12.5, 13, 14.5, 16], [1, 2, 2.4, 3, 4, 5, 5.33, 6, 6.67, 8, 10.7, 13.3]];
      const k = Math.min(3, Math.floor(p.material)), t = p.material - k, f0 = 440 * Math.pow(2, (p.note - 69) / 12), dm = 0.6 * (1 - p.bright) ** 2 + 0.01; let d = "";
      K[k].forEach((v, i) => { const q = v + t * (K[k + 1][i] - v), x = xOf(f0 * q); if (x < 1) d += `M${(x * PW).toFixed(1)} ${PH}V${(PH - (PH - 12) / (1 + dm * (q - 1) * (1 + 0.1 * q)) / Math.sqrt(1 + 0.2 * i)).toFixed(1)}`; });
      return [d, ""];
    },
    imprint: (p) => { let d = "", a = ""; const w = 10 - 6 * p.sharp; for (let i = 0; i < 14; i++) { const f = 95 * Math.pow(1.4, i), h = 34 + 22 * Math.sin(i * 1.3 + 1), x = xOf(f) * PW, y = xOf(f * Math.pow(2, p.shift / 12)) * PW; a += `M${(x - w).toFixed(1)} ${PH}L${x.toFixed(1)} ${PH - h}L${(x + w).toFixed(1)} ${PH}Z`; d += `M${(y - w).toFixed(1)} ${PH}L${y.toFixed(1)} ${(PH - h).toFixed(1)}L${(y + w).toFixed(1)} ${PH}`; } return [d, a]; },
    tarab: (p) => {
      const C = [[0, 7, 12, 19, 24, 31, 36], [0, 7, 12, 15, 19, 24, 27], [0, 7, 12, 16, 19, 24, 28], [0, 7, 14, 19, 24, 26, 31], [0, 7, 12, 13, 19, 24, 28]][Math.round(clamp(p.chord, 0, 4))]; let d = "";
      C.forEach((s, i) => { const y = PH - 10 - s / 36 * (PH - 20), n = 1 + i; for (let j = 0; j <= 80; j++) { const t = j / 80; d += `${j ? "L" : "M"}${(t * PW).toFixed(1)} ${(y - Math.sin(Math.PI * n * t) * 5 * (0.3 + p.mix) * (1 + p.buzz * Math.sin(9 * Math.PI * t))).toFixed(1)}`; } });
      return [d, ""];
    },
    fractal: (p) => {  // all 128 echoes, where they fall and how strong they are
      const th = p.bloom * Math.PI / 2, c = Math.cos(th), s = Math.sin(th); let d = ""; const end = Array.from({ length: 7 }, (_, i) => Math.pow(p.ratio, i)).reduce((a, b) => a + b, 0);
      for (let m = 0; m < 128; m++) { let a = 1, b = 0, t = 0, l = 1; for (let i = 0; i < 7; i++) { const u = c * a + s * b, v = c * b - s * a, on = m >> i & 1; if (on) { t += Math.pow(p.ratio, 6 - i); a = 0; b = v; } else { a = u; b = 0; } } l = Math.abs(a + b); if (l > 0.004) d += `M${(8 + t / end * (PW - 16)).toFixed(1)} ${PH}V${(PH - (PH - 10) * Math.pow(l, 0.6)).toFixed(1)}`; }
      return [d, ""];
    },
    amber: (p) => graphOf((x) => (0.35 + 0.6 * p.mix) * Math.min(1, x * 14) * (1 - p.bloom * Math.exp(-x * 9)) * Math.pow(10, -3 * x * 12 / p.decay * (1 - p.hold))),
  };
  function picture(f) {
    const p = vals(f), draw = PICS[f.name]; if (!draw) return null;
    const wire = (el) => { const paint = () => { const [l, a] = draw(p); el.querySelector(".gl").setAttribute("d", l); el.querySelector(".gf").setAttribute("d", a); }; paint(); return (np) => { Object.assign(p, np); paint(); }; };
    return { html: `<div class="glass picg"><svg viewBox="0 0 ${PW} ${PH}" aria-hidden="true"><path class="gg" d="${[1, 2, 3].map((v) => `M0 ${PH * v / 4}H${PW}`).join("")}${[1, 2, 3, 4, 5].map((v) => `M${PW * v / 6} 0V${PH}`).join("")}"/><path class="gf"/><path class="gl"/></svg></div>`, wire };
  }
  const graph = (f, whole, at) => builtin(f, "eq") ? eqGraph(f, whole) : meters(f) ? dynGraph(f, at) : f.type === "builtin" ? picture(f) : null;

  return { vals, val, response, family, meters, screen, dial, turn, graph, shapes, isInput: (f) => builtin(f, "input") };
})();

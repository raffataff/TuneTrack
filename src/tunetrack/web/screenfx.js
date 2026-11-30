// Screen FX: a 1-bit dithered field on the glass of each working seat's screen (rack.css lays it under the text).
// A low-res canvas per screen, upscaled with hard pixels; a slow plasma always moves while the seat works, and
// the seat's own events (tool calls, words, hand-ins) kick its energy up, throw a ripple and then decay.
// One shared loop at ~15 fps draws only working or still-fading seats; nothing runs when no seat works.
(() => {
  const DOT = 3, FPS = 15, BASE = 0.3, DECAY = 0.9, PAD = 1;  // css px per dot, frames a second, resting opacity, seconds to fade a kick, dots clear round the words
  const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => (v + 0.5) / 16);
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const S = {};  // seat -> { el, cv, cx, w, h, img, on, fade, energy, ripples, rgb }
  let raf = 0, last = 0, t = 0;

  // Each seat's glass shows its own job. at(x, y, w, h, c, e) -> brightness 0..1 for one dot (x, y in dots),
  // c = the seat's clock (runs faster while it is busy), e = its energy right now (0..1.4).
  const fr = (v) => v - Math.floor(v), hash = (n) => fr(Math.sin(n * 127.1 + 31.7) * 43758.5453);
  const glow = (d, r = 0.7) => Math.exp(-(d * d) / r);
  const PAT = {
    // a plan: task bars on four lanes sliding past a "now" line
    producer(x, y, w, h, c) {
      if (Math.abs(x - Math.round(w * 0.72)) < 0.5) return 0.9;
      const lanes = 4, lh = h / lanes, lane = Math.floor(y / lh), ry = y - lane * lh;
      if (ry < 1 || ry > lh - 1.5) return 0;
      const p = x + c * (4 + lane), seg = Math.floor(p / 17), len = 4 + hash(seg * 7 + lane) * 11;
      return p - seg * 17 < len ? (x > w * 0.72 ? 0.45 : 1) : 0;
    },
    // film: sprocket holes top and bottom, frames rolling past a playhead, each shot its own brightness
    spotting(x, y, w, h, c) {
      const off = x + c * 9;
      if (y < 2 || y >= h - 2) return (y === 0 || y === h - 1) ? 0 : (off % 4 < 2 ? 0.85 : 0.1);
      if (Math.abs(x - Math.round(w / 2)) < 0.5) return 1;
      if (off % 16 < 1) return 0.6;
      const shot = hash(Math.floor(off / 16)), g = (y - 2) / (h - 4);
      return shot * 0.45 * (shot > 0.5 ? g : 1 - g);
    },
    // a melody: note heads walking along a five-line staff
    composer(x, y, w, h, c) {
      const step = h / 12, top = h / 2 - step * 4;
      const onLine = [0, 2, 4, 6, 8].some((k) => Math.abs(y - (top + k * step)) < 0.5);
      const p = x + c * 7, n = Math.floor(p / 7), mid = n * 7 + 3.5 - c * 7;
      const pitch = Math.round(3 * Math.sin(n * 0.71) + 2 * Math.sin(n * 0.29 + 1.3)), ny = h / 2 - pitch * step;
      const head = Math.hypot((x - mid) * 0.7, y - ny) < 1.3 ? 1 : 0;
      const stem = Math.abs(x - (mid + 1)) < 0.5 && y < ny && y > ny - step * 3.5 ? 0.8 : 0;
      return Math.max(onLine ? 0.32 : 0, head, stem);
    },
    // voices: four lines moving against each other, each in its own register
    arranger(x, y, w, h, c) {
      let v = 0;
      for (let k = 0; k < 4; k++) {
        const base = h * (0.2 + k * 0.2), yy = base + Math.sin(x * (0.09 + k * 0.03) + c * (0.8 + k * 0.35) * (k % 2 ? -1 : 1) + k) * h * 0.11;
        v = Math.max(v, (Math.abs(y - yy) < 0.9 ? 1 : glow(y - yy, 1.2) * 0.5) * (1 - k * 0.1));
      }
      return v;
    },
    // a step sequencer: four instrument rows, sixteen steps, the playhead lighting what plays
    rhythm(x, y, w, h, c) {
      const ROWS = [0x8888 | 0x0020, 0x0808, 0xaaaa, 0x1244], cw = w / 16, rh = h / 4;
      const col = Math.floor(x / cw), row = Math.floor(y / rh);
      if (x - col * cw < 1 || y - row * rh < 1) return 0;
      const on = (ROWS[row] >> (15 - col)) & 1, play = Math.floor(c * 7.3) % 16;
      if (col === play) return on ? 1 : 0.28;
      return on ? 0.6 + 0.4 * Math.max(0, 1 - ((play - col + 16) % 16) / 4) : 0.06;
    },
    // an oscilloscope: one cycle morphing sine -> square -> saw as the patch is shaped
    sound(x, y, w, h, c, e) {
      const m = fr(c * 0.08) * 3, amp = h * (0.3 + Math.min(e, 1) * 0.12), mid = h / 2;
      const wave = (px) => {
        const ph = fr(px / w * 2 + c * 0.25), s = Math.sin(ph * 6.283), q = ph < 0.5 ? 1 : -1, z = 1 - 2 * ph;
        const [a, b] = m < 1 ? [s, q] : m < 2 ? [q, z] : [z, s];
        return mid - (a + (b - a) * (fr(m) ** 2 * (3 - 2 * fr(m)))) * amp;
      };
      const y0 = wave(x), y1 = wave(x + 1), lo = Math.min(y0, y1) - 0.6, hi = Math.max(y0, y1) + 0.6;
      return y >= lo && y <= hi ? 1 : Math.abs(y - mid) < 0.5 && x % 2 ? 0.15 : 0;
    },
    // tape: the recorded waveform scrolls out of the record head; a blinking REC dot
    tracking(x, y, w, h, c) {
      const head = Math.round(w * 0.82), mid = (h - 1) / 2;
      if (x > w - 5 && x < w - 2 && y > 0 && y < 3) return fr(c * 0.9) < 0.55 ? 1 : 0;
      if (x === head) return 0.75;
      if (x > head) return Math.abs(y - mid) < 0.5 ? 0.15 : 0;
      const n = Math.floor(head - x + c * 10), a = (0.15 + 0.85 * hash(n) * (0.5 + 0.5 * Math.sin(n * 0.13))) * mid;
      const d = Math.abs(y - mid);
      return d <= a ? (a - d < 1 ? 0.9 : 0.42) : 0;
    },
    // a spectrum analyser: bars falling away to the highs, a hot top on each
    mix(x, y, w, h, c, e) {
      const bw = 3, b = Math.floor(x / bw), nb = Math.ceil(w / bw);
      if (x % bw === bw - 1) return 0;
      const tilt = 1 - (b / nb) * 0.55;
      const lv = Math.min(1, tilt * (0.35 + 0.6 * Math.abs(Math.sin(b * 1.7 + c * 2.1) * Math.sin(b * 0.53 - c * 2.9)) + e * 0.25));
      const top = h - lv * h;
      return y < top ? 0 : y - top < 1.5 ? 1 : 0.3 + 0.4 * (y / h);
    },
    // a scan: a line sweeps across and back; what it has passed is ticked off on a grid
    review(x, y, w, h, c) {
      const ph = fr(c * 0.22), fwd = ph < 0.5, sx = (fwd ? ph * 2 : 2 - ph * 2) * (w - 1);
      const d = fwd ? sx - x : x - sx;
      if (Math.abs(d) < 0.6) return 1;
      if (d > 0) return Math.max(Math.exp(-d / 3) * 0.7, x % 4 === 1 && y % 3 === 1 ? 0.35 : 0);
      return x % 4 === 1 && y % 3 === 1 ? 0.08 : 0;
    },
    // anything else: a slow plasma
    any(x, y, w, h, c) {
      const v = (Math.sin(x * 0.11 + c * 0.9) + Math.sin(y * 0.45 - c * 1.3) + Math.sin((x * 0.6 + y) * 0.09 + c * 0.55)) / 6 + 0.5;
      return v * v;
    },
  };

  function rgbOf(el) {
    const c = getComputedStyle(el).getPropertyValue("--seat").trim() || "#7cf0d6";
    const probe = document.createElement("i"); probe.style.color = c; document.body.appendChild(probe);
    const m = getComputedStyle(probe).color.match(/\d+(\.\d+)?/g) || [124, 240, 214]; probe.remove();
    return m.slice(0, 3).map(Number);
  }
  function fit(s) {
    const w = Math.max(8, Math.ceil(s.el.clientWidth / DOT)), h = Math.max(4, Math.ceil(s.el.clientHeight / DOT));
    if (w === s.w && h === s.h) return;
    s.w = s.cv.width = w; s.h = s.cv.height = h; s.img = s.cx.createImageData(w, h);
  }
  function attach(seat, el) {
    if (!el || (S[seat] && S[seat].el === el)) return;
    const cv = document.createElement("canvas"); cv.className = "sfx"; cv.setAttribute("aria-hidden", "true");
    el.prepend(cv);
    S[seat] = { el, cv, cx: cv.getContext("2d"), w: 0, h: 0, img: null, on: false, fade: 0, energy: 0, ripples: [], rgb: null, clock: Math.random() * 100, at: PAT[seat] || PAT.any };
  }
  function state(seat, on) {
    const s = S[seat]; if (!s || s.on === on) return;
    s.on = on; if (on) { s.rgb = rgbOf(s.el); s.energy = Math.max(s.energy, 0.6); }
    wake();
  }
  // a seat did something: amount 0..1 (a tool call ~.5, a hand-in 1)
  function kick(seat, amount = 0.5) {
    const s = S[seat]; if (!s || !s.on || still.matches) return;
    s.energy = Math.min(1.4, s.energy + amount);
    if (s.ripples.length < 6) s.ripples.push({ x: 0.15 + Math.random() * 0.7, y: Math.random(), t0: t, a: amount });
    wake();
  }
  // the words keep a clear margin: each line of text (as laid out, wrapped lines too) plus PAD dots all round
  // is cut out of the field, snapped to the dot grid
  function textMask(s) {
    const { w, h, el } = s, m = s.mask && s.mask.length === w * h ? s.mask.fill(0) : (s.mask = new Uint8Array(w * h));
    const er = el.getBoundingClientRect(), ox = er.left + el.clientLeft, oy = er.top + el.clientTop;
    const sx = w / el.clientWidth, sy = h / el.clientHeight, rg = document.createRange();
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, { acceptNode: (n) => n.data.trim() ? 1 : 3 });
    for (let n; (n = tw.nextNode());) {
      rg.selectNodeContents(n);
      for (const r of rg.getClientRects()) {
        if (!r.width) continue;
        const x0 = Math.max(0, Math.floor((r.left - ox) * sx) - PAD), x1 = Math.min(w - 1, Math.ceil((r.right - ox) * sx) + PAD - 1);
        const y0 = Math.max(0, Math.floor((r.top - oy) * sy) - PAD), y1 = Math.min(h - 1, Math.ceil((r.bottom - oy) * sy) + PAD - 1);
        for (let y = y0; y <= y1; y++) m.fill(1, y * w + x0, y * w + x1 + 1);
      }
    }
    return m;
  }
  function wake() { if (!raf && !still.matches) { last = 0; raf = requestAnimationFrame(frame); } }

  function draw(s, dt) {
    s.fade = Math.max(0, Math.min(1, s.fade + (s.on ? dt / 0.4 : -dt / 0.6)));
    s.energy *= Math.exp(-dt / DECAY);
    s.ripples = s.ripples.filter((r) => t - r.t0 < 1.6);
    if (!s.fade) { s.cx.clearRect(0, 0, s.w, s.h); return false; }
    fit(s);
    s.clock += dt * (1 + Math.min(s.energy, 1) * 0.9);  // busy seats run faster
    const { w, h, img, rgb, clock: c, energy: e, at } = s, d = img.data, gain = s.fade, mask = textMask(s);
    const rip = s.ripples.map((r) => ({ x: r.x * w, y: r.y * h, rad: (t - r.t0) * w * 0.55, a: r.a * (1 - (t - r.t0) / 1.6) }));
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = (y * w + x) * 4;
        if (mask[y * w + x]) { d[i + 3] = 0; continue; }
        let v = at(x, y, w, h, c, e) * gain;
        for (const r of rip) {  // a ring that spreads from where the kick landed
          const dd = Math.abs(Math.hypot((x - r.x) * 0.55, y - r.y) - r.rad);
          if (dd < 3) v += (1 - dd / 3) * r.a * 0.8;
        }
        const lit = v > BAYER[(y & 3) * 4 + (x & 3)];
        d[i] = rgb[0]; d[i + 1] = rgb[1]; d[i + 2] = rgb[2]; d[i + 3] = lit ? 255 : 0;
      }
    }
    s.cx.putImageData(img, 0, 0);
    s.cv.style.opacity = (BASE + Math.min(0.3, s.energy * 0.3)) * s.fade;
    return true;
  }
  function frame(now) {
    raf = 0;
    if (last && now - last < 1000 / FPS) { raf = requestAnimationFrame(frame); return; }
    const dt = last ? Math.min(0.25, (now - last) / 1000) : 1 / FPS; last = now; t += dt;
    let any = false;
    for (const k in S) { if (!S[k].el.isConnected) { delete S[k]; continue; } if (draw(S[k], dt)) any = true; }
    if (any) raf = requestAnimationFrame(frame);
  }
  still.addEventListener?.("change", () => { if (still.matches) for (const k in S) { S[k].fade = 0; S[k].cx.clearRect(0, 0, S[k].w, S[k].h); } else wake(); });
  window.ScreenFX = { attach, state, kick };
})();

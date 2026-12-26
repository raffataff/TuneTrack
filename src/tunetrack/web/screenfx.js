// Screen FX: the dot-matrix display behind the words on every seat's screen (rack.css lays it under the text).
// Each seat has three displays, stepped with the DISPLAY keys left of the glass (studio.js): the first is the one it
// has always had. A display draws dots into a low-res buffer; the buffer fades like phosphor, is dithered down to a
// few brightness steps and painted in the seat's colour, with hot dots going white.
//   working: bright and quick; the seat's own events (tool calls, words, hand-ins) kick it up and throw a ripple
//   idle:    dim and slow, a few frames a second
//   vacant:  dark
// What travels along the patch cables shows too: a wavefront leaves toward the cable edge, or comes in from it.
// One loop drives every screen, only while the Studio room is on show. With motion off, each display is a still.
(() => {
  const DOT = 2, PAD = 2;                       // css px per dot; dots kept clear round the words
  const FPS = { work: 22, idle: 7 }, DECAY = 0.9; // frames a second; seconds for a kick to fade
  const GAIN = { work: 0.62, idle: 0.24, off: 0 }, SHOWN = 2.6;  // brightness by state; seconds a display you picked stays lit up
  const LEVELS = 5, ALPHA = [0, 0.2, 0.4, 0.62, 0.84, 1];
  const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => (v + 0.5) / 16);
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const calm = () => still.matches || document.documentElement.dataset.motion === "off";
  const S = {};  // seat -> its screen
  let raf = 0, last = 0, t = 0, fontGen = 0;

  // ------------------------------------------------------------ drawing: everything is dots, the brightest wins
  let G = null, W = 0, H = 0;
  const TAU = Math.PI * 2, fr = (v) => v - Math.floor(v), hash = (n) => fr(Math.sin(n * 127.1 + 31.7) * 43758.5453);
  const mix = (a, b, k) => a + (b - a) * k, ease = (k) => k * k * (3 - 2 * k), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  function px(x, y, v) { x = Math.round(x); y = Math.round(y); if (x < 0 || y < 0 || x >= W || y >= H) return; const i = y * W + x; if (G[i] < v) G[i] = v; }
  function box(x, y, w, h, v) { for (let j = Math.round(y), b = Math.round(y + h); j < b; j++) for (let i = Math.round(x), r = Math.round(x + w); i < r; i++) px(i, j, v); }
  function vl(x, y0, y1, v, every = 1) { if (y0 > y1) [y0, y1] = [y1, y0]; for (let y = Math.round(y0); y <= y1; y += every) px(x, y, v); }
  function hl(y, x0, x1, v, every = 1) { for (let x = Math.round(x0); x <= x1; x += every) px(x, y, v); }
  function ln(x0, y0, x1, y1, v, v1 = v) { const n = Math.max(1, Math.ceil(Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0)))); for (let i = 0; i <= n; i++) px(mix(x0, x1, i / n), mix(y0, y1, i / n), mix(v, v1, i / n)); }
  function ring(cx, cy, rx, ry, v, a0 = 0, a1 = TAU, gap = 1) { const n = Math.max(6, Math.ceil(Math.abs(a1 - a0) * Math.max(rx, ry) * 1.2)); for (let i = 0; i <= n; i += gap) { const a = a0 + (a1 - a0) * i / n; px(cx + Math.cos(a) * rx, cy + Math.sin(a) * ry, v); } }
  function disc(cx, cy, r, v) { for (let y = -Math.ceil(r); y <= r; y++) for (let x = -Math.ceil(r); x <= r; x++) if (x * x + y * y <= r * r + 0.3) px(cx + x, cy + y, v); }
  // a 3x5 face for the figures some displays show
  const GLYPH = { 0: "75557", 1: "26227", 2: "71747", 3: "71317", 4: "55711", 5: "74717", 6: "74757", 7: "71122", 8: "75757", 9: "75717", ":": "04040", "-": "00700", ".": "00004", V: "55552", U: "55557", L: "44447", F: "74644", S: "74717", " ": "00000" };
  function text(str, x, y, v, k = 1) { for (const ch of String(str)) { const g = GLYPH[ch]; if (g) for (let r = 0; r < 5; r++) for (let c = 0; c < 3; c++) if ((+g[r] >> (2 - c)) & 1) box(x + c * k, y + r * k, k, k, v); x += (ch === ":" || ch === "." ? 2 : 4) * k; } return x; }

  // ------------------------------------------------------------ the displays
  // draw(c, e, A): c = the seat's clock in seconds (quicker while it is busy), e = its energy right now (0..1.4),
  // A = { x, w, cx } the glass that is free of words, right of the text, for figures that should not sit behind it.
  // trail = how long its dots glow after they move on, in seconds.
  const DISPLAYS = {
    producer: [
      { name: "PLAN", trail: 0.05, draw(c) {  // task bars on four lanes sliding past a "now" line
        const now = Math.round(W * 0.72), lh = H / 4;
        vl(now, 0, H, 0.95); px(now - 1, 0, 0.9); px(now + 1, 0, 0.9);
        for (let l = 0; l < 4; l++) {
          const off = c * (5 + l * 1.3), y = Math.round(l * lh + 2), bh = Math.max(2, Math.round(lh - 4));
          for (let s = Math.floor(off / 26) - 1; s * 26 - off < W; s++) {
            const x = s * 26 - off, len = 7 + hash(s * 7 + l) * 16, live = x < now && x + len > now;
            if (live) { box(x, y, now - x, bh, 0.95); box(now, y, x + len - now, bh, 0.45); }
            else if (x + len <= now) box(x, y, len, bh, 0.62);
            else { hl(y, x, x + len - 1, 0.4); hl(y + bh - 1, x, x + len - 1, 0.4); vl(x, y, y + bh - 1, 0.4); vl(x + len - 1, y, y + bh - 1, 0.4); }
          }
        } } },
      { name: "DISPATCH", trail: 0.22, draw(c, e, A) {  // the hub and its eight seats: work goes out, takes come back
        const cx = A.cx, cy = (H - 1) / 2, rx = clamp(A.w * 0.42, 18, 62), ry = H / 2 - 4;
        ring(cx, cy, rx, ry, 0.14, 0, TAU, 3);
        disc(cx, cy, 2.4 + 0.7 * Math.sin(c * 4), 1); ring(cx, cy, 6, 5, 0.35);
        for (let k = 0; k < 8; k++) {
          const a = (k + 0.5) / 8 * TAU, x = cx + Math.cos(a) * rx, y = cy + Math.sin(a) * ry, ph = fr(c * 0.42 + hash(k * 3.1)), lap = Math.floor(c * 0.42 + hash(k * 3.1));
          const busy = hash(k * 9.7 + lap) < 0.55 + e * 0.4, back = hash(k + lap * 5.3) < 0.45;
          for (let d = 0.2; d < 0.92; d += 0.09) px(mix(cx, x, d), mix(cy, y, d), 0.16);
          if (busy) { const f = back ? 1 - ph : ph; for (let q = 0; q < 4; q++) { const g = clamp(f + (back ? q : -q) * 0.05, 0.12, 1); px(mix(cx, x, g), mix(cy, y, g), 1 - q * 0.22); } }
          const hit = busy ? Math.max(0, 1 - (back ? ph : 1 - ph) * 5) : 0;
          box(x - 1, y - 1, 3, 3, 0.45 + hit * 0.55);
        } } },
      { name: "SONG MAP", trail: 0.04, draw(c) {  // the form: sections as tall as they are loud, the playhead walking through
        const LEN = [4, 8, 8, 4, 8, 8, 4, 8, 5], LV = [0.28, 0.5, 0.88, 0.4, 0.58, 0.95, 0.36, 1, 0.3], sum = LEN.reduce((a, b) => a + b, 0), head = fr(c * 0.035) * W, base = H - 3;
        let x = 0;
        LEN.forEach((l, i) => {
          const w = l / sum * W, top = base - LV[i] * (H - 7), in_ = head >= x && head < x + w;
          for (let q = Math.round(x) + 1; q < x + w - 1; q++) {
            const y = top + (hash(q * 1.7 + i) - 0.5) * 3 * LV[i] + (q - x < 3 ? 3 - (q - x) : 0), past = q < head;
            vl(q, y, base, past ? 0.55 : 0.2, past ? 1 : 2); px(q, y, past || in_ ? 1 : 0.5);
          }
          vl(x, 0, H, 0.32, 3); x += w;
        });
        hl(H - 1, 0, head, 0.9); vl(head, 0, H, 1); px(head - 1, 0, 1); px(head + 1, 0, 1); } },
    ],
    spotting: [
      { name: "FILM", trail: 0.03, draw(c) {  // frames rolling past a playhead, each shot its own light
        const off = c * 13, fw = 26;
        for (let s = Math.floor(off / 6); s * 6 - off < W; s++) { box(s * 6 - off, 1, 3, 2, 0.8); box(s * 6 - off, H - 3, 3, 2, 0.8); }
        for (let s = Math.floor(off / fw); s * fw - off < W; s++) {
          const x = s * fw - off, a = hash(Math.floor(s / 3)), hz = 6 + a * (H - 14), sun = x + 6 + hash(Math.floor(s / 3) + 9) * 12;
          for (let i = 1; i < fw - 1; i++) for (let y = 5; y < H - 5; y++) px(x + i, y, y > hz + Math.sin((i + s * 26) * 0.17) * 2 ? 0.42 - a * 0.15 : 0.06 + 0.2 * (y / H) * a);
          disc(sun, hz - 3, 2, 0.6); vl(x, 5, H - 5, 0.5);
        }
        const p = Math.round(W / 2); vl(p, 0, H, 1); hl(0, p - 2, p + 2, 1); hl(H - 1, p - 2, p + 2, 1); } },
      { name: "LEADER", trail: 0.16, draw(c, e, A) {  // the countdown on the head of a reel
        const cx = Math.round(A.cx), cy = Math.round((H - 1) / 2), r = H / 2 - 2, k = fr(c * 0.9), a = k * TAU - Math.PI / 2, n = 8 - Math.floor(c * 0.9) % 6;
        hl(cy, 0, W, 0.22, 2); vl(cx, 0, H, 0.22, 2); ring(cx, cy, r, r, 0.8); ring(cx, cy, r - 3, r - 3, 0.4);
        for (let q = 0; q < 26; q++) { const b = a - q * 0.05; if (b < -Math.PI / 2) break; for (let d = 1; d < r - 3; d++) px(cx + Math.cos(b) * d, cy + Math.sin(b) * d, 0.34 - q * 0.011); }
        ln(cx, cy, cx + Math.cos(a) * r, cy + Math.sin(a) * r, 0.9);
        box(cx - 6, cy - 9, 12, 18, 0); text(n, cx - 4, cy - 7, 1, 3);
        for (let m = 1; m < 5; m++) for (const d of [-1, 1]) { ring(cx + d * m * 30, cy, 2, 2, 0.3); } } },
      { name: "TIMECODE", trail: 0.02, draw(c, e, A) {  // running timecode over the frame ruler
        const f = Math.floor(c * 24), p = (v) => String(v).padStart(2, "0"), long = A.w > 96, s = `${long ? "01:" : ""}${p(Math.floor(f / 1440) % 60)}:${p(Math.floor(f / 24) % 60)}:${p(f % 24)}`;
        const tw = (long ? 74 : 54); text(s, Math.round(A.cx - tw / 2), 4, 1, 2);
        const y = H - 3, off = c * 24;
        for (let s2 = Math.floor(off); s2 - off < W / 4; s2++) { const x = (s2 - off) * 4, m = ((s2 % 12) + 12) % 12; vl(x, y - (m === 0 ? 7 : m % 3 ? 1 : 3), y, m === 0 ? 0.8 : 0.35); }
        hl(H - 2, 0, W, 0.3); for (let k = 0; k < 6; k++) { const at = k * 53 + 31, x = ((at - off * 1) % 160 + 160) % 160 * 4; disc(x, y - 6, 1.6, 0.9); } } },
    ],
    composer: [
      { name: "STAFF", trail: 0.05, draw(c) {  // a melody walking along the five lines
        const st = Math.max(2, Math.floor(H / 12)), mid = Math.round(H / 2);
        for (let k = -2; k <= 2; k++) hl(mid + k * st * 2, 0, W, 0.26);
        const off = c * 11, gap = 13;
        for (let n = Math.floor(off / gap) - 1; n * gap - off < W; n++) {
          const x = n * gap - off, p = Math.round(3.4 * Math.sin(n * 0.71) + 2 * Math.sin(n * 0.29 + 1.3)), y = mid - p * st, up = p < 1, near = Math.max(0, 1 - Math.abs(x - W * 0.6) / 40);
          if (((n % 8) + 8) % 8 === 0) vl(x - 6, mid - st * 4, mid + st * 4, 0.35);
          for (let j = -1; j <= 1; j++) for (let i = -2; i <= 2; i++) if (Math.abs(i - j * -0.6) + Math.abs(j) * 0.9 < 2.4) px(x + i, y + j, 0.72 + near * 0.28);
          vl(x + (up ? 2 : -2), y, y + (up ? -1 : 1) * st * 6, 0.6);
          if (hash(n) < 0.35) hl(y + (up ? -1 : 1) * st * 6, x + (up ? 2 : -2), x + (up ? 5 : 1), 0.6);
        } } },
      { name: "ROLL", trail: 0.12, draw(c) {  // the piano roll scrolling to the playhead, each note flaring as it sounds
        const rows = Math.floor(H / 3), head = Math.round(W * 0.62), off = c * 17;
        for (let r = 0; r < rows; r++) if ([1, 3, 6, 8, 10].includes(r % 12)) hl(r * 3 + 1, 0, W, 0.09, 2);
        for (let b = Math.floor(off / 24); b * 24 - off < W; b++) vl(b * 24 - off, 0, H, 0.16, 2);
        for (let v = 0; v < 3; v++) { const g = [12, 24, 48][v];
          for (let n = Math.floor(off / g) - 2; n * g - off < W; n++) {
            if (hash(n * 3.3 + v * 17) < 0.18) continue;
            const x = n * g - off, r = Math.round(rows * [0.24, 0.55, 0.84][v] + Math.sin(n * [0.9, 0.7, 1.1][v] + v) * rows * [0.18, 0.12, 0.07][v]), len = g * (0.55 + hash(n + v) * 0.4), on = x <= head && x + len > head;
            box(x, r * 3, len, 2, on ? 1 : x + len <= head ? 0.55 : 0.36); if (on) { hl(r * 3 - 1, head - 3, head + 3, 0.6); hl(r * 3 + 2, head - 3, head + 3, 0.6); }
          } }
        vl(head, 0, H, 0.8); } },
      { name: "INTERVAL", trail: 0.42, draw(c, e, A) {  // two notes as one figure: fifth, fourth, third, octave
        const R = [[3, 2], [4, 3], [5, 4], [2, 1], [5, 3]], i = Math.floor(c / 7), [a, b] = R[((i % 5) + 5) % 5], cx = A.cx, cy = (H - 1) / 2, rx = clamp(A.w * 0.4, 14, 46), ry = H / 2 - 2, ph = c * 0.5;
        for (let k = 0; k < 90; k++) { const u = c * 5 + k * 0.028; px(cx + Math.sin(u * b + ph) * rx, cy + Math.sin(u * a) * ry, 1); }
        for (let u = 0; u < TAU; u += 0.02) px(cx + Math.sin(u * b + ph) * rx, cy + Math.sin(u * a) * ry, 0.34);
        if (A.w > 120) { text(a, cx + rx + 8, cy - 7, 0.7); hl(cy, cx + rx + 7, cx + rx + 11, 0.4); text(b, cx + rx + 8, cy + 3, 0.7); } } },
    ],
    arranger: [
      { name: "VOICES", trail: 0.07, draw(c) {  // four lines moving against each other, each in its register
        for (let k = 0; k < 4; k++) { let py = null;
          for (let x = 0; x < W; x++) {
            const y = H * (0.17 + k * 0.22) + Math.sin(x * (0.05 + k * 0.016) + c * (0.8 + k * 0.35) * (k % 2 ? -1 : 1) + k) * H * 0.11;
            if (py != null) vl(x, py, y, 0.95 - k * 0.12); px(x, y + 1, 0.4 - k * 0.05); py = y;
          } } } },
      { name: "STAGE", trail: 0.25, draw(c, e, A) {  // the orchestra from above: sections swell and hand over
        const cx = A.cx, by = H - 2, wide = clamp(A.w * 0.46, 24, 66), sec = c * 0.5;
        box(cx - 1, by - 2, 3, 2, 1); const beat = fr(c * 1.6); ln(cx, by - 3, cx + Math.sin(beat * TAU) * 3, by - 6, 0.8);
        for (let r = 0; r < 4; r++) { const k = (r + 1.35) / 4.35, n = 7 + r * 4;
          for (let i = 0; i < n; i++) {
            const a = Math.PI * (0.05 + 0.9 * (i + 0.5) / n), s = Math.floor((i / n) * (r < 2 ? 4 : 3)) + r * 4, sw = Math.max(0, Math.sin(sec * (0.7 + hash(s) * 0.7) * TAU * 0.5 + hash(s * 3) * TAU));
            const x = cx - Math.cos(a) * wide * k, y = by - 1 - Math.sin(a) * (H - 6) * k, v = 0.44 + 0.56 * sw; px(x, y, v); px(x + 1, y, v); if (sw > 0.35) { px(x, y - 1, v); px(x + 1, y - 1, v); }
          } } } },
      { name: "DENSITY", trail: 0.03, draw(c) {  // how much is playing: layers stacked, thickening and thinning
        for (let x = 0; x < W; x++) {
          const u = x * 0.036 + c * 0.42, th = [0, 1, 2, 3].map((k) => Math.max(0.4, (0.5 + 0.5 * Math.sin(u * (1 + k * 0.33) + k * 2.1)) * (0.55 + 0.45 * Math.sin(u * 0.43 + k * 1.3)) * H * 0.46));
          let y = H / 2 - (th[0] + th[1] + th[2] + th[3]) / 2;
          for (let k = 0; k < 4; k++) { vl(x, y, y + th[k], [0.72, 0.3, 0.52, 0.18][k]); px(x, y, 0.95); y += th[k]; }
          px(x, y, 0.95);
        }
        const h = Math.round(W * 0.8); vl(h, 0, H, 0.7, 2); } },
    ],
    rhythm: [
      { name: "STEPS", trail: 0.1, draw(c) {  // four rows, sixteen steps, the playhead lighting what plays
        const ROWS = [0x8888 | 0x0020, 0x0808, 0xaaaa, 0x1244], cw = W / 16, rh = H / 4, play = Math.floor(c * 7.3) % 16, sub = fr(c * 7.3);
        for (let col = 0; col < 16; col++) for (let r = 0; r < 4; r++) {
          const on = (ROWS[r] >> (15 - col)) & 1, x = Math.round(col * cw) + 1, y = Math.round(r * rh) + 1, w = Math.round((col + 1) * cw) - x - 1, h = Math.round((r + 1) * rh) - y - 1, age = (play - col + 16) % 16;
          if (on) box(x, y, w, h, age === 0 ? 1 : 0.42 + 0.4 * Math.max(0, 1 - age / 4)); else { box(x, y, w, h, age === 0 ? 0.24 : 0.07); if (col % 4 === 0) px(x, y, 0.4); }
          if (on && age === 0 && sub < 0.4) { hl(y - 1, x, x + w - 1, 0.7); hl(y + h, x, x + w - 1, 0.7); }
        } } },
      { name: "WHEELS", trail: 0.2, draw(c, e, A) {  // polyrhythm: hits spread round wheels that turn at their own pace
        const SET = [[16, 5, 2], [12, 7, 1.5], [8, 3, 1], [16, 9, 2]], r = Math.floor(H / 2) - 2, n = clamp(Math.floor(A.w / (r * 2 + 8)), 1, 4), cy = (H - 1) / 2;
        for (let q = 0; q < n; q++) { const [steps, hits, sp] = SET[q], cx = A.cx + (q - (n - 1) / 2) * (r * 2 + 8), pos = c * sp * 0.25, play = Math.floor(fr(pos) * steps), a = fr(pos) * TAU - Math.PI / 2;
          ring(cx, cy, r, r, 0.16); let hot = 0;
          for (let i = 0; i < steps; i++) { const on = (i * hits) % steps < hits, b = i / steps * TAU - Math.PI / 2, age = (play - i + steps) % steps, x = cx + Math.cos(b) * r, y = cy + Math.sin(b) * r; if (on) { const v = age === 0 ? 1 : 0.55 + 0.3 * Math.max(0, 1 - age / 3); box(x - 1, y - 1, 2, 2, v); if (age === 0) hot = 1 - fr(fr(pos) * steps); } else px(x, y, 0.4); }
          ln(cx, cy, cx + Math.cos(a) * (r - 3), cy + Math.sin(a) * (r - 3), 0.5, 0.95); disc(cx, cy, 1 + hot * 3, 0.5 + hot * 0.5);
        } } },
      { name: "SKINS", trail: 0.12, draw(c, e, A) {  // the kit's heads, ringing as they are struck
        const PAT = [0x9020, 0x0808, 0x2492, 0x0105], n = clamp(Math.floor(A.w / 34), 2, 4), gap = Math.min(44, A.w / n), step = c * 6.4;
        for (let q = 0; q < n; q++) { const cx = A.cx + (q - (n - 1) / 2) * gap, cy = H * 0.46, rx = Math.min(15, gap / 2 - 3), ry = H * 0.27;
          let age = 99; for (let b = 0; b < 16; b++) { const i = ((Math.floor(step) - b) % 16 + 16) % 16; if ((PAT[q] >> (15 - i)) & 1) { age = b + fr(step); break; } }
          const hit = Math.exp(-age * 0.75), dip = hit * 2;
          ring(cx, cy, rx, ry, 0.45 + hit * 0.55); ring(cx, cy + 7, rx, ry, 0.35, 0.05, Math.PI - 0.05); vl(cx - rx, cy, cy + 7, 0.35); vl(cx + rx, cy, cy + 7, 0.35);
          for (let k = 0; k < 3; k++) { const f = fr(age * 0.22 + k / 3); if (hit > 0.06) ring(cx, cy + dip * (1 - f), rx * f, ry * f, hit * (1.1 - f)); }
          if (age < 0.5) { disc(cx, cy, 2, 1); }
        } } },
    ],
    sound: [
      { name: "SCOPE", trail: 0.09, draw(c, e) {  // one wave morphing sine, square, saw as the patch is shaped
        const m = fr(c * 0.08) * 3, amp = H * (0.32 + Math.min(e, 1) * 0.12), mid = (H - 1) / 2; let py = null;
        hl(mid, 0, W, 0.2, 2); for (let x = 0; x < W; x += 16) vl(x, mid - 1, mid + 1, 0.3);
        for (let x = 0; x < W; x++) {
          const ph = fr(x / 74 + c * 0.25), s = Math.sin(ph * TAU), q = ph < 0.5 ? 1 : -1, z = 1 - 2 * ph, [a, b] = m < 1 ? [s, q] : m < 2 ? [q, z] : [z, s], y = mid - mix(a, b, ease(fr(m))) * amp;
          if (py != null) vl(x, py, y, 0.95); px(x, y + (y < mid ? 1 : -1), 0.4); py = y;
        } } },
      { name: "FILTER", trail: 0.12, draw(c, e) {  // harmonics under a resonant curve that sweeps
        const cut = 0.66 + 0.2 * Math.sin(c * 0.55), res = 0.55 + 0.35 * Math.sin(c * 0.23 + 1) + e * 0.15, base = H - 2; let py = null;
        const curve = (u) => { const d = u - cut, flat = d < 0 ? 1 : Math.exp(-d * 7.5); return flat * 0.56 + Math.exp(-(d * d) / 0.0022) * 0.42 * clamp(res, 0, 1); };
        for (let x = 0; x < W; x++) { const y = base - curve(x / W) * (H - 4); if (py != null) vl(x, py, y, 1); py = y; if ((x & 3) === 0) vl(x, y + 2, base, 0.13, 2); }
        for (let k = 1, x = 7; x < W; k++, x = 7 + (k - 1) * 9) { const lv = Math.min(curve(x / W), 1 / Math.sqrt(k) + 0.18) * (0.8 + 0.2 * Math.sin(c * 5 + k * 1.9)); vl(x, base - lv * (H - 6), base, 0.6); vl(x + 1, base - lv * (H - 6), base, 0.34); }
        hl(H - 1, 0, W, 0.3); vl(cut * W, 0, H, 0.3, 3); } },
      { name: "TERRAIN", trail: 0.05, draw(c) {  // the wavetable as a landscape, scanned from back to front
        const L = 7, scan = Math.floor(c * 5) % (L * 2 - 2), at = scan < L ? scan : L * 2 - 2 - scan, top = new Float32Array(W).fill(H + 1);
        for (let k = 0; k < L; k++) {  // front line first; a dot shows only above everything in front of it
          const f = k / (L - 1), y0 = H - 3 - f * H * 0.52, dx = f * 16; let py = null;
          for (let x = 0; x < W; x++) {
            const u = (x - dx) / 46 + c * 0.1, env = 0.35 + 0.65 * Math.abs(Math.sin(x / W * Math.PI)), y = y0 - (Math.sin(u * TAU) + Math.sin(u * TAU * (2 + f * 2) + c * 0.7) * (0.2 + 0.6 * f) + 0.9) * H * 0.105 * env;
            const y1 = py == null ? y : py; for (let q = Math.min(y, y1); q <= Math.max(y, y1); q++) if (q < top[x]) px(x, q, k === at ? 1 : 0.62 - f * 0.34);
            if (y < top[x]) top[x] = y; py = y;
          }
        } } },
    ],
    tracking: [
      { name: "TAPE", trail: 0.02, draw(c) {  // the recorded wave scrolling out of the record head
        const head = Math.round(W * 0.84), mid = (H - 1) / 2, off = Math.floor(c * 22); hl(mid, head, W, 0.2, 2);
        for (let x = 0; x < head; x++) { const n = head - x - off, a = (0.12 + 0.88 * hash(n) * Math.pow(0.5 + 0.5 * Math.sin(n * 0.09), 1.4)) * (mid - 1); vl(x, mid - a, mid + a, 0.4); vl(x, mid - a * 0.55, mid + a * 0.55, 0.62); px(x, mid - a, 0.95); px(x, mid + a, 0.95); }
        vl(head, 0, H, 0.9); hl(0, head - 2, head + 2, 0.9); hl(H - 1, head - 2, head + 2, 0.9); if (fr(c * 0.9) < 0.55) disc(W - 7, 5, 2.2, 1); } },
      { name: "REELS", trail: 0.08, draw(c, e, A) {  // two reels turning, tape threading past the heads
        const r = H / 2 - 2, cy = r + 1, sp = clamp(A.w * 0.3, r + 5, 44), full = 0.5 + 0.3 * Math.sin(c * 0.05), y = H - 2;
        [[-1, full], [1, 1 - full]].forEach(([d, f]) => { const cx = A.cx + d * sp, pack = r * (0.42 + f * 0.46), a = -c * (2.4 - f);
          ring(cx, cy, r, r, 0.75); for (let q = 4.4; q < pack; q += 1.3) ring(cx, cy, q, q, 0.2); ring(cx, cy, pack, pack, 0.5); disc(cx, cy, 1.4, 1);
          for (let k = 0; k < 3; k++) { const b = a + k * TAU / 3; ln(cx + Math.cos(b) * 2, cy + Math.sin(b) * 2, cx + Math.cos(b) * (r - 1), cy + Math.sin(b) * (r - 1), 1, 0.55); }
          ln(cx + d * r, cy + 2, A.cx + d * 7, y, 0.4); });
        for (let x = -7; x <= 7; x++) px(A.cx + x, y, fr((x + c * 20) / 4) < 0.5 ? 1 : 0.4);
        for (const x of [-5, 0, 5]) box(A.cx + x - 1, y - 5, 3, 3, x ? 0.5 : 0.95); } },
      { name: "VU", trail: 0.14, draw(c, e, A, s) {  // a pair of needles with a real meter's lazy swing
        const w = clamp(A.w / 2 - 4, 26, 54), r = H - 6;
        for (const d of [-1, 1]) { const cx = A.cx + d * (w / 2 + 3), cy = H + 3, k = d < 0 ? "vl" : "vr", want = clamp(0.42 + 0.34 * Math.sin(c * 2.1 + d) * Math.sin(c * 0.83) + 0.2 * hash(Math.floor(c * 5) + d) + e * 0.16, 0, 1);
          s[k] = mix(s[k] ?? 0.2, want, 0.16); const a = (v) => -Math.PI / 2 + (v - 0.5) * 1.7;
          const X = (q, m) => cx + Math.cos(a(q)) * m * (w / 52), Y = (q, m) => cy + Math.sin(a(q)) * m;
          for (let q = 0; q <= 1; q += 0.02) px(X(q, r + 3), Y(q, r + 3), q > 0.74 ? 1 : 0.42);
          for (let q = 0; q <= 1.001; q += 0.125) ln(X(q, r + 4), Y(q, r + 4), X(q, r + 6), Y(q, r + 6), q > 0.74 ? 0.95 : 0.55);
          ln(cx, cy, X(s[k], r + 2), Y(s[k], r + 2), 0.7, 1); text("VU", cx - 4, H - 11, 0.34); hl(H - 1, cx - w / 2, cx + w / 2, 0.3);
          if (s[k] > 0.76) disc(cx + w / 2 - 3, H - 5, 1.6, 1);
        } } },
    ],
    mix: [
      { name: "SPECTRUM", trail: 0.03, draw(c, e, A, s) {  // bars falling away to the highs, their peaks left hanging
        const nb = Math.ceil(W / 5), pk = s.pk && s.pk.length === nb ? s.pk : (s.pk = new Float32Array(nb));
        for (let b = 0; b < nb; b++) {
          const lv = Math.min(1, (1 - (b / nb) * 0.55) * (0.32 + 0.6 * Math.abs(Math.sin(b * 1.7 + c * 2.1) * Math.sin(b * 0.53 - c * 2.9)) + e * 0.25)), top = H - lv * (H - 2);
          pk[b] = Math.max(lv, pk[b] - 0.012); for (let y = Math.round(top); y < H; y++) hl(y, b * 5, b * 5 + 3, (y & 1) ? 0.18 : 0.34 + 0.34 * (y / H)); hl(top, b * 5, b * 5 + 3, 0.8); hl(H - pk[b] * (H - 2) - 2, b * 5, b * 5 + 3, 0.95);
        } } },
      { name: "STEREO", trail: 0.5, draw(c, e, A) {  // a goniometer: the mix as a cloud, wide or narrow, over its correlation
        const cx = A.cx, cy = (H - 5) / 2, rx = clamp(A.w * 0.36, 16, 44), ry = cy - 1, wide = 0.62 + 0.34 * Math.sin(c * 0.31) + e * 0.15;
        ln(cx, cy - ry, cx + rx, cy, 0.24); ln(cx + rx, cy, cx, cy + ry, 0.24); ln(cx, cy + ry, cx - rx, cy, 0.24); ln(cx - rx, cy, cx, cy - ry, 0.24); vl(cx, cy - ry, cy + ry, 0.2, 2); hl(cy, cx - rx, cx + rx, 0.2, 2);
        for (let k = 0; k < 90; k++) { const u = c * 9 + k * 0.23, m = Math.sin(u * 1.3) * Math.sin(u * 0.37 + 1), d = (Math.sin(u * 3.7 + 0.6) * Math.cos(u * 0.91)) * wide * (0.4 + 0.6 * hash(k)), f = 1 / Math.max(1, Math.abs(m) + Math.abs(d)); px(cx + d * f * rx, cy - m * f * ry, 0.95); }
        const y = H - 2, cor = 0.95 - wide * 0.9; hl(y, cx - rx, cx + rx, 0.28, 2); vl(cx, y - 1, y + 1, 0.5); box(cx + cor * rx - 2, y - 1, 4, 3, 1); } },
      { name: "CONSOLE", trail: 0.05, draw(c, e) {  // the desk under automation: faders riding, a meter beside each
        const sw = 13, n = Math.ceil(W / sw), base = H - 2;
        for (let k = 0; k < n; k++) { const x = k * sw + 4, seg = c * 0.22 + hash(k) * 3, a = hash(k * 7 + Math.floor(seg)), b = hash(k * 7 + Math.floor(seg) + 1), v = mix(a, b, ease(clamp(fr(seg) * 2.2, 0, 1))) * 0.7 + 0.15, y = base - 2 - v * (H - 7);
          vl(x, 1, base, 0.24); box(x - 2, y - 1, 5, 3, 0.62); hl(y, x - 2, x + 2, 1);
          const lv = clamp(v * (0.55 + 0.5 * Math.abs(Math.sin(c * (3 + hash(k) * 3) + k))) + e * 0.1, 0, 1); for (let q = 0; q < lv * (H - 3); q += 2) hl(base - q, x + 5, x + 6, q > H * 0.68 ? 1 : 0.5);
          if (k % 4 === 0) px(x, 0, 0.7);
        } } },
    ],
    review: [
      { name: "SCAN", trail: 0.03, draw(c) {  // a line sweeps across and back, ticking off what it has passed
        const ph = fr(c * 0.16), fwd = ph < 0.5, sx = (fwd ? ph * 2 : 2 - ph * 2) * (W - 1);
        for (let x = 3; x < W; x += 7) for (let y = 2; y < H; y += 6) { const d = fwd ? sx - x : x - sx, ok = d > 0; if (!ok) { px(x, y, 0.16); continue; } const v = 0.45 + 0.55 * Math.exp(-d / 14); px(x - 1, y, v); px(x, y + 1, v); px(x + 1, y, v); px(x + 2, y - 1, v); }
        for (let k = 0; k < 22; k++) vl(sx + (fwd ? -k : k), 0, H, 0.42 * Math.exp(-k / 8), 2); vl(sx, 0, H, 1); } },
      { name: "RADAR", trail: 0.3, draw(c, e, A) {  // a sweep looking for faults; what it finds lights up and fades
        const cx = A.cx, cy = (H - 1) / 2, rx = clamp(A.w * 0.4, 16, 52), ry = H / 2 - 1.5, a = c * 1.5;
        for (const k of [0.36, 0.68]) ring(cx, cy, rx * k, ry * k, 0.2, 0, TAU, 2); ring(cx, cy, rx, ry, 0.55); hl(cy, cx - rx, cx + rx, 0.15, 2); vl(cx, cy - ry, cy + ry, 0.15, 2);
        for (let q = 0; q < 14; q++) { const b = a - q * 0.055; ln(cx, cy, cx + Math.cos(b) * rx, cy + Math.sin(b) * ry, 0.12, 0.5 - q * 0.034); }
        ln(cx, cy, cx + Math.cos(a) * rx, cy + Math.sin(a) * ry, 0.6, 1);
        for (let k = 0; k < 7; k++) { const lap = Math.floor((a - k * 0.9) / TAU), b = k * 0.9, r = 0.25 + 0.65 * hash(k * 3 + lap), age = fr((a - b) / TAU); if (hash(k + lap * 7.7) < 0.7) { const v = Math.exp(-age * 3.2), x = cx + Math.cos(b) * rx * r, y = cy + Math.sin(b) * ry * r; box(x - 1, y - 1, 2, 2, v); if (age < 0.12) ring(cx + Math.cos(b) * rx * r, y, 3, 3, v * 0.7); } } } },
      { name: "LOUDNESS", trail: 0.02, draw(c, e, A) {  // loudness over time against its target line, with the figure
        const at = (n) => 0.52 + 0.2 * Math.sin(n * 0.031) + 0.1 * Math.sin(n * 0.083 + 1) + 0.07 * (hash(n) - 0.5), wide = A.w > 70, end = wide ? W - 38 : W - 3, off = Math.floor(c * 9), Y = (v) => H - 2 - v * (H - 4), aim = 0.6; let py = null, now = 0;
        for (let x = 0; x < end; x++) { const v = at(x - Math.round(end) + off + 4000), y = Y(v); if (py != null) vl(x, py, y, 0.95); vl(x, y + 1, H - 1, 0.1 + 0.2 * (x / end), 2); if (v > aim) vl(x, y + 1, Y(aim), 0.5); py = y; now = v; }
        hl(Y(aim), 0, end, 0.7, 4); hl(Y(aim), 1, end, 0.7, 4);
        if (wide) { text((-23 + now * 15).toFixed(1), W - 34, 5, 1); text("LUFS", W - 34, 14, 0.45); const lv = Y(now); box(W - 8, lv, 4, H - lv, 0.6); hl(Y(aim), W - 11, W - 2, 0.9); } } },
    ],
    any: [{ name: "FIELD", trail: 0, draw(c) { for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const v = (Math.sin(x * 0.07 + c * 0.9) + Math.sin(y * 0.3 - c * 1.3) + Math.sin((x * 0.6 + y) * 0.06 + c * 0.55)) / 6 + 0.5; px(x, y, v * v); } } }],
  };
  const setOf = (seat) => DISPLAYS[seat] || DISPLAYS.any;

  // ------------------------------------------------------------ a screen
  // the seat's colour, lifted until it reads on dark glass, and what its dots turn into at each brightness step
  function palette(s) {
    const c = getComputedStyle(s.el).getPropertyValue("--seat").trim() || "#7cf0d6";
    if (s.col === c) return; s.col = c;
    const probe = document.createElement("i"); probe.style.color = c; document.body.appendChild(probe);
    let rgb = (getComputedStyle(probe).color.match(/\d+(\.\d+)?/g) || [124, 240, 214]).slice(0, 3).map(Number); probe.remove();
    const lum = (v) => v[0] * 0.3 + v[1] * 0.59 + v[2] * 0.11, white = (k) => rgb.map((v) => v + (255 - v) * k);
    if (lum(rgb) < 120) rgb = white((120 - lum(rgb)) / (255 - lum(rgb)));
    s.lut = new Uint32Array(LEVELS + 1);
    for (let i = 1; i <= LEVELS; i++) { const [r, g, b] = white(i === LEVELS ? 0.55 : i === LEVELS - 1 ? 0.12 : 0).map(Math.round); s.lut[i] = (Math.round(ALPHA[i] * 255) << 24 | b << 16 | g << 8 | r) >>> 0; }
  }
  function fit(s) {
    const w = Math.max(8, Math.ceil(s.el.clientWidth / DOT)), h = Math.max(4, Math.ceil(s.el.clientHeight / DOT));
    if (w === s.w && h === s.h) return;
    s.w = s.cv.width = w; s.h = s.cv.height = h; s.cv.style.width = w * DOT + "px"; s.cv.style.height = h * DOT + "px";
    s.img = s.cx.createImageData(w, h); s.out = new Uint32Array(s.img.data.buffer); s.buf = new Float32Array(w * h); s.now = new Float32Array(w * h); s.sig = "";
  }
  // The words keep a clear margin: each line of text, as laid out, is cut out of the field with a soft edge.
  // Also finds the glass right of the words. Measured again only when the words, the size or the fonts change.
  function mask(s) {
    const { w, h, el } = s, sig = el.textContent + w + "x" + h + "f" + fontGen; if (s.sig === sig) return; s.sig = sig;
    const m = s.mask && s.mask.length === w * h ? s.mask.fill(1) : (s.mask = new Float32Array(w * h).fill(1));
    const er = el.getBoundingClientRect(), k = er.width / el.offsetWidth || 1, ox = er.left + el.clientLeft * k, oy = er.top + el.clientTop * k, u = DOT * k, rg = document.createRange();
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, { acceptNode: (n) => n.data.trim() && !n.parentElement.closest(".osd, .clk") ? 1 : 3 }); let right = 0;
    const cut = (r, pad) => {
      if (!r.width) return; const box = [(r.left - ox) / u, (r.top - oy) / u, (r.right - ox) / u, (r.bottom - oy) / u];
      for (let q = pad + 2; q >= pad; q--) { const v = q === pad ? 0 : q === pad + 1 ? 0.35 : 0.7, x0 = Math.max(0, Math.floor(box[0]) - q), x1 = Math.min(w, Math.ceil(Math.min(box[2], w)) + q), y0 = Math.max(0, Math.floor(box[1]) - q + 1), y1 = Math.min(h, Math.ceil(box[3]) + q - 1);
        for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) if (m[y * w + x] > v) m[y * w + x] = v; }
      return Math.min(w, box[2]);
    };
    for (let n; (n = tw.nextNode());) { rg.selectNodeContents(n); for (const r of rg.getClientRects()) right = Math.max(right, cut(r, PAD) || 0); }
    let end = w;
    for (const x of el.querySelectorAll(".osd, .clk")) if (x.textContent) { rg.selectNodeContents(x); for (const r of rg.getClientRects()) { cut(r, PAD); if (r.width && x.className === "clk dimv") end = Math.min(end, (r.left - ox) / u - 5); } }
    const x0 = Math.min(right + 6, w); if (end - x0 < 64) end = w;  // the clock at the end of the line keeps its corner when there is room
    const free = end - x0 >= 44 ? { x: x0, w: end - x0 - 2 } : { x: w - Math.min(w, 60), w: Math.min(w, 60) - 2 };
    s.free = { x: free.x, w: free.w, cx: free.x + free.w / 2 }; if (!s.A) s.A = { ...s.free };
  }

  function attach(seat, el) {
    if (!el || (S[seat] && S[seat].el === el)) return;
    const cv = document.createElement("canvas"); cv.className = "sfx"; cv.setAttribute("aria-hidden", "true"); el.prepend(cv);
    const osd = document.createElement("span"); osd.className = "osd"; osd.setAttribute("aria-hidden", "true"); el.append(osd);
    const was = S[seat] || {};
    S[seat] = { seat, el, cv, osd, cx: cv.getContext("2d"), w: 0, h: 0, mode: "off", level: 0, energy: 0, ripples: [], waves: [], clock: Math.random() * 100, pick: was.pick || 0, shown: -9, flip: -9, dir: 1, next: 0, sig: "" };
  }
  // "work" | "idle" | "off" (nobody in the seat)
  function state(seat, mode) {
    const s = S[seat]; if (!s) return;
    if (s.mode !== mode) { s.mode = mode; if (mode === "work") s.energy = Math.max(s.energy, 0.6); s.next = 0; }
    wake();
  }
  // choose a seat's display. dir (1 / -1): a key was pressed, so it changes channel in view and says its name
  function show(seat, i, dir = 0) {
    const s = S[seat], n = setOf(seat).length; i = ((Math.round(i) || 0) % n + n) % n; if (!s) return i;
    if (s.pick !== i || dir) {
      s.pick = i; s.next = 0;
      if (dir) {
        s.dir = dir; s.flip = s.shown = t; s.osd.textContent = setOf(seat)[i].name; s.osd.classList.remove("on"); void s.osd.offsetWidth; s.osd.classList.add("on");
        clearTimeout(s.osdT); s.osdT = setTimeout(() => { s.osd.classList.remove("on"); s.osdT = setTimeout(() => { s.osd.textContent = ""; wake(); }, 260); }, 1500);
      }
    }
    wake(); return i;
  }
  // a seat did something: amount 0..1 (a tool call ~.5, a hand-in 1)
  function kick(seat, amount = 0.5) {
    const s = S[seat]; if (!s || s.mode === "off" || calm()) return;
    s.energy = Math.min(1.4, s.energy + amount); if (s.ripples.length < 5) s.ripples.push({ x: 0.15 + Math.random() * 0.7, y: Math.random(), t0: t, a: amount });
    wake();
  }
  // something left along a cable ("out") or arrived on one ("in"): a wavefront across the glass, and the unit's lamp
  function io(seat, way, col) {
    const s = S[seat]; if (!s) return;
    const lamp = s.el.closest(".unit")?.querySelector(`.io [data-io="${way}"]`);
    if (lamp) { lamp.style.setProperty("--c", col || "var(--seat)"); lamp.classList.add("on"); clearTimeout(lamp.t); lamp.t = setTimeout(() => lamp.classList.remove("on"), 420); }
    if (calm()) return;
    const edge = document.querySelector("#studio")?.classList.contains("sideL") ? -1 : 1;  // the side the cables are on
    if (s.waves.length < 4) s.waves.push({ dir: way === "out" ? edge : -edge, t0: t }); s.energy = Math.min(1.4, s.energy + 0.35); wake();
  }

  function paint(s, dt) {
    const on = s.mode === "work", shown = t - s.shown < SHOWN, want = shown ? Math.max(GAIN.work, GAIN[s.mode]) : GAIN[s.mode];
    s.level = calm() ? want : s.level + (want - s.level) * Math.min(1, dt * (want > s.level ? 7 : 2.4));
    s.energy *= Math.exp(-dt / DECAY); s.ripples = s.ripples.filter((r) => t - r.t0 < 1.5); s.waves = s.waves.filter((r) => t - r.t0 < 0.95);
    if (s.level < 0.015) { if (s.w && !s.dark) { s.cx.clearRect(0, 0, s.w, s.h); s.dark = true; } return; }
    s.dark = false; fit(s); palette(s); mask(s);
    if (!s.w || !s.el.clientWidth) return;
    const e = Math.min(s.energy, 1.4), d = setOf(s.seat)[s.pick] || setOf(s.seat)[0], A = s.A, k = calm() ? 1 : Math.min(1, dt * 5);
    A.x = mix(A.x, s.free.x, k); A.w = mix(A.w, s.free.w, k); A.cx = A.x + A.w / 2;
    s.clock += dt * (on || shown ? 1 + Math.min(e, 1) * 0.9 : 0.3 + Math.min(e, 1));
    ({ w: W, h: H } = s); G = s.now; G.fill(0);
    d.draw(s.clock, e, A, s);
    for (const r of s.ripples) { const f = (t - r.t0) / 1.5, rad = f * W * 0.5; ring(r.x * W, r.y * H, rad, rad * 0.8, r.a * (1 - f) * 0.9); ring(r.x * W, r.y * H, rad * 0.9, rad * 0.72, r.a * (1 - f) * 0.4); }
    for (const r of s.waves) { const f = (t - r.t0) / 0.95, x = r.dir > 0 ? mix(W * 0.25, W + 10, f * f) : mix(W + 2, W * 0.2, 1 - (1 - f) ** 2); for (let q = 0; q < 16; q++) vl(x - q * r.dir, 0, H, (r.dir > 0 ? 1 : 1 - f) * (0.95 - q * 0.06), q > 4 ? 2 : 1); }
    const flip = calm() ? 1 : clamp((t - s.flip) / 0.42, 0, 1), edge = flip * (W + 14), { buf, out, lut, mask: m } = s, keep = d.trail && !calm() ? Math.exp(-dt / (on || shown ? d.trail : d.trail * 1.5)) : 0, bright = s.level * (1 + Math.min(e, 1) * 0.45);
    for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i++) {
      let v = Math.max(G[i], buf[i] * keep); buf[i] = v < 0.02 ? 0 : v;
      if (flip < 1) { const q = (s.dir > 0 ? x : W - 1 - x) - edge; if (q > 0) v = hash(i + s.clock * 60) * 0.55 * (1 - flip); else if (q > -10) v = Math.max(v, 1 + q / 10); }
      const n = v * m[i] * LEVELS + BAYER[(y & 3) * 4 + (x & 3)]; out[i] = lut[n >= LEVELS ? LEVELS : n | 0];
    }
    s.cx.putImageData(s.img, 0, 0); s.cv.style.opacity = Math.min(1, bright).toFixed(3);
  }

  const onShow = () => !document.hidden && document.body.dataset.room === "studio";
  function wake() { if (!raf && onShow()) { last = 0; raf = requestAnimationFrame(frame); } }
  function frame(now) {
    raf = 0; if (!onShow()) return;
    const el = last ? Math.min(0.25, (now - last) / 1000) : 1 / FPS.work; last = now; t += el;
    let live = false;
    for (const k in S) {
      const s = S[k]; if (!s.el.isConnected) { delete S[k]; continue; }
      const quick = s.mode === "work" || t - s.shown < SHOWN + 0.6 || s.energy > 0.05 || s.waves.length || Math.abs(s.level - GAIN[s.mode]) > 0.03;
      if (!quick && s.mode === "off") { if (!s.dark) paint(s, 1); if (s.dark || !s.w) continue; }
      live = true; if (t < s.next) continue;
      const step = 1 / (quick ? FPS.work : FPS.idle), dt = Math.min(0.25, t - (s.at ?? t - step)); s.at = t; s.next = t + step * 0.92; paint(s, dt);
    }
    if (live && !calm()) raf = requestAnimationFrame(frame);
    else if (live && Object.values(S).some((s) => t - s.shown < SHOWN)) setTimeout(wake, 300);  // a still, until the display you picked dims again
  }
  still.addEventListener?.("change", wake); document.addEventListener("visibilitychange", wake);
  addEventListener("resize", wake); addEventListener("tt-fonts", () => { fontGen++; wake(); }); document.fonts?.ready.then(() => { fontGen++; wake(); });
  new MutationObserver(() => { for (const k in S) { S[k].next = 0; S[k].col = ""; } wake(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-motion", "style"] });
  window.ScreenFX = { attach, state, show, kick, io, wake, count: (seat) => setOf(seat).length, name: (seat, i) => (setOf(seat)[i] || setOf(seat)[0]).name };
})();

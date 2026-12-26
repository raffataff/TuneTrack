// Needs You alerts: when something new lands in the inbox, a sound plays, and when the window is not in front a
// Windows notification says what it is (the app window is Edge/Chrome, so the Web Notification is a real toast).
// Four variants, each a sound made here with WebAudio (no files) and a way of reaching you when you are away.
// Picked on the Alerts tab of Studio setup; kept in the library's ui prefs like the appearance.
"use strict";
window.TTAlerts = (() => {
  const VARIANTS = [
    { k: "bell", name: "Desk bell", what: "A clear two-note bell. A Windows notification when you're away.", away: "toast" },
    { k: "talkback", name: "Talkback", what: "Two soft intercom blips. Notification, and the taskbar title flashes until you look.", away: "toast+title" },
    { k: "cue", name: "Tape cue", what: "A warm rising marimba line. The notification stays on screen until you deal with it.", away: "sticky" },
    { k: "redlight", name: "Red light", what: "A console double beep that repeats every minute while you're away and it waits.", away: "repeat" },
  ];
  const defaults = { variant: "bell", volume: 60, away: true };
  let P = { ...defaults }, ctx = null, seen = null, flash = null, again = null, live = [];
  const baseTitle = document.title;

  const norm = (v) => ({ variant: [...VARIANTS.map((x) => x.k), "off"].includes(v?.variant) ? v.variant : defaults.variant,
    volume: Number.isFinite(v?.volume) ? Math.max(0, Math.min(100, v.volume)) : defaults.volume, away: v?.away !== false });
  const save = () => {
    try { localStorage.setItem("tt.alerts", JSON.stringify(P)); } catch { /* private mode */ }
    api("ui_prefs", { set: { studio_alerts: P } }, null).catch(() => {});
  };
  try { P = norm(JSON.parse(localStorage.getItem("tt.alerts") || "null")); } catch { /* defaults */ }
  api("ui_prefs", {}, null).then((p) => { if (p?.studio_alerts) P = norm(p.studio_alerts); }).catch(() => {});

  // ------------------------------------------------------------ the sounds
  const audio = () => {
    ctx = ctx || new AudioContext();
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    return ctx;
  };
  // browsers start audio only after a click: wake the context on the first one so a later alert can sound
  addEventListener("pointerdown", () => { try { audio(); } catch { /* no audio */ } }, { once: true, capture: true });

  // one voice: oscillators at freq*ratio with their own gains, through an envelope
  function tone(c, out, t, freq, { type = "sine", partials = [[1, 1]], attack = 0.004, decay = 0.6, gain = 0.3, glide = 0 }) {
    const env = c.createGain();
    env.gain.setValueAtTime(0, t);
    env.gain.linearRampToValueAtTime(gain, t + attack);
    env.gain.exponentialRampToValueAtTime(0.0001, t + attack + decay);
    env.connect(out);
    for (const [ratio, g] of partials) {
      const o = c.createOscillator(), og = c.createGain();
      o.type = type; o.frequency.setValueAtTime(freq * ratio, t);
      if (glide) o.frequency.exponentialRampToValueAtTime(freq * ratio * glide, t + attack + decay);
      og.gain.value = g; o.connect(og).connect(env);
      o.start(t); o.stop(t + attack + decay + 0.05);
    }
  }
  const SOUNDS = {
    // B5 then E6, struck-bell partials with a long ring
    bell: (c, o, t) => {
      const bell = { partials: [[1, 1], [2.76, 0.32], [5.4, 0.12], [8.93, 0.05]], decay: 1.6, gain: 0.32 };
      tone(c, o, t, 987.77, bell); tone(c, o, t + 0.17, 1318.5, { ...bell, decay: 2.0 });
    },
    // two short rounded blips, the second higher, a little pitch drop on each like a talkback key
    talkback: (c, o, t) => {
      const blip = { type: "triangle", attack: 0.008, decay: 0.12, gain: 0.34, glide: 0.94 };
      tone(c, o, t, 880, blip); tone(c, o, t + 0.13, 1174.7, blip);
    },
    // D5 F#5 A5 D6: wooden bar partials (1, 4, 10), quick decay
    cue: (c, o, t) => {
      const bar = { partials: [[1, 1], [3.99, 0.18], [10.1, 0.04]], attack: 0.003, decay: 0.55, gain: 0.34 };
      [587.33, 739.99, 880, 1174.7].forEach((f, i) => tone(c, o, t + i * 0.09, f, { ...bar, decay: i === 3 ? 0.9 : 0.45 }));
    },
    // square double beep at 1 kHz, filtered so it is firm but not harsh
    redlight: (c, o, t) => {
      const lp = c.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 3200; lp.connect(o);
      const beep = { type: "square", attack: 0.004, decay: 0.11, gain: 0.16 };
      [0, 0.16, 0.5, 0.66].forEach((d) => tone(c, lp, t + d, 1046.5, beep));
    },
  };
  function play(k = P.variant, volume = P.volume) {
    if (!SOUNDS[k] || volume <= 0) return;
    try {
      const c = audio(), out = c.createGain();
      out.gain.value = (volume / 100) ** 2; out.connect(c.destination);
      SOUNDS[k](c, out, c.currentTime + 0.03);
    } catch { /* no audio device */ }
  }

  // ------------------------------------------------------------ away: notification, title, repeat
  const away = () => document.hidden || !document.hasFocus();
  const what = (a) => a.title || a.question || a.text || "Something is waiting on you";
  async function permit() {
    if (!("Notification" in window)) return "unsupported";
    if (Notification.permission === "default") { try { await Notification.requestPermission(); } catch { /* ignored */ } }
    return Notification.permission;
  }
  function notify(list, v) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const a = list[list.length - 1], more = list.length > 1 ? ` (+${list.length - 1} more)` : "";
    const who = a.from && a.from !== "you" ? `${String(a.from).replace(/^./, (x) => x.toUpperCase())}: ` : "";
    try {
      const n = new Notification(`TuneTrack · Needs you${more}`, {
        body: who + what(a), icon: "/web/icon.svg", tag: "tt-needs", renotify: true,
        requireInteraction: v.away === "sticky", silent: true,  // our own sound plays instead of the Windows one
      });
      n.onclick = () => { window.focus(); n.close(); if (window.TTNeeds) TTNeeds.open(a.id); };
      live.push(n);
    } catch { /* blocked */ }
  }
  function titleFlash(count) {
    clearInterval(flash); let on = false;
    flash = setInterval(() => { on = !on; document.title = on ? `● NEEDS YOU (${count})` : baseTitle; }, 1000);
  }
  function back() {  // you are looking again: stop everything that was trying to reach you
    clearInterval(flash); flash = null; clearInterval(again); again = null; document.title = baseTitle;
    live.forEach((n) => { try { n.close(); } catch { /* gone */ } }); live = [];
  }
  addEventListener("focus", back);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && document.hasFocus()) back(); });

  function fire(list, count) {
    const v = VARIANTS.find((x) => x.k === P.variant);
    if (!v) return;
    play(v.k);
    if (!P.away || !away()) return;
    notify(list, v);
    if (v.away === "toast+title" || v.away === "repeat") titleFlash(count);
    if (v.away === "repeat") {
      clearInterval(again);
      again = setInterval(() => { if (!away() || !(ST.board?.needs_you || []).length) back(); else play(v.k); }, 60000);
    }
  }

  // called with every board refresh; the first board only sets what has been seen, so opening the app is quiet
  function check(board) {
    if (!board) return;
    const items = board.needs_you || [], ids = new Set(items.map((a) => a.id));
    if (seen === null) { seen = ids; return; }
    const fresh = items.filter((a) => !seen.has(a.id)).sort((x, y) => x.created - y.created);
    seen = ids;
    if (!items.length) back();
    if (fresh.length) fire(fresh, items.length);
  }
  const reset = () => { seen = null; };  // a different project opened: its inbox is not news

  // a test from setup: plays now, and if asked, notifies as though away after a few seconds so you can switch
  function test(k, awayToo) {
    play(k);
    if (!awayToo) return;
    permit().then((perm) => {
      if (perm !== "granted") { toast(perm === "unsupported" ? "This browser can't show notifications." : "Notifications are blocked for TuneTrack. Allow them from the lock icon or the app's site settings."); return; }
      toast("Switch to another window: a test alert comes in 4 seconds.", true);
      const prev = P.variant;
      setTimeout(() => { P.variant = k; const sav = P.away; P.away = true;
        if (away()) fire([{ id: "", from: "producer", title: "Test alert: this is what Needs You looks like" }], 1);
        else { play(k); toast("The window was still in front, so only the sound played.", true); }
        P.variant = prev; P.away = sav; }, 4000);
    });
  }
  const set = (v) => { P = norm({ ...P, ...v }); save(); if (P.away && P.variant !== "off") permit(); };

  return { VARIANTS, check, reset, play, test, permit, set, get: () => ({ ...P }), defaults };
})();

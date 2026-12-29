// TuneTrack desk (arrangement, piano roll, mixer) and the shared header. Every edit goes through /api/call (the
// same API the agents use); the project file is the source of truth. studio.js draws the crew rack and follows
// /api/events, so agent edits show up live; the 1 s poll below is only the fallback when that stream is down.
"use strict";

const $ = (s) => document.querySelector(s);
const PALETTE = ["#5e9cec", "#ec785e", "#78c878", "#d296e6", "#f0c850", "#5ac8c8", "#e66ea0", "#aaaa5a", "#8c8cf0", "#f09650"];
const NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const S = {
  doc: null, version: 0, path: null, lastRender: null, library: null, catalog: null, sfz: null,
  take: null, takeMeta: null, sessionVersion: 0,  // the take the desk has open (null: the session itself)
  // track: the track in front (the panel's, the anchor of a Shift run); tracks: every picked track. Setting track
  // picks that one alone; pickTrack() adds and takes away (Ctrl, Shift).
  // clip: the clip in front (the piano roll's); clips: every picked clip. Setting clip picks that one alone.
  sel: { notes: new Set(), tracks: new Set(), _t: null, _c: null, clips: new Set(),
    get track() { return this._t; }, set track(id) { this._t = id || null; this.tracks = new Set(id ? [id] : []); },
    get clip() { return this._c; }, set clip(id) { this._c = id || null; this.clips = new Set(id ? [id] : []); if (id) S.view = id; } },
  // view: the clip the editor under the tracks shows while none is picked (picking a track brings up its clip). It is
  // only looked at: Delete, M, Q and the rest act on picked clips.
  view: null,
  zoom: 22, rollZoom: 64, rowH: 12, snap: 1, playhead: 0, loopOn: false, lastLen: 1,
  // edit tools (tools.js): tool on the arrangement, rollTool in the piano roll; area: where the pointer last worked
  tool: "object", rollTool: "select", area: "arr", hover: null,
  pendingSave: null, busy: false, tab: "roll",
  audio: { ctx: null, buf: null, src: null, start: 0, offset: 0, playing: false, version: -1 },
  // LIVE transport (S.live is taken: studio.js's event-stream flag). on: the user's choice; st: last engine state
  eng: { on: false, st: null, at: 0, busy: false, stopAfter: false, hold: false, raf: 0 },
};
try { S.eng.on = localStorage.getItem("tt.live") === "1"; } catch { /* no storage */ }

// ---------------------------------------------------------------- api
const TOKEN = document.querySelector('meta[name="tt-token"]')?.content || "";
// With a take open on the desk, the server points the desk's own calls (edits, undo, playback, export) at that
// take. Board calls ignore it. A seat's bench edits what it shows, which need not be what the desk has open: it
// passes its own take (null: the session), and rev where an edit only makes sense against the revision it read.
async function api(fn, args = {}, take = S.take, rev = null) {
  const body = take ? { fn, args, take, session: S.path } : { fn, args };
  if (rev != null) body.rev = rev;
  const r = await fetch("/api/call", { method: "POST", headers: { "Content-Type": "application/json", "X-TuneTrack-Token": TOKEN }, body: JSON.stringify(body) });
  const j = await r.json();
  if (j.error) { const e = new Error(j.error); e.conflict = !!j.conflict; throw e; }
  return j.result;
}
// An edit that names a thing by its place in a list (the second effect, the third track) only means what the page
// showed: it carries the revision the page read, and is refused and reloaded if the project has moved on.
// automation sends a whole lane (clear + points), so it too must not overwrite a lane the page has not seen.
const BY_PLACE = new Set(["fx_update", "fx_move", "fx_remove", "track_move", "automation"]);
async function act(fn, args, msg) {
  const rev = BY_PLACE.has(fn) && S.doc ? S.doc.rev ?? null : null;
  try { status(msg || "", "busy"); const r = await api(fn, args, S.take, rev); status(""); await loadState(); return r; }
  catch (e) {
    const moved = e.conflict && rev != null && /changed since you loaded/.test(e.message);
    toast(moved ? "Someone else changed this while you were looking at it, so that edit was not made. The desk now shows it as it is: try again." : e.message);
    status(moved ? "" : "error", moved ? "" : "err"); if (e.conflict) loadState().catch(() => {}); throw e;
  }
}
function status(text, cls = "") { const el = $("#status"); el.textContent = text; el.className = "status " + cls; }
let toastTimer;
function toast(text, info = false) {
  const el = $("#toast"); el.textContent = text; el.className = info ? "info" : "";
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.className = "hidden", info ? 3000 : 7000);
}
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------------------------------------------------------------- time
const bpb = () => S.doc ? S.doc.time_sig[0] * 4 / S.doc.time_sig[1] : 4;
function tempoPts() {
  const pts = [[0, S.doc.tempo], ...(S.doc.tempo_changes || [])].sort((a, b) => a[0] - b[0]);
  const out = []; let sec = 0;
  pts.forEach((p, i) => { if (i) sec += (p[0] - pts[i - 1][0]) * 60 / pts[i - 1][1]; out.push({ b: p[0], bpm: p[1], s: sec }); });
  return out;
}
function beatToSec(b) { const pts = tempoPts(); let p = pts[0]; for (const q of pts) if (q.b <= b) p = q; return p.s + (b - p.b) * 60 / p.bpm; }
function secToBeat(s) { const pts = tempoPts(); let p = pts[0]; for (const q of pts) if (q.s <= s) p = q; return p.b + (s - p.s) * p.bpm / 60; }
function tempoAt(b) { const pts = tempoPts(); let p = pts[0]; for (const q of pts) if (q.b <= b) p = q; return p.bpm; }
function fmtPos(b) { const bar = Math.floor(b / bpb()) + 1; return `${bar}:${(b - (bar - 1) * bpb() + 1).toFixed(2)}`; }
const snapB = (b, snap = S.snap) => snap > 0 ? Math.round(b / snap) * snap : b;
const floorB = (b, snap = S.snap) => snap > 0 ? Math.floor(b / snap + 1e-9) * snap : b;
const noteName = (p) => NOTE_NAMES[p % 12] + (Math.floor(p / 12) - 1);
const trackColor = (t, i) => /^(#[\da-f]{3,8}|[a-z]+|[a-z]+\([\d\s.,%/a-z]+\))$/i.test(t.color || "") ? t.color : PALETTE[i % PALETTE.length];  // it goes into style attributes as it is
// The canvases' palette, matching style.css's tokens. UI_FONT/MONO are what the canvases write labels in.
const CV = {
  bg: "#0d1217", band: "rgba(173,199,220,.021)", beat: "#171f27", bar: "#232d36", phrase: "#313d46",
  lane: "#090d11", laneHi: "rgba(173,199,220,.065)", loop: "rgba(79,220,132,.045)",
  ruler: "#141c24", rulerTxt: "#c1c8d0", tick: "#3d4b57", tickMinor: "#2c3741", marker: "#ffb224", play: "#ff5545",
  vfd: "#7cf0d6", vfdBg: "#0a1716",
};
// the canvases' fonts follow Setup's (the CSS variables on <html>); shell.js fires "tt-fonts" when they change
let UI_FONT = "'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif", MONO = "'Cascadia Mono', Consolas, ui-monospace, monospace", LEGEND = "Bahnschrift, 'Segoe UI', sans-serif";
const syncFonts = () => {
  const cs = getComputedStyle(document.documentElement), v = (n, d) => cs.getPropertyValue(n).trim() || d;
  UI_FONT = v("--ui", UI_FONT); MONO = v("--mono", MONO); LEGEND = v("--legend", LEGEND);
};
syncFonts(); addEventListener("tt-fonts", syncFonts);
// a rounded rectangle path (r per corner: [tl, tr, br, bl] or one number)
function rrect(g, x, y, w, h, r) { g.beginPath(); g.roundRect(x, y, Math.max(0, w), Math.max(0, h), r); }
const songEnd = () => {
  let e = 0; for (const t of S.doc.tracks) for (const c of t.clips) e = Math.max(e, c.start + c.length);
  if (S.doc.loop) e = Math.max(e, S.doc.loop.end); if (S.doc.length) e = Math.max(e, S.doc.length); return e;
};
const findClip = (id) => { for (const t of S.doc.tracks) for (const c of t.clips) if (c.id === id) return [t, c]; return [null, null]; };

// ---------------------------------------------------------------- load / poll
const TAKE_LIVE = ["open", "submitted"];
async function loadState() {
  const asked = S.take;
  const st = await (await fetch("/api/state" + (asked ? "?take=" + encodeURIComponent(asked) : ""))).json();
  if (asked !== S.take) return;  // the desk moved to another take while this was in flight; that load wins
  if (!st.project) { S.doc = null; S.path = null; leaveTake(); renderAll(); window.Studio?.set(null, null); openProjectModal(st.recent || []); return; }
  if (asked) {
    // A take id only means something inside its own session, and only while the take is still in play.
    const moved = S.path && st.project !== S.path, gone = !st.take || !TAKE_LIVE.includes(st.take.state);
    if (moved || gone) {
      if (!moved) toast(st.take ? `${asked} was ${st.take.state === "accepted" ? "accepted into the session" : "closed"}. The desk is back on the session.` : `${asked} is not a take of this session. The desk is back on the session.`, true);
      leaveTake(); return loadState();
    }
  }
  S.doc = st.doc; S.pic = st.picture || null; S.version = st.version; S.sessionVersion = st.session_version; S.path = st.project; S.takeMeta = st.take;
  window.Studio?.set(st.board, st.crew);
  // notes as last loaded, per clip: whole-list saves send these so the server can refuse a stale overwrite
  S.base = {}; S.baseLen = {};
  for (const t of S.doc.tracks) for (const c of t.clips) { S.baseLen[c.id] = c.length; if (c.notes) S.base[c.id] = c.notes.map((n) => [...n]); }
  if (st.last_render && !S.lastRender) S.lastRender = st.last_render;
  S.lastStale = !!st.last_render_stale;  // the song has changed since the render on disk
  for (const id of [...S.sel.clips]) if (!findClip(id)[1]) S.sel.clips.delete(id);
  if (S.view && !findClip(S.view)[1]) { S.view = null; S.sel.notes.clear(); }
  if (S.sel.clip && !findClip(S.sel.clip)[1]) { const keep = S.sel.clips; S.sel.clip = [...keep].pop() || null; if (S.sel.clip) S.sel.clips = keep; S.sel.notes.clear(); }
  const ids = new Set(S.doc.tracks.map((t) => t.id));
  for (const id of [...S.sel.tracks]) if (!ids.has(id)) S.sel.tracks.delete(id);
  if (S.sel.track && !ids.has(S.sel.track)) S.sel._t = [...S.sel.tracks].pop() || null;
  renderAll(); loadDrumNames(); window.DrumKit?.sync();
}
setInterval(async () => {
  if (S.pendingSave || S.drag || S.live) return;
  try {
    const v = await (await fetch("/api/version" + (S.take ? "?take=" + encodeURIComponent(S.take) : ""))).json();
    if (v.version !== S.version || v.project !== S.path || v.session_version !== S.sessionVersion) await loadState();
  } catch { /* server restarting */ }
}, 1000);

// ---------------------------------------------------------------- takes on the desk
// The desk shows the session, or one take of it. In a take, every edit, undo, playback and export is the take's;
// the session does not change until the take is accepted.
function leaveTake() {
  if (!S.take && !S.takeMeta) return;
  S.take = null; S.takeMeta = null; switchedView();
}
function switchedView() {
  if (liveMode() && isPlaying()) livePlay(); else stop(false);  // a live engine re-points at what the desk now shows
  S.audio.buf = null; S.audio.version = -1; S.lastRender = null;
  S.sel.notes.clear(); clearTimeout(S.pendingSave); S.pendingSave = null; SAVES.clear();
  window.Studio?.listen();  // the event stream follows the take the desk has open
}
async function openTake(id, room = true) {
  if (S.pendingSave) { toast("Still saving your last edit: try again in a moment."); return; }
  S.take = id || null; S.takeMeta = null; switchedView();
  if (room) window.Studio?.room("desk");
  await loadState();
}
async function cutTake(args) {
  try {
    status("cutting a take…", "busy");
    const r = await api("take_cut", args); status("");
    await openTake(r.take);
    toast(r.continued ? `Picked up ${r.take} where it was left.` : `${r.take} cut. The desk now edits the take; the session stays as it is until the take is accepted.`, true);
  } catch (e) { status(""); toast(e.message); }
}
function renderTakeBar() {
  const bar = $("#takeBar"), board = window.Studio?.board(), m = S.takeMeta;
  document.body.classList.toggle("intake", !!m);
  bar.classList.toggle("hidden", !S.doc);
  if (!S.doc) return;
  const takes = (board && board.takes) || [], seatName = (id) => (board && (board.seats.find((s) => s.seat === id) || {}).title) || (id === "you" ? "You" : id || "");
  const sel = $("#takeSel"), opts = [["", "SESSION"], ...takes.map((t) => [t.id, `${t.id.toUpperCase()} · ${seatName(t.seat)} · ${t.state === "submitted" ? "handed in" : "in progress"}${t.name && t.name !== t.id ? " · " + t.name : ""}`])];
  if (m && !takes.some((t) => t.id === m.id)) opts.push([m.id, m.id.toUpperCase()]);
  const sig = JSON.stringify(opts);
  if (sel.dataset.sig !== sig) { sel.dataset.sig = sig; sel.innerHTML = opts.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join(""); }
  if (document.activeElement !== sel) sel.value = S.take || "";
  $("#takeLamp").className = "lamp " + (m ? "cyan" : "green");
  $("#takeRead").innerHTML = m
    ? `${esc(seatName(m.seat).toUpperCase())}${m.task ? ` · <span class="amb">${esc(m.task)}</span>` : ""} · ${m.changes} CHANGE${m.changes === 1 ? "" : "S"}`
    : `THE SONG · REV ${S.doc.rev ?? "?"}`;
  $("#takeRead").title = m ? "Whose take this is, the task it is for, and how many things it changes" : "You are editing the session itself: every change is the music everyone hears";
  $("#takeTags").innerHTML = m ? `${m.state === "submitted" ? `<span class="tag cy" title="${esc(m.summary || "")}">HANDED IN</span>` : ""}${m.returns ? `<span class="tag stale ${m.reason ? "why" : ""}" id="takeWhy" title="${esc(m.reason || "")}">RETURNED ${m.returns}×${m.reason ? " · WHY" : ""}</span>` : ""}${m.session_moved ? `<span class="tag stale" title="The session has changed since this take was cut. SYNC brings those changes into the take.">SESSION MOVED ON</span>` : ""}` : "";
  if (m && m.reason && $("#takeWhy")) $("#takeWhy").onclick = () => { modal(`<h2>${esc(m.id)} was sent back</h2><div class="reader">${esc(m.reason)}</div><div class="row"><button class="ghost" id="twClose">Close</button></div>`); $("#twClose").onclick = closeModal; };
  for (const id of ["takeChanges", "takeSync", "takeSubmit", "takeLeave"]) $("#" + id).classList.toggle("hidden", !m);
  $("#takeNew").classList.toggle("hidden", !!m);
  // what the go key does: a take waiting on your sign-off goes back to Needs You with your edits in it; any other
  // take of yours is handed over (to the Producer or straight into the song)
  const stop = m && board && board.needs_you.find((a) => a.take === m.id && a.stage), info = m && takes.find((t) => t.id === m.id);
  if (m && (stop || (info && info.replaces))) $("#takeTags").insertAdjacentHTML("afterbegin", stop
    ? `<span class="tag bad" title="This take waits on you at ${esc(stop.id)}. Your edits go into it; SIGN OFF takes you back to pass it on, accept it or send it back.">WAITING ON YOUR SIGN-OFF</span>`
    : `<span class="tag cy" title="Your own version of this task. When you hand it over, ${esc(info.replaces)} is put away.">YOUR VERSION · INSTEAD OF ${esc(info.replaces.toUpperCase())}</span>`);
  if (m) {
    const k = $("#takeSubmit");
    $("#takeSync").disabled = !m.session_moved;
    k.textContent = stop ? "SIGN OFF…" : m.state === "submitted" ? "HAND OVER AGAIN…" : "HAND OVER…";
    k.title = stop ? "Back to Needs You with your changes: pass it to the Producer, accept it, or send it back" : "Send this take to the Producer, or merge it into the song";
    k.disabled = !stop && !m.changes;
    k.dataset.stop = stop ? stop.id : "";
  }
}
$("#takeSel").onchange = (e) => openTake(e.target.value, false);
$("#takeLeave").onclick = () => openTake(null, false);
$("#takeNew").onclick = () => {
  const board = window.Studio?.board(); if (!board) return;
  const mine = board.seats.filter((s) => s.occupant && s.occupant.kind === "human");
  const tasksOf = (seat) => board.tasks.filter((t) => t.seat === seat && ["queued", "working", "needs_you"].includes(t.state));
  // A sheet: the seat it is for (tiles), that seat's open tasks (rows), a name.
  const P = { seat: mine[0] ? mine[0].seat : "", task: "" };
  const who = (s) => s.occupant ? (s.occupant.kind === "human" ? "You sit here" : s.label || s.occupant.kind) : "Empty";
  const el = Sheet.open({ title: "Cut a take", size: "seat", body: `<form class="sform" autocomplete="off">
      <p class="spWhy">A take is a private copy of the song. The Desk edits the copy: notes, instruments, the mix. Nobody hears it until you press HAND OVER, which sends it to the Producer (who can have other seats check it) or merges it straight into the song. Only what you changed is merged.</p>
      <div class="phH sub">For seat</div>
      <div class="tiles ctSeats"><button type="button" data-seat=""><b>NO SEAT</b><span>Your own take</span></button>
        ${board.seats.map((s) => `<button type="button" data-seat="${esc(s.seat)}"><b>${esc(s.title)}</b><span>${esc(who(s))}</span></button>`).join("")}</div>
      <div class="phH sub">For task</div>
      <div class="spRows ctTasks" role="radiogroup"></div>
      <label class="fld"><span>Name</span><input id="ctName" placeholder="What this take tries, e.g. busier bass in the B section (optional)"></label>
    </form>`, foot: `<span class="spacer"></span><button class="key" id="ctCancel">CANCEL</button><button class="key go" id="ctOk">CUT THE TAKE</button>` });
  const draw = () => {
    el.querySelectorAll("[data-seat]").forEach((b) => b.classList.toggle("on", b.dataset.seat === P.seat));
    const ts = P.seat ? tasksOf(P.seat) : [];
    if (!ts.some((t) => t.id === P.task)) P.task = "";
    el.querySelector(".ctTasks").innerHTML = [{ id: "", title: P.seat ? "No task: try something of your own" : "No task" }, ...ts].map((t) => `<button type="button" role="radio" data-task="${esc(t.id)}" class="${P.task === t.id ? "on" : ""}" aria-checked="${P.task === t.id}">
      <span class="spM"><i class="dot"></i>${t.id ? `<b>${esc(t.id)}</b>&nbsp;` : ""}${esc(t.title)}</span><span>${t.take ? `<em class="tag cy">CONTINUES ${esc(t.take)}</em>` : ""}</span></button>`).join("");
    el.querySelectorAll("[data-task]").forEach((b) => b.onclick = () => { P.task = b.dataset.task; draw(); });
  };
  el.querySelectorAll("[data-seat]").forEach((b) => b.onclick = () => { P.seat = b.dataset.seat; draw(); });
  draw();
  const go = () => { const args = { seat: P.seat || null, task: P.task || null, name: $("#ctName").value.trim() || null }; Sheet.close(true); cutTake(args); };
  el.querySelector("#ctCancel").onclick = () => Sheet.close();
  el.querySelector("#ctOk").onclick = go;
  el.querySelector(".sform").onsubmit = (e) => { e.preventDefault(); go(); };
};
function changeList(d) {
  const board = window.Studio?.board(), seat = board && board.seats.find((s) => s.seat === d.seat);
  const conf = (d.session_moved && d.session_moved.conflicts) || [];
  return `<ul class="changes">${d.changes.map((c) => `<li class="${seat && !seat.owns.includes(c.kind) ? "out" : ""}"><b>${esc(c.where)}</b> ${esc(c.what)}</li>`).join("") || `<li>No changes yet.</li>`}
    ${conf.map((c) => `<li class="conf">conflict · ${esc(c.where)}: ${esc(c.why || "")}</li>`).join("")}</ul>
    ${d.session_moved ? `<p class="hint" style="margin-top:10px">The session has moved on since this take was cut (${d.session_moved.changes} change${d.session_moved.changes === 1 ? "" : "s"}); ${conf.length ? `${conf.length} of them collide with this take.` : "they merge cleanly."}</p>` : ""}`;
}
$("#takeChanges").onclick = async () => {
  const id = S.take; if (!id) return;
  try {
    const d = await api("take_diff", { take: id });
    modal(`<h2>${esc(id)} · what it changes</h2>${changeList(d)}<div class="row"><button class="ghost" id="tcClose">Close</button></div>`);
    $("#tcClose").onclick = closeModal;
  } catch (e) { toast(e.message); }
};
$("#takeSync").onclick = () => syncTake("fail");
async function syncTake(on_conflict) {
  const id = S.take; if (!id) return;
  try {
    status("bringing in the session's changes…", "busy");
    const r = await api("take_sync", { take: id, on_conflict }); status("");
    if (!r.synced) {
      const box = modal(`<h2>${esc(id)} · the session changed the same things</h2>
        <p class="hint">Nothing was changed. Choose which version the take keeps where they collide; everything else comes in either way.</p>
        <ul class="changes">${r.conflicts.map((c) => `<li class="conf">${esc(c.where)}: ${esc(c.why || "")}</li>`).join("")}</ul>
        <div class="row"><button class="ghost" id="syCancel">Cancel</button><button class="key" data-w="session">TAKE THE SESSION'S</button><button class="key go" data-w="mine">KEEP MINE</button></div>`);
      $("#syCancel").onclick = closeModal;
      box.querySelectorAll("[data-w]").forEach((b) => b.onclick = () => { closeModal(); syncTake(b.dataset.w); });
      return;
    }
    await loadState();
    toast(r.brought_in && r.brought_in.length ? `${id} now has the session's ${r.brought_in.length} change${r.brought_in.length === 1 ? "" : "s"}.` : `${id} is up to date.`, true);
  } catch (e) { status(""); toast(e.message); }
}
$("#takeSubmit").onclick = async () => {
  const id = S.take, m = S.takeMeta; if (!id || !m) return;
  if (S.pendingSave) { toast("Still saving your last edit: try again in a moment."); return; }
  const stopId = $("#takeSubmit").dataset.stop;
  if (stopId) { if (window.TTNeeds) TTNeeds.open(stopId); return; }  // a sign-off: answered on Needs You, with your edits in it
  handOver(id, m);
};
// Hand over a take of yours: to the Producer's agent (who may have other seats check it), or straight into the song.
async function handOver(id, m) {
  let d; try { d = await api("take_diff", { take: id }); } catch (e) { toast(e.message); return; }
  const board = window.Studio?.board(), crew = (window.TTStudio && window.TTStudio.ST.crew) || {};
  const info = board && board.takes.find((t) => t.id === id), replaces = info && info.replaces;
  const agent = (s) => s.occupant && s.occupant.kind === "agent";
  const prod = board && board.seats.some((s) => s.seat === "producer" && agent(s));
  const checkers = board ? board.seats.filter((s) => agent(s) && s.seat !== "producer") : [];
  const P = { to: prod ? "producer" : "song", check: new Set() };
  const el = Sheet.open({ title: `Hand over ${id}`, sub: `${m.changes} CHANGE${m.changes === 1 ? "" : "S"}`, size: "seat", body: `<form class="sform" autocomplete="off">
      <p class="spWhy">What happens to your work now.${replaces ? ` ${esc(replaces.toUpperCase())}, the seat's take you are replacing, is put away when you hand this over.` : ""}</p>
      <div class="phH sub">Where it goes</div>
      <div class="tiles hoTo">
        <button type="button" data-to="producer" ${prod ? "" : "disabled"}><b>TO THE PRODUCER</b><span>${prod
          ? `Its agent hears it against the brief, then accepts it, sends it back to you, or has other seats check it.${crew.running ? "" : " The crew is stopped now: it hears it when you start the crew."}`
          : "No agent sits in the Producer seat. Seat one to have your work reviewed."}</span></button>
        <button type="button" data-to="song"><b>INTO THE SONG NOW</b><span>Merge your changes straight away (one undo step). Nobody reviews it first.</span></button>
      </div>
      <div class="hoCheck ${checkers.length ? "" : "hidden"}"><div class="phH sub">Ask the Producer to have these seats check it <i>optional</i></div>
        <div class="seg hoSeats">${checkers.map((s) => `<button type="button" class="key toggle" data-seat="${esc(s.seat)}">${esc(s.title.toUpperCase())}</button>`).join("")}</div></div>
      <label class="fld"><span>Note</span><textarea id="hiText" rows="3" placeholder="What you changed and what to listen for (optional)">${esc(m.summary || "")}</textarea></label>
      <div class="phH sub">What it changes</div>${changeList(d)}
    </form>`, foot: `<span class="spacer"></span><button class="key" id="hiCancel">CANCEL</button><button class="key go" id="hiOk"></button>` });
  const draw = () => {
    el.querySelectorAll("[data-to]").forEach((b) => b.classList.toggle("on", b.dataset.to === P.to));
    el.querySelector(".hoCheck").classList.toggle("hidden", P.to !== "producer" || !checkers.length);
    el.querySelectorAll("[data-seat]").forEach((b) => b.classList.toggle("on", P.check.has(b.dataset.seat)));
    el.querySelector("#hiOk").textContent = P.to === "producer" ? "SEND TO THE PRODUCER" : "MERGE INTO THE SONG";
  };
  el.querySelectorAll("[data-to]").forEach((b) => b.onclick = () => { P.to = b.dataset.to; draw(); });
  el.querySelectorAll("[data-seat]").forEach((b) => b.onclick = () => { P.check.has(b.dataset.seat) ? P.check.delete(b.dataset.seat) : P.check.add(b.dataset.seat); draw(); });
  draw();
  el.querySelector("#hiCancel").onclick = () => Sheet.close();
  const go = async () => {
    const ok = el.querySelector("#hiOk"); ok.disabled = true;
    try {
      status(P.to === "song" ? "merging…" : "handing over…", "busy");
      await api("hand_over", { take: id, summary: el.querySelector("#hiText").value.trim(), to: P.to, check: [...P.check] }, null);
      status(""); Sheet.close(true);
      await openTake(null, false);
      toast(P.to === "song" ? `${id} is in the song. The desk is back on the session.`
        : `${id} went to the Producer${crew.running ? "" : " (it hears it when you start the crew)"}. The desk is back on the session.`, true);
      window.TTStudio?.refresh(true);
    } catch (e) { status(""); toast(e.message); ok.disabled = false; }
  };
  el.querySelector("#hiOk").onclick = go;
  el.querySelector(".sform").onsubmit = (e) => { e.preventDefault(); go(); };
}

// Show the desk on one of its panels with a track in front (a seat's bench sends you here).
function deskShow(tab, trackId) {
  const t = trackId && S.doc && S.doc.tracks.find((x) => x.id === trackId);
  if (t) { S.sel.track = t.id; followTrack(); }
  const b = document.querySelector(`#tabs button[data-tab="${tab}"]`); if (b) b.click();
  window.Desk?.open();
  renderAll(); if (t) revealLane(t.id); if (tab === "roll") focusRoll();
}
function renderAll() {
  const d = S.doc;
  $("#projName").textContent = d ? d.name + (S.takeMeta ? " › " + S.takeMeta.id : "") : "No project";
  renderTakeBar();
  if (d) {
    if (document.activeElement !== $("#tempo")) $("#tempo").value = d.tempo;
    if (document.activeElement !== $("#key")) $("#key").value = d.key;
    if (document.activeElement !== $("#sig")) $("#sig").value = d.time_sig.join("/");
  }
  $("#loopBtn").classList.toggle("on", S.loopOn);
  audioTag();
  window.TTMix?.refresh();  // the MIX room or the Desk's Mixer tab, when one shows
  if (document.body.dataset.room !== "desk") return;  // canvases have no size while the desk is hidden
  drawHeaders(); drawArrangement(); drawRoll(); renderPanel();
}
// Preview playback is a render of the project: say whether what you hear is the current revision. LIVE says what
// the real-time engine is doing instead.
const TAG_TITLE = $("#audioState").title;
function audioTag() {
  const el = $("#audioState"), a = S.audio;
  const what = S.take ? S.take.toUpperCase() + " · " : "";  // playback is of what the desk shows
  if (liveMode()) return liveTag(el, what);
  el.title = TAG_TITLE;
  if (S.doc && !a.buf && S.lastRender) {  // on disk, but this window has not loaded it
    el.textContent = `${what}RENDERED EARLIER${S.lastStale ? " · CHANGED SINCE" : ""}`; el.className = "tag" + (S.lastStale ? " stale" : "");
    el.title = `There is a render of this ${S.take ? "take" : "song"}${S.lastStale ? ", but it has changed since" : ""}. This window has not loaded it yet: Play renders whatever changed and plays it.`;
  } else if (!S.doc || !a.buf) { el.textContent = what + "NO RENDER"; el.className = "tag"; }
  else if (a.version === S.version) { el.textContent = `${what}RENDER = REV ${S.doc.rev ?? "?"}`; el.className = "tag ok"; }
  else { el.textContent = `${what}RENDER REV ${a.rev ?? "?"} · NOW ${S.doc.rev ?? "?"}`; el.className = "tag stale"; }
}

// ---------------------------------------------------------------- top bar
$("#tempo").addEventListener("change", (e) => act("project_set", { tempo: +e.target.value }));
$("#key").addEventListener("change", (e) => act("project_set", { key: e.target.value }));
$("#sig").addEventListener("change", (e) => act("project_set", { time_sig: e.target.value }));
$("#snap").addEventListener("change", (e) => { S.snap = +e.target.value; });
$("#undoBtn").onclick = () => act("undo");
$("#redoBtn").onclick = () => act("redo");
$("#loopBtn").onclick = () => {
  S.loopOn = !S.loopOn;
  if (liveMode() && S.eng.st.on) api("live_loop", { on: S.loopOn && !!(S.doc && S.doc.loop) }).then(liveState, (e) => toast(e.message));
  renderAll();
};
$("#liveBtn").onclick = () => {
  const L = S.eng, on = !L.on;
  if (on) {
    stop(false);  // still preview mode here: stops a playing preview
    if (S.doc) api("live_warm", { take: S.take || null }).then(liveState, () => {});  // load now, not on the first play
  } else if (L.st && L.st.on) { L.st.playing = false; api("live_off").then(liveState, (e) => toast(e.message)); }
  L.on = on; try { localStorage.setItem("tt.live", on ? "1" : "0"); } catch { /* no storage */ }
  $("#playBtn").classList.remove("on"); $("#liveBtn").classList.toggle("on", on); renderAll();
};
$("#playBtn").onclick = () => play();
$("#stopBtn").onclick = () => stop(true);
$("#exportBtn").onclick = () => openExportModal();
$("#projBtn").onclick = async () => openProjectModal((await api("project_list")).recent);
$("#addMidi").onclick = () => openAddTrack("midi");
$("#addAudio").onclick = () => openAddTrack("audio");
$("#addBus").onclick = () => openAddTrack("bus");
document.querySelectorAll("#tabs button[data-tab]").forEach((b) => b.onclick = (e) => {
  S.tab = b.dataset.tab; if (e?.isTrusted) { window.TTTab?.leftByHand(); window.Desk?.open(); }  // a folded panel opens
  document.querySelectorAll("#tabs button[data-tab]").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "panel-" + S.tab));
  if (S.tab === "mixer") window.TTMix?.show();
  renderPanel(); drawRoll(); window.Desk?.head();
});

// ---------------------------------------------------------------- track headers
// The source tracks a solo elsewhere keeps silent (engine.soloed_sources): soloing a bus plays whatever feeds it,
// directly or through other buses. Empty with no solo anywhere. Shown dimmed in the headers and on the console.
window.soloSilenced = function (tracks) {
  // an output track (one output of a split drum kit) is silent with its kit track's mute, and soloed with it
  const feedOf = (t) => t.feed && (t.feed.id || t.feed.track);
  const kitMuted = new Set(tracks.filter((t) => feedOf(t) && tracks.some((k) => k.id === feedOf(t) && k.mute)).map((t) => t.id));
  const soloed = tracks.filter((t) => t.solo);
  if (!soloed.length) return kitMuted;
  const targets = (t) => new Set([t.output_id || t.output, ...(t.sends || []).map((s) => s.id || s.to)].filter(Boolean));
  const meets = (t, set) => [...targets(t)].some((x) => set.has(x));
  const keep = new Set(tracks.filter((t) => t.kind !== "bus" && (t.solo || t.solo_safe)).map((t) => t.id));
  const wanted = new Set(soloed.filter((t) => t.kind === "bus").map((t) => t.id));
  for (let grow = wanted.size > 0; grow;) {
    grow = false;
    for (const b of tracks) if (b.kind === "bus" && !wanted.has(b.id) && meets(b, wanted)) { wanted.add(b.id); grow = true; }
  }
  if (wanted.size) for (const t of tracks) if (t.kind !== "bus" && meets(t, wanted)) keep.add(t.id);
  for (const t of tracks) if (feedOf(t) && keep.has(feedOf(t))) keep.add(t.id);
  return new Set(tracks.filter((t) => t.kind !== "bus" && (!keep.has(t.id) || kitMuted.has(t.id))).map((t) => t.id));
};

function drawHeaders() {
  const box = $("#trackHeaders"); box.innerHTML = "";
  if (!S.doc) return;
  loadSoundNames();
  const lay = laneLayout(), L = laneH(), hushed = window.soloSilenced(S.doc.tracks);
  lay.order.forEach((i, k) => {
    const t = S.doc.tracks[i];
    if (lay.busY != null && isBus(t) && (!k || !isBus(S.doc.tracks[lay.order[k - 1]]))) {  // the rule above the buses
      const rule = document.createElement("div"); rule.className = "busRule"; rule.style.height = BUS_GAP + "px";
      rule.innerHTML = `<span>BUSES</span>`; rule.title = "Buses: shared effects the tracks above send to or play through. They hold no clips.";
      box.appendChild(rule);
    }
    const kit = t.feed && S.doc.tracks.find((k) => k.id === (t.feed.id || t.feed.track));
    const el = document.createElement("div");
    el.className = "th" + (S.sel.tracks.has(t.id) ? " sel" : "") + (t.mute || hushed.has(t.id) ? " quiet" : "") + (isThin(t) ? " thin" : "") + (isBus(t) ? " bus" : "") + (kit ? " piece" : "");
    el.dataset.id = t.id;
    if (hushed.has(t.id) && !t.mute) el.title = "Silent: another track is soloed";
    el.style.setProperty("--track-color", trackColor(t, i));
    if (lay[i].h !== L) el.style.setProperty("--track-height", lay[i].h + "px");
    const piece = kit && t.name === `${kit.name} ${t.feed.group}` ? t.feed.group : "";  // under its kit, "Kick" says enough
    const inst = t.kind === "midi" ? (t.instrument ? soundName(t.instrument) : "no instrument")
      : t.kind === "output" ? `${t.feed?.group || "output"} out of ${kit ? kit.name : "?"}` : isBus(t) ? feedsOf(t) : t.kind;
    const tip = [t.kind === "midi" && t.instrument ? instLabel(t.instrument) : inst, t.role && `role: ${t.role}`].filter(Boolean).join("\n");
    const vol = `<div class="vol"><input type="range" min="-60" max="12" step="0.5" value="${+t.volume_db}" aria-label="${esc(t.name)} gain"><span>${(+t.volume_db).toFixed(1)}</span></div>`;
    el.innerHTML = `<div class="name" title="${esc(isThin(t) ? `${t.name}: ${inst}` : t.name)}"><i></i><span>${esc(piece || t.name)}</span></div>
      ${isThin(t) ? vol : ""}<div class="btns"><button class="m ${t.mute ? "on" : ""}" title="Mute" aria-pressed="${!!t.mute}">M</button><button class="s ${t.solo ? "on" : ""}" title="Solo" aria-pressed="${!!t.solo}">S</button>${window.Tracking?.headerButtons(t) || ""}</div>
      ${isThin(t) ? "" : `<div class="inst" title="${esc(tip)}">${window.Tracking?.headerInst(t) || esc(inst)}</div>${vol}`}
      <div class="tm" data-m="${esc(t.id)}" aria-hidden="true"><i></i><i></i></div>`;
    el.onclick = (e) => { if (e.target.closest("input, button, select") || headerDrag.went) return; pickTrack(t.id, e); };
    el.onpointerdown = (e) => headerDragStart(e, el, t);
    el.ondblclick = (e) => {  // on the name: rename; anywhere else on the panel: open its notes or its sound
      if (e.target.closest("input, button, select")) return;
      if (e.target.closest(".name")) renameTrack(t); else { window.Desk?.open(); focusRoll(); }
    };
    el.oncontextmenu = (e) => { e.preventDefault(); trackMenu(e, t); };
    el.querySelector(".m").onclick = () => act("track_update", { track: t.id, mute: !t.mute });
    el.querySelector(".s").onclick = () => act("track_update", { track: t.id, solo: !t.solo });
    const vr = el.querySelector(".vol input");
    if (t.automation?.volume_db?.length) vr.title = AUTO_TIP;
    vr.oninput = () => { el.querySelector(".vol span").textContent = (+vr.value).toFixed(1); liveMix(t.id, { db: +vr.value }); };
    vr.onchange = () => act("track_update", { track: t.id, volume_db: +vr.value });
    vr.ondblclick = () => { liveMix(t.id, { db: 0 }); act("track_update", { track: t.id, volume_db: 0 }); };
    window.Tracking?.bindHeader(el, t);
    window.Automation?.bindHeader(el, t);
    box.appendChild(el);
    if (lay[i].a) box.appendChild(Automation.header(t, lay[i]));  // the names of its open automation lanes
  });
  box.scrollTop = lanesWrap.scrollTop;
  window.Tracking?.meters(); window.Desk?.meters();
}
// what plays into a bus: the tracks sending to it or routed through it
function feedsOf(b) {
  const here = (x) => x === b.id || x === b.name;
  const n = S.doc.tracks.filter((x) => x.id !== b.id && (here(x.output_id || x.output) || (x.sends || []).some((s) => here(s.id || s.to)))).length;
  return n ? `fed by ${n} track${n === 1 ? "" : "s"}` : "nothing feeds it yet";
}
// A sound's name as a person says it: the saved sound's own name, a sample instrument's file, a plugin without its
// "(64 Bit)". Takes a device or its short form ("patch:bbc-celli"). instLabel is the full technical one, for tooltips.
const SOUNDS = { names: new Map(), asked: "", busy: false };
const DRUMS = new Map();  // kit id -> name, "drum:<sound id>" -> name, read once a song has one
let drumsAsked = false;
function loadDrumNames() {
  if (drumsAsked || !S.doc.tracks.some((t) => t.instrument && ["kit", "drum"].includes(t.instrument.type))) return;
  drumsAsked = true;
  api("drum_catalog", {}, null).then((c) => {
    for (const k of c.kits) DRUMS.set(k.id, k.name);
    for (const s of c.sounds) DRUMS.set(`drum:${s.id}`, `${s.name} ${s.piece}`);
    if (document.body.dataset.room === "desk") { drawHeaders(); renderPanel(); } window.TTMix?.refresh();
  }).catch(() => { drumsAsked = false; });
}
const words = (s) => { const w = String(s || "").replace(/[_-]+/g, " ").trim(); return w.charAt(0).toUpperCase() + w.slice(1); };
function soundName(d) {
  if (!d) return "";
  if (typeof d === "string") {
    const m = /^(patch|sfz|synth|kit|drum|vst3|builtin):(.*)$/.exec(d); if (!m) return d;
    d = { type: m[1], name: m[2], patch: m[1] === "patch" ? m[2] : null };
  }
  if (d.patch) return SOUNDS.names.get(d.patch) || words(d.patch);
  if (d.type === "kit") return `${(d.params || {}).title || DRUMS.get(d.name) || words(d.name)} kit`;
  if (d.type === "drum") return DRUMS.get(`drum:${d.name}`) || words(d.name);
  if (d.type === "sfz") return words(d.name.split(/[\\/]/).pop().replace(/\.sfz$/i, ""));
  if (d.type === "vst3") return d.name.replace(/\.vst3$/i, "").replace(/\s*[([](x?64|32|86)[ -]?bits?[)\]]|\s*\(x64\)/i, "").trim() || d.name;
  return words(d.name);
}
// the saved sounds' names, read once and again when the song uses one that is not known yet
function loadSoundNames() {
  const miss = S.doc.tracks.map((t) => t.instrument && t.instrument.patch).filter((id) => id && !SOUNDS.names.has(id)).join("|");
  if (!miss || SOUNDS.busy || SOUNDS.asked === miss) return;
  SOUNDS.busy = true; SOUNDS.asked = miss;
  api("library_status", {}, null).then((r) => {
    for (const p of r.patches || []) if (p.name) SOUNDS.names.set(p.id, p.name);
    SOUNDS.busy = false; if (document.body.dataset.room === "desk") drawHeaders(); window.TTMix?.refresh();
  }).catch(() => { SOUNDS.busy = false; });
}
function instLabel(i) {
  if (i.type === "kit" || i.type === "drum") return soundName(i);
  if (i.patch) return `${i.name} · ${i.patch}`;
  if (i.type === "sfz") return "sfz · " + i.name.split(/[\\/]/).pop();
  return `${i.type} · ${i.name}`;
}
// ---------------------------------------------------------------- picking and moving tracks
// One selection for the Desk's headers and lanes and every console: a click picks one track, Ctrl (Cmd) adds or
// takes one away, Shift picks the run from the track in front. Escape or a click on empty space lets them all go.
// from: where the pick was made ("desk" or "mix"); the other side scrolls to show it.
function pickTrack(id, e = {}, from = "desk") {
  const sel = S.sel, order = rowOrder().map((i) => S.doc.tracks[i].id), add = e.ctrlKey || e.metaKey;  // as they are shown
  if (e.shiftKey && sel.track && order.includes(sel.track) && order.includes(id)) {
    const a = order.indexOf(sel.track), b = order.indexOf(id), run = order.slice(Math.min(a, b), Math.max(a, b) + 1);
    sel.tracks = new Set(add ? [...sel.tracks, ...run] : run);  // the anchor stays in front
  } else if (add) {
    if (sel.tracks.has(id)) { sel.tracks.delete(id); if (sel._t === id) sel._t = [...sel.tracks].pop() || null; }
    else { sel.tracks.add(id); sel._t = id; }
  } else sel.track = id;
  trackSelChanged(from);
}
function clearTrackSel(from = "desk") { if (!S.sel.tracks.size && !S.sel.track) return; S.sel.track = null; trackSelChanged(from); }
function trackSelChanged(from) {
  followTrack();
  if (document.body.dataset.room === "desk") {
    drawHeaders(); drawArrangement(); drawRoll(); renderPanel();
    if (from === "mix" && S.sel.track) revealLane(S.sel.track);
  }
  window.TTMix?.marks(from !== "mix");  // a pick made on the Desk scrolls the console to it
  if (from !== "mix") window.TTTab?.picked();
}
// One track in front: the editor under the tracks shows its clip at the playhead (or beat), else the nearest one. A
// clip of its own that is already picked stays.
function followTrack(beat = S.playhead) {
  const t = S.doc && S.sel.tracks.size === 1 ? S.doc.tracks.find((x) => x.id === S.sel.track) : null;
  if (!t) { if (S.doc && !S.sel.track && !S.sel.clip) { S.view = null; S.sel.notes.clear(); } return; }
  if (S.sel.clip && findClip(S.sel.clip)[0] === t) return;
  const far = (c) => (c.muted ? 1e6 : 0) + Math.max(0, c.start - beat, beat - (c.start + c.length) + 1e-6);  // a muted pass only when there is no other
  const near = t.clips.reduce((a, c) => (!a || far(c) < far(a) ? c : a), null), was = S.sel.clip || S.view;
  S.sel.clip = null; S.view = near ? near.id : null;
  if (was !== S.view) S.sel.notes.clear();
}
// scroll the lanes (and headers) so a track shows
function revealLane(id) {
  const i = S.doc ? S.doc.tracks.findIndex((t) => t.id === id) : -1; if (i < 0) return;
  const lay = laneLayout(), r = lay[i], top = lanesWrap.scrollTop, h = lanesWrap.clientHeight;
  sizeLanes(lay);
  if (r.y < top) lanesWrap.scrollTop = r.y;
  else if (r.y + r.h > top + h) lanesWrap.scrollTop = Math.max(0, r.y + r.h - h);
}
// Move tracks next to another (after: below it, or right of it on a console), keeping their own order. The
// project stores one move at a time, so a group goes in as a few moves, then the desk reads it once.
async function moveTracks(ids, target, after = false) {
  if (!S.doc) return;
  const order = S.doc.tracks.map((t) => t.id), set = new Set(ids), moving = order.filter((id) => set.has(id));
  if (!moving.length || set.has(target)) return;
  const rest = order.filter((id) => !set.has(id)), ti = rest.indexOf(target); if (ti < 0) return;
  const at = ti + (after ? 1 : 0), want = [...rest.slice(0, at), ...moving, ...rest.slice(at)];
  if (want.join("\n") === order.join("\n")) return;
  const cur = [...order]; let rev = S.doc.rev ?? null;
  status(moving.length > 1 ? `moving ${moving.length} tracks…` : "moving the track…", "busy");
  try {
    for (let i = 0; i < want.length; i++) {
      if (cur[i] === want[i]) continue;
      await api("track_move", { track: want[i], index: i }, S.take, rev); rev = null;  // the first carries what the page read
      cur.splice(cur.indexOf(want[i]), 1); cur.splice(i, 0, want[i]);
    }
    status("");
  } catch (e) { status(""); toast(e.message); }
  await loadState();
}
// the ids a drag takes: the picked group when the dragged track is in it, otherwise that track alone (now picked)
function dragGroup(id, from) {
  if (S.sel.tracks.has(id) && S.sel.tracks.size > 1) return S.doc.tracks.map((t) => t.id).filter((x) => S.sel.tracks.has(x));
  if (!S.sel.tracks.has(id) || S.sel.track !== id) { S.sel.track = id; trackSelChanged(from); }
  return [id];
}
// Drag a header up or down to move the track (a picked group goes with it). A press that does not travel is a click.
const headerDrag = { went: false };
function headerDragStart(e, el, t) {
  if (e.button || e.target.closest("input, button, select")) return;
  const box = $("#trackHeaders"), y0 = e.clientY; let ids = null, drop = null;
  headerDrag.went = false;
  const clear = () => box.querySelectorAll(".th.dropT, .th.dropB").forEach((x) => x.classList.remove("dropT", "dropB"));
  const move = (ev) => {
    if (!ids) { if (Math.abs(ev.clientY - y0) < 5) return; ids = dragGroup(t.id, "desk").filter((id) => isBus(S.doc.tracks.find((x) => x.id === id)) === isBus(t)); headerDrag.went = true; document.body.classList.add("trackDrag"); }
    // tracks move among the tracks and buses among the buses, which always sit underneath
    const ths = [...box.querySelectorAll(".th[data-id]")].filter((x) => x.classList.contains("bus") === isBus(t)); clear(); drop = null;
    const r0 = box.getBoundingClientRect();
    if (ev.clientY < r0.top + 16) box.scrollTop = lanesWrap.scrollTop = Math.max(0, lanesWrap.scrollTop - 12);
    else if (ev.clientY > r0.bottom - 16) lanesWrap.scrollTop += 12;
    for (const th of ths) {
      const r = th.getBoundingClientRect();
      if (ev.clientY < r.top || ev.clientY > r.bottom) continue;
      const after = ev.clientY > r.top + r.height / 2;
      if (!ids.includes(th.dataset.id)) { th.classList.add(after ? "dropB" : "dropT"); drop = { id: th.dataset.id, after }; }
      break;
    }
    if (!drop && ths.length && ev.clientY > ths[ths.length - 1].getBoundingClientRect().bottom) {
      const last = ths[ths.length - 1]; if (!ids.includes(last.dataset.id)) { last.classList.add("dropB"); drop = { id: last.dataset.id, after: true }; }
    }
  };
  const up = () => {
    removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", up);
    document.body.classList.remove("trackDrag"); clear();
    if (ids && drop) moveTracks(ids, drop.id, drop.after);
    setTimeout(() => { headerDrag.went = false; }, 0);  // the click that ends a drag picks nothing
  };
  addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", up);
}
$("#trackHeaders").addEventListener("click", (e) => { if (e.target.id === "trackHeaders") clearTrackSel(); });
async function renameTrack(t) { const n = prompt("Track name", t.name); if (n && n !== t.name) act("track_update", { track: t.id, name: n }); }
// A drum kit that can play each piece on a mixer track of its own: a built-in kit or MODO DRUM (api._kit_groups).
const canSplit = (t) => t.kind === "midi" && !!t.instrument && (t.instrument.type === "kit" || (t.instrument.type === "vst3" && /modo drum/i.test(t.instrument.name || "")));
const kitPieces = (t) => S.doc.tracks.filter((x) => x.kind === "output" && x.feed && (x.feed.id || x.feed.track) === t.id);
async function splitKit(t, on) {
  const n = kitPieces(t);
  if (!on && n.some((x) => (x.fx || []).length || x.volume_db || x.pan) && !confirm(`Put "${t.name}" back on one track? The levels and effects on its ${n.length} pieces go with their tracks.`)) return;
  const r = await act("track_update", { track: t.id, split: on }).catch(() => null);
  if (r) toast(on ? `Each piece of ${t.name} has its own track now. The notes stay on ${t.name}` : `${t.name} plays on one track again`, true);
}
function trackMenu(e, t) {
  const shown = rowOrder().map((i) => S.doc.tracks[i]).filter((x) => isBus(x) === isBus(t)), at = shown.indexOf(t);
  menu(e, [
    ["Rename…", () => renameTrack(t)],
    ["Duplicate", () => act("track_duplicate", { track: t.id })],
    ...(at > 0 ? [["Move up", () => moveTracks([t.id], shown[at - 1].id)]] : []),
    ...(at < shown.length - 1 ? [["Move down", () => moveTracks([t.id], shown[at + 1].id, true)]] : []),
    ...(t.instrument && t.instrument.type === "kit" ? [["Drum kit…", () => DrumKit.open(t.id)]] : []),
    ...(canSplit(t) ? [kitPieces(t).length ? ["Put the kit back on one track", () => splitKit(t, false)] : ["Split the kit over tracks", () => splitKit(t, true)]] : []),
    ...(window.TTTab?.menuItem(t) || []),
    ["Delete track", () => confirm(`Delete track "${t.name}"?`) && act("track_remove", { track: t.id })],
  ]);
}

// ---------------------------------------------------------------- arrangement
const lanesWrap = $("#lanesWrap"), lanes = $("#lanes"), ruler = $("#ruler");
const laneH = () => parseInt(getComputedStyle(lanesWrap).getPropertyValue("--lane"));
// Where each track's lane sits ({y, h} per track; .total is the height of them all). A lane is laneH() tall and
// grows for a track with more than 2 recording passes (about PASS_ROW px a row), so its pass rows stay readable.
// a: the height of the track's open automation lanes, under its lane (automation.js); the next track starts below.
// The lanes are shown with the buses last, whatever their place in the project: .order is the tracks' places in the
// project from top to bottom, .busY where the rule above the buses sits (null without one). Buses and a kit's outputs
// hold no clips, so theirs are slim.
const PASS_ROW = 18, THIN = 36, BUS_GAP = 22;
const isBus = (t) => t.kind === "bus", isThin = (t) => t.kind === "bus" || t.kind === "output";
function rowOrder() {
  const ts = S.doc ? S.doc.tracks : [], all = ts.map((_, i) => i);
  return [...all.filter((i) => !isBus(ts[i])), ...all.filter((i) => isBus(ts[i]))];
}
function laneLayout() {
  const L = laneH(), out = []; let y = 0;
  out.order = rowOrder(); out.busY = null;
  for (const i of out.order) {
    const t = S.doc.tracks[i], p = passRows(t);
    if (isBus(t) && out.busY === null && y > 0) { out.busY = y; y += BUS_GAP; }
    const h = isThin(t) && !t.clips.length ? THIN : p && p.length > 2 ? Math.max(L, p.length * PASS_ROW + 6) : L;
    out[i] = { y, h, a: window.Automation?.height(t) || 0 };
    y += h + out[i].a;
  }
  out.total = y; return out;
}
// The lanes canvas is only as big as what shows: it sticks to the corner of the scrolling box, a spacer beside it is
// as big as the whole song, and it is drawn again on every scroll. (One canvas for a whole long song is more than a
// browser can hold zoomed in, and slow to draw.)
const lanesSpace = $("#lanesSpace");
function sizeLanes(lay = laneLayout()) {
  const endB = S.doc ? songEnd() + bpb() * 8 : 0, vw = lanesWrap.clientWidth, vh = lanesWrap.clientHeight;
  const W = Math.max(vw, Math.ceil(endB * S.zoom)), H = Math.max(vh, lay.total);
  lanes.style.height = vh + "px";
  lanesSpace.style.width = W + "px"; lanesSpace.style.height = H + "px"; lanesSpace.style.marginTop = -vh + "px";
  return { vw, vh, W, H, endB };
}
// a pointer's place on the lanes, in pixels from the song's start and the first track's top
function lanesAt(e) {
  const r = lanesWrap.getBoundingClientRect();
  return [e.clientX - r.left - lanesWrap.clientLeft + lanesWrap.scrollLeft, e.clientY - r.top - lanesWrap.clientTop + lanesWrap.scrollTop];
}
// how many bars apart to draw lines (or numbers) so they stay at least `room` pixels apart: 1, 2, 4, 8…
function barStep(barPx, room) { let n = 1; while (barPx * n < room && n < 4096) n *= 2; return n; }
// Zoom: z pixels a beat, keeping `beat` at `px` from the left edge (without them: the playhead when it shows, else the
// middle). fitZoom is the one where the whole song shows.
const ZOOM_MAX = 320;
const fitZoom = () => Math.max(0.05, (lanesWrap.clientWidth - 14) / Math.max(bpb(), songEnd()));
function setZoom(z, beat = null, px = null) {
  if (!S.doc) return;
  const vw = lanesWrap.clientWidth, low = Math.min(3, fitZoom() * songEnd() / (songEnd() + bpb() * 8) || 3);
  if (px === null) { const p = S.playhead * S.zoom - lanesWrap.scrollLeft; px = p >= 0 && p <= vw ? p : vw / 2; }
  if (beat === null) beat = (lanesWrap.scrollLeft + px) / S.zoom;
  S.zoom = Math.min(ZOOM_MAX, Math.max(low, z));
  sizeLanes(); lanesWrap.scrollLeft = beat * S.zoom - px; drawArrangement();
}
function fitCanvas(cv, w, h) {
  const r = devicePixelRatio || 1;
  if (cv.width !== Math.round(w * r) || cv.height !== Math.round(h * r)) { cv.width = Math.round(w * r); cv.height = Math.round(h * r); }
  cv.style.width = w + "px"; cv.style.height = h + "px";
  const g = cv.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0); return g;
}
function drawArrangement() {
  const g0 = ruler.getContext("2d");
  if (!S.doc) { g0.clearRect(0, 0, ruler.width, ruler.height); fitCanvas(lanes, 10, 10); lanesSpace.style.cssText = ""; window.Desk?.overview(); return; }
  const lay = laneLayout(), { vw, vh } = sizeLanes(lay);
  if (vw < 2 || vh < 2) return;  // folded away: the editor has the whole room
  const g = fitCanvas(lanes, vw, vh), sx = Math.round(lanesWrap.scrollLeft), sy = Math.round(lanesWrap.scrollTop);
  $("#trackHeaders").scrollTop = lanesWrap.scrollTop;
  // from here on in the song's own coordinates: x from beat 0, y from the first lane; W and H are the edges that show
  const W = sx + vw, H = sy + vh;
  g.translate(-sx, -sy);
  g.fillStyle = CV.bg; g.fillRect(sx, sy, vw, vh);
  const barW = bpb() * S.zoom, step = barStep(barW, 7), bar0 = Math.floor(sx / barW / step) * step;
  const phrase = 4 * step;  // every other 4-bar phrase is a shade lighter (longer stretches when zoomed far out)
  for (let p = Math.floor(sx / barW / phrase); p * phrase * barW < W; p++) if (p % 2) { g.fillStyle = CV.band; g.fillRect(p * phrase * barW, sy, barW * phrase, vh); }
  if (S.doc.loop) { g.fillStyle = CV.loop; g.fillRect(S.doc.loop.start * S.zoom, sy, (S.doc.loop.end - S.doc.loop.start) * S.zoom, vh); }
  if (S.zoom >= 12) for (let b = Math.floor(sx / S.zoom); b * S.zoom < W; b++) { g.fillStyle = CV.beat; g.fillRect(Math.round(b * S.zoom), sy, 1, vh); }
  for (let bar = bar0; bar * barW < W; bar += step) {
    g.fillStyle = bar % phrase ? CV.bar : CV.phrase; g.fillRect(Math.round(bar * barW), sy, 1, vh);
  }
  if (lay.busY !== null) {  // the rule above the buses
    g.fillStyle = "#0a0e12"; g.fillRect(sx, lay.busY, vw, BUS_GAP);
    g.fillStyle = CV.lane; g.fillRect(sx, lay.busY + BUS_GAP - 1, vw, 1); g.fillStyle = CV.laneHi; g.fillRect(sx, lay.busY, vw, 1);
  }
  S.doc.tracks.forEach((t, i) => {
    const { y, h: L } = lay[i];
    if (y > H || y + L + 1 < sy) return;
    const col = trackColor(t, i);
    if (S.sel.tracks.has(t.id)) {
      g.fillStyle = col; g.globalAlpha = 0.09; g.fillRect(sx, y, vw, L); g.globalAlpha = 0.5; g.fillRect(sx, y, vw, 1); g.globalAlpha = 1;
    }
    g.fillStyle = CV.lane; g.fillRect(sx, y + L - 1, vw, 1); g.fillStyle = CV.laneHi; g.fillRect(sx, y + L, vw, 1);
    for (const c of t.clips) if (c.start * S.zoom < W + 4 && (c.start + c.length) * S.zoom > sx - 4) drawClip(g, t, c, y, L, col);
  });
  window.Automation?.draw(g, lay, W);
  const dr = S.drag;
  if (dr && dr.kind === "clip" && dr.moved) {  // where the clips would land
    g.strokeStyle = dr.mode === "copy" ? CV.marker : "#fff"; g.setLineDash([4, 3]);
    for (const d of dr.ghosts.length > 1 ? dr.ghosts : [dr.ghost]) {
      const r = lay[d.row] || { y: d.row * laneH(), h: laneH() };
      g.strokeRect(d.start * S.zoom + 0.5, r.y + 3.5, d.length * S.zoom - 1, r.h - 8);
    }
    g.setLineDash([]);
  }
  if (dr && dr.kind === "draw") {  // the pencil's new clip
    const r = lay[dr.row]; g.fillStyle = "rgba(255,178,36,.16)"; g.strokeStyle = CV.marker;
    g.fillRect(dr.start * S.zoom, r.y + 3, (dr.end - dr.start) * S.zoom, r.h - 8); g.strokeRect(dr.start * S.zoom + 0.5, r.y + 3.5, (dr.end - dr.start) * S.zoom - 1, r.h - 9);
  }
  if (dr && dr.kind === "marquee" && dr.moved) {
    g.fillStyle = "rgba(238,246,255,.06)"; g.strokeStyle = "rgba(238,246,255,.7)"; g.setLineDash([3, 3]);
    const x = Math.min(dr.x0, dr.x1), y = Math.min(dr.y0, dr.y1), w = Math.abs(dr.x1 - dr.x0), h = Math.abs(dr.y1 - dr.y0);
    g.fillRect(x, y, w, h); g.strokeRect(x + 0.5, y + 0.5, w, h); g.setLineDash([]);
  }
  if (S.tool === "split" && S.hover && S.hover.at != null && !dr) {  // where the scissors would cut
    const [t, c] = findClip(S.hover.clip), i = t ? S.doc.tracks.indexOf(t) : -1;
    if (c && S.hover.at > c.start && S.hover.at < c.start + c.length) {
      const [cy, ch] = clipBox(t, c.lane, lay[i].y, lay[i].h), x = Math.round(S.hover.at * S.zoom) + 0.5;
      g.strokeStyle = "#fff"; g.setLineDash([3, 2]); g.beginPath(); g.moveTo(x, cy - 2); g.lineTo(x, cy + ch + 2); g.stroke(); g.setLineDash([]);
    }
  }
  if (S.doc.punch) {  // the punch points: red lines through the lanes, the stretch tinted while PUNCH is on
    const on = !!window.Tracking?.punchOn?.(), a = S.doc.punch.start * S.zoom, b = S.doc.punch.end * S.zoom;
    if (on) { g.fillStyle = "rgba(255,85,69,.045)"; g.fillRect(a, sy, b - a, vh); }
    g.fillStyle = on ? "rgba(255,85,69,.7)" : "rgba(255,85,69,.3)"; g.fillRect(Math.round(a), sy, 1, vh); g.fillRect(Math.round(b), sy, 1, vh);
  }
  for (const m of S.doc.markers) { g.fillStyle = "rgba(255,178,36,.38)"; g.fillRect(Math.round(m.at * S.zoom), sy, 1, vh); }
  window.Picture?.overlay(g, H);
  window.Tracking?.overlay(g, lay);
  const phx = Math.round(S.playhead * S.zoom);
  g.fillStyle = "rgba(255,85,69,.18)"; g.fillRect(phx - 1.5, sy, 4, vh); g.fillStyle = CV.play; g.fillRect(phx, sy, 1.25, vh);
  drawRuler();
}
// Recording passes share a stretch of time (tracking.js): a track that has them shows each pass on a row of its
// own inside its lane, the heard one bright and the others dim.
function passRows(t) {
  const ls = [...new Set(t.clips.map((c) => c.lane || 0))].sort((a, b) => a - b);
  return ls.length > 1 ? ls : null;
}
function clipBox(t, lane, y, L) {
  const rows = passRows(t);
  if (!rows) return [y + 3, L - 8];
  const h = (L - 6) / rows.length;
  return [y + 3 + Math.max(0, rows.indexOf(lane || 0)) * h, h - 1];
}
// A clip's fades in beats from its edges (fades are kept in seconds), and its fades and volume as drawn now: a
// drag on a handle shows its new value before it is saved.
function fadeBeats(c, fi = c.fade_in || 0, fo = c.fade_out || 0) {
  const e = c.start + c.length;
  return [fi ? secToBeat(beatToSec(c.start) + fi) - c.start : 0, fo ? e - secToBeat(beatToSec(e) - fo) : 0];
}
function clipLook(c) {
  const d = S.drag, me = d && d.clip === c;
  return { fi: me && d.kind === "fade" && d.which === "in" ? d.val : c.fade_in || 0, fo: me && d.kind === "fade" && d.which === "out" ? d.val : c.fade_out || 0,
    gain: me && d.kind === "gain" ? d.val : c.gain_db || 0 };
}
const fmtDb = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(1) + " dB";
function drawClip(g, t, c, y, L, col) {
  const x = c.start * S.zoom, w = Math.max(3, c.length * S.zoom), sel = S.sel.clips.has(c.id) || S.sel.clip === c.id;
  const [cy, ch] = clipBox(t, c.lane, y, L), band = ch >= 34 ? 15 : 0;  // a pass row has no room for a title band
  const paint = S.drag && S.drag.kind === "paint" && S.drag.ids.has(c.id) ? S.drag.tool : null;
  const muted = paint === "mute" ? !S.drag.first : c.muted;
  const R = Math.min(5, w / 3, ch / 3), opacity = paint === "erase" ? 0.25 : muted ? 0.35 : 1, look = clipLook(c);
  g.save();
  g.globalAlpha = opacity;
  rrect(g, x + 1, cy, w - 2, ch, R);
  g.fillStyle = "#0b0f14"; g.fill();
  g.fillStyle = col; g.globalAlpha = opacity * 0.14; g.fill(); g.globalAlpha = opacity;
  if (band) {
    rrect(g, x + 1, cy, w - 2, band, [R, R, 0, 0]); g.fill();
    g.fillStyle = "#ffffff30"; g.fillRect(x + 1 + R, cy + 1, Math.max(0, w - 2 - 2 * R), 1);
  } else { g.fillRect(x + 1 + R, cy, Math.max(0, w - 2 - 2 * R), 2); }
  rrect(g, x + 1.5, cy + 0.5, w - 3, ch - 1, R);
  g.strokeStyle = sel ? "#eef6ff" : col; g.globalAlpha = opacity * (sel ? 1 : 0.77);
  g.lineWidth = sel ? 2 : 1; g.stroke(); g.globalAlpha = opacity;
  g.beginPath(); g.rect(x + 2, cy, Math.max(0, w - 4), ch); g.clip();
  if (!sel && S.view === c.id && !S.sel.clip) { g.fillStyle = "#eef6ff"; g.fillRect(x + 2, cy + ch - 2, w - 4, 2); }  // the one the editor below shows
  if (band && w > 14) {
    g.fillStyle = "rgba(6,7,9,.92)"; g.font = `600 10.5px ${UI_FONT}`;
    g.fillText((c.name || (c.kind === "audio" ? (c.file || "").split("/").pop() : ""))
      + (c.bpm ? ` · ${+c.bpm.toFixed(2)} bpm` : "") + (c.pitch ? ` · ${c.pitch > 0 ? "+" : ""}${+c.pitch.toFixed(2)} st` : "")
      + (Math.abs(look.gain) >= 0.05 ? ` · ${fmtDb(look.gain)}` : ""), x + 6, cy + 11);
  }
  const top = cy + (band ? band + 2 : 3), h = Math.max(2, ch - (band ? band + 4 : 5));
  if (c.kind === "midi" && c.notes.length) {
    let lo = 127, hi = 0; for (const n of c.notes) { lo = Math.min(lo, n[0]); hi = Math.max(hi, n[0]); }
    const span = Math.max(12, hi - lo + 2);
    g.fillStyle = col;
    const b0 = (lanesWrap.scrollLeft - x) / S.zoom - 0.01, b1 = b0 + (lanesWrap.clientWidth + 8) / S.zoom;  // what shows of it
    for (const n of c.notes) {
      if (n[1] >= c.length || n[1] > b1 || n[1] + n[2] < b0) continue;
      const ny = top + (hi + 1 - n[0]) / span * h;
      g.fillRect(x + n[1] * S.zoom, ny, Math.max(1.5, Math.min(n[2], c.length - n[1]) * S.zoom - 0.5), Math.max(1.5, h / span - 0.5));
    }
  } else if (c.kind === "audio") {
    g.globalAlpha = opacity * 0.8;
    if (!window.Tracking?.wave(g, c, x, w, top, h, col)) {
      // Keep the placeholder stable when the clip is cut while the waveform loads.
      const o = (c.offset || 0) * 40;
      g.fillStyle = col;
      for (let i = 0; i < w; i += 3) {
        const a = (Math.sin((i / S.zoom * 9 + o) * 0.37) * 0.5 + 0.5) * h;
        g.fillRect(x + i, top + (h - a) / 2, 2, a);
      }
    }
    g.globalAlpha = opacity;
    window.Warp?.draw(g, c, x, w, cy, ch, sel, top);
    // fades: the part of the clip a fade turns down is shaded, its curve drawn over the waveform
    const [fi, fo] = fadeBeats(c, look.fi, look.fo), bot = cy + ch, fx = x + fi * S.zoom, ox = x + w - fo * S.zoom;
    g.fillStyle = "rgba(4,6,8,.55)"; g.strokeStyle = col; g.lineWidth = 1.25;
    if (fi > 0) { g.beginPath(); g.moveTo(x, top); g.lineTo(fx, top); g.lineTo(x, bot); g.closePath(); g.fill(); g.beginPath(); g.moveTo(x, bot); g.lineTo(fx, top); g.stroke(); }
    if (fo > 0) { g.beginPath(); g.moveTo(x + w, top); g.lineTo(ox, top); g.lineTo(x + w, bot); g.closePath(); g.fill(); g.beginPath(); g.moveTo(ox, top); g.lineTo(x + w, bot); g.stroke(); }
    g.lineWidth = 1;
    // handles (fade in, volume, fade out along the top) on the picked and the hovered clip
    if ((sel || (S.hover && S.hover.clip === c.id)) && w > 24 && S.tool === "object") {
      const hz = S.hover && S.hover.clip === c.id ? S.hover.zone : null;
      const knob = (kx, on) => { g.fillStyle = on ? CV.marker : "#eef6ff"; g.strokeStyle = "#05080b"; g.fillRect(Math.round(kx) - 3, cy + 1, 7, 7); g.strokeRect(Math.round(kx) - 2.5, cy + 1.5, 6, 6); };
      knob(Math.max(x + 5, fx), hz === "fin" || (S.drag && S.drag.clip === c && S.drag.which === "in"));
      knob(Math.min(x + w - 5, ox), hz === "fout" || (S.drag && S.drag.clip === c && S.drag.which === "out"));
      g.fillStyle = hz === "gain" || (S.drag && S.drag.clip === c && S.drag.kind === "gain") ? CV.marker : "#eef6ff";
      g.beginPath(); g.arc(x + w / 2, cy + 4.5, 3.5, 0, Math.PI * 2); g.fill(); g.strokeStyle = "#05080b"; g.stroke();
    }
    if (S.drag && S.drag.clip === c && (S.drag.kind === "gain" || S.drag.kind === "fade")) {
      const d = S.drag, txt = d.kind === "gain" ? fmtDb(d.val) : `fade ${d.which} ${(d.val * 1000).toFixed(0)} ms`;
      g.font = `600 11px ${MONO}`; const tw = g.measureText(txt).width;
      const tx = Math.min(x + w - tw - 8, Math.max(x + 4, (d.kind === "gain" ? x + w / 2 : d.which === "in" ? fx : ox) - tw / 2));
      g.fillStyle = "rgba(5,8,11,.85)"; g.fillRect(tx - 4, cy + 10, tw + 8, 16); g.fillStyle = CV.marker; g.fillText(txt, tx, cy + 22);
    }
  }
  if (paint === "erase") { g.strokeStyle = CV.play; g.lineWidth = 2; g.beginPath(); g.moveTo(x + 4, cy + 4); g.lineTo(x + w - 4, cy + ch - 4); g.moveTo(x + w - 4, cy + 4); g.lineTo(x + 4, cy + ch - 4); g.stroke(); g.lineWidth = 1; }
  const hz = S.hover && S.hover.clip === c.id && S.tool === "object" && !S.drag ? S.hover.zone : null;  // the edge a drag would trim
  if (hz === "L" || hz === "R") { g.fillStyle = "#eef6ff"; g.globalAlpha = 0.9; g.fillRect(hz === "L" ? x + 2 : x + w - 5, cy + 2, 3, ch - 4); g.globalAlpha = 1; }
  if (!band && w > 26) { g.fillStyle = muted ? col : "#ffffff"; g.font = `9px ${UI_FONT}`; g.fillText("P" + (c.lane || 0), x + 4, cy + Math.min(ch - 2, 10)); }
  g.restore();
}
// Bar numbers and section names. Returns the stretches the numbers take ([left, right]), so others can write beside them.
function drawBarScale(g, W, H, zoom, sx) {
  const barPx = bpb() * zoom, every = barStep(barPx, 44), step = barStep(barPx, 7), spans = [];
  g.font = `10px ${MONO}`; g.textBaseline = "alphabetic";
  for (let bar = Math.max(0, Math.floor((sx - 60) / barPx / step) * step); bar * barPx < sx + W; bar += step) {
    const x = Math.round(bar * barPx - sx);
    if (barPx >= 48) for (let k = 1; k < bpb(); k++) { g.fillStyle = CV.tickMinor; g.fillRect(x + Math.round(k * zoom), H - 4, 1, 4); }
    const major = bar % every === 0;
    g.fillStyle = major ? CV.tick : CV.tickMinor; g.fillRect(x, major ? H - 11 : H - 6, 1, major ? 11 : 6);
    if (major) { g.fillStyle = bar % (4 * every) ? "#9da8b3" : CV.rulerTxt; g.fillText(bar + 1, x + 4, H - 3); spans.push([x, x + 7 + g.measureText(bar + 1).width]); }
  }
  g.font = `600 9.5px ${LEGEND}`; g.textBaseline = "middle";
  const ms = [...S.doc.markers].sort((a, b) => a.at - b.at);
  ms.forEach((m, i) => {
    const x = Math.round(m.at * zoom - sx), label = String(m.name).toUpperCase(), tw = g.measureText(label).width;
    const room = i + 1 < ms.length ? (ms[i + 1].at - m.at) * zoom - 3 : 1e9, w = Math.min(tw + 12, room);  // up to the next section
    if (x + Math.max(16, w) < 0 || x > W) return;
    if (w > 16) {
      rrect(g, x, 5, w, 12, [0, 3, 3, 0]); g.fillStyle = "rgba(255,178,36,.17)"; g.fill();
      g.save(); g.beginPath(); g.rect(x, 0, w - 2, H); g.clip(); g.fillStyle = CV.marker; g.fillText(label, x + 6, 11.5); g.restore();
    }
    g.fillStyle = CV.marker; g.fillRect(x, 5, 1.5, H - 5);
  });
  g.textBaseline = "alphabetic";
  return spans;
}
function drawRuler() {
  const W = lanesWrap.clientWidth, H = 30, g = fitCanvas(ruler, W, H), sx = lanesWrap.scrollLeft;
  g.fillStyle = CV.ruler; g.fillRect(0, 0, W, H);
  if (!S.doc) return;
  if (S.doc.loop) {  // the loop region: a bar along the top, lit while the loop is on
    const lx = S.doc.loop.start * S.zoom - sx, lw = (S.doc.loop.end - S.doc.loop.start) * S.zoom;
    rrect(g, lx, 0.5, lw, 4, 2); g.fillStyle = S.loopOn ? "rgba(79,220,132,.8)" : "rgba(79,220,132,.25)"; g.fill();
  }
  const taken = drawBarScale(g, W, H, S.zoom, sx);
  if (S.doc.punch) {  // punch in and out: red flags joined by a line, bright while PUNCH is on
    const on = !!window.Tracking?.punchOn?.(), a = S.doc.punch.start * S.zoom - sx, b = S.doc.punch.end * S.zoom - sx;
    g.fillStyle = on ? CV.play : "rgba(255,85,69,.45)"; g.fillRect(a, 6, b - a, 2);
    for (const [px, dir] of [[a, 1], [b, -1]]) {
      g.fillRect(Math.round(px) - (dir < 0 ? 1 : 0), 2, 1.5, H - 2);
      g.beginPath(); g.moveTo(px, 2); g.lineTo(px + 8 * dir, 6.5); g.lineTo(px, 11); g.closePath(); g.fill();
    }
  }
  // tempo changes (a fit to picture hits makes many): a cyan tick at each, its bpm along the bottom where it fits
  const tempos = tempoChanges();
  if (tempos.length > 1) {
    g.font = `9px ${MONO}`; let room = -1e9;
    for (const [b, bpm] of tempos) {
      const x = b * S.zoom - sx; if (x > W) break;
      g.fillStyle = "rgba(92,200,255,.8)"; g.fillRect(Math.round(x), H - 9, 1, 9);
      const label = String(+bpm.toFixed(1)), w = g.measureText(label).width + 6, bar = taken.find(([a, z]) => x < z && x + w > a);
      const at = bar ? bar[1] - 2 : x;  // beside the bar number, not over it
      if (at >= room && at + w > 0 && at - x < 44 && !taken.some(([a, z]) => at < z - 2 && at + w > a)) { g.fillStyle = "#5cc8ff"; g.fillText(label, at + 3, H - 3); room = at + w; }
    }
  }
  const px = Math.round(S.playhead * S.zoom - sx); g.fillStyle = CV.play;
  g.beginPath(); g.moveTo(px - 5.5, H - 10); g.lineTo(px + 6.5, H - 10); g.lineTo(px + 6.5, H - 6); g.lineTo(px + 0.5, H); g.lineTo(px - 5.5, H - 6); g.closePath(); g.fill();
  drawChords(); window.Picture?.draw(); window.Picture?.sync(); window.Desk?.overview();
}

// ---------------------------------------------------------------- chord track
// One lane under the ruler. Double-click a bar to write its chord (symbols or roman numerals in the key; several
// in one slot share it), Tab moves on to the next slot, drag a chord's right edge to make it longer or shorter.
// Every change is one harmony() call, so it lands in the take when the desk has one open.
const chordCv = $("#chords"), chordEdit = $("#chordEdit");
let chordEditing = null;  // the slot the box is open on ({chord, at, end}); not kept on the element, where "slot" is the browser's
const chordList = () => [...(S.doc.chord_track || [])].sort((a, b) => a.at - b.at);
function drawChords() {
  const W = lanesWrap.clientWidth, H = parseInt(getComputedStyle(document.documentElement).getPropertyValue("--chordH")) - 1;
  const g = fitCanvas(chordCv, W, H), sx = lanesWrap.scrollLeft;
  g.fillStyle = "#0a0d0d"; g.fillRect(0, 0, W, H);
  if (!S.doc) return;
  const step = barStep(bpb() * S.zoom, 7);
  for (let bar = Math.floor(sx / (bpb() * S.zoom) / step) * step; bar * bpb() * S.zoom < sx + W; bar += step) {
    g.fillStyle = bar % (4 * step) ? "#121817" : "#1a2322"; g.fillRect(Math.round(bar * bpb() * S.zoom - sx), 0, 1, H);
  }
  const list = chordList(), d = S.drag && S.drag.kind === "chord" ? S.drag : null;
  g.font = `11.5px ${MONO}`; g.textBaseline = "middle";
  if (!list.length) { g.fillStyle = "#3f5a55"; g.fillText("No chords yet: double-click a bar to write its chord, or WRITE… for a whole progression", 10, H / 2 + 1); }
  for (const c of list) {
    const len = d && d.chord === c ? d.end - c.at : c.len, x = c.at * S.zoom - sx, w = len * S.zoom;
    if (x + w < 0 || x > W) continue;
    rrect(g, x + 1.5, 3, Math.max(2, w - 3), H - 6, 3); g.fillStyle = CV.vfdBg; g.fill(); g.strokeStyle = "rgba(124,240,214,.16)"; g.stroke();
    g.fillStyle = c.key ? CV.marker : CV.vfd; g.fillRect(x + 1.5, 5, 2, H - 10);  // amber edge: this chord is in another key
    g.save(); g.beginPath(); g.rect(x + 3, 0, Math.max(0, w - 5), H); g.clip();
    // a name cut short reads as another chord (Bm as B), so one that doesn't fit is left out
    if (g.measureText(c.chord).width + 10 <= w) { g.fillStyle = CV.vfd; g.fillText(c.chord + (c.key ? "  (" + c.key + ")" : ""), x + 8, H / 2 + 1); }
    g.restore();
  }
  g.fillStyle = CV.play; g.fillRect(Math.round(S.playhead * S.zoom - sx), 0, 1.25, H);
}
// What is under the pointer: a chord, or the empty slot there (the bar, cut short by its neighbours).
function chordHit(e) {
  const r = chordCv.getBoundingClientRect(), beat = Math.max(0, (e.clientX - r.left + lanesWrap.scrollLeft) / S.zoom);
  return chordSlot(beat, (e.clientX - r.left + lanesWrap.scrollLeft));
}
function chordSlot(beat, x = null) {
  const list = chordList(), c = list.find((k) => beat >= k.at - 1e-9 && beat < k.at + k.len - 1e-9);
  if (c) return { chord: c, at: c.at, end: c.at + c.len, edge: x !== null && (c.at + c.len) * S.zoom - x < 7 };
  let at = Math.floor(beat / bpb() + 1e-9) * bpb(), end = at + bpb();
  for (const k of list) { if (k.at + k.len <= beat + 1e-9) at = Math.max(at, k.at + k.len); else if (k.at > beat) { end = Math.min(end, k.at); break; } }
  return { chord: null, at, end, edge: false };
}
function editChord(slot) {
  const sx = lanesWrap.scrollLeft;
  if (slot.at * S.zoom < sx || slot.at * S.zoom > sx + lanesWrap.clientWidth - 90) { lanesWrap.scrollLeft = Math.max(0, slot.at * S.zoom - 120); drawRuler(); }
  chordEditing = slot; chordEdit.value = slot.chord ? slot.chord.chord : ""; chordEdit.classList.remove("hidden", "bad");
  chordEdit.style.left = slot.at * S.zoom - lanesWrap.scrollLeft + "px"; chordEdit.style.width = Math.max(84, (slot.end - slot.at) * S.zoom) + "px";
  chordEdit.placeholder = "Am7 · iv · F/A"; chordEdit.title = `Chord for ${fmtPos(slot.at)} to ${fmtPos(slot.end)}. Enter sets it, Tab sets it and moves on, empty clears it, Esc leaves it.`;
  chordEdit.focus(); chordEdit.select();
}
function closeChordEdit() { chordEdit.classList.add("hidden"); chordEditing = null; }
// Returns false when the server refused the text (a chord it cannot read): the box stays open and says why.
async function commitChord() {
  const slot = chordEditing, text = chordEdit.value.trim();
  if (!slot) return true;
  if (text === (slot.chord ? slot.chord.chord : "")) { closeChordEdit(); return true; }
  const args = { at: slot.at, end: slot.end };
  if (!text) args.clear = true;
  else {
    args.progression = text;
    if (!text.includes(":")) args.chord_length = (slot.end - slot.at) / text.split(/\s+/).length;  // several chords share the slot
    if (slot.chord && slot.chord.key) args.key = slot.chord.key;
  }
  try { await act("harmony", args); closeChordEdit(); return true; }
  catch { chordEdit.classList.add("bad"); chordEdit.focus(); return false; }
}
chordEdit.addEventListener("keydown", async (e) => {
  e.stopPropagation();  // the desk's own keys (space, delete, undo) are not for a text box
  if (e.key === "Escape") { closeChordEdit(); return; }
  if (e.key !== "Enter" && e.key !== "Tab") { chordEdit.classList.remove("bad"); return; }
  e.preventDefault();
  const slot = chordEditing, next = e.key === "Tab" && slot ? (e.shiftKey ? slot.at - 1e-3 : slot.end) : null;
  if (await commitChord() && next !== null && next >= 0) editChord(chordSlot(next));
});
chordEdit.addEventListener("blur", closeChordEdit);
chordCv.addEventListener("dblclick", (e) => { if (S.doc) editChord(chordHit(e)); });
chordCv.addEventListener("mousemove", (e) => { if (S.doc && !S.drag) chordCv.style.cursor = chordHit(e).edge ? "ew-resize" : "text"; });
chordCv.addEventListener("mousedown", (e) => {
  if (!S.doc || e.button !== 0) return;
  const h = chordHit(e);
  if (h.edge) { e.preventDefault(); S.drag = { kind: "chord", chord: h.chord, end: h.end, moved: false }; }
});
function chordDrag(e) {
  const d = S.drag, r = chordCv.getBoundingClientRect(), b = (e.clientX - r.left + lanesWrap.scrollLeft) / S.zoom;
  const end = Math.max(d.chord.at + (S.snap || 0.25), snapB(b, S.snap || 0.25));
  if (end !== d.end) { d.end = end; d.moved = true; drawChords(); }
}
async function chordDrop(d) {
  const c = d.chord, was = c.at + c.len;
  if (!d.moved || Math.abs(d.end - was) < 1e-6) { drawChords(); return; }
  // longer: the chord is written again over the new range (what it covers is replaced); shorter: its tail is cleared
  if (d.end > was) await act("harmony", { progression: c.chord, at: c.at, end: d.end, chord_length: d.end - c.at, ...(c.key ? { key: c.key } : {}) });
  else await act("harmony", { clear: true, at: d.end, end: was });
}
chordCv.addEventListener("contextmenu", (e) => {
  e.preventDefault(); if (!S.doc) return;
  const h = chordHit(e);
  menu(e, [
    [h.chord ? `Change ${h.chord.chord}…` : `Write a chord at ${fmtPos(h.at)}…`, () => editChord(h)],
    ...(h.chord ? [[`Clear ${h.chord.chord}`, () => act("harmony", { clear: true, at: h.at, end: h.end })]] : []),
    ["Write a progression…", () => openProgression(h.at)],
    ...(chordList().length ? [["Clear the whole chord track", () => confirm("Clear every chord? The parts stay as they are.") && act("harmony", { clear: true })]] : []),
  ]);
});
$("#chordSet").onclick = () => S.doc && openProgression(floorB(S.playhead, bpb()));
function openProgression(at) {
  const barOf = (b) => Math.floor(b / bpb() + 1e-9) + 1, secs = [...S.doc.markers].sort((a, b) => a.at - b.at), ranges = [];
  secs.forEach((m, i) => ranges.push([`Section ${m.name} (from bar ${barOf(m.at)}${secs[i + 1] ? " to " + (barOf(secs[i + 1].at) - 1) : ""})`, { section: m.name }]));
  if (S.doc.loop) ranges.push([`The loop (bars ${barOf(S.doc.loop.start)} to ${barOf(S.doc.loop.end) - 1})`, { at: S.doc.loop.start, end: S.doc.loop.end }]);
  ranges.push([`From bar ${barOf(at)}, for as long as it is written`, { at }]);
  const box = modal(`<h2>Chord track</h2>
    <p class="hint">The harmony the parts are checked against, and what chords() and pattern() follow. One chord per bar unless you
      give a length in beats (<code>Dm:2 G7:2</code>). Chord symbols or roman numerals in the key, <code>%</code> repeats the last
      chord, <code>N.C.</code> leaves a gap. Over a section or the loop, the progression repeats until it is full.</p>
    <div class="grid2">
      <span>Where</span><select id="cpRange">${ranges.map((r, i) => `<option value="${i}">${esc(r[0])}</option>`).join("")}</select>
      <span>Progression</span><input id="cpProg" spellcheck="false" autocomplete="off" placeholder="i VI III VII   ·   Am7 F/A G   ·   i:2 iv:2 V7:4">
      <span>Key here</span><input id="cpKey" spellcheck="false" placeholder="${esc(S.doc.key)} (the project key) - fill in for a modulation">
    </div>
    <p class="hint">Notes already written do not move when the chords change: score() and the Render report show what no longer fits.</p>
    <div class="row"><button id="cpCancel" class="ghost">Close</button><button id="cpClear" class="ghost danger">Clear this range</button><button id="cpSet">Set</button></div>`);
  const args = () => ({ ...ranges[+$("#cpRange").value][1] });
  const done = (r) => { closeModal(); const said = [r.repeated && "repeated " + r.repeated, ...(r.warnings || [])].filter(Boolean).join(" · "); if (said) toast(said, true); };
  $("#cpCancel").onclick = closeModal;
  $("#cpClear").onclick = async () => { const a = args(); if (a.end === undefined && !a.section) a.end = songEnd() + bpb(); try { done(await act("harmony", { clear: true, ...a })); } catch { /* shown */ } };
  $("#cpSet").onclick = async () => {
    const prog = $("#cpProg").value.trim(), key = $("#cpKey").value.trim();
    if (!prog) { $("#cpProg").focus(); return; }
    try { done(await act("harmony", { progression: prog, ...args(), ...(key ? { key } : {}) })); } catch { /* the toast says what was wrong */ }
  };
  $("#cpProg").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#cpSet").click(); });
  $("#cpProg").focus();
}
lanesWrap.addEventListener("scroll", () => { if (S.doc) drawArrangement(); });
// (desk.js draws again when a panel changes size, and has the wheel over the headers, the ruler and the overview)
const wheelZoom = (e) => Math.exp(-Math.max(-120, Math.min(120, e.deltaY * (e.deltaMode ? 33 : 1))) * 0.0014);
lanesWrap.addEventListener("wheel", (e) => {
  if (!e.ctrlKey || !S.doc) return; e.preventDefault();
  const px = lanesAt(e)[0] - lanesWrap.scrollLeft;
  setZoom(S.zoom * wheelZoom(e), (lanesWrap.scrollLeft + px) / S.zoom, px);
}, { passive: false });

// What is under the pointer. row: the track's place in the project (-1 for none); pos: its place among the lanes that
// can hold clips, from the top (-1 above them, their number below).
function laneHit(e) {
  const [x, y] = lanesAt(e), lay = laneLayout(), able = lay.order.filter((i) => !isBus(S.doc.tracks[i]));
  const row = lay.findIndex((r) => y >= r.y && y < r.y + r.h + r.a), pos = y < 0 ? -1 : row >= 0 && able.includes(row) ? able.indexOf(row) : able.length;
  const t = S.doc && S.doc.tracks[row], beat = x / S.zoom;
  // zone: which part of the clip is under the pointer: L/R its edges (trim), body, and on audio along its top
  // edge the fade-in (fin) and fade-out (fout) handles and the volume (gain) in the middle; along its bottom
  // edge its hit markers (warp: mark = the one under the pointer, or -1)
  let clip = null, edge = false, zone = null, mark = -1;
  if (t && y < lay[row].y + lay[row].h) for (const c of t.clips) {  // (below the lane: its automation)
    if (beat < c.start || beat > c.start + c.length) continue;
    const [cy, ch] = clipBox(t, c.lane, lay[row].y, lay[row].h);
    if (passRows(t) && (y < cy || y > cy + ch)) continue;  // passes overlap in time: the row under the pointer
    clip = c; zone = "body";
    const x0 = c.start * S.zoom, x1 = (c.start + c.length) * S.zoom, grip = Math.min(7, (x1 - x0) / 4);
    if (c.kind === "audio" && y < cy + 10 && x1 - x0 > 24) {
      const [fi, fo] = fadeBeats(c), fx = Math.max(x0 + 5, x0 + fi * S.zoom), ox = Math.min(x1 - 5, x1 - fo * S.zoom);
      if (Math.abs(x - fx) <= 6) zone = "fin"; else if (Math.abs(x - ox) <= 6) zone = "fout"; else if (Math.abs(x - (x0 + x1) / 2) <= 6) zone = "gain";
    }
    if (zone === "body") zone = x1 - x < grip ? "R" : x - x0 < grip ? "L" : "body";
    if (zone === "body" && window.Warp?.inBand(c, y, cy, ch, x1 - x0)) { zone = "warp"; mark = Warp.near(c, x); }
    edge = zone === "R";
  }
  return { row, pos, able, t, beat, clip, edge, zone, mark, x, y };
}
// The clips the arrangement's edits act on: every picked one (the one in front last)
function pickedClips() {
  const ids = [...S.sel.clips].filter((id) => findClip(id)[1]);
  if (S.sel.clip && !ids.includes(S.sel.clip)) ids.push(S.sel.clip);
  return ids;
}
const one = (ids) => (ids.length === 1 ? ids[0] : ids);  // clip_edit takes one id or a list (one undo step)
const quiet = (p) => p.catch(() => {});  // act() has already said what went wrong
// The arrangement's tools (tools.js has the palette): object (pick, move, Alt copies, edges trim, audio fade and
// volume handles), split, glue, erase, mute, draw. Dragging on empty space draws a box that picks clips.
lanes.addEventListener("mousedown", (e) => {
  if (window.Automation?.mouse(e)) return;  // on an automation lane
  if (!S.doc || e.button !== 0) return;
  S.area = "arr";
  const h = laneHit(e), tool = S.tool;
  if ((tool === "erase" || tool === "mute") && h.t) {
    S.drag = { kind: "paint", tool, ids: new Set(), first: null }; paintAt(h); return;
  }
  if (tool === "split" && h.clip) { splitWithScissors(h, e); return; }
  if (tool === "glue" && h.clip) {
    const ids = S.sel.clips.has(h.clip.id) && S.sel.clips.size > 1 ? pickedClips() : [h.clip.id];
    quiet(act("clip_edit", { clip: one(ids), op: "glue" }, "Gluing…")); return;
  }
  if (tool === "draw" && h.t && !h.clip) {
    if (h.t.kind !== "midi") { toast("The pencil draws MIDI clips: draw on an instrument track's lane.", true); return; }
    const s = floorB(h.beat, S.snap || 1);
    S.sel.track = h.t.id; S.drag = { kind: "draw", t: h.t, row: h.row, start: s, end: s + (S.snap || 1) }; drawArrangement(); return;
  }
  if (!h.clip) {  // empty space: a box that picks clips; a click without a drag picks the track (or lets them go)
    S.drag = { kind: "marquee", x0: h.x, y0: h.y, x1: h.x, y1: h.y, t: h.t, add: e.ctrlKey || e.metaKey || e.shiftKey,
      mods: { ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey }, base: new Set(S.sel.clips), moved: false };
    return;
  }
  if (S.sel.tracks.size > 1 && S.sel.tracks.has(h.t.id)) S.sel._t = h.t.id;  // a clip in a picked group keeps the group
  else S.sel.track = h.t.id;
  if (e.ctrlKey && passRows(h.t) && window.Tracking) { S.sel.clip = h.clip.id; Tracking.compStart(e, h); return; }  // comp: Ctrl+drag along a pass
  if (h.zone === "warp" && S.tool === "object" && !e.ctrlKey && !e.metaKey) { Warp.down(e, h); return; }  // hit markers
  if (e.ctrlKey || e.metaKey || e.shiftKey) {  // add the clip to the picked ones, or take it away
    if (!S.sel.clips.size && S.sel.clip) S.sel.clips.add(S.sel.clip);
    if (S.sel.clips.has(h.clip.id)) { S.sel.clips.delete(h.clip.id); if (S.sel._c === h.clip.id) S.sel._c = [...S.sel.clips].pop() || null; }
    else { S.sel.clips.add(h.clip.id); S.sel._c = h.clip.id; }
    S.sel.notes.clear(); renderAll(); return;
  }
  if (h.zone === "fin" || h.zone === "fout") {
    S.sel.clip = h.clip.id; const c = h.clip, [fi, fo] = fadeBeats(c);
    // grab: how far the pointer is from the fade's own edge (the knob sits a little inside a fade of 0), so the
    // fade only changes as far as the pointer moves
    const grab = h.beat - (h.zone === "fin" ? c.start + fi : c.start + c.length - fo);
    S.drag = { kind: "fade", which: h.zone === "fin" ? "in" : "out", clip: c, val: h.zone === "fin" ? c.fade_in || 0 : c.fade_out || 0, grab, moved: false };
    renderAll(); return;
  }
  if (h.zone === "gain") {
    S.sel.clip = h.clip.id; const g0 = h.clip.gain_db || 0;
    S.drag = { kind: "gain", clip: h.clip, y0: e.clientY, g0, val: g0, moved: false }; renderAll(); return;
  }
  const group = S.sel.clips.has(h.clip.id) && S.sel.clips.size > 1;
  if (!group && S.sel.clip !== h.clip.id) { S.sel.clip = h.clip.id; S.sel.notes.clear(); focusRoll(); }
  else if (group && S.sel._c !== h.clip.id) { S.sel._c = h.clip.id; S.sel.notes.clear(); drawRoll(); }
  const mode = h.zone === "R" ? "resize" : h.zone === "L" ? "trim" : (e.altKey ? "copy" : "move");
  const mates = mode === "move" || mode === "copy" ? pickedClips().map(findClip).filter((x) => x[1]) : [[h.t, h.clip]];
  S.drag = { kind: "clip", mode, clip: h.clip, t: h.t, x0: h.x, beat0: h.beat, pos0: h.pos, by: 0, rows: 0,
    ghost: { start: h.clip.start, length: h.clip.length, row: h.row },
    ghosts: mates.map(([t, c]) => { const row = S.doc.tracks.indexOf(t); return { c, pos0: h.able.indexOf(row), row, start: c.start, length: c.length }; }), moved: false };
  renderAll();
});
// the earliest beat a clip's left edge can be dragged back to: where its audio file starts
function trimFloor(c) {
  if (c.kind !== "audio") return 0;
  if ((c.warp || []).length && window.Warp) return Math.max(0, c.start + Warp.beatOf(c, 0));
  const back = c.bpm ? (c.offset || 0) * c.bpm / 60 : c.start - secToBeat(beatToSec(c.start) - (c.offset || 0));
  return Math.max(0, c.start - back);
}
function clipDrag(e) {
  const h = laneHit(e), d = S.drag, c = d.clip, dx = (h.x - d.x0) / S.zoom, end = c.start + c.length, min = S.snap || 0.25;
  if (Math.abs(h.x - d.x0) > 3 || h.pos !== d.pos0) d.moved = true;
  if (d.mode === "resize") d.ghost.length = Math.max(min, snapB(end + dx) - c.start);  // the end lands on the grid
  else if (d.mode === "trim") {
    d.ghost.start = Math.min(end - Math.min(min, c.length / 2), Math.max(trimFloor(c), snapB(c.start + dx)));
    d.ghost.length = end - d.ghost.start;
  } else {
    // every picked clip moves as far as the one under the pointer, which lands on the grid; rows are counted over the
    // tracks without the buses, as clip_edit counts them
    const n = h.able.length, lo = Math.min(...d.ghosts.map((g) => g.pos0)), hi = Math.max(...d.ghosts.map((g) => g.pos0));
    d.by = Math.max(-Math.min(...d.ghosts.map((g) => g.c.start)), snapB(c.start + dx) - c.start);
    d.rows = Math.max(-lo, Math.min(n - 1 - hi, h.pos - d.pos0));
    for (const g of d.ghosts) { g.start = g.c.start + d.by; g.row = h.able[g.pos0 + d.rows]; }
    d.ghost.start = c.start + d.by; d.ghost.row = h.able[Math.max(0, Math.min(n - 1, d.pos0 + d.rows))];
  }
  drawArrangement();
}
function marqueeDrag(e) {
  const d = S.drag; [d.x1, d.y1] = lanesAt(e);
  if (Math.abs(d.x1 - d.x0) + Math.abs(d.y1 - d.y0) > 4) d.moved = true;
  if (!d.moved) return;
  const b0 = Math.min(d.x0, d.x1) / S.zoom, b1 = Math.max(d.x0, d.x1) / S.zoom, y0 = Math.min(d.y0, d.y1), y1 = Math.max(d.y0, d.y1), lay = laneLayout();
  const got = new Set(d.add ? d.base : []); let last = null;
  S.doc.tracks.forEach((t, i) => {
    for (const c of t.clips) {
      const [cy, ch] = clipBox(t, c.lane, lay[i].y, lay[i].h);
      if (cy + ch >= y0 && cy <= y1 && c.start + c.length >= b0 && c.start <= b1) { got.add(c.id); last = c.id; }
    }
  });
  S.sel.clips = got; S.sel._c = last || [...got].pop() || null; S.sel.notes.clear();
  drawArrangement();
}
// Erase and mute act on every clip the pointer crosses while the button is down; mute sets them all the way the
// first one goes (a muted first clip: unmute them all).
function paintAt(h) {
  const d = S.drag; if (!h.clip || d.ids.has(h.clip.id)) return;
  if (d.first === null) d.first = !!h.clip.muted;
  d.ids.add(h.clip.id); drawArrangement();
}
function splitWithScissors(h, e) {
  const at = e.altKey ? h.beat : snapB(h.beat);  // Alt: exactly where you click, off the grid
  const ids = S.sel.clips.has(h.clip.id) && S.sel.clips.size > 1 ? pickedClips() : [h.clip.id];
  if (ids.length === 1 && !(at > h.clip.start + 1e-6 && at < h.clip.start + h.clip.length - 1e-6)) { toast("That is the clip's edge: cut inside it (hold Alt to cut off the grid).", true); return; }
  quiet(act("clip_edit", { clip: one(ids), op: "split", at }));
}
window.addEventListener("mousemove", (e) => {
  if (!S.drag) return;
  const k = S.drag.kind;
  if (k === "clip") clipDrag(e);
  else if (k === "marquee") marqueeDrag(e);
  else if (k === "paint") paintAt(laneHit(e));
  else if (k === "draw") { const d = S.drag; d.end = Math.max(d.start + (S.snap || 1), snapB(laneHit(e).beat, S.snap || 1)); drawArrangement(); }
  else if (k === "fade") {
    const d = S.drag, c = d.clip, h = d.hit ? d.hit(e) : laneHit(e), s0 = beatToSec(c.start), s1 = beatToSec(c.start + c.length), at = beatToSec(Math.max(0, h.beat - d.grab));
    d.val = d.which === "in" ? Math.max(0, Math.min(s1 - s0 - (c.fade_out || 0), at - s0)) : Math.max(0, Math.min(s1 - s0 - (c.fade_in || 0), s1 - at));
    d.moved = true; drawArrangement(); window.Wave?.draw();
  } else if (k === "gain") {
    const d = S.drag; d.val = Math.round(Math.max(-60, Math.min(24, d.g0 + (d.y0 - e.clientY) * (e.shiftKey ? 0.05 : 0.25))) * 10) / 10;
    d.moved = d.moved || Math.abs(e.clientY - d.y0) > 2; drawArrangement(); window.Wave?.draw();
  } else if (k === "warp") Warp.move(e);
  else if (k === "wave") Wave.drag(e);
  else if (k === "ruler") rulerDrag(e);
  else if (S.drag.kind === "comp") Tracking.compDrag(e);
  else if (S.drag.kind === "chord") chordDrag(e);
  else rollDrag(e);
});
window.addEventListener("mouseup", async (e) => {
  const d = S.drag; if (!d) return; S.drag = null;
  if (d.kind === "wave") return;
  if (d.kind === "clip") {
    if (!d.moved) { drawArrangement(); return; }
    const dest = S.doc.tracks[d.ghost.row];
    if (d.mode === "resize") await quiet(act("clip_set", { clip: d.clip.id, length: d.ghost.length }));
    else if (d.mode === "trim") await quiet(act("clip_edit", { clip: d.clip.id, op: "trim", at: d.ghost.start }));
    else if (d.ghosts.length > 1) {
      if (Math.abs(d.by) > 1e-9 || d.rows) await quiet(act("clip_edit", { clip: d.ghosts.map((g) => g.c.id), op: d.mode, by: d.by, rows: d.rows }));
      else drawArrangement();
    } else if (d.mode === "copy") await quiet(act("clip_edit", { clip: d.clip.id, op: "copy", to: d.ghost.start, track: dest.id }));
    else await quiet(act("clip_set", { clip: d.clip.id, start: d.ghost.start, track: dest.id !== d.t.id ? dest.id : null }));
  } else if (d.kind === "marquee") {
    if (d.moved) { renderAll(); return; }
    if (!d.t) { S.sel.clip = null; S.view = null; S.sel.notes.clear(); clearTrackSel(); renderAll(); return; }  // under the tracks: let everything go
    S.sel.clip = null;
    if (d.add) { pickTrack(d.t.id, d.mods); drawRoll(); drawArrangement(); return; }
    S.sel.track = d.t.id; followTrack(d.x0 / S.zoom); renderAll(); window.TTMix?.marks(true);
  } else if (d.kind === "paint") {
    const ids = [...d.ids]; drawArrangement(); if (!ids.length) return;
    await quiet(act("clip_edit", { clip: one(ids), op: d.tool === "erase" ? "delete" : d.first ? "unmute" : "mute" }));
  } else if (d.kind === "draw") {
    const r = await act("clip_create", { track: d.t.id, start: d.start, length: d.end - d.start }).catch(() => null);
    if (r) { S.sel.clip = r.clip; focusRoll(); renderAll(); }
  } else if (d.kind === "fade") {
    if (!d.moved) { drawArrangement(); return; }
    await quiet(act("clip_edit", { clip: d.clip.id, op: "fade", [d.which === "in" ? "fade_in" : "fade_out"]: Math.round(d.val * 1000) / 1000 }));
  } else if (d.kind === "gain") {
    if (!d.moved || d.val === d.g0) { drawArrangement(); return; }
    await quiet(act("clip_edit", { clip: d.clip.id, op: "gain", gain_db: d.val }));
  } else if (d.kind === "warp") await Warp.up(d);
  else if (d.kind === "ruler") {
    if (d.loop && d.b1 !== d.b0) await quiet(act("project_set", { loop: { start: Math.min(d.b0, d.b1), end: Math.max(d.b0, d.b1) } }));
    if (d.punch && d.moved && S.doc.punch) await quiet(act("project_set", { punch: { start: S.doc.punch.start, end: S.doc.punch.end } }));
  } else if (d.kind === "chord") await chordDrop(d);
  else if (d.kind === "comp") await Tracking.compDrop(d);
  else rollUp(e);
});
lanes.addEventListener("dblclick", async (e) => {
  if (window.Automation?.mouse(e)) return;
  const h = laneHit(e);
  if (!h.t) return;
  if (h.clip && h.zone === "warp") { if (h.mark >= 0) Warp.remove(h.clip, h.mark); return; }
  if (h.clip) { window.Desk?.open(); focusRoll(); return; }
  if (h.t.kind !== "midi") return;
  const r = await act("clip_create", { track: h.t.id, start: floorB(h.beat, bpb()), length: bpb() });
  S.sel.clip = r.clip; focusRoll(); renderAll();
});
lanes.addEventListener("contextmenu", (e) => {
  if (window.Automation?.mouse(e)) return;
  e.preventDefault(); const h = laneHit(e);
  if (!h.clip) return;
  // a right-click on one of several picked clips acts on all of them
  if (!(S.sel.clips.has(h.clip.id) && S.sel.clips.size > 1)) S.sel.clip = h.clip.id; else S.sel._c = h.clip.id;
  renderAll();
  const c = h.clip, ids = pickedClips(), many = ids.length > 1, them = many ? ` ${ids.length} clips` : "";
  const clips = ids.map((id) => findClip(id)[1]), audio = clips.some((x) => x.kind === "audio");
  menu(e, [
    [c.kind === "audio" ? "Open in the waveform editor" : "Open in piano roll", () => { window.Desk?.open(); focusRoll(); }],
    ...(many ? [] : [["Rename…", () => { const n = prompt("Clip name", c.name); if (n !== null) act("clip_set", { clip: c.id, name: n }); }]]),
    [`Duplicate${them}  (Ctrl+D)`, () => quiet(act("clip_edit", { clip: one(ids), op: "duplicate", times: 1 }))],
    [`Split${them} at playhead  (Alt+X)`, () => quiet(act("clip_edit", { clip: one(ids), op: "split", at: S.playhead }))],
    [many ? `Glue the${them}  (G)` : "Glue to the next clip  (G)", () => quiet(act("clip_edit", { clip: one(ids), op: "glue" }))],
    [`Quantize${them}  (Q)`, () => window.Tools?.quantizeClips()],
    ...(audio ? [...(window.Warp?.menu(c, h) || []),
      [`Find hit markers${them}`, () => quiet(act("clip_edit", { clip: one(ids.filter((id) => findClip(id)[1].kind === "audio")), op: "warp", markers: "hits", sensitivity: (window.Tools?.sens?.() ?? 50) / 100 }, "Finding the hits…"))],
      ...(clips.some((x) => (x.warp || []).length) ? [["Clear hit markers (play as recorded)", () => quiet(act("clip_edit", { clip: one(ids.filter((id) => (findClip(id)[1].warp || []).length)), op: "warp", markers: [] }))]] : []),
      ["Cut at hits (slice)", () => window.Tools?.slice(ids)],
      ["Clear fades", () => quiet(act("clip_edit", { clip: one(ids.filter((id) => findClip(id)[1].kind === "audio")), op: "fade", fade_in: 0, fade_out: 0 }))],
      ["Volume back to 0 dB", () => quiet(act("clip_edit", { clip: one(ids.filter((id) => findClip(id)[1].kind === "audio")), op: "gain", gain_db: 0 }))]] : []),
    [c.muted ? `Unmute${them}  (M)` : `Mute${them}  (M)`, () => quiet(act("clip_edit", { clip: one(ids), op: c.muted ? "unmute" : "mute" }))],
    ...(many ? [] : window.Tracking?.clipMenu(h.t, c) || []),
    ...(window.TTTab?.menuItem(h.t) || []),
    [`Delete${them}`, () => quiet(act("clip_edit", { clip: one(ids), op: "delete" }))],
  ]);
});
// what the pointer would do here: the cursor, a handle lit, the scissors' cut line
lanes.addEventListener("mousemove", (e) => {
  if (S.drag || !S.doc) return;
  const h = laneHit(e);
  lanes.style.cursor = window.Tools?.cursor(h) || "";
  const at = S.tool === "split" ? (e.altKey ? h.beat : snapB(h.beat)) : h.zone === "warp" ? h.beat : null;
  const hv = h.clip ? { clip: h.clip.id, zone: h.zone, mark: h.mark, at } : null;
  const was = S.hover;
  if (!hv !== !was || (hv && (hv.clip !== was.clip || hv.zone !== was.zone || hv.at !== was.at || hv.mark !== was.mark))) { S.hover = hv; drawArrangement(); }
});
lanes.addEventListener("mouseleave", () => { if (S.hover) { S.hover = null; drawArrangement(); } });

ruler.addEventListener("mousedown", (e) => {
  if (!S.doc) return;
  const b = Math.max(0, (e.offsetX + lanesWrap.scrollLeft) / S.zoom), x = e.offsetX + lanesWrap.scrollLeft, P = S.doc.punch;
  // a punch flag (the top of the ruler at the punch in or out) drags that point; Alt-drag draws a new punch range
  const flag = P && e.offsetY < 14 ? (Math.abs(x - P.start * S.zoom - 4) <= 6 ? "start" : Math.abs(x - P.end * S.zoom + 4) <= 6 ? "end" : null) : null;
  if (flag) { S.drag = { kind: "ruler", punch: true, edge: flag, moved: false }; return; }
  if (e.altKey) { const s = snapB(b, S.snap || 1); S.drag = { kind: "ruler", punch: true, b0: s, b1: s, moved: false }; return; }
  if (e.shiftKey || e.offsetY < 8) { S.drag = { kind: "ruler", loop: true, b0: snapB(b, S.snap || 1), b1: snapB(b, S.snap || 1) }; return; }
  setPlayhead(snapB(b)); S.drag = { kind: "ruler", loop: false };
});
ruler.addEventListener("mousemove", (e) => {
  if (S.drag || !S.doc) return;
  const P = S.doc.punch, x = e.offsetX + lanesWrap.scrollLeft;
  ruler.style.cursor = P && e.offsetY < 14 && (Math.abs(x - P.start * S.zoom - 4) <= 6 || Math.abs(x - P.end * S.zoom + 4) <= 6) ? "ew-resize" : "";
});
function rulerDrag(e) {
  const r = ruler.getBoundingClientRect(), b = Math.max(0, (e.clientX - r.left + lanesWrap.scrollLeft) / S.zoom), d = S.drag;
  if (d.punch) {
    const s = snapB(b, S.snap || 1), P = S.doc.punch;
    if (d.edge === "start") P.start = Math.max(0, Math.min(P.end - (S.snap || 1), s));
    else if (d.edge === "end") P.end = Math.max(P.start + (S.snap || 1), s);
    else { d.b1 = s; if (d.b1 === d.b0) return; S.doc.punch = { start: Math.min(d.b0, d.b1), end: Math.max(d.b0, d.b1) }; }
    d.moved = true; drawArrangement(); return;
  }
  if (d.loop) { d.b1 = snapB(b, S.snap || 1); S.doc.loop = { start: Math.min(d.b0, d.b1), end: Math.max(d.b0, d.b1) }; drawArrangement(); }
  else setPlayhead(snapB(b));
}
// I and O put the punch in and out at the playhead (the other point stays, or a bar away when there is none)
function setPunch(which, at = S.playhead) {
  const P = S.doc.punch, b = Math.max(0, snapB(at, S.snap || 1));
  const p = which === "start" ? { start: b, end: P && P.end > b ? P.end : b + bpb() } : { start: P && P.start < b ? P.start : Math.max(0, b - bpb()), end: b };
  if (p.end <= p.start) { toast("The punch out has to come after the punch in.", true); return; }
  return quiet(act("project_set", { punch: p }));
}
// [[beat, bpm], ...] from the start, each a real change (the first is the song's tempo)
function tempoChanges() {
  const out = [];
  for (const p of tempoPts()) if (!out.length || Math.abs(p.bpm - out[out.length - 1][1]) > 1e-6) out.push([p.b, p.bpm]);
  return out;
}
ruler.addEventListener("contextmenu", (e) => {
  e.preventDefault(); const b = snapB((e.offsetX + lanesWrap.scrollLeft) / S.zoom, bpb());
  const changes = S.doc.tempo_changes || [], near = changes.find((c) => Math.abs(c[0] * S.zoom - (e.offsetX + lanesWrap.scrollLeft)) <= 5);
  const tb = snapB((e.offsetX + lanesWrap.scrollLeft) / S.zoom, S.snap || 1);  // a tempo change sits on a beat, not only a bar
  const setChanges = (list) => act("project_set", { tempo_changes: list.sort((x, y) => x[0] - y[0]) });
  menu(e, [
    [`Tempo change at ${fmtPos(tb)}…`, () => {
      const v = prompt(`Tempo from ${fmtPos(tb)} on (bpm)`, String(+tempoAt(tb).toFixed(2))); if (!v) return;
      const bpm = +v; if (!(bpm >= 20 && bpm <= 400)) { toast("A tempo between 20 and 400 bpm"); return; }
      if (tb <= 0) act("project_set", { tempo: bpm }); else setChanges([...changes.filter((c) => Math.abs(c[0] - tb) > 1e-6), [tb, bpm]]);
    }],
    ...(near ? [[`Remove the tempo change at ${fmtPos(near[0])} (${+near[1].toFixed(2)} bpm)`, () => setChanges(changes.filter((c) => c !== near))]] : []),
    ...(changes.length ? [[`Clear all ${changes.length} tempo change${changes.length === 1 ? "" : "s"} (steady ${+S.doc.tempo.toFixed(2)} bpm)`, () => setChanges([])]] : []),
    ["Add marker here…", () => { const n = prompt("Marker name"); if (n) act("markers", { add: [{ at: b, name: n }] }); }],
    ["Set loop start here", () => act("project_set", { loop: { start: b, end: Math.max(b + bpb(), S.doc.loop ? S.doc.loop.end : b + 8 * bpb()) } })],
    ["Set loop end here", () => act("project_set", { loop: { start: S.doc.loop ? Math.min(S.doc.loop.start, b - bpb()) : 0, end: b } })],
    ["Clear loop", () => act("project_set", { loop: "off" })],
    [`Punch in here  (I at the playhead)`, () => setPunch("start", b)],
    [`Punch out here  (O at the playhead)`, () => setPunch("end", b)],
    ...(S.doc.loop ? [["Punch range = the loop region", () => quiet(act("project_set", { punch: { start: S.doc.loop.start, end: S.doc.loop.end } }))]] : []),
    ...(S.doc.punch ? [["Clear the punch range", () => quiet(act("project_set", { punch: "off" }))]] : []),
    ...S.doc.markers.map((m) => [`Remove marker "${m.name}"`, () => act("markers", { remove: [m.name] })]),
  ]);
});
function setPlayhead(b) {
  S.playhead = Math.max(0, b); $("#pos").textContent = fmtPos(S.playhead);
  if (liveMode()) {
    if (S.eng.st.playing && !S.eng.st.audition) { S.eng.st.beat = S.playhead; S.eng.at = performance.now(); api("live_seek", { beat: S.playhead }).then(liveState, (e) => toast(e.message)); }
  } else if (S.audio.playing) { stop(false); startPlayback(); }
  drawArrangement(); drawRoll(); if (S.tab === "tab") window.TTTab?.playhead();
}

// ---------------------------------------------------------------- piano roll
const roll = $("#roll"), rollWrap = $("#rollWrap"), rollRuler = $("#rollRuler"), velCv = $("#vel");
const KEYW = 64, KEY_LABEL_W = 26, VEL_H = 54, VEL_RANGE = VEL_H - 8;
const rollSpace = $("#rollSpace"), BLACKS = [1, 3, 6, 8, 10];
// The clip the editor shows and edits notes in: the picked one, else the one a picked track brought up (S.view)
function selClip() { const id = S.sel.clip || S.view; return id && S.doc ? findClip(id) : [null, null]; }
// bring the editor up on that clip, its notes in the middle
function focusRoll() {
  if (S.tab !== "roll") document.querySelector('#tabs button[data-tab="roll"]').click();
  shownClip = null; drawRoll();
}
let shownClip = null;  // the clip the roll was last centred on: another one is centred when it is first drawn
function sizeRoll(c) {
  const vw = rollWrap.clientWidth, vh = rollWrap.clientHeight;
  const W = Math.max(vw, Math.ceil(KEYW + (c.length + bpb()) * S.rollZoom)), H = 128 * S.rowH;
  roll.style.height = vh + "px";
  rollSpace.style.width = W + "px"; rollSpace.style.height = H + "px"; rollSpace.style.marginTop = -vh + "px";
  return [vw, vh];
}
function centreRoll(c) {
  const [vw, vh] = sizeRoll(c), ph = S.playhead - c.start, x = ph * S.rollZoom;
  let mid = 66;
  if (c.notes.length) { let lo = 127, hi = 0; for (const n of c.notes) { lo = Math.min(lo, n[0]); hi = Math.max(hi, n[0]); } mid = (lo + hi) / 2;
    if ((hi - lo + 2) * S.rowH > vh) mid = c.notes.reduce((a, n) => a + n[0], 0) / c.notes.length; }  // too wide a range to show: where most of it is
  rollWrap.scrollTop = (127.5 - mid) * S.rowH - vh / 2;
  rollWrap.scrollLeft = ph > 0 && ph < c.length && x > (vw - KEYW) * 0.8 ? x - (vw - KEYW) / 3 : 0;  // the playhead shows when it is in the clip
}
// z pixels a beat, keeping what is at px (from the left edge) there. The lowest shows the whole clip.
function setRollZoom(z, px = KEYW + (rollWrap.clientWidth - KEYW) / 2) {
  const [, c] = selClip(); if (c?.kind !== "midi") return;
  const beat = (rollWrap.scrollLeft + px - KEYW) / S.rollZoom;
  S.rollZoom = Math.min(400, Math.max(Math.min(8, (rollWrap.clientWidth - KEYW - 10) / c.length), z));
  sizeRoll(c); rollWrap.scrollLeft = beat * S.rollZoom - (px - KEYW); drawRoll();
}
function setRowH(h, py = rollWrap.clientHeight / 2) {
  const [, c] = selClip(); if (c?.kind !== "midi") return;
  const at = (rollWrap.scrollTop + py) / S.rowH;
  S.rowH = Math.min(30, Math.max(5, h)); sizeRoll(c); rollWrap.scrollTop = at * S.rowH - py; drawRoll();
}
// the whole clip and all its notes
function fitRoll() {
  const [, c] = selClip(); if (c?.kind !== "midi") return;
  S.rollZoom = Math.min(400, (rollWrap.clientWidth - KEYW - 10) / c.length);
  if (c.notes.length) { let lo = 127, hi = 0; for (const n of c.notes) { lo = Math.min(lo, n[0]); hi = Math.max(hi, n[0]); } S.rowH = Math.min(20, Math.max(5, rollWrap.clientHeight / (hi - lo + 4))); }
  centreRoll(c); rollWrap.scrollLeft = 0; drawRoll();
}
function drawRoll() {
  window.Desk?.head();
  if (S.tab !== "roll") return;
  const [t, c] = selClip();
  if (c?.kind === "audio") { shownClip = null; window.Wave?.draw(); return; }
  if (c?.kind !== "midi") { shownClip = null; return; }  // desk.js says what to do instead
  if (rollWrap.clientWidth < KEYW || rollWrap.clientHeight < 2) return;
  if (shownClip !== c.id) { shownClip = c.id; centreRoll(c); }
  const [vw, vh] = sizeRoll(c), g = fitCanvas(roll, vw, vh);
  // in the clip's own coordinates from here on; W and H are the edges that show, y0 and vh what shows of the height
  const sx = Math.round(rollWrap.scrollLeft), sy = Math.round(rollWrap.scrollTop), W = sx + vw, H = sy + vh;
  const pTop = Math.min(127, 127 - Math.floor(sy / S.rowH)), pBot = Math.max(0, 127 - Math.floor(H / S.rowH));
  g.translate(-sx, -sy);
  g.fillStyle = CV.bg; g.fillRect(sx, sy, vw, vh);
  for (let p = pBot; p <= pTop; p++) {
    const y = (127 - p) * S.rowH;
    g.fillStyle = BLACKS.includes(p % 12) ? "#10171d" : "#172028"; g.fillRect(sx, y, vw, S.rowH);
    g.fillStyle = p % 12 === 0 ? CV.phrase : "#0d1419"; g.fillRect(sx, y + S.rowH - 1, vw, 1);
  }
  const len = c.length, X = (b) => KEYW + b * S.rollZoom, b0 = Math.max(0, (sx) / S.rollZoom), b1 = (W - KEYW) / S.rollZoom;
  let step = S.snap > 0 && S.snap * S.rollZoom >= 6 ? S.snap : 0.25;
  while (step * S.rollZoom < 5 && step < 1) step *= 2;
  if (step * S.rollZoom >= 4) for (let k = Math.floor(b0 / step); k * step <= Math.min(b1, len + bpb()); k++) {
    const b = k * step, isBeat = Math.abs(b - Math.round(b)) < 1e-6;
    g.fillStyle = isBeat ? CV.bar : CV.beat; g.fillRect(Math.round(X(b)), sy, 1, vh);
  }
  const bars = barStep(bpb() * S.rollZoom, 7) * bpb();
  for (let beat = Math.ceil((c.start + b0) / bars) * bars; beat <= c.start + Math.min(b1, len + bpb()); beat += bars) {
    g.fillStyle = CV.phrase; g.fillRect(Math.round(X(beat - c.start)), sy, 1, vh);
  }
  if (X(len) < W) { g.fillStyle = "rgba(0,0,0,.4)"; g.fillRect(X(len), sy, W - X(len), vh); }
  const col = trackColor(t, S.doc.tracks.indexOf(t)), named = S.rowH >= 12;
  if (named) g.font = `600 ${Math.min(11, S.rowH - 3.5)}px ${MONO}`;
  c.notes.forEach((n, i) => {
    if (n[0] < pBot || n[0] > pTop || n[1] > b1 || n[1] + n[2] < b0 - KEYW / S.rollZoom) return;
    const y = (127 - n[0]) * S.rowH, sel = S.sel.notes.has(i), nw = Math.max(3, n[2] * S.rollZoom - 1), x = X(n[1]);
    rrect(g, x + 0.5, y + 1, nw, S.rowH - 2, Math.min(2.5, (S.rowH - 2) / 2));
    g.fillStyle = sel ? "#ffffff" : col; g.globalAlpha = sel ? 1 : 0.6 + 0.4 * n[3] / 127; g.fill(); g.globalAlpha = 1;
    g.strokeStyle = sel ? CV.marker : "rgba(0,0,0,.55)"; g.lineWidth = sel ? 1.5 : 1; g.stroke(); g.lineWidth = 1;
    if (!sel && S.rowH >= 9) { g.fillStyle = "rgba(255,255,255,.22)"; g.fillRect(x + 2, y + 2, Math.max(0, nw - 3), 1); }
    if (named && nw > 28) { g.fillStyle = "rgba(4,7,10,.78)"; g.fillText(noteName(n[0]), Math.max(x, sx + KEYW) + 4, y + S.rowH / 2 + 3.5, nw - 6); }
  });
  if (S.drag && S.drag.kind === "box") {
    const d = S.drag; g.strokeStyle = CV.marker; g.fillStyle = "rgba(255,178,36,.06)"; g.setLineDash([3, 3]);
    g.fillRect(Math.min(d.x0, d.x1), Math.min(d.y0, d.y1), Math.abs(d.x1 - d.x0), Math.abs(d.y1 - d.y0));
    g.strokeRect(Math.min(d.x0, d.x1), Math.min(d.y0, d.y1), Math.abs(d.x1 - d.x0), Math.abs(d.y1 - d.y0)); g.setLineDash([]);
  }
  const ph = S.playhead - c.start; if (ph >= 0 && ph <= len) { g.fillStyle = CV.play; g.fillRect(Math.round(X(ph)), sy, 1.25, vh); }
  // Keep the keyboard and octave labels visible when the clip scrolls horizontally.
  const under = !S.drag && rollKey != null ? rollKey : -1;  // the pitch the pointer is on, lit on the keyboard
  g.fillStyle = "#0b1117"; g.fillRect(sx, sy, KEYW, vh);
  for (let p = pBot; p <= pTop; p++) {
    const y = (127 - p) * S.rowH, black = BLACKS.includes(p % 12);
    const keyX = sx + KEY_LABEL_W, keyWidth = KEYW - KEY_LABEL_W - 1;
    g.fillStyle = p === under && !black ? col : "#d4d9dd"; g.fillRect(keyX, y, keyWidth, S.rowH - (black ? 0 : 0.5));
    if (black) {
      g.fillStyle = p === under ? col : "#20262c"; g.fillRect(keyX, y, keyWidth - 11, S.rowH - 0.5);
      g.fillStyle = "#3b454e"; g.fillRect(keyX, y, keyWidth - 11, 1);
    }
    if (p % 12 === 0 || p === under) { g.fillStyle = p === under ? "#ffffff" : CV.rulerTxt; g.font = `9px ${MONO}`; g.fillText(noteName(p), sx + 4, y + S.rowH / 2 + 3, KEY_LABEL_W - 6); }
  }
  g.fillStyle = CV.phrase; g.fillRect(sx + KEYW - 1, sy, 1, vh);
  drawRollRuler(c, S.rollZoom, rollWrap.scrollLeft, rollWrap.clientWidth);
  drawVel(c, col);
}
let rollKey = null;
// the bar scale over the roll (and over the waveform, desk.js): zoom in pixels a beat, sx how far it is scrolled
function drawRollRuler(c, zoom, sx, W) {
  const H = 29, g = fitCanvas(rollRuler, W, H);
  g.fillStyle = CV.ruler; g.fillRect(0, 0, W, H);
  g.fillStyle = CV.phrase; g.fillRect(0, H - 1, W, 1);
  if (W <= KEYW) return;
  g.save(); g.beginPath(); g.rect(KEYW, 0, W - KEYW, H); g.clip(); g.translate(KEYW, 0);
  drawBarScale(g, W - KEYW, H, zoom, c.start * zoom + sx);
  const px = Math.round((S.playhead - c.start) * zoom - sx);
  if (S.playhead >= c.start && S.playhead <= c.start + c.length) { g.fillStyle = CV.play; g.beginPath(); g.moveTo(px - 5.5, H - 10); g.lineTo(px + 6.5, H - 10); g.lineTo(px + 6.5, H - 6); g.lineTo(px + 0.5, H); g.lineTo(px - 5.5, H - 6); g.closePath(); g.fill(); }
  g.restore();
}
// a press or drag on it moves the playhead, as on the ruler over the tracks
rollRuler.addEventListener("pointerdown", (e) => {
  const [, c] = selClip(); if (!c || e.button) return;
  const to = (ev) => {
    const wave = c.kind === "audio", z = wave ? Wave.zoom() : S.rollZoom, sx = wave ? Wave.left() : rollWrap.scrollLeft;
    const b = c.start + (ev.clientX - rollRuler.getBoundingClientRect().left - KEYW + sx) / z;
    setPlayhead(Math.max(c.start, Math.min(c.start + c.length, ev.altKey ? b : snapB(b))));
  };
  e.preventDefault(); rollRuler.setPointerCapture(e.pointerId); to(e);
  rollRuler.onpointermove = to; rollRuler.onpointerup = rollRuler.onpointercancel = () => { rollRuler.onpointermove = rollRuler.onpointerup = rollRuler.onpointercancel = null; };
});
function drawVel(c, col) {
  const W = rollWrap.clientWidth, g = fitCanvas(velCv, W, VEL_H), sx = rollWrap.scrollLeft;
  g.fillStyle = CV.bg; g.fillRect(0, 0, W, VEL_H);
  g.fillStyle = CV.ruler; g.fillRect(0, 0, KEYW, VEL_H);
  g.fillStyle = CV.phrase; g.fillRect(0, 0, W, 1); g.fillRect(KEYW - 1, 0, 1, VEL_H);
  g.fillStyle = CV.bar; g.fillRect(KEYW, Math.round(VEL_H / 2), W, 1);
  g.fillStyle = CV.rulerTxt; g.font = `9px ${LEGEND}`; g.fillText("VELOCITY", 6, 14, KEYW - 12);
  if (!c) return;
  c.notes.forEach((n, i) => {
    const x = Math.round(KEYW + n[1] * S.rollZoom - sx); if (x < KEYW || x >= W) return;
    const h = Math.max(1, VEL_RANGE * n[3] / 127), sel = S.sel.notes.has(i);
    g.fillStyle = sel ? "#ffffff" : col; g.fillRect(x, VEL_H - h, 2, h); g.fillRect(x - 1, VEL_H - h, 4, 2);
  });
}
rollWrap.addEventListener("scroll", () => drawRoll());
rollWrap.addEventListener("wheel", (e) => {  // Ctrl: closer or further in time; Ctrl+Shift: taller or lower rows
  if (!e.ctrlKey) return; e.preventDefault();
  const r = rollWrap.getBoundingClientRect(), k = Math.exp(-(e.deltaY || e.deltaX) * 0.0014);
  if (e.shiftKey) setRowH(S.rowH * k, e.clientY - r.top); else setRollZoom(S.rollZoom * wheelZoom(e), Math.max(KEYW, e.clientX - r.left));
}, { passive: false });
function rollHit(e) {
  const r = rollWrap.getBoundingClientRect(), x = e.clientX - r.left + rollWrap.scrollLeft, y = e.clientY - r.top + rollWrap.scrollTop;
  const beat = (x - KEYW) / S.rollZoom, pitch = 127 - Math.floor(y / S.rowH);
  const [, c] = selClip(); let idx = -1, edge = false;
  if (c) for (let i = c.notes.length - 1; i >= 0; i--) {
    const n = c.notes[i];
    if (n[0] === pitch && beat >= n[1] && beat <= n[1] + n[2]) { idx = i; edge = (n[1] + n[2] - beat) * S.rollZoom < 6; break; }
  }
  return { x, y, beat, pitch, idx, edge, c };
}
// The roll's tools (tools.js has the palette): select (click picks, drag moves, the end resizes, a drag on empty
// space draws a box, double-click adds), draw (click adds, drag sets the length), erase (click or drag across),
// split (cuts the note there, on the grid), glue (joins a note to the next one of the same pitch).
function addNote(c, h) {
  const start = Math.max(0, floorB(h.beat + c.start) - c.start);  // on the song's grid, not the clip's
  c.notes.push([h.pitch, start, S.lastLen, 90]); S.sel.notes.clear(); S.sel.notes.add(c.notes.length - 1);
  return start;
}
roll.addEventListener("mousedown", (e) => {
  const h = rollHit(e); if (!h.c || e.button !== 0 || h.x < rollWrap.scrollLeft + KEYW) return;
  S.area = "roll";
  const tool = S.rollTool;
  if (tool === "erase") { S.drag = { kind: "nerase", moved: false }; eraseNote(h); return; }
  if (tool === "split" && h.idx >= 0) { splitNotes(h, e); return; }
  if (tool === "glue" && h.idx >= 0) { glueNote(h); return; }
  if (h.idx >= 0) {
    if (e.shiftKey || e.ctrlKey) { S.sel.notes.has(h.idx) ? S.sel.notes.delete(h.idx) : S.sel.notes.add(h.idx); drawRoll(); return; }
    if (!S.sel.notes.has(h.idx)) { S.sel.notes.clear(); S.sel.notes.add(h.idx); }
    S.lastLen = h.c.notes[h.idx][2];
    S.drag = { kind: h.edge ? "nresize" : "nmove", b0: h.beat, p0: h.pitch, orig: h.c.notes.map((n) => n.slice()), moved: false };
  } else if (tool === "draw" && !e.shiftKey && !e.ctrlKey) {
    const start = addNote(h.c, h);
    S.drag = { kind: "nresize", b0: start + S.lastLen, p0: h.pitch, orig: h.c.notes.map((n) => n.slice()), moved: true, created: true };
    scheduleSave();
  } else {
    const add = e.shiftKey || e.ctrlKey; if (!add) S.sel.notes.clear();
    S.drag = { kind: "box", x0: h.x, y0: h.y, x1: h.x, y1: h.y, base: new Set(add ? S.sel.notes : []) };
  }
  drawRoll();
});
function eraseNote(h) {
  const d = S.drag; if (h.idx < 0 || !h.c) return;
  h.c.notes.splice(h.idx, 1); S.sel.notes.clear(); d.moved = true; drawRoll();
}
function splitNotes(h, e) {
  const c = h.c, at = e.altKey ? h.beat : snapB(h.beat + c.start) - c.start, made = [];
  const which = S.sel.notes.has(h.idx) && S.sel.notes.size > 1 ? [...S.sel.notes] : [h.idx];
  for (const i of which) {
    const n = c.notes[i], cut = n && n[1] + 1e-6 < at && at < n[1] + n[2] - 1e-6 ? at : null;
    if (cut === null) continue;
    made.push([n[0], cut, n[1] + n[2] - cut, n[3]]); n[2] = cut - n[1];
  }
  if (!made.length) { toast("That is the note's edge: cut inside it (hold Alt to cut off the grid).", true); return; }
  c.notes.push(...made); S.sel.notes.clear(); scheduleSave(); drawRoll();
}
function glueNote(h) {
  const c = h.c, n = c.notes[h.idx]; let next = -1;
  c.notes.forEach((m, i) => { if (i !== h.idx && m[0] === n[0] && m[1] > n[1] + 1e-6 && (next < 0 || m[1] < c.notes[next][1])) next = i; });
  if (next < 0) { toast("No later note of the same pitch to glue it to.", true); return; }
  const m = c.notes[next]; n[2] = Math.max(n[1] + n[2], m[1] + m[2]) - n[1];
  c.notes.splice(next, 1); S.sel.notes.clear(); scheduleSave(); drawRoll();
}
function rollDrag(e) {
  const d = S.drag, h = rollHit(e), [, c] = selClip(); if (!c) return;
  if (d.kind === "box") {
    d.x1 = h.x; d.y1 = h.y;
    const b0 = (Math.min(d.x0, d.x1) - KEYW) / S.rollZoom, b1 = (Math.max(d.x0, d.x1) - KEYW) / S.rollZoom;
    const p1 = 127 - Math.floor(Math.min(d.y0, d.y1) / S.rowH), p0 = 127 - Math.floor(Math.max(d.y0, d.y1) / S.rowH);
    S.sel.notes = new Set(d.base || []); c.notes.forEach((n, i) => { if (n[0] >= p0 && n[0] <= p1 && n[1] + n[2] >= b0 && n[1] <= b1) S.sel.notes.add(i); });
    drawRoll(); return;
  }
  if (d.kind === "nerase") { eraseNote(h); return; }
  if (d.kind === "vel") { velDrag(e); return; }
  const db = h.beat - d.b0, dp = h.pitch - d.p0;
  if (Math.abs(db) * S.rollZoom > 2 || dp) d.moved = true;
  for (const i of S.sel.notes) {
    const o = d.orig[i], n = c.notes[i]; if (!o || !n) continue;
    if (d.kind === "nmove") { n[1] = Math.max(0, snapB(o[1] + db)); n[0] = Math.max(0, Math.min(127, o[0] + dp)); }
    else { n[2] = Math.max(S.snap > 0 ? S.snap / 2 : 0.0625, snapB(o[1] + o[2] + db) - o[1]); S.lastLen = n[2]; }
  }
  drawRoll();
}
function rollUp() { const d = S.drag; if (d && (d.moved || d.kind === "vel")) scheduleSave(); drawRoll(); }
roll.addEventListener("dblclick", (e) => {
  const h = rollHit(e); if (!h.c || h.x < rollWrap.scrollLeft + KEYW || S.rollTool !== "select") return;
  if (h.idx < 0) { addNote(h.c, h); scheduleSave(); drawRoll(); return; }  // double-click empty space: a note
  h.c.notes.splice(h.idx, 1); S.sel.notes.clear(); scheduleSave(); drawRoll();
});
roll.addEventListener("mousemove", (e) => {
  if (S.drag) return;
  const h = rollHit(e), key = h.c && h.pitch >= 0 && h.pitch < 128 ? h.pitch : null;
  roll.style.cursor = window.Tools?.rollCursor(h) || "";
  if (key !== rollKey) { rollKey = key; drawRoll(); }
});
roll.addEventListener("mouseleave", () => { if (rollKey !== null) { rollKey = null; if (!S.drag) drawRoll(); } });
velCv.addEventListener("mousedown", (e) => { const [, c] = selClip(); if (!c) return; S.drag = { kind: "vel" }; velDrag(e); });
function velDrag(e) {
  const [, c] = selClip(), r = velCv.getBoundingClientRect(), x = e.clientX - r.left + rollWrap.scrollLeft, y = e.clientY - r.top;
  const v = Math.max(1, Math.min(127, Math.round((VEL_H - y) / VEL_RANGE * 127))), beat = (x - KEYW) / S.rollZoom;
  const targets = S.sel.notes.size ? [...S.sel.notes] : c.notes.map((n, i) => i).filter((i) => Math.abs(c.notes[i][1] - beat) * S.rollZoom < 5);
  for (const i of targets) c.notes[i][3] = v;
  drawRoll();
}
// The clips whose notes changed and are not saved yet, each with the notes and length it was loaded with. They are
// saved a moment after the last change, also when another clip has been picked by then.
const SAVES = new Map();
function scheduleSave() {
  clearTimeout(S.pendingSave);
  const [, edited] = selClip();
  if (edited && SAVES.get(edited.id)?.c !== edited) SAVES.set(edited.id, { c: edited, base: S.base[edited.id] || [], len: S.baseLen?.[edited.id] });
  S.pendingSave = setTimeout(async () => {
    S.pendingSave = null; const list = [...SAVES.values()]; SAVES.clear();
    if (!list.length) return;
    // the server keeps notes in time order: the picked ones are found again by what they are, not where they were
    const [, c] = selClip(), keep = c?.notes ? [...S.sel.notes].map((i) => c.notes[i]).filter(Boolean).map((n) => n.slice()) : [], picked = S.sel.notes;
    try {
      for (const s of list) await api("clip_set", { clip: s.c.id, notes: s.c.notes, expect_notes: s.base, ...(s.c.length !== s.len ? { length: s.c.length } : {}) });
      await loadState();
      const [, now] = selClip();
      if (now && c && now.id === c.id && keep.length && S.sel.notes === picked) {
        S.sel.notes = new Set(keep.map((k) => now.notes.findIndex((n) => n[0] === k[0] && Math.abs(n[1] - k[1]) < 1e-3 && Math.abs(n[2] - k[2]) < 1e-3)).filter((i) => i >= 0));
        drawRoll();
      }
    } catch (e) { toast(e.message); if (e.conflict) await loadState(); }
  }, 350);
  drawArrangement();
}

// ---------------------------------------------------------------- keyboard
document.addEventListener("keydown", (e) => {
  const at = document.activeElement, slider = at.tagName === "INPUT" && at.type === "range", field = ["INPUT", "TEXTAREA", "SELECT"].includes(at.tagName);
  // undo and redo in every room that edits the song. A slider has no undo of its own; it lets go so the room can redraw.
  const step = e.ctrlKey && { z: "undo", y: "redo" }[e.key.toLowerCase()];
  if (step && (!field || slider) && ["desk", "mix", "cables"].includes(document.body.dataset.room)) {
    e.preventDefault(); if (slider) at.blur();
    quiet(act(step)); return;
  }
  if (field) return;
  const [, c] = selClip();
  if (e.code === "Space") { e.preventDefault(); isPlaying() ? stop(false) : play(); return; }
  // Escape lets the picked tracks go, when it is not closing something else
  if (e.key === "Escape" && !e.defaultPrevented && ["desk", "mix"].includes(document.body.dataset.room) && $("#modal").classList.contains("hidden")
    && $("#menu").classList.contains("hidden")) { clearTrackSel(document.body.dataset.room); return; }
  if (document.body.dataset.room !== "desk") return;  // editing keys belong to the desk
  if (S.tab === "roll" && c && c.kind === "midi") {
    if (e.ctrlKey && e.key.toLowerCase() === "a") { e.preventDefault(); c.notes.forEach((n, i) => S.sel.notes.add(i)); drawRoll(); return; }
    if (S.sel.notes.size && (e.key === "Delete" || e.key === "Backspace")) {
      c.notes = c.notes.filter((n, i) => !S.sel.notes.has(i)); S.sel.notes.clear(); scheduleSave(); drawRoll(); return;
    }
    const moves = { ArrowUp: [0, e.shiftKey ? 12 : 1], ArrowDown: [0, e.shiftKey ? -12 : -1], ArrowLeft: [-(S.snap || 0.25), 0], ArrowRight: [S.snap || 0.25, 0] };
    if (S.sel.notes.size && moves[e.key]) {
      e.preventDefault(); const [db, dp] = moves[e.key];
      for (const i of S.sel.notes) { const n = c.notes[i]; n[1] = Math.max(0, n[1] + db); n[0] = Math.max(0, Math.min(127, n[0] + dp)); }
      scheduleSave(); drawRoll(); return;
    }
    if (e.ctrlKey && e.key.toLowerCase() === "d" && S.sel.notes.size) {
      e.preventDefault(); const sel = [...S.sel.notes].map((i) => c.notes[i]);
      const span = Math.max(...sel.map((n) => n[1] + n[2])) - Math.min(...sel.map((n) => n[1]));
      const add = sel.map((n) => [n[0], n[1] + span, n[2], n[3]]); S.sel.notes.clear();
      add.forEach((n) => { c.notes.push(n); S.sel.notes.add(c.notes.length - 1); }); scheduleSave(); drawRoll(); return;
    }
  }
  const ids = pickedClips();
  if (ids.length && !S.sel.notes.size && e.key === "Delete") quiet(act("clip_edit", { clip: one(ids), op: "delete" }));
  if (ids.length && e.ctrlKey && e.key.toLowerCase() === "d" && !S.sel.notes.size) { e.preventDefault(); quiet(act("clip_edit", { clip: one(ids), op: "duplicate" })); }
});

// ---------------------------------------------------------------- the control room
// What you listen through: dim, mono and the monitor level (the MIX room's keys). It changes what you hear, on LIVE
// (the engine) and when a render plays here, never the mix or a file. The desk's own meters read before it.
const MON = {
  dim: false, mono: false, db: 0, at: 0, gain: null, taps: null,
  into(ctx) {  // where a render plays into: the meters' taps, then level and mono, then the speakers
    if (!MON.gain) {
      const inp = ctx.createGain(), split = ctx.createChannelSplitter(2);
      MON.gain = ctx.createGain(); MON.gain.channelCountMode = "explicit"; MON.gain.channelInterpretation = "speakers";
      MON.taps = [0, 1].map((c) => { const a = ctx.createAnalyser(); a.fftSize = 2048; split.connect(a, c); return a; });
      inp.channelCount = 2; inp.channelCountMode = "explicit"; inp.connect(split); inp.connect(MON.gain); MON.gain.connect(ctx.destination); MON.inp = inp;
    }
    MON.apply(); return MON.inp;
  },
  apply() {
    if (!MON.gain) return;
    MON.gain.channelCount = MON.mono ? 1 : 2;  // one channel: left and right at half each, on both speakers
    MON.gain.gain.setTargetAtTime(Math.pow(10, (MON.db + (MON.dim ? -20 : 0)) / 20), MON.gain.context.currentTime, 0.015);
  },
  set(what) {
    Object.assign(MON, what); MON.at = performance.now(); MON.apply();
    clearTimeout(MON.tm); MON.tm = setTimeout(() => api("live_monitor", { dim: MON.dim, mono: MON.mono, db: MON.db }, null).catch(() => {}), 40);
  },
  read(st) { if (st && st.monitor && performance.now() - MON.at > 1500) { const m = st.monitor; if (m.dim !== MON.dim || m.mono !== MON.mono || m.db !== MON.db) { Object.assign(MON, m); MON.apply(); } } },
  // what plays here right now, as the engine reports it: {pk: [l, r], stereo: [rms l, rms r, correlation]}
  levels() {
    if (!S.audio.playing || !MON.taps) return null;
    const x = MON.taps.map((a) => { const b = new Float32Array(a.fftSize); a.getFloatTimeDomainData(b); return b; });
    let ll = 0, rr = 0, lr = 0; const pk = [0, 0];
    for (let i = 0; i < x[0].length; i++) { const l = x[0][i], r = x[1][i]; ll += l * l; rr += r * r; lr += l * r; pk[0] = Math.max(pk[0], Math.abs(l)); pk[1] = Math.max(pk[1], Math.abs(r)); }
    const n = x[0].length;
    return { pk, stereo: [Math.sqrt(ll / n), Math.sqrt(rr / n), ll * rr > 1e-12 ? lr / Math.sqrt(ll * rr) : 0] };
  },
};

// ---------------------------------------------------------------- transport (Web Audio)
async function play() {
  if (!S.doc || S.busy) return;
  if (liveMode()) return livePlay();
  window.Studio?.hush();
  try {
    if (S.audio.version !== S.version || !S.audio.buf) {
      S.busy = true; status("rendering…", "busy");
      const rep = await api("preview");
      S.lastRender = rep; S.busy = false;
      const file = rep.files[0];
      S.audio.ctx = S.audio.ctx || new AudioContext();
      const data = await (await fetch("/api/audio?file=" + encodeURIComponent(file) + "&t=" + Date.now())).arrayBuffer();
      S.audio.buf = await S.audio.ctx.decodeAudioData(data); S.audio.version = S.version; S.audio.rev = S.doc.rev; audioTag();
      status(rep.warnings.length ? `${rep.warnings.length} warning(s) - see Render report` : "", rep.warnings.length ? "busy" : "");
      if (S.tab === "report") renderPanel();
    }
    startPlayback();
  } catch (e) { S.busy = false; toast(e.message); status("render failed", "err"); }
}
function startPlayback() {
  const a = S.audio, ctx = a.ctx; if (!a.buf) return;
  if (ctx.state === "suspended") ctx.resume();
  const src = ctx.createBufferSource(); src.buffer = a.buf; src.connect(MON.into(ctx));
  let off = beatToSec(S.playhead);
  if (S.loopOn && S.doc.loop) {
    src.loop = true; src.loopStart = beatToSec(S.doc.loop.start); src.loopEnd = beatToSec(S.doc.loop.end);
    if (off < src.loopStart || off >= src.loopEnd) off = src.loopStart;
  }
  if (off >= a.buf.duration) off = 0;
  src.start(0, off); a.src = src; a.start = ctx.currentTime; a.offset = off; a.playing = true;
  src.onended = () => { if (a.src === src) { a.playing = false; $("#playBtn").classList.remove("on"); } };
  $("#playBtn").classList.add("on"); tick();
}
function stop(rewind) {
  const a = S.audio; if (a.src) { try { a.src.stop(); } catch { /* already stopped */ } a.src = null; }
  a.playing = false; $("#playBtn").classList.remove("on");
  const L = S.eng;
  if (liveMode()) {
    if (L.busy) L.stopAfter = true;  // a live_play still in flight: stop once it lands
    else if (L.st.on && L.st.playing) {
      L.st.playing = false; L.hold = true;
      api("live_stop").then((s) => { L.hold = false; liveState(s); window.Tracking?.stopped(s); }, (e) => { L.hold = false; toast(e.message); });
    }
  }
  if (rewind) setPlayhead(0);
}
function tick() {
  const a = S.audio; if (!a.playing) return;
  let t = a.offset + (a.ctx.currentTime - a.start);
  if (a.src && a.src.loop) { const ls = a.src.loopStart, le = a.src.loopEnd; if (t >= le) t = ls + ((t - ls) % (le - ls)); }
  showPlayhead(secToBeat(t));
  requestAnimationFrame(tick);
}
function showPlayhead(b) {
  S.playhead = b; $("#pos").textContent = fmtPos(b);
  const x = b * S.zoom;
  if (x > lanesWrap.scrollLeft + lanesWrap.clientWidth - 40) lanesWrap.scrollLeft = x - 80;
  rollFollows(b);
  drawArrangement(); if (S.tab === "roll") drawRoll(); else if (S.tab === "tab") window.TTTab?.playhead();
}
// While it plays the editor goes along: to the track's next clip when it only shows one (none picked), and a page
// further when the playhead runs off its right edge.
function rollFollows(b) {
  if (S.tab !== "roll" || S.drag || S.pendingSave) return;
  let [t, c] = selClip(); if (!c) return;
  if (!S.sel.clip && !S.sel.notes.size && (b < c.start || b >= c.start + c.length)) {
    const next = t.clips.find((x) => !x.muted && b >= x.start && b < x.start + x.length);
    if (next) { S.view = next.id; c = next; }
  }
  if (c.kind !== "midi" || shownClip !== c.id || b < c.start || b >= c.start + c.length) return;
  const x = (b - c.start) * S.rollZoom - rollWrap.scrollLeft, w = rollWrap.clientWidth - KEYW;
  if (x > w - 24 && x < w + 40) rollWrap.scrollLeft += x - 40;
}

// ---------------------------------------------------------------- transport (LIVE engine)
// LIVE drives the server's real-time engine instead of playing a render; /api/live streams its state.
const liveMode = () => S.eng.on && !!(S.eng.st && S.eng.st.available);
// a gear audition (gear.js) plays on the same engine: it is not the Desk's playback
const isPlaying = () => liveMode() ? !!S.eng.st.playing && !S.eng.st.audition : S.audio.playing;
async function livePlay() {
  const L = S.eng; if (L.busy || !S.doc) return;
  window.Studio?.hush();
  const wasOn = L.st.on; L.busy = true; L.stopAfter = false; L.hold = false; audioTag();
  if (!wasOn) status("starting the live engine…", "busy");
  try {
    const st = await api("live_play", { beat: S.playhead, loop: S.loopOn && !!S.doc.loop, take: S.take || null });
    status(""); L.busy = false; liveState(st);
    const w = st.warnings || []; if (!wasOn && w.length) toast(`${w.length} engine warning(s): ${w[0]}`);
    if (L.stopAfter) { L.stopAfter = false; stop(false); }
  } catch (e) { L.busy = false; toast(e.message); status("live engine failed", "err"); audioTag(); }
}
function liveState(st) {
  if (!st) return;
  const L = S.eng, flip = !!(L.st && L.st.available) !== !!st.available;
  L.st = st; L.at = performance.now(); MON.read(st);
  // the LIVE key stays where it is; without an engine it is greyed out and says why
  $("#liveBtn").disabled = !st.available; $("#liveBtn").classList.toggle("on", L.on && !!st.available);
  $("#liveBtn").title = st.available ? "LIVE: play through the real-time engine (your plugins, as you edit) instead of a rendered preview"
    : "LIVE is not available: the real-time engine is not built or could not start" + (st.error ? ` (${st.error})` : "");
  if (L.hold) st.playing = false;  // frames sent before our live_stop landed
  if (flip) renderAll();
  window.Tracking?.sync(); window.Picture?.guideSync();
  if (!liveMode()) return;
  $("#playBtn").classList.toggle("on", (!!st.playing && !st.audition) || L.busy);
  audioTag(); window.TTConsole?.meters(); window.Desk?.meters();
  if (st.playing && !st.audition && !L.raf) L.raf = requestAnimationFrame(liveTick);
}
function liveTick() {
  const L = S.eng, st = L.st; L.raf = 0;
  if (!liveMode() || !st.playing || st.audition || !S.doc) return;
  let b = secToBeat(beatToSec(st.beat || 0) + (performance.now() - L.at) / 1000);
  const lp = S.doc.loop;
  if (st.looping && lp && lp.end > lp.start && b >= lp.end) b = lp.start + ((b - lp.start) % (lp.end - lp.start));
  showPlayhead(Math.max(0, b));  // a count-in runs before the start
  L.raf = requestAnimationFrame(liveTick);
}
function liveTag(el, what) {
  const L = S.eng, st = L.st, d = st.device;
  el.title = (st.on && d ? `${d.name} · ${d.sr} Hz · ${d.block} samples · CPU ${Math.round((st.cpu || 0) * 100)}% · ${st.dropouts || 0} dropout(s)\n` : "")
    + (st.on && d && d.converted ? `The project is ${d.rate} Hz and this output cannot run at that rate: playback is converted to ${d.sr} Hz.\n` : "")
    + (st.error ? st.error + "\n" : "") + "Live is the raw mix: no loudness normalisation or limiter, unlike an export."
    + (st.on ? "\nClick: choose the audio device to play through and record from." : "")
    + (st.warm ? "\nThe engine is loaded and waiting: play starts at once. It does not hold the audio interface until then." : "");
  const cut = (s) => s.length > 40 ? s.slice(0, 39) + "…" : s;
  const [text, cls] = st.loading || L.busy ? ["LIVE · LOADING", "tag stale"] : st.error ? ["LIVE · " + cut(st.error), "tag bad"]
    : st.recording ? [what + "LIVE · REC", "tag bad"] : st.audition ? ["LIVE · GEAR AUDITION", "tag cy"]
    : st.on ? [what + "LIVE · " + (d ? d.type : "?"), "tag cy"] : ["LIVE · READY", "tag"];
  el.textContent = text; el.className = cls + (st.on ? " pick" : "");  // pick: a click opens the device menu (tracking.js)
}
const peakPct = (p) => p > 0 ? Math.max(0, Math.min(100, (20 * Math.log10(p) + 60) / 60 * 100)) : 0;
// A fader, pan or send being dragged on LIVE is heard at once (live_mix: the engine moves it without a reload);
// letting go saves it as before. One call in flight at a time, carrying the latest value of each control.
const LM = { want: new Map(), busy: false };
const AUTO_TIP = "This track's volume is automated: the fader moves the whole curve up or down.";
function liveMix(id, what, take = S.take || null) {
  const st = S.eng.st; if (!liveMode() || !st || !st.on) return;
  const key = `${take}|${id}|${"fx" in what ? "fx" + what.fx : what.to || ("pan" in what ? "pan" : "db")}`, last = LM.want.get(key);
  if (last && what.params) what = { ...what, params: { ...last.ch.params, ...what.params } };  // two settings of one effect: both go
  LM.want.set(key, { take, ch: { id, ...what } });
  if (!LM.busy) liveMixSend();
}
async function liveMixSend() {
  LM.busy = true;
  try {
    while (LM.want.size) {
      const take = LM.want.values().next().value.take, chs = [];
      for (const [k, v] of LM.want) if (v.take === take) { chs.push(v.ch); LM.want.delete(k); }
      await api("live_mix", { changes: chs, take }, null).catch(() => {});  // the drag still saves on release
    }
  } finally { LM.busy = false; }
}
const liveES = new EventSource("/api/live");
liveES.onmessage = (m) => { try { liveState(JSON.parse(m.data)); } catch { /* bad frame */ } };

// ---------------------------------------------------------------- panels
function renderPanel() {
  if (S.tab === "mixer") window.TTMix?.refresh();
  else if (S.tab === "inspector") renderInspector();
  else if (S.tab === "report") renderReport();
  else if (S.tab === "brief") renderBrief();
  else if (S.tab === "tab") window.TTTab?.render();
}
async function openLiveWindow(track, slot) {
  status("opening the plugin window…", "busy");
  try { const r = await api("live_window", { track, slot, take: S.take || null }); status(""); if (r && r.opened === false) toast("The plugin window did not open."); }
  catch (e) { status(""); toast(e.message); }
}
const fxLabel = (f) => (f.patch ? `${f.name} · ${f.patch}` : f.name) +
  (f.sidechain ? ` ← ${(S.doc.tracks.find((x) => x.id === f.sidechain) || { name: "?" }).name}` : "");
const canSidechain = (f) => f.type === "vst3" || (f.type === "builtin" && ["compressor", "gate"].includes(f.name));
async function ensureLibrary(force = false) {
  if (!S.library || force) {
    [S.library, S.catalog, S.sfz] = await Promise.all([api("library_status"), api("synths_list", { old: true }), api("sfz_list")]);
  }
}
function paramRows(defs, values, prefix) {
  return `<div class="params">${Object.entries(defs).map(([k, def]) => {
    const v = values && k in values ? values[k] : def;
    const span = Math.abs(def) > 0 ? Math.abs(def) * 4 : 1, step = Math.abs(def) >= 100 ? 1 : Math.abs(def) >= 1 ? 0.01 : 0.001;
    const min = def < 0 ? def * 3 : 0, max = def < 0 ? -def * 1 + 12 : Math.max(span, 1);
    return `<label class="param"><span title="${k}">${k}</span><input type="range" min="${min}" max="${max}" step="${step}" value="${v}" data-p="${prefix}${k}"><input type="number" step="${step}" value="${v}" data-pn="${prefix}${k}"></label>`;
  }).join("")}</div>`;
}
async function renderInspector() {
  const box = $("#inspector");
  const t = S.doc && S.doc.tracks.find((x) => x.id === S.sel.track);
  if (!t) { box.innerHTML = `<div class="empty">Select a track (click its header).</div>`; return; }
  await ensureLibrary();
  const inst = t.instrument;
  const kit = t.kind === "output" && t.feed ? S.doc.tracks.find((k) => k.id === (t.feed.id || t.feed.track)) : null;
  const oldDrums = inst && inst.type === "synth" && inst.name === "drums";
  const synthDef = inst && inst.type === "synth" && S.catalog.synths[inst.name];
  const DRUM_DIALS = { tune: [-12, 12, 0], decay: [.2, 3, 1], tone: [-1, 1, 0], punch: [-1, 1, 0], drive: [0, 1, 0], room: [0, 1, 0], level: [-40, 12, 0], pan: [-1, 1, 0] };
  const outs = S.doc.tracks.filter((x) => x.kind === "bus" && x.id !== t.id);
  const liveOk = !!(S.eng.st && S.eng.st.available);
  // The track's strip on the left, then its signal chain left to right: the instrument, each insert, an empty slot.
  const color = PALETTE[S.doc.tracks.indexOf(t) % PALETTE.length];
  const TYPE = { synth: "BUILT-IN SYNTH", vst3: "VST3", sfz: "SFZ", builtin: "BUILT-IN", patch: "SAVED SOUND", kit: "DRUM KIT", drum: "DRUM SOUND" };
  box.innerHTML = `<div class="insp">
  <aside class="inspStrip" style="--tc:${color}">
    <div class="inspName"><b>${esc(t.name)}</b><span class="legend">${t.kind === "midi" ? "INSTRUMENT" : esc(t.kind.toUpperCase())} TRACK</span></div>
    <label class="fld"><span>Role</span><input id="roleIn" value="${esc(t.role || "")}" placeholder="violin, bass, pad…"></label>
    <label class="fld"><span>Layer</span><input id="layerIn" value="${esc(t.layer || "")}" placeholder="base, combat…"></label>
    <label class="fld"><span>Output</span><select id="outSel"><option value="master">Master</option>${outs.map((b) => `<option value="${esc(b.id)}" ${t.output === b.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select></label>
  </aside>
  <div class="chain">
    ${t.kind === "midi" ? `<section class="dev inst ${inst ? "" : "empty"}">
      <header><span class="lamp ${inst ? "green" : ""}"></span><div class="dvT"><span class="legend">${inst ? TYPE[inst.patch ? "patch" : inst.type] || esc(inst.type) : "NO INSTRUMENT"}</span>
        <b title="${inst ? esc(instLabel(inst)) : ""}">${inst ? esc(instLabel(inst)) : "Empty"}</b></div></header>
      ${synthDef ? `<p class="dvD">${esc(synthDef.description)}</p>` : ""}
      ${inst && inst.type === "kit" ? `<p class="dvD">Swap any piece for another sound, or for the same piece of another kit, and turn its dials.</p>` : ""}
      ${oldDrums ? `<p class="dvD">The old drum machine. This song keeps it until you choose one of the drum kits.</p>` : ""}
      <div class="dvK">${inst && (inst.type === "kit" || oldDrums) ? `<button class="key go" id="kitBtn">${oldDrums ? "CHOOSE A KIT" : "EDIT KIT"}</button>` : ""}<button class="key" id="chooseInst">${inst ? "CHANGE" : "CHOOSE"}</button><button class="key" id="audBtn" ${inst ? "" : "disabled"}>▶ HEAR</button>
        ${canSplit(t) ? `<button class="key" id="splitBtn" title="${kitPieces(t).length ? "Remove the tracks of the pieces: the whole kit plays on this track again" : "Kick, snare, hats and so on each get a mixer track of their own. The notes stay here"}">${kitPieces(t).length ? "ONE TRACK" : "SPLIT"}</button>` : ""}
        ${inst && inst.type === "vst3" ? `<button class="key" id="capBtn" title="Opens the plugin window on this computer: pick a sound, close the window, and it is saved as a sound you can reuse">PICK SOUND</button>` : ""}
        ${inst && inst.type === "vst3" && liveOk ? `<button class="key" data-win="inst" title="Open this plugin's window in the live engine">WINDOW</button>` : ""}</div>
      ${synthDef ? `<div class="dvP">${paramRows(synthDef.params, inst.params, "i:")}</div>` : ""}
      ${inst && inst.type === "drum" ? `<div class="dvP"><div class="params">${Object.entries(DRUM_DIALS).map(([k, [lo, hi, def]]) => { const v = (inst.params || {})[k] ?? def, st = hi > 3 ? .5 : .05;
        return `<label class="param"><span>${k}</span><input type="range" min="${lo}" max="${hi}" step="${st}" value="${v}" data-p="i:${k}"><input type="number" min="${lo}" max="${hi}" step="${st}" value="${v}" data-pn="i:${k}"></label>`; }).join("")}</div></div>` : ""}
    </section><span class="wire"></span>` : ""}
    ${kit ? `<section class="dev inst"><header><span class="lamp green"></span><div class="dvT"><span class="legend">PIECE OF A KIT</span><b>${esc(t.feed.group || "Output")} of ${esc(kit.name)}</b></div></header>
      <p class="dvD">Its notes are on ${esc(kit.name)}. Level, pan, effects and sends set here change only this piece.</p>
      <div class="dvK">${kit.instrument && kit.instrument.type === "kit" ? `<button class="key go" id="kitBtn">EDIT KIT</button>` : ""}<button class="key" id="toKit">SHOW ${esc(kit.name.toUpperCase())}</button></div></section><span class="wire"></span>` : ""}
    ${(t.fx || []).map((f, i) => {
      const def = f.type === "builtin" && S.catalog.effects[f.name];
      return `<section class="dev ${f.bypass ? "off" : ""}">
        <header><button class="pwr ${f.bypass ? "" : "on"}" data-byp="${i}" title="${f.bypass ? "Turn on" : "Bypass"}"></button>
          <div class="dvT"><span class="legend">INSERT ${i + 1} · ${def ? "BUILT-IN" : esc(f.type.toUpperCase())}</span><b title="${esc(fxLabel(f))}">${esc(fxLabel(f))}</b></div>
          <button class="mini danger" data-del="${i}" title="Remove this effect">×</button></header>
        ${def ? `<p class="dvD">${esc(def.description)}</p>` : ""}
        ${f.type === "vst3" ? `<div class="dvK"><button class="key" data-vp="${i}">PARAMETERS</button>${liveOk ? `<button class="key" data-win="${i}" title="Open this plugin's window in the live engine">WINDOW</button>` : ""}</div>` : ""}
        ${canSidechain(f) ? `<label class="fld" title="Another track's sound drives this effect's detector (ducking). Plugins without a sidechain input refuse."><span>Sidechain</span>
          <select data-sc="${i}"><option value="">none</option>${S.doc.tracks.filter((x) => x.kind !== "bus" && x.id !== t.id)
            .map((x) => `<option value="${esc(x.id)}" ${f.sidechain === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>` : ""}
        ${def ? `<div class="dvP">${paramRows(def.params, f.params, `f${i}:`)}</div>` : ""}
      </section><span class="wire"></span>`;
    }).join("")}
    <button class="dev add" id="addFx" title="Add an effect after the last one"><b>+</b><span class="legend">ADD EFFECT</span></button>
  </div></div>`;
  const on = (sel, ev, fn) => { const el = box.querySelector(sel); if (el) el[ev] = fn; };
  on("#chooseInst", "onclick", () => openDevicePicker(true, (dev) => act("track_update", { track: t.id, instrument: dev }), null, inst ? devString(inst) : null));
  on("#kitBtn", "onclick", () => DrumKit.open(kit ? kit.id : t.id));
  on("#splitBtn", "onclick", () => splitKit(t, !kitPieces(t).length));
  on("#toKit", "onclick", () => { pickTrack(kit.id); revealLane(kit.id); });
  on("#audBtn", "onclick", async () => {
    status("auditioning…", "busy");
    try { const r = await api("audition", { instrument: inst.type === "kit" || inst.type === "drum" ? { type: inst.type, name: inst.name, params: inst.params || {} } : devString(inst) }); status(""); playFile(r.file); if (r.silent) toast("Audition was silent - the instrument has no sound loaded"); }
    catch (e) { toast(e.message); status("", ""); }
  });
  on("#capBtn", "onclick", () => openCapture(t));
  on("#roleIn", "onchange", (e) => act("track_update", { track: t.id, role: e.target.value }));
  on("#layerIn", "onchange", (e) => act("track_update", { track: t.id, layer: e.target.value }));
  on("#outSel", "onchange", (e) => act("track_update", { track: t.id, output: e.target.value }));
  on("#addFx", "onclick", () => openDevicePicker(false, (dev) => act("fx_add", { track: t.id, device: dev })));
  box.querySelectorAll("[data-byp]").forEach((b) => b.onclick = () => act("fx_update", { track: t.id, index: +b.dataset.byp, bypass: !t.fx[+b.dataset.byp].bypass }));
  box.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => act("fx_remove", { track: t.id, index: +b.dataset.del }));
  box.querySelectorAll("[data-vp]").forEach((b) => b.onclick = () => openVstParams(t, +b.dataset.vp));
  box.querySelectorAll("[data-win]").forEach((b) => b.onclick = () => openLiveWindow(t.id, b.dataset.win === "inst" ? "inst" : +b.dataset.win));
  box.querySelectorAll("[data-sc]").forEach((s) => s.onchange = () => act("fx_update", { track: t.id, index: +s.dataset.sc, sidechain: s.value }));
  const commit = (key, val) => {
    const [where, name] = key.split(":");
    if (where === "i") act("track_update", { track: t.id, instrument_params: { [name]: val } });
    else act("fx_update", { track: t.id, index: +where.slice(1), params: { [name]: val } });
  };
  box.querySelectorAll("[data-p]").forEach((r) => {
    const num = box.querySelector(`[data-pn="${r.dataset.p}"]`);
    r.oninput = () => num.value = r.value; r.onchange = () => commit(r.dataset.p, +r.value);
    num.onchange = () => { r.value = num.value; commit(r.dataset.p, +num.value); };
  });
}
const devString = (d) => d.patch ? `patch:${d.patch}` : `${d.type}:${d.name}`;
function playFile(file) {
  const a = new Audio("/api/audio?file=" + encodeURIComponent(file) + "&t=" + Date.now()); a.play();
}

function renderReport() {
  const box = $("#report"), r = S.lastRender;
  if (!r) { box.innerHTML = `<div class="empty">No render yet. Press Play or Export.</div>`; return; }
  const m = r.mix || {}, b = m.bands_pct || {};
  const maxB = Math.max(1, ...Object.values(b));
  box.innerHTML = `
  <div class="card"><h3>Mix</h3><table class="kv">
    <tr><td>Loudness</td><td><b>${m.lufs} LUFS</b> (normalised ${r.normalize_gain_db >= 0 ? "+" : ""}${r.normalize_gain_db} dB)</td></tr>
    <tr><td>True peak</td><td>${m.true_peak_dbtp} dBTP${S.doc && m.true_peak_dbtp > S.doc.master.ceiling_db + 0.05 ? ` <span class="warn">over your ${S.doc.master.ceiling_db} dB ceiling: render again</span>` : ""} · limiter ${r.limiter_max_reduction_db} dB</td></tr>
    <tr><td>Duration</td><td>${m.duration_s} s · ${r.loop_mode === "off" ? "one-shot" : r.loop_mode}${r.loop_seam ? ` · seam jump ${r.loop_seam.sample_jump}` : ""}</td></tr>
    <tr><td>Stereo correlation</td><td>${m.stereo_correlation}</td></tr></table>
    <div class="bars">${Object.entries(b).map(([k, v]) => `<div style="height:${(v / maxB) * 100}%" title="${k}: ${v}%"><span>${k.replace("_", "-")}<br>${v}%</span></div>`).join("")}</div><br>
  </div>
  <div class="card"><h3>Warnings</h3>${r.warnings.length ? `<ul class="tight">${r.warnings.map((w) => `<li class="warn">${esc(w)}</li>`).join("")}</ul>` : `<span class="ok">None</span>`}</div>
  <div class="card"><h3>Tracks</h3><table class="kv">${Object.entries(r.tracks).map(([n, s]) => `<tr><td>${esc(n)}</td><td>peak ${s.peak_dbfs} dBFS</td><td>rms ${s.rms_dbfs} dBFS</td><td class="muted">${s.render}</td></tr>`).join("")}</table></div>
  <div class="card"><h3>Files</h3>${r.files.map((f) => `<div>${/\.(wav|ogg|flac|mp3)$/i.test(f) ? `<button class="small" data-play="${esc(f)}">▶</button>` : ""} ${esc(f)}</div>`).join("")}</div>`;
  box.querySelectorAll("[data-play]").forEach((b) => b.onclick = () => playFile(b.dataset.play));
}

function renderBrief() {
  const box = $("#brief"); if (!S.doc) { box.innerHTML = ""; return; }
  const br = S.doc.brief || {}, keys = Array.from(new Set(["genre", "style", "mood", "use", "game", "length", "size", "references", "arrangement", "notes", ...Object.keys(br)])).filter((k) => !["stills", "reference_tracks", "reference_file", "style2"].includes(k));
  // size: how big the cast starts (the crew may still grow it); length: seconds or m:ss
  const sizeSel = `<select data-b="size" title="How big the cast starts. The crew may still add parts the music calls for.">${["", "small", "medium", "full"].map((v) => `<option value="${v}"${(br.size || "") === v ? " selected" : ""}>${v || "auto (from the cue)"}</option>`).join("")}</select>`;
  // screenshots kept as mood references (picture(file=<image>)): shown, not typed into
  const still = (s, i) => `/api/picture?kind=still&n=${i}${S.take ? "&take=" + encodeURIComponent(S.take) : ""}&v=${encodeURIComponent(s.file || "")}`;
  const stills = (br.stills || []).map((s, i) => `<figure><a href="${still(s, i)}" target="_blank" rel="noopener" title="Open the full image"><img loading="lazy" src="${still(s, i)}" alt="${esc(s.note || s.file || "")}"></a><figcaption>${esc(s.note || String(s.file || "").split("/").pop())}<button class="mini" data-still-rm="${i + 1}" title="Take this screenshot out of the brief">×</button></figcaption></figure>`).join("");
  box.innerHTML = `<div class="card"><h3>Brief (what the music is for)</h3><div class="grid2">
    ${keys.map((k) => `<span>${esc(k)}</span>${k === "style" ? StylePick.html("briefStyle") : k === "size" ? sizeSel : k === "notes" || k === "arrangement" ? `<textarea data-b="${k}" rows="3">${esc(br[k] || "")}</textarea>` : `<input data-b="${k}"${k === "length" ? ' placeholder="e.g. 2:30 or 90"' : ""} value="${esc(typeof br[k] === "string" ? br[k] : br[k] == null ? "" : JSON.stringify(br[k]))}">`}`).join("")}
  </div></div>
  ${stills ? `<div class="card"><h3>Stills (screenshots for the mood)</h3><div class="stillsB">${stills}</div></div>` : ""}
  ${window.Refs ? Refs.html() : ""}
  <div class="card"><h3>Delivery</h3><div class="grid2">
    <span>Loop region</span><span>${S.doc.loop ? `${fmtPos(S.doc.loop.start)} → ${fmtPos(S.doc.loop.end)}` : "none (shift-drag on the ruler to set)"}</span>
    <span>Target loudness</span><input id="lufsIn" type="number" step="0.5" value="${S.doc.master.target_lufs}">
    <span>Peak ceiling dB</span><input id="ceilIn" type="number" step="0.1" value="${S.doc.master.ceiling_db}">
    <span title="The longest a one-shot may ring past the end. The render stops 1 s after the reverb and releases have died away.">Max tail seconds</span><input id="tailIn" type="number" step="0.5" value="${S.doc.tail}">
  </div></div>`;
  box.querySelectorAll("[data-b]").forEach((el) => el.onchange = () => act("project_set", { brief: { [el.dataset.b]: el.value } }));
  const genre = box.querySelector('[data-b="genre"]');
  const guide = StylePick.wire($("#briefStyle"), { genre: () => genre.value, style: br.style, style2: br.style2,
    onChange: (set) => act("project_set", { brief: set }) });
  genre.oninput = guide.soon;
  box.querySelectorAll("[data-still-rm]").forEach((el) => el.onclick = () => act("picture", { remove_still: el.dataset.stillRm }).catch(() => {}));
  if (window.Refs) Refs.wire();
  $("#lufsIn").onchange = (e) => act("project_set", { target_lufs: +e.target.value });
  $("#ceilIn").onchange = (e) => act("project_set", { ceiling_db: +e.target.value });
  $("#tailIn").onchange = (e) => act("project_set", { tail: +e.target.value });
}

// ---------------------------------------------------------------- modals & menus
function modal(html) { $("#modalBox").innerHTML = html; $("#modal").classList.remove("hidden"); return $("#modalBox"); }
function closeModal() { $("#modal").classList.add("hidden"); }
$("#modal").addEventListener("mousedown", (e) => { if (e.target.id === "modal") closeModal(); });
// Escape closes what is on top: a menu, then a dialog. It stops there, so a sheet or drawer underneath stays open.
addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const up = ["#menu", "#modal"].map((q) => $(q)).find((x) => x && !x.classList.contains("hidden")); if (!up) return;
  e.preventDefault(); e.stopImmediatePropagation();
  // a dialog with a Cancel or Close key runs it, so whatever that key tidies up is done here too
  const no = up.id === "modal" && [...up.querySelectorAll("button")].find((b) => /^(cancel|close)$/i.test(b.textContent.trim()));
  if (no && !no.disabled) no.click(); else up.classList.add("hidden");
}, true);
// items: [label, fn]; an item without fn is a section heading.
function menu(e, items) {
  const m = $("#menu"); m.innerHTML = ""; if (!items.length) return;
  items.forEach(([label, fn]) => {
    const d = document.createElement("div"); d.textContent = label;
    if (fn) d.onclick = () => { m.classList.add("hidden"); fn(); }; else d.className = "mh";
    m.appendChild(d);
  });
  m.classList.remove("hidden");  // placed once its size is known: a long one scrolls and stays in the window
  m.style.left = Math.max(4, Math.min(e.clientX, innerWidth - m.offsetWidth - 8)) + "px"; m.style.top = Math.max(4, Math.min(e.clientY, innerHeight - m.offsetHeight - 8)) + "px";
}
document.addEventListener("mousedown", (e) => { if (!e.target.closest("#menu")) $("#menu").classList.add("hidden"); });

// The Projects screen (a sheet over the whole room): every project as a row you can search and sort, its details
// beside the list, and a new one on the right.
// brief.form, chosen on a new project and in the Producer's brief box (studio.js): the Producer plans to it
// (crew/briefs.py). The one-shot wording avoids the word loop on purpose (api._delivery_check reads "loop" in the
// brief as a request for a looped export).
const FORMS = [["", "CREW DECIDES", "The Producer picks the form from the rest of the brief"],
               ["loop", "LOOP", "Seamless loop: the last bar leads back into the first (game music, beats)"],
               ["full track: one-shot with an intro and a real ending", "FULL TRACK", "Plays once, start to finish: a song, theme or concert piece with an ending"]];
const formSeg = (id, cur = "") => `<div class="seg" id="${id}">${FORMS.map(([v, label, tip]) => `<button type="button" class="${v === cur ? "on" : ""}" data-v="${esc(v)}" title="${esc(tip)}">${label}</button>`).join("")}</div>`;
async function openProjectModal() {
  let d = { details: [], current: null };
  try { d = await api("project_list"); } catch (e) { toast(e.message); }
  const cards = d.details || [];
  const ROOTS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
  const MODES = ["major", "minor", "dorian", "phrygian", "lydian", "mixolydian", "harmonic minor"];
  const METERS = ["4/4", "3/4", "6/8", "2/4", "5/4", "7/8", "12/8"];
  const IDEAS = {
    genre: ["orchestral", "film score", "rock", "pop", "hip-hop", "jazz", "metal", "synthwave", "lo-fi", "chiptune", "ambient", "folk"],
    mood: ["hopeful", "tense", "playful", "melancholy", "heroic", "mysterious", "calm", "driving"],
    use: ["main menu", "theme tune", "song", "concert piece", "trailer", "exploration", "battle", "boss", "town / shop", "stinger", "ambience", "credits"],
  };
  const el = Sheet.open({ title: "Projects", sub: `${cards.length} on this computer`, size: "full", body: `<div class="ph">
    <div class="phLib"></div>
    <form class="phNew" autocomplete="off">
      <div class="phH">New project</div>
      <label class="fld big"><span>Name</span><input id="npName" value="Menu Theme" spellcheck="false"></label>
      <div class="phRow2">
        <div class="fld"><span>Tempo</span><div class="unit2"><input id="npTempo" type="number" min="20" max="300" value="96"><i>BPM</i>
          <button type="button" class="mini" id="npTap" title="Tap the beat a few times">TAP</button></div></div>
        <div class="fld"><span>Key</span><div class="unit2"><select id="npRoot">${ROOTS.map((r) => `<option ${r === "D" ? "selected" : ""}>${r}</option>`).join("")}</select>
          <select id="npMode">${MODES.map((m) => `<option ${m === "minor" ? "selected" : ""}>${m}</option>`).join("")}</select></div></div>
      </div>
      <div class="fld"><span>Meter</span><div class="seg" id="npSig">${METERS.map((m, i) => `<button type="button" class="${i ? "" : "on"}" data-v="${m}">${m}</button>`).join("")}</div></div>
      <div class="phH sub">Brief <i>what the crew writes toward · optional</i></div>
      <div class="fld"><span>Form</span>${formSeg("npForm")}</div>
      <div class="fld"><span>Length</span><input id="npLength" placeholder="e.g. 90 s, 2:30, about 4 minutes · blank: the crew decides"></div>
      ${Object.entries(IDEAS).map(([k, list]) => `<div class="fld"><span>${k}</span><input id="np_${k}" placeholder="type, or pick below">
        <div class="ideas" data-for="np_${k}">${list.map((x) => `<button type="button" class="mini">${esc(x)}</button>`).join("")}</div>${k === "genre" ? StylePick.html("npStyle") : ""}</div>`).join("")}
      <div class="phGo"><button type="submit" class="key go" id="npCreate">CREATE PROJECT</button></div>
    </form></div>` });
  const items = cards.map((c) => ({ ...c, id: c.path, dim: c.exists === false,
    hay: [c.name, c.path, c.key, ...Object.values(c.brief || {}).filter((v) => typeof v === "string")].join(" ").toLowerCase(), f: {} }));
  const bySort = { edited: (a, b) => (b.modified || 0) - (a.modified || 0), name: (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }) };
  let sort = "edited";
  const said = (c) => Object.entries(c.brief || {}).filter(([k, v]) => v && typeof v === "string" && !["style", "style2"].includes(k));
  const briefLine = (c) => said(c).map(([, v]) => v).join(" · ");
  const open = async (it) => {
    if (it.exists === false) { toast("That project's folder is gone"); return; }
    Sheet.close(true);
    if (it.path === d.current && S.doc) return;
    leaveTake(); await act("project_open", { path: it.path });
  };
  const lib = el.querySelector(".phLib");
  const sortKeys = document.createElement("div"); sortKeys.className = "seg";
  sortKeys.innerHTML = `<button type="button" data-s="edited" class="on">EDITED</button><button type="button" data-s="name">NAME</button>`;
  const list = () => {
    pickList(lib, {
      items, current: d.current, cols: "minmax(0,1fr) 104px 58px 52px 52px 86px", sort: bySort[sort],
      head: ["Project", "Key", "Tempo", "Meter", "Tracks", "Edited"], placeholder: "FIND A PROJECT", tip: "Double-click or Enter opens it",
      empty: "No project matches.", none: "No projects yet. Make one on the right.",
      row: (c) => `<span class="phN"><b>${c.path === d.current ? `<span class="lamp amber" title="Open now"></span>` : ""}${esc(c.name)}${c.exists === false ? `<em class="tag bad">MISSING</em>` : ""}</b>
          <small>${esc(briefLine(c) || c.path)}</small></span>
        <span>${esc(c.key || "—")}</span><span class="num">${c.tempo ? Math.round(c.tempo * 10) / 10 : "—"}</span><span class="num">${esc(c.time_sig || "—")}</span>
        <span class="num">${c.tracks ?? "—"}</span><span class="muted">${c.modified ? ago(c.modified) : ""}</span>`,
      detail: (c, box) => {
        box.innerHTML = `<div class="legend">${c.path === d.current ? "OPEN NOW" : "PROJECT"}</div><h3>${esc(c.name)}</h3>
          <dl class="facts"><dt>Key</dt><dd>${esc(c.key || "—")}</dd><dt>Tempo</dt><dd>${c.tempo ? c.tempo + " BPM" : "—"}</dd><dt>Meter</dt><dd>${esc(c.time_sig || "—")}</dd>
            <dt>Tracks</dt><dd>${c.tracks ?? "—"}</dd><dt>Edited</dt><dd>${c.modified ? new Date(c.modified * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "—"}</dd>
            ${Object.entries(c.brief || {}).filter(([, v]) => v && typeof v === "string").map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
          <div class="gId" title="${esc(c.path)}">${esc(c.path)}</div>
          <div class="keys"><button type="button" class="key go" data-k="open" ${c.exists === false ? "disabled" : ""}>${c.path === d.current ? "BACK TO IT" : "OPEN"}</button>
            <button type="button" class="key" data-k="cache" ${c.exists === false ? "disabled" : ""}
              title="Delete cached renders nothing in this project (or its open takes) would use again. Songs and takes are untouched.">CLEAR CACHE</button></div>`;
        box.querySelector('[data-k="open"]').onclick = () => open(c);
        // two clicks: the first measures what would go, the second deletes it
        const cb = box.querySelector('[data-k="cache"]'); let found = null;
        const gb = (mb) => mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${Math.round(mb)} MB`;
        cb.onclick = async () => {
          cb.disabled = true;
          try {
            if (!found) {
              cb.textContent = "CHECKING…";
              found = await api("cleanup", { project: c.path, dry_run: true }, null);
              if (!found.removed) { cb.textContent = "CACHE IS CLEAN"; return; }
              cb.textContent = `FREE ${gb(found.freed_mb)}`; cb.classList.add("go"); cb.disabled = false;
              cb.title = `${found.removed} cached render${found.removed === 1 ? "" : "s"} no longer used. Click again to delete them.`;
            } else {
              cb.textContent = "CLEARING…";
              const r = await api("cleanup", { project: c.path }, null);
              cb.classList.remove("go"); cb.textContent = "CACHE IS CLEAN";
              toast(`Freed ${gb(r.freed_mb)} from ${c.name}`);
            }
          } catch (e) { toast(e.message); cb.textContent = "CLEAR CACHE"; cb.disabled = false; found = null; }
        };
      },
      onPick: open,
    });
    lib.querySelector(".plTools").appendChild(sortKeys);
  };
  list();
  sortKeys.querySelectorAll("button").forEach((b) => b.onclick = () => {
    sort = b.dataset.s; sortKeys.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); list();
  });
  // a new project
  const form = el.querySelector(".phNew");
  let sig = "4/4", formV = "";
  form.querySelectorAll("#npForm button").forEach((b) => b.onclick = () => { formV = b.dataset.v; form.querySelectorAll("#npForm button").forEach((x) => x.classList.toggle("on", x === b)); });
  form.querySelectorAll("#npSig button").forEach((b) => b.onclick = () => { sig = b.dataset.v; form.querySelectorAll("#npSig button").forEach((x) => x.classList.toggle("on", x === b)); });
  form.querySelectorAll(".ideas").forEach((g) => g.querySelectorAll("button").forEach((b) => b.onclick = () => {
    const inp = $("#" + g.dataset.for), have = inp.value.split(",").map((s) => s.trim()).filter(Boolean);
    const i = have.indexOf(b.textContent); if (i >= 0) have.splice(i, 1); else have.push(b.textContent);
    inp.value = have.join(", "); b.classList.toggle("on", i < 0);
    if (inp.id === "np_genre") guide.refresh();
  }));
  const guide = StylePick.wire($("#npStyle"), { genre: () => $("#np_genre").value });
  $("#np_genre").oninput = guide.soon;
  let taps = [];
  $("#npTap").onclick = () => {
    const now = performance.now(); taps = taps.filter((t) => now - t < 2500); taps.push(now);
    if (taps.length > 1) $("#npTempo").value = Math.round(60000 * (taps.length - 1) / (now - taps[0]));
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const name = $("#npName").value.trim(); if (!name) { toast("Give the project a name"); $("#npName").focus(); return; }
    const brief = {}; Object.keys(IDEAS).forEach((k) => { const v = $("#np_" + k).value.trim(); if (v) brief[k] = v; });
    if (formV) brief.form = formV;
    for (const k in guide.pick) if (guide.pick[k] !== "auto") brief[k] = guide.pick[k];
    const len = $("#npLength").value.trim(); if (len) brief.length = len;
    // read every field before the sheet closes: closing removes the form from the page
    const args = { name, tempo: +$("#npTempo").value, key: `${$("#npRoot").value} ${$("#npMode").value}`, time_sig: sig, brief };
    Sheet.close(true); leaveTake();
    await act("project_new", args);
  };
}
// ---------------------------------------------------------------- choosers and forms as sheets (sheet.js)
const DEV_SRC = { kit: "Drum kits", patch: "Saved sounds", vst3: "Plug-ins", sfz: "SFZ", synth: "Built-in", builtin: "Built-in" };
const devFrom = (i) => i.by === "built-in" ? "TuneTrack" : i.source === "kit" ? `TuneTrack · ${i.by}` : i.by;
async function deviceItems(instrument) {
  const all = (await api("catalog", { kind: instrument ? "instrument" : "effect" })).items;
  return all.map((i) => ({ ...i, dim: i.missing, f: { source: DEV_SRC[i.source], type: i.type, maker: i.maker },
    hay: [i.name, i.by, i.maker, i.type, ...(i.tags || []), i.role || "", i.about || ""].join(" ").toLowerCase() }));
}
// The instrument / effect browser in any host: facets, a list you walk with the keys, the highlighted item's detail
// with a preview in the project's key and tempo. opts: current (device string in use), use(item) -> the main key's
// label, onPick(item), onHi(item) (the highlight moved), hear (an Audio the caller stops when it closes).
function deviceBrowser(host, items, instrument, opts) {
  let playing = null;
  const hear = opts.hear;
  return pickList(host, {
    items, current: opts.current, placeholder: instrument ? "SEARCH SOUNDS, PLUG-INS, TAGS" : "SEARCH EFFECTS",
    groups: [{ key: "source", label: "Source", order: ["Saved sounds", "Drum kits", "Built-in", "SFZ", "Plug-ins"] }, { key: "type", label: "Type" }, { key: "maker", label: "Maker" }],
    cols: "minmax(0,1.3fr) minmax(0,1fr) 132px", head: ["Name", "From", "Type"], tip: opts.tip || "Double-click or Enter loads it",
    empty: "Nothing matches. Clear the search or a filter.",
    row: (i) => `<span class="dpN">${i.id === opts.current ? `<span class="lamp amber" title="In use"></span>` : ""}<b>${esc(i.name)}</b>${i.new ? `<em class="tag stale">NEW</em>` : ""}</span>
      <span class="muted">${esc(devFrom(i))}</span><span class="muted">${esc(i.type)}</span>`,
    detail: (i, box) => {
      if (opts.onHi) opts.onHi(i);
      const loose = i.source === "vst3" && i.kind === "instrument";
      box.innerHTML = `<div class="legend">${esc(DEV_SRC[i.source])} · ${esc(i.type)}</div><h3>${esc(i.name)}</h3>
        <div class="by">${esc(devFrom(i))}${i.maker && i.maker !== i.by && i.maker !== devFrom(i) ? ` · ${esc(i.maker)}` : ""}</div>
        ${i.about ? `<p class="about">${esc(i.about)}</p>` : ""}
        ${(i.tags || []).length ? `<div class="chips">${i.tags.map((t) => `<em>${esc(t)}</em>`).join("")}</div>` : ""}
        ${i.role ? `<dl class="facts"><dt>Role</dt><dd>${esc(i.role)}</dd></dl>` : ""}
        ${loose ? `<p class="note">Loads with no sound chosen. Pick one in its window afterwards, or use one of its saved sounds.</p>` : ""}
        ${i.missing ? `<p class="note bad">Its plug-in file is gone from this computer.</p>` : ""}
        <div class="keys"><button type="button" class="key" data-k="hear" title="A short phrase in this project's key and tempo">${playing === i.id ? "■ STOP" : "▶ PREVIEW"}</button>
          <button type="button" class="key go" data-k="use" ${i.missing ? "disabled" : ""}>${esc(opts.use(i))}</button></div>
        <div class="gId" title="${esc(i.id)}">${esc(i.id)}</div>`;
      box.querySelector('[data-k="use"]').onclick = () => opts.onPick(i);
      const hb = box.querySelector('[data-k="hear"]');
      hb.onclick = async () => {
        if (playing === i.id) { hear.pause(); playing = null; hb.textContent = "▶ PREVIEW"; return; }
        hb.disabled = true; hb.textContent = "RENDERING…";
        try {
          const r = await api("gear_audition", { item: i.id, phrase: "auto", live: false });
          hear.src = "/api/audio?file=" + encodeURIComponent(r.file) + "&t=" + Date.now(); await hear.play(); playing = i.id;
          if (r.silent) toast("The preview was silent: no sound is loaded in it", true);
        } catch (e) { toast(e.message); playing = null; }
        hb.disabled = false; hb.textContent = playing === i.id ? "■ STOP" : "▶ PREVIEW";
        hear.onended = () => { playing = null; if (document.contains(hb)) hb.textContent = "▶ PREVIEW"; };
      };
    },
    onPick: opts.onPick,
  });
}
// Choose an instrument or an effect (a sheet). current: the device string in use now (marked, and the list starts
// on it); onCancel runs when the sheet is closed without a pick.
async function openDevicePicker(instrument, cb, onCancel, current = null) {
  let items;
  try { items = await deviceItems(instrument); } catch (e) { toast(e.message); return; }
  const hear = new Audio(); let picked = false;
  const el = Sheet.open({ title: instrument ? "Instrument" : "Insert effect", sub: `${items.length} on this computer`, size: "wide",
    body: `<div class="dpHost"></div>`, onClose: () => { if (!picked && onCancel) onCancel(); } });
  el._stop = () => hear.pause();
  const pick = (it) => { if (it.missing) { toast("Its plug-in file is gone"); return; } picked = true; hear.pause(); Sheet.close(true); cb(it.id); };
  deviceBrowser(el.querySelector(".dpHost"), items, instrument, { current, hear, onPick: pick,
    use: (i) => i.id === current ? "KEEP" : instrument ? "LOAD" : "INSERT" });
}

// Add a track (a sheet): the kind, its name, and for an instrument track the browser right beside it; the
// highlighted instrument is the one it gets. The name and role follow the highlight until you type your own.
async function openAddTrack(kind = "midi") {
  let items = [];
  try { items = await deviceItems(true); } catch (e) { toast(e.message); }
  const KINDS = [["midi", "INSTRUMENT", "Notes played by an instrument: a saved sound, a built-in synth, SFZ or a plug-in."],
    ["audio", "AUDIO", "Recorded or imported sound: voice, guitar, a loop, a sound effect."],
    ["bus", "BUS", "A shared effect other tracks send to, such as one reverb for the whole band."]];
  const ROLES = ["melody", "strings", "pad", "bass", "drums", "percussion", "keys", "brass", "woodwinds", "fx"];
  const hear = new Audio();
  const el = Sheet.open({ title: "Add track", size: kind === "midi" ? "wide" : "", body: `<div class="at">
    <form class="atForm" autocomplete="off">
      <div class="tiles atKinds">${KINDS.map(([k, t, d]) => `<button type="button" data-kind="${k}"><b>${t}</b><span>${esc(d)}</span></button>`).join("")}</div>
      <label class="fld big"><span>Name</span><input id="atName" spellcheck="false"></label>
      <div class="fld atMidi"><span>Role</span><input id="atRole" placeholder="what it plays: violin, bass, pad…">
        <div class="ideas">${ROLES.map((r) => `<button type="button" class="mini">${r}</button>`).join("")}</div></div>
      <div class="fld atBus"><span>Effect</span><div class="seg" id="atFx"><button type="button" data-v="builtin:reverb" class="on">REVERB</button><button type="button" data-v="builtin:delay">DELAY</button><button type="button" data-v="">NONE</button></div></div>
      <div class="atChosen atMidi"><span class="legend">Instrument</span><b id="atInst">—</b><span class="muted">Highlight one in the list. Enter or double-click adds the track.</span></div>
      <div class="phGo"><button type="submit" class="key go">ADD TRACK</button></div>
    </form>
    <div class="atPick"></div></div>` });
  el._stop = () => hear.pause();
  const P = { kind, fx: "builtin:reverb", named: false, roled: false, browser: null, inst: null };
  const name = el.querySelector("#atName"), role = el.querySelector("#atRole");
  const title = (s) => s.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  const defaults = { audio: "Audio", bus: "Reverb" };
  name.oninput = () => { P.named = !!name.value.trim(); };
  role.oninput = () => { P.roled = !!role.value.trim(); };
  el.querySelectorAll(".atMidi .ideas button").forEach((b) => b.onclick = () => { role.value = b.textContent; P.roled = true; if (!P.named) name.value = title(b.textContent); });
  el.querySelectorAll("#atFx button").forEach((b) => b.onclick = () => {
    P.fx = b.dataset.v; el.querySelectorAll("#atFx button").forEach((x) => x.classList.toggle("on", x === b));
    if (!P.named) name.value = P.fx ? title(P.fx.split(":")[1]) : "Bus";
  });
  const onHi = (i) => {
    P.inst = i; el.querySelector("#atInst").textContent = `${i.name} · ${devFrom(i)}`;
    if (!P.roled) role.value = i.role || (i.source === "kit" ? "drums" : "");
    if (!P.named && P.kind === "midi") name.value = title(i.role || (i.source === "kit" ? "drums" : i.name));
  };
  function setKind(k) {
    P.kind = k;
    el.classList.toggle("wide", k === "midi");
    el.querySelector(".at").classList.toggle("solo", k !== "midi");
    el.querySelectorAll("[data-kind]").forEach((b) => b.classList.toggle("on", b.dataset.kind === k));
    el.querySelectorAll(".atMidi").forEach((x) => x.classList.toggle("hidden", k !== "midi"));
    el.querySelectorAll(".atBus").forEach((x) => x.classList.toggle("hidden", k !== "bus"));
    if (k === "midi") {
      if (!P.browser) P.browser = deviceBrowser(el.querySelector(".atPick"), items, true, { hear, onHi, onPick: add, use: () => "ADD TRACK", tip: "Double-click or Enter adds the track" });
      else if (P.inst) onHi(P.inst);
    } else {
      if (!P.named) name.value = defaults[k];
      setTimeout(() => name.focus(), 0);
    }
  }
  async function add() {
    const n = name.value.trim(); if (!n) { toast("Give the track a name"); name.focus(); return; }
    const inst = P.kind === "midi" && P.browser ? P.browser.item : null;
    if (inst && inst.missing) { toast("Its plug-in file is gone"); return; }
    const args = { name: n, kind: P.kind, instrument: inst ? inst.id : null };
    if (P.kind === "midi" && role.value.trim()) args.role = role.value.trim();
    if (P.kind === "bus" && P.fx) args.fx = [P.fx];
    hear.pause(); Sheet.close(true);
    const r = await act("track_add", args); S.sel.track = r.track; renderAll();
  }
  el.querySelectorAll("[data-kind]").forEach((b) => b.onclick = () => setKind(b.dataset.kind));
  el.querySelector(".atForm").onsubmit = (e) => { e.preventDefault(); add(); };
  setKind(kind);
}

// A VST3 effect's parameters (a sheet): filter by name. Each setting reads as the plugin shows it ("-0.1 dB"); the
// slider is its travel, and clicking the value types one in the plugin's own units. On LIVE the values come from the
// playing instance, so what is turned in the plugin's window shows here too.
async function openVstParams(t, i) {
  const f = t.fx[i], at = `${t.id}:${i}`, take = S.take || null, SHOW = 120;
  const el = Sheet.open({ title: fxLabel(f), sub: "PARAMETERS", size: "seat", body: `<div class="vp">
    <div class="plTools"><input class="shQ" type="search" spellcheck="false" placeholder="FILTER PARAMETERS"><span class="plCount"></span></div>
    <div class="vpList"><p class="muted">Loading the plug-in…</p></div></div>` });
  const q = el.querySelector(".shQ"), list = el.querySelector(".vpList"), count = el.querySelector(".plCount");
  const live = () => liveMode() && !!S.eng.st && !!S.eng.st.on;
  const gen = () => (((S.eng.st || {}).edits) || {})[at];
  // the text with the plugin's unit, which a VST3 gives apart ("-1.0" and "dB")
  const units = new Map(), shown = (name, text) => { const u = units.get(name); return u && text && !String(text).toLowerCase().endsWith(u.toLowerCase()) ? `${text} ${u}` : String(text ?? ""); };
  const save = (params) => act("fx_update", { track: t.id, index: i, params });
  const typeText = (vb, name, onText) => {
    const value = vb.textContent, inp = document.createElement("input"); let done = false;
    inp.type = "text"; inp.className = "vpIn"; inp.value = value; inp.setAttribute("aria-label", `${name} value`);
    const end = (keep) => { if (done) return; done = true; const x = inp.value.trim(); inp.replaceWith(vb); if (keep && x && x !== value) onText(x); };
    inp.onkeydown = (e) => { if (e.key === "Enter") end(true); else if (e.key === "Escape") { e.stopPropagation(); end(false); } };
    inp.onblur = () => end(true);
    vb.replaceWith(inp); inp.select();
  };
  const wire = (row) => {
    const rg = row.querySelector("input[type=range]"), vb = row.querySelector(".v"), name = rg.dataset.n;
    let tm = null, n = 0;
    rg.oninput = () => {  // the text the plugin would show there, asked of the live instance as the slider moves
      if (!live()) { vb.textContent = "…"; return; }
      clearTimeout(tm); tm = setTimeout(async () => {
        const mine = ++n;
        try {
          const r = await api("live_param_text", { track: t.id, slot: i, name, value: +rg.value, take });
          if (mine === n && r.live && r.text != null) vb.textContent = shown(name, r.text);
        } catch { /* the next move asks again */ }
      }, 40);
    };
    rg.onchange = () => save({ [name]: +(+rg.value).toFixed(4) }).then(() => load(true), () => {});
    vb.onclick = () => typeText(vb, name, async (txt) => {
      if (live()) {  // the engine finds the travel that shows it, so the setting is kept as a number
        try {
          const r = await api("live_param_text", { track: t.id, slot: i, name, text: txt, take });
          if (r.live && typeof r.value === "number") {
            rg.value = r.value; vb.textContent = r.text ? shown(name, r.text) : txt; if (r.note) toast(r.note);
            return save({ [name]: +r.value.toFixed(6) }).then(() => load(true), () => {});  // a value at a step edge stays on its side
          }
        } catch (e) { return toast(e.message); }
      }
      vb.textContent = txt; save({ [name]: txt }).then(() => load(true), () => {});  // kept as text: matched to the plugin when it loads
    });
  };
  let seq = 0, timer = 0, seen = gen();
  const load = async (quiet = false) => {
    const my = ++seq;
    try {
      const r = await api("fx_params", { track: t.id, slot: i, take, query: q.value.trim() || null });
      if (my !== seq || !document.contains(list)) return;
      if (quiet && list.contains(document.activeElement)) return;  // a hand on a control here: leave it be
      for (const p of r.params) if (p.label) units.set(p.name, p.label);
      const ps = r.params.slice(0, SHOW);
      count.textContent = `${r.params.length} / ${r.total}${r.live ? " · AS IT PLAYS" : ""}`;
      list.innerHTML = ps.length ? `<div class="params">${ps.map((p) => {
        const txt = shown(p.name, p.text), step = p.steps > 1 ? 1 / (p.steps - 1) : 0.001;
        return `<label class="param" title="${esc(p.name)}: drag the slider, or click the value to type one as the plugin shows it"><span>${esc(p.name)}</span>
          <input type="range" min="0" max="1" step="${step}" value="${p.value}" data-n="${esc(p.name)}" aria-valuetext="${esc(txt)}"><button type="button" class="v" title="Click to type a value as the plugin shows it">${esc(txt)}</button></label>`;
      }).join("")}</div>
        ${r.params.length > ps.length ? `<p class="muted">${r.params.length - ps.length} more: type to narrow the list.</p>` : ""}` : `<p class="muted">No parameter matches.</p>`;
      list.querySelectorAll(".param").forEach(wire);
    } catch (e) { if (!quiet && document.contains(list)) list.innerHTML = `<p class="bad">${esc(e.message)}</p>`; }
  };
  // what is turned in the plugin's window: the engine counts its edits, and the list is read again when they rest
  let wt = 0;
  const onLive = () => {
    if (!document.contains(list)) { liveES.removeEventListener("message", onLive); return; }
    const g = gen(); if (g == null || g === seen) return;
    seen = g; clearTimeout(wt); wt = setTimeout(() => load(true), 250);
  };
  liveES.addEventListener("message", onLive);
  q.oninput = () => { clearTimeout(timer); timer = setTimeout(load, 250); };
  load(); setTimeout(() => q.focus(), 0);
}

// Save a sound from a plug-in's own window as a reusable patch (a sheet).
function openCapture(t) {
  const inst = t.instrument;
  const el = Sheet.open({ title: "Pick a sound", sub: esc(inst.name), body: `<form class="sform" autocomplete="off">
      <ol class="steps"><li>The plug-in's own window opens on this computer.</li><li>Load a preset or program and shape it.</li>
        <li><b>Close the plug-in window.</b> The sound is saved as a patch this track uses, and the crew can call it by name.</li></ol>
      <label class="fld big"><span>Patch name</span><input id="cpName" placeholder="Warm Strings"></label>
      <div class="phRow2"><label class="fld"><span>Role</span><input id="cpRole" value="${esc(t.role || "")}" placeholder="violin, bass, pad…"></label>
        <label class="fld"><span>Tags</span><input id="cpTags" placeholder="strings, legato, warm"></label></div>
      <label class="fld"><span>Description</span><input id="cpDesc" placeholder="what it sounds like, what it is best for"></label>
      <div class="fld"><span>Dynamics</span><div class="seg" id="cpCC"><button type="button" data-v="" class="on" title="Loudness follows how hard notes are played">VELOCITY</button>
        <button type="button" data-v="1" title="Loudness follows the mod wheel (most orchestral libraries)">CC1 · MOD WHEEL</button><button type="button" data-v="11" title="Loudness follows expression">CC11 · EXPRESSION</button></div></div>
    </form>`, foot: `<span class="spacer"></span><button class="key" id="cpCancel">CANCEL</button><button class="key go" id="cpGo">OPEN PLUG-IN WINDOW</button>` });
  let cc = "";
  el.querySelectorAll("#cpCC button").forEach((b) => b.onclick = () => { cc = b.dataset.v; el.querySelectorAll("#cpCC button").forEach((x) => x.classList.toggle("on", x === b)); });
  el.querySelector("#cpCancel").onclick = () => Sheet.close();
  setTimeout(() => $("#cpName").focus(), 0);
  const go = async () => {
    const name = $("#cpName").value.trim(); if (!name) { toast("Give the patch a name"); $("#cpName").focus(); return; }
    const args = { plugin: inst.name, name, tags: $("#cpTags").value.split(",").map((s) => s.trim()).filter(Boolean),
      description: $("#cpDesc").value, role: $("#cpRole").value || null, dynamics_cc: cc ? +cc : null, base_patch: inst.patch || null };
    Sheet.close(true); status("waiting for the plugin window to close…", "busy");
    try {
      const meta = await api("patch_capture", args); status("");
      if (meta.warning) toast(meta.warning); else toast(`Saved patch "${meta.id}"`, true);
      S.library = null; await act("track_update", { track: t.id, instrument: `patch:${meta.id}` });
    } catch (e) { toast(e.message); status("", ""); }
  };
  el.querySelector("#cpGo").onclick = go;
  el.querySelector(".sform").onsubmit = (e) => { e.preventDefault(); go(); };
}

// Export (a sheet): file type, how the loop is cut, extras, where it goes.
function openExportModal() {
  if (!S.doc) return;
  const LOOPS = [["auto", "AUTO", S.doc.loop ? "Uses the loop region: a seamless loop with loop points" : "No loop region set: plays once with its tail"],
    ["off", "ONE-SHOT", "Plays once and lets the tail ring out"], ["loop", "LOOP BODY", "Only the loop, tail folded into its start"],
    ["intro+loop", "INTRO + LOOP", "From the top, with loop points around the loop"]];
  const EXTRAS = [["norm", "NORMALISE", `Brings it to ${S.doc.master.target_lufs} LUFS`, true], ["stems", "STEMS", "Each track as its own file", false],
    ["layers", "LAYERS", "Each adaptive layer as its own file", false], ["midi", "MIDI", "A .mid of every part", false]];
  const P = { fmt: "wav", bits: 24, loop: "auto", norm: true, stems: false, layers: false, midi: false };
  const el = Sheet.open({ title: "Export", sub: esc(S.doc.name), body: `<form class="sform" autocomplete="off">
      <div class="phRow2"><div class="fld"><span>File type</span><div class="seg" id="exFmt">${["wav", "ogg", "flac", "mp3"].map((f) => `<button type="button" data-v="${f}">${f.toUpperCase()}</button>`).join("")}</div></div>
        <div class="fld exBits"><span>Bit depth</span><div class="seg" id="exBits">${[16, 24, 32].map((b) => `<button type="button" data-v="${b}">${b}-BIT</button>`).join("")}</div></div></div>
      <div class="phH sub">Loop</div>
      <div class="tiles" id="exLoop">${LOOPS.map(([k, t, d]) => `<button type="button" data-v="${k}"><b>${t}</b><span>${esc(d)}</span></button>`).join("")}</div>
      <div class="phH sub">Also</div>
      <div class="tiles" id="exExtra">${EXTRAS.map(([k, t, d]) => `<button type="button" data-v="${k}" aria-pressed="false"><b>${t}</b><span>${esc(d)}</span></button>`).join("")}</div>
      <div class="phH sub">Where</div>
      <label class="fld"><span>Save to</span><input id="exOut" spellcheck="false" placeholder="the project's renders folder"></label>
      <p class="muted sNote">Or a full path into your game, such as C:\\Game\\Audio\\Music\\menu.ogg: its extension sets the file type.</p>
    </form>`, foot: `<span class="spacer"></span><button class="key" id="exCancel">CANCEL</button><button class="key go" id="exGo">RENDER</button>` });
  const draw = () => {
    el.querySelectorAll("#exFmt button").forEach((b) => b.classList.toggle("on", b.dataset.v === P.fmt));
    el.querySelectorAll("#exBits button").forEach((b) => b.classList.toggle("on", +b.dataset.v === P.bits));
    el.querySelector(".exBits").classList.toggle("off", P.fmt !== "wav");
    el.querySelectorAll("#exLoop button").forEach((b) => b.classList.toggle("on", b.dataset.v === P.loop));
    el.querySelectorAll("#exExtra button").forEach((b) => { b.classList.toggle("on", P[b.dataset.v]); b.setAttribute("aria-pressed", P[b.dataset.v]); });
  };
  el.querySelectorAll("#exFmt button").forEach((b) => b.onclick = () => { P.fmt = b.dataset.v; draw(); });
  el.querySelectorAll("#exBits button").forEach((b) => b.onclick = () => { P.bits = +b.dataset.v; draw(); });
  el.querySelectorAll("#exLoop button").forEach((b) => b.onclick = () => { P.loop = b.dataset.v; draw(); });
  el.querySelectorAll("#exExtra button").forEach((b) => b.onclick = () => { P[b.dataset.v] = !P[b.dataset.v]; draw(); });
  draw();
  el.querySelector("#exCancel").onclick = () => Sheet.close();
  const go = async () => {
    const args = { format: P.fmt, bits: P.bits, loop: P.loop, normalize: P.norm, stems: P.stems, layers: P.layers, midi: P.midi };
    if ($("#exOut").value.trim()) args.out = $("#exOut").value.trim();
    Sheet.close(true); status("rendering…", "busy");
    try { S.lastRender = await api("render", args); S.lastStale = false; audioTag(); status("exported"); document.querySelector('#tabs button[data-tab="report"]').click(); }
    catch (e) { toast(e.message); status("render failed", "err"); }
  };
  el.querySelector("#exGo").onclick = go;
  el.querySelector(".sform").onsubmit = (e) => { e.preventDefault(); go(); };
}

loadState();

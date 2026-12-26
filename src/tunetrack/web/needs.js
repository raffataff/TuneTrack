// Needs You: one sheet for everything that waits on you. The queue down the left, each item headed with what it
// needs from you (LISTEN & SIGN OFF, CONFIRM, APPROVE PLAN, CHOOSE, ANSWER, UNBLOCK). On the right, a workspace
// made for that item: a take's work as its seat's bench draws it (the instruments for Sound, the roll for the note
// seats, the console for Mix) with A/B against the song and room to change it yourself; the Producer's verdict;
// a plan to edit and approve; options side by side. The answers sit along the bottom.
// Also the INVOLVE key in the top bar: how much of the work stops at you, and away mode.
// Loaded after studio.js and uses its globals (ST, api, esc, h, title, abKeys, wireAb, hush, ...).
"use strict";
const TTNeeds = (() => {
  const { ST, AB, h, title, seatOf, taskOf, focusedIn, abKeys, wireAb, hush, audition, workRoll, workPicture, ticketEl, ticketTakes, optionDo, REPLIES, LISTEN, refresh, call } = window.TTStudio;
  const N = { el: null, cur: null, sig: "", B: null, hear: new Audio(), diffs: {} };
  const VERB = { sign: "LISTEN & SIGN OFF", decide: "LISTEN & DECIDE", confirm: "CONFIRM", plan: "APPROVE PLAN",
    choose: "CHOOSE", unblock: "UNBLOCK", provide: "PROVIDE", answer: "ANSWER", export: "EXPORT", delivered: "FINAL MIX" };
  const kindOf = (a) => a.stage === "signoff" ? (a.options.some((o) => o.do === "pass") ? "sign" : "decide")
    : a.stage ? ({ confirm: "confirm", plan: "plan", choose: "choose", export: "export", delivered: "delivered" })[a.stage] || "answer"
    : a.take ? "decide" : a.kind === "blocker" ? "unblock" : a.kind === "input" ? "provide" : "answer";
  const items = () => (ST.board ? ST.board.needs_you : []).slice().sort((x, y) => x.created - y.created);
  const from = (a) => a.from === "you" ? (a.kind === "blocker" ? "Floor" : "Studio") : title(a.from);
  const takeOf = (id) => ST.board && ST.board.takes.find((t) => t.id === id);
  const letter = (i) => String.fromCharCode(65 + i);

  // ---- the sheet -------------------------------------------------------------------------------------------------
  function open(id) {
    if (!ST.board) { toast("Open a project first"); return; }
    const all = items();
    N.cur = id && all.some((a) => a.id === id) ? id : all.some((a) => a.id === N.cur) ? N.cur : (all[0] || {}).id || null;
    const el = Sheet.open({ title: "Needs you", sub: count(all.length), size: "full",
      body: `<div class="ny"><nav class="nyQ" aria-label="Waiting on you"></nav><section class="nyW"></section></div>` });
    el._stop = () => { hush(); N.hear.pause(); N.el = null; clearTimeout(N.shut); };
    N.el = el; N.sig = ""; N.had = all.length > 0; N.done = false;
    drawQueue(); drawItem();
  }
  const count = (n) => n ? `${n} WAITING ON YOU` : "NOTHING WAITING";
  // the board moved on: the queue follows, and the workspace too unless you are in the middle of something there
  function update() {
    if (!N.el) return;
    if (!document.contains(N.el)) { N.el = null; return; }
    const all = items();
    N.el.querySelector(".shSub").textContent = count(all.length);
    // the last one is dealt with: say so, then go back to where you were
    if (all.length) { N.had = true; N.done = false; clearTimeout(N.shut); }
    else if (N.had) { N.had = false; N.done = true; clearTimeout(N.shut); N.shut = setTimeout(goBack, 1300); }
    const gone = N.cur && !all.some((a) => a.id === N.cur);
    if (!all.some((a) => a.id === N.cur)) { N.cur = (all[0] || {}).id || null; N.sig = ""; }
    drawQueue();
    if (gone) { drawItem(); return; }
    const w = N.el.querySelector(".nyW");
    if (N.sig !== sigOf(all.find((a) => a.id === N.cur)) && !focusedIn(w) && !(N.B && N.B.hold)) drawItem();
  }
  function goBack() { if (N.el && document.contains(N.el) && !items().length && $("#modal").classList.contains("hidden")) Sheet.close(); }
  const sigOf = (a) => a ? JSON.stringify([a.id, a.title, a.detail, a.options, a.tasks, a.takes,
    (a.tasks || []).map((t) => { const x = taskOf(t); return x && [x.state, x.title, x.detail]; })]) : "none";
  function drawQueue() {
    const q = N.el.querySelector(".nyQ"), all = items();
    q.innerHTML = all.length ? all.map((a) => `<button class="nyRow ${a.id === N.cur ? "on" : ""}" data-id="${esc(a.id)}">
        <span class="nyVerb k-${kindOf(a)}">${VERB[kindOf(a)]}</span><b>${esc(a.title)}</b>
        <span class="nyFrom">${esc(from(a))} · ${esc(a.id)} · ${esc(ago(a.created))}</span></button>`).join("")
      : `<div class="nyQEmpty">Nothing waiting.</div>`;
    q.querySelectorAll(".nyRow").forEach((b) => b.onclick = () => { if (N.cur !== b.dataset.id) { hush(); N.cur = b.dataset.id; drawQueue(); drawItem(); } });
  }
  function drawItem() {
    const w = N.el.querySelector(".nyW"), a = items().find((x) => x.id === N.cur);
    N.sig = sigOf(a); N.B = null; N.hear.pause();
    if (!a) {
      w.innerHTML = N.done ? `<div class="nyEmpty done"><i class="lamp green"></i><b>ALL CLEAR</b><p>That was the last one.</p><i class="nyBackBar"></i></div>`
        : `<div class="nyEmpty"><i class="lamp green"></i><b>Nothing is waiting on you.</b>
        <p>The crew carries on by itself. Switch SIGN OFF on a seat in the rack to hear its work before it goes on, or use the
        INVOLVE key in the top bar to set every seat at once.</p><button class="key go" data-k="back">GO BACK</button></div>`;
      const b = w.querySelector('[data-k="back"]'); if (b) b.onclick = () => Sheet.close();
      return;
    }
    const k = kindOf(a);
    w.innerHTML = `<header class="nyHead">
        <div class="nyMeta"><span class="nyVerb k-${k}">${VERB[k]}</span><span class="legend">${esc(from(a))} · ${esc(a.id)}${a.task ? " · " + esc(a.task) : ""} · ${esc(ago(a.created))}</span></div>
        <h3>${esc(a.title)}</h3>${ask(a) ? `<p class="nyAsk">${ask(a)}</p>` : ""}</header>
      <div class="nyBody"></div>${a.stage || a.take ? `<footer class="nyAns"></footer>` : ""}`;
    const body = w.querySelector(".nyBody");
    if (k === "plan") planWork(body, a);
    else if (k === "choose") chooseWork(body, a);
    else if (k === "export" || k === "delivered") finalWork(body, a);
    else if (a.take) takeWork(body, a);
    else {
      body.classList.add("nyTicket"); body.appendChild(ticketEl(a));
      body.querySelectorAll("[data-desk]").forEach((b) => { const go = b.onclick; b.onclick = () => { Sheet.close(true); go(); }; });
    }
    if (a.stage || a.take) answers(w.querySelector(".nyAns"), a);
    wireAb(w);
  }
  function ask(a) {
    const seat = a.from && a.from !== "you" ? esc(title(a.from)) : "the seat", p = a.proposal || {};
    switch (kindOf(a)) {
      case "sign": return `Hear what the ${seat} seat handed in. Pass it on to the Producer, send it back with your notes, or change it yourself first: here, or on the Desk.`;
      case "decide": return "Hear it against the song, then accept it, send it back with what has to change, or discard it.";
      case "confirm": return `The Producer heard ${esc(a.take)} and wants to <b>${esc({ accept: "accept it", return: "send it back", discard: "discard it" }[p.decision] || p.decision)}</b>. Confirm it, overrule it, or ask the Producer to listen again.`;
      case "plan": return `${a.from === "producer" ? "The Producer" : seat} wants to hand out these tasks. Nothing starts until you approve. Change a title or a detail, drop a task or add one first if you like.`;
      case "choose": return `The ${seat} seat made ${(a.takes || []).length} versions of ${esc(a.task || "this task")}. Hear each one and keep the one you want.`;
      case "export": return a.mark ? "The crew has nothing left to do. Hear the song as it is, then export the final mix, or say what should change first." : "";
      case "delivered": return "The final mix is rendered. Play it, open its folder, or read the report.";
      default: return "";
    }
  }

  // ---- answering a stop ------------------------------------------------------------------------------------------
  const needsText = (a, o) => (o.do === "return" && !o.confirm) || o.do === "ask" || o.do === "plan_back" || o.do === "more";
  const HINT = { return: "Say what has to change, so the seat can act on it.", ask: "Say what the Producer should listen for.",
    plan_back: "Say what to change in the plan.", more: "Say what the Producer should change before the export." };
  const PLACE = { sign: "A note for the Producer, or what has to change if you send it back",
    decide: "What has to change, if you send it back: bars, tracks, what you heard",
    confirm: "Your note: needed to send it back or to ask again, optional otherwise",
    plan: "What to change, to send the plan back (or a note to go with your OK)",
    choose: "What you liked about it, or what was wrong with all of them",
    export: "What should change first, if you send notes to the Producer", delivered: "A note to keep with it (optional)" };
  function answers(foot, a) {
    const k = kindOf(a), opts = a.options.filter((o) => k !== "choose" || o.do !== "choose");
    const tk = a.take && takeOf(a.take), canAsk = (k === "sign" || k === "decide") && tk && tk.task;
    foot.innerHTML = `<textarea class="nyNote" rows="2" placeholder="${esc(PLACE[k] || "A note to go with your answer (optional)")}"></textarea>
      <div class="nyKeys">${opts.map((o, i) => `<div class="nyA"><button class="key ${i === 0 && o.do !== "return" ? "go" : ""} ${o.do === "discard" ? "warn" : ""}" data-opt="${esc(o.id)}">${esc(o.label.toUpperCase())}</button>
          <span>${esc(explain(a, o))}</span></div>`).join("")}</div>
      <div class="nyKeys2">${canAsk ? `<label class="nyAsk2" title="The seat makes two versions next time, and you choose"><input type="checkbox" class="nyTwo"> if you send it back: two versions next time, and you pick one</label>` : ""}
        <span class="nyErr hidden"></span></div>`;
    foot.querySelectorAll("[data-opt]").forEach((b) => b.onclick = () => answer(a, a.options.find((o) => o.id === b.dataset.opt), foot));
  }
  // what each answer does, in a line under its key (these used to be tooltips only)
  function explain(a, o) {
    const tk = (a.take && takeOf(a.take)) || {}, seat = tk.seat && seatOf(tk.seat) ? title(tk.seat) : "the seat";
    const prod = ST.board.seats.some((s) => s.seat === "producer" && s.occupant && s.occupant.kind === "agent");
    switch (o.do) {
      case "pass": return "The Producer's agent hears it, with your note and anything you changed, and decides.";
      case "accept": return kindOf(a) === "sign" && prod ? "Merge it into the song now. The Producer does not hear it first." : "Merge it into the song now (one undo step).";
      case "return": return o.confirm ? `Back to ${seat} with the Producer's reason and your note.` : `Back to ${seat} with your note. It carries on in the same take and hands in again.`;
      case "discard": return "Throw this take away. The song stays as it is; its task stays open.";
      case "ask": return "The Producer listens again, with your note, before deciding.";
      case "plan_ok": return "The tasks go to their seats and start.";
      case "plan_back": return "The Producer revises the plan with your note. Nothing starts yet.";
      case "export": return "Render the song as it is now as the final mix, measure it and file the report. The files come back here.";
      case "more": return "The Producer gets your notes as a task. You are asked again once they are in.";
      case "later": return "Close this. The crew stays as it is; export from here the next time the crew finishes.";
      case "ok": return "Clear it from Needs You. The files and the report stay where they are.";
      default: return TIP[o.do] || "";
    }
  }
  const TIP = { pass: "Send it on to the Producer's agent, with your note", accept: "Merge it into the song now (one undo step)",
    return: "Back to the seat that made it, with your note; it carries on in the same take", discard: "Close it without merging (it stays on disk)",
    ask: "Start the Producer again on this take, with your note", plan_ok: "The tasks go to their seats", plan_back: "The Producer revises the plan with your note" };
  async function answer(a, o, foot) {
    const note = foot.querySelector(".nyNote"), err = foot.querySelector(".nyErr"), text = note.value.trim();
    err.classList.add("hidden");
    if (needsText(a, o) && !text) {
      err.textContent = a.stage === "choose" ? "Say what was wrong with all of them." : HINT[o.do];
      err.classList.remove("hidden"); note.focus(); return;
    }
    if (o.do === "discard" && !confirm(`Discard ${a.take}? Its work stays on disk but is not merged.`)) return;
    foot.querySelectorAll("button").forEach((b) => b.disabled = true);
    try {
      const two = foot.querySelector(".nyTwo");
      await send(a, o, text, two && two.checked);
    } catch (e) {
      err.textContent = e.message; err.classList.remove("hidden");
      foot.querySelectorAll("button").forEach((b) => b.disabled = false);
    }
  }
  // the answer itself, from the sheet or from the small panel
  async function send(a, o, text, two) {
    const tk = a.take && takeOf(a.take);
    status("answering…", "busy");
    try {
      if (two && o && o.do === "return" && tk && tk.task) await api("task_update", { task: tk.task, options: 2 }, null);
      await api("attention_resolve", { item: a.id, option: o ? o.id : null, text }, null);
    } finally { status(""); }
    hush();
    toast(o && DONE[o.do] ? DONE[o.do](a) : "Answered.", true);
    refresh(true);
  }
  const DONE = { pass: (a) => `${a.take} passed to the Producer.`, accept: (a) => `${a.take} merged into the song.`,
    return: (a) => `${a.take || "It"} went back to the ${title(a.from === "producer" ? (takeOf(a.take) || {}).seat || "seat" : a.from)}.`,
    discard: (a) => `${a.take} discarded.`, ask: () => "The Producer will hear it again.", plan_ok: () => "Plan approved: the tasks go to their seats.",
    plan_back: () => "The plan went back to the Producer.", choose: () => "Kept. The others were put away.",
    export: () => "Rendering the final mix. It comes back here when it is done.", more: () => "Your notes went to the Producer.",
    later: () => "Not exported.", ok: () => "Cleared." };

  // ---- the end of the job: export the final mix, then its files and numbers ---------------------------------------
  function finalWork(body, a) {
    const lines = String(a.detail || "").split(/\n+/).filter(Boolean);
    const files = a.files || [], heard = files.filter((f) => /\.(wav|flac|ogg|mp3)$/i.test(f));
    const name = (f) => f.split(/[\\/]/).pop();
    body.innerHTML = `${a.stage === "export" ? `<div class="opts hear"><span class="ab"><button class="key" data-ab="session" title="Render and play the song as it is now">\u25b6 SONG AS IT IS</button></span>
        <button class="key" data-k="deskSong" title="See the song as it is on the Desk">OPEN ON DESK</button></div>` : ""}
      ${files.length ? `<ul class="nyFiles">${files.map((f) => `<li>${heard.includes(f) ? `<button class="key" data-play="${esc(f)}" title="Play it">\u25b6</button>` : `<span class="nyFileGap"></span>`}
          <b>${esc(name(f))}</b><code title="${esc(f)}">${esc(f)}</code>
          <button class="mini" data-copy="${esc(f)}" title="Copy the full path">COPY PATH</button>
          <button class="mini" data-reveal="${esc(f)}" title="Show it in its folder">SHOW IN FOLDER</button></li>`).join("")}</ul>` : ""}
      ${a.report ? `<div class="opts"><button class="key" data-report="${esc(a.report)}" title="Its numbers, what is still open, and what made it">READ ${esc(a.report)}</button></div>` : ""}
      <div class="nyFinal">${lines.filter((l) => !/^(File|Folder): /.test(l) || !files.length).map((l) => `<p>${esc(l)}</p>`).join("")}</div>`;
    const ds = body.querySelector('[data-k="deskSong"]'); if (ds) ds.onclick = () => deskAt(null);
    body.querySelectorAll("[data-play]").forEach((b) => b.onclick = async () => {
      if (b.classList.contains("playing")) { N.hear.pause(); b.classList.remove("playing"); return; }
      hush(); N.hear.src = "/api/audio?file=" + encodeURIComponent(b.dataset.play) + "&t=" + Date.now();
      try { await N.hear.play(); body.querySelectorAll(".playing").forEach((x) => x.classList.remove("playing")); b.classList.add("playing"); N.hear.onended = () => b.classList.remove("playing"); }
      catch (e) { toast(e.message); }
    });
    body.querySelectorAll("[data-copy]").forEach((b) => b.onclick = () => navigator.clipboard.writeText(b.dataset.copy).then(() => toast("Path copied.", true), () => toast(b.dataset.copy, true)));
    body.querySelectorAll("[data-reveal]").forEach((b) => b.onclick = () => api("reveal", { file: b.dataset.reveal }, null).catch((e) => toast(e.message)));
  }

  // ---- what a take changes, each line with a key to hear it there and one to open it there on the Desk ----------
  const firstBar = (what) => { const m = /\bbars? (\d+)/.exec(what || ""); return m ? +m[1] : null; };
  // from a bar before the change, so you hear it come in (the A/B keys then switch at that place)
  function hearAt(take, bar) { N.hear.pause(); audition(take, bar ? beatToSec(Math.max(0, bar - 2) * bpb()) : 0); }
  async function deskAt(take, bar, where) {
    hush(); N.hear.pause(); Sheet.close(true); await openTake(take || null);
    if (!S.doc) return;
    const t = where && S.doc.tracks.find((x) => x.name === where), b = bar ? (bar - 1) * bpb() : null;
    if (t) { pickTrack(t.id); revealLane(t.id); }
    if (b != null) { setPlayhead(b); lanesWrap.scrollLeft = Math.max(0, b * S.zoom - 120); drawArrangement(); }
    // a part's notes: its clip at that bar in the piano roll, scrolled to the bar
    const c = t && b != null && t.kind !== "audio" && (t.clips.find((x) => x.start <= b && b < x.start + x.length)
      || t.clips.slice().sort((x, y) => Math.abs(x.start - b) - Math.abs(y.start - b))[0]);
    if (c) { S.sel.clip = c.id; S.sel.notes.clear(); focusRoll(); rollWrap.scrollLeft = Math.max(0, (b - c.start - bpb()) * S.rollZoom); drawRoll(); }
  }
  function changeRows(ul, take, changes, after = "") {
    ul.innerHTML = changes.map((c, i) => {
      const bar = firstBar(c.what), TK = take.toUpperCase();
      return `<li class="${c.cls || ""}" data-i="${i}"><span class="nyGo">
          <button class="mini" data-k="hearAt" title="Hear ${esc(TK)} from just before ${bar ? `bar ${bar}` : "the top"}">▶ ${bar ? `BAR ${bar}` : "TOP"}</button>
          <button class="mini" data-k="deskAt" title="Open ${esc(TK)} on the Desk${bar ? ` at bar ${bar}` : ""}${c.where ? `, on ${esc(c.where)}` : ""}">DESK</button></span>
        <b>${esc(c.where)}</b> ${esc(c.what)}</li>`;
    }).join("") + after || "<li>No changes.</li>";
    ul.querySelectorAll("li[data-i]").forEach((li) => {
      const c = changes[+li.dataset.i], bar = firstBar(c.what);
      li.querySelector('[data-k="hearAt"]').onclick = () => hearAt(take, bar);
      li.querySelector('[data-k="deskAt"]').onclick = () => deskAt(take, bar, c.where);
    });
  }
  // where the Desk opens a take: on its first change that names bars
  const firstChange = (d) => { const c = (d && d.changes || []).find((x) => firstBar(x.what)) || (d && d.changes || [])[0]; return c ? [firstBar(c.what), c.where] : [null, null]; };

  // ---- a take: its work as its seat sees it, A/B, and room to change it ------------------------------------------
  function takeWork(body, a) {
    const tk = takeOf(a.take) || {}, p = a.proposal, TK = a.take.toUpperCase();
    const who = tk.seat && seatOf(tk.seat) ? title(tk.seat) : "", theirs = who ? `${who}'s` : "their";
    const mine = ST.board.takes.find((t) => t.replaces === a.take && t.state === "open");
    body.innerHTML = `${p ? `<div class="nyVerdict v-${esc(p.decision)}"><span class="legend">THE PRODUCER SAYS</span>
        <b>${esc({ accept: "ACCEPT", return: "SEND IT BACK", discard: "DISCARD" }[p.decision] || p.decision)}</b>${p.reason ? `<p>${esc(p.reason)}</p>` : ""}</div>` : ""}
      ${tk.summary ? `<div class="nySum"><span class="legend">${esc(who || "Their")} summary</span><p>${esc(tk.summary)}</p></div>` : ""}
      <div class="nyBar"><span class="legend">HEAR IT</span>${abKeys(a.take)}
        <button class="key" data-k="desk" title="Open ${esc(TK)} on the Desk, at its first change">OPEN ON DESK</button><span class="spacer"></span>
        <span class="vfd small nySrc">${esc(TK)} · ${tk.returns ? `CAME BACK ${tk.returns}× · ` : ""}<span class="amb nyN">…</span></span></div>
      <div class="nyWhat"><span class="legend">WHAT ${esc(TK)} CHANGES · ▶ PLAYS IT FROM JUST BEFORE THERE · DESK OPENS IT THERE</span>
        <ul class="changes nyChg"><li>reading…</li></ul></div>
      ${who ? `<div class="nyHands"><span class="legend">OR GO HANDS-ON</span>
        <button class="nyHand" data-k="desk"><b>EDIT ${esc(theirs.toUpperCase())} TAKE</b><span>Open ${esc(TK)} on the Desk and change what they made: notes, instruments, the mix. Then come back here, or press SIGN OFF on the Desk, to pass it on or accept it.</span></button>
        <button class="nyHand" data-k="mine"><b>${mine ? `CONTINUE YOUR VERSION (${esc(mine.id.toUpperCase())})` : "START FROM THE ORIGINAL"}</b><span>Your own take of the song as it is, without ${esc(theirs)} work. ${esc(TK)} waits here until you hand yours over, then it is put away.</span></button></div>`
        : `<div class="nyHands one"><button class="nyHand" data-k="desk"><b>OPEN ON THE DESK</b><span>See and change ${esc(TK)} in the arrangement, piano roll and mixer, then come back here to answer.</span></button></div>`}
      <div class="nyYours hidden"><span class="legend">WHAT YOU CHANGED IN ${esc(TK)} SINCE IT WAS HANDED IN</span><ul class="changes"></ul></div>
      <div class="legend nyWorkH">${esc(who ? who.toUpperCase() + "'S" : "THE")} WORK IN ${esc(TK)} · WHAT YOU CHANGE HERE GOES INTO THE TAKE</div>
      <div class="nyWork"><div class="empty">Reading ${esc(a.take)}…</div></div>`;
    let first = [null, null];
    body.querySelectorAll('[data-k="desk"]').forEach((b) => b.onclick = () => deskAt(a.take, ...first));
    const mk = body.querySelector('[data-k="mine"]');
    if (mk) mk.onclick = async () => {
      mk.disabled = true;
      try {
        const r = await api("your_version", { item: a.id }, null);
        hush(); Sheet.close(true); await openTake(r.take);
        toast(r.continued ? `Back in ${r.take}, your version.` : `${r.take} is your version, cut from the song without ${a.take}. Hand it over from the Desk when it is ready.`, true);
      } catch (e) { toast(e.message); mk.disabled = false; }
    };
    N.B = { data: null, version: null, take: a.take, hidden: new Set(), err: null, busy: false, hold: 0, focus: null, seat: tk.seat };
    loadWork();
    const yours = () => api("take_yours", { take: a.take }, null).then((y) => {
      const box = document.contains(body) && body.querySelector(".nyYours"); if (!box) return;
      box.classList.toggle("hidden", !y.changes.length);
      box.querySelector("ul").innerHTML = y.changes.map((c) => { const i = c.indexOf(": "); return `<li><b>${esc(i > 0 ? c.slice(0, i) : c)}</b> ${esc(i > 0 ? c.slice(i + 2) : "")}</li>`; }).join("");
    }).catch(() => {});
    (N.reDiff = () => yours() && api("take_diff", { take: a.take }, null).then((d) => {
      if (!document.contains(body)) return;
      const ul = body.querySelector(".nyChg"), out = new Set((d.outside_seat || []).map((x) => x.split(":")[0]));
      const conf = (d.session_moved && d.session_moved.conflicts) || [];
      first = firstChange(d);
      changeRows(ul, a.take, d.changes.map((c) => ({ ...c, cls: out.has(c.where) ? "out" : "" })),
        conf.map((c) => `<li class="conf">conflict · ${esc(c.where)}: ${esc(c.why || "")}</li>`).join(""));
      body.querySelector(".nyN").textContent = `${d.changes.length} CHANGE${d.changes.length === 1 ? "" : "S"}${conf.length ? ` · ${conf.length} CLASH` : ""}`;
    }).catch(() => {}))();
  }
  async function loadWork() {
    const B = N.B; if (!B) return;
    const seat = B.seat && seatOf(B.seat) ? B.seat : "arranger";  // a take cut for no seat reads like the note seats'
    try { const r = await api("seat_bench", { seat, take: B.take, have: B.version }, null); if (!r.unchanged) { B.data = r; B.version = r.version; } B.err = null; }
    catch (e) { B.err = e.message; }
    if (N.B === B) drawWork();
  }
  function drawWork() {
    const B = N.B, box = N.el && N.el.querySelector(".nyWork"); if (!B || !box) return;
    const d = B.data;
    if (!d) { box.innerHTML = `<div class="empty">${esc(B.err || "Reading…")}</div>`; return; }
    const s = seatOf(B.seat) || seatOf("arranger");
    if (d.view === "sound") return sounds(box, d, B);
    if (d.view === "mix") {
      return TTConsole.render(box, d, B, { take: B.take, active: () => !!N.el, redraw: drawWork,
        edited: () => { delete AB.cache[B.take]; }, reload: async () => { B.version = null; await loadWork(); N.reDiff(); } });
    }
    if (d.view === "picture") return workPicture(box, d, B, s);
    workRoll(box, d, B, s);
    // the part chips redraw this workspace, not the seat's bench in the rack
    box.querySelectorAll("[data-trk]").forEach((b) => b.onclick = () => { B.hidden.has(b.dataset.trk) ? B.hidden.delete(b.dataset.trk) : B.hidden.add(b.dataset.trk); drawWork(); });
  }
  // Sound: one slot per part, what it was before this take, a key to hear the sound alone, and CHANGE to swap it
  // in the take from the instrument browser, right here.
  function sounds(box, d, B) {
    const midi = d.tracks.map((t, i) => [t, i]).filter(([t]) => t.kind === "midi");
    box.innerHTML = midi.length ? `<div class="nySlots">${midi.map(([t, i]) => {
      const can = t.instrument && /^(synth|kit|drum|patch|vst3|sfz):/.test(t.instrument), moved = t.new || (t.was && "instrument" in t.was);
      return `<div class="nySlot ${moved ? "moved" : ""}" style="--c:${trackColor(t, i)}" data-trk="${esc(t.id)}">
        <div class="nm"><b>${esc(t.name)}</b><span>${esc(t.role || "")}${(t.clips || []).length ? "" : " · no part yet"}</span></div>
        <div class="nyInst"><span class="vfd small">${esc(t.instrument || "no instrument")}</span>
          ${t.was && "instrument" in t.was ? `<span class="wasI">was ${esc(t.was.instrument || "nothing")}</span>` : t.new ? `<span class="wasI">new track</span>` : `<span class="wasI dim">unchanged</span>`}</div>
        <div class="nyK">${can ? `<button class="key" data-k="hear" title="A short phrase on this sound alone, in the song's key and tempo">▶ SOUND</button>` : ""}
          <button class="key" data-k="change" title="Choose another instrument for this part, in the take">CHANGE…</button></div></div>`;
    }).join("")}</div><p class="nyHint">Hear the parts together with B above. CHANGE swaps an instrument in ${esc(B.take.toUpperCase())}; the Producer is told what you changed when you pass it on.</p>`
      : `<div class="empty">No instrument tracks in this take.</div>`;
    box.querySelectorAll("[data-k=hear]").forEach((b) => b.onclick = async () => {
      const t = d.tracks.find((x) => x.id === b.closest("[data-trk]").dataset.trk);
      if (b.classList.contains("playing")) { N.hear.pause(); b.classList.remove("playing"); return; }
      hush(); b.disabled = true; status("rendering a phrase…", "busy");
      try {
        const r = await api("gear_audition", { item: t.instrument, phrase: "auto", live: false }, null);
        N.hear.src = "/api/audio?file=" + encodeURIComponent(r.file) + "&t=" + Date.now(); await N.hear.play();
        box.querySelectorAll(".playing").forEach((x) => x.classList.remove("playing")); b.classList.add("playing");
        N.hear.onended = () => b.classList.remove("playing");
        if (r.silent) toast("That phrase was silent: the instrument has no sound loaded.", true);
      } catch (e) { toast(e.message); }
      status(""); b.disabled = false;
    });
    box.querySelectorAll("[data-k=change]").forEach((b) => b.onclick = () => browse(box, d, B, d.tracks.find((x) => x.id === b.closest("[data-trk]").dataset.trk)));
  }
  async function browse(box, d, B, t) {
    let list;
    try { list = await deviceItems(true); } catch (e) { toast(e.message); return; }
    B.hold++;  // the board may redraw meanwhile: keep the browser
    box.innerHTML = `<div class="nyBrowse"><div class="nyBrowseBar"><span class="legend">INSTRUMENT FOR</span><b>${esc(t.name)}</b>
      <span class="muted">now ${esc(t.instrument || "none")}</span><span class="spacer"></span><button class="key" data-k="back">BACK</button></div><div class="nyBrowseHost"></div></div>`;
    const back = () => { B.hold = Math.max(0, B.hold - 1); N.hear.pause(); drawWork(); };
    box.querySelector('[data-k="back"]').onclick = back;
    deviceBrowser(box.querySelector(".nyBrowseHost"), list, true, { current: t.instrument, hear: N.hear,
      use: (i) => i.id === t.instrument ? "KEEP" : `USE ON ${t.name.toUpperCase()}`,
      onPick: async (it) => {
        if (it.missing) { toast("Its plug-in file is gone"); return; }
        if (it.id === t.instrument) { back(); return; }
        try {
          status("changing the instrument…", "busy");
          await api("track_update", { track: t.id, instrument: it.id }, B.take);
          status(""); delete AB.cache[B.take]; toast(`${t.name} now plays ${it.name} in ${B.take}.`, true);
        } catch (e) { status(""); toast(e.message); }
        B.hold = Math.max(0, B.hold - 1); N.hear.pause(); B.version = null; loadWork(); N.reDiff();
      } });
  }

  // ---- a plan: the tasks, editable, and what the Producer also changed on the session ----------------------------
  function planWork(body, a) {
    const rows = (a.tasks || []).map((id) => taskOf(id) || { id, missing: true });
    const seats = ST.board.seats.filter((s) => s.occupant).map((s) => s.seat);
    body.innerHTML = `<div class="nyPlan">
      <div class="nyPlanHead"><span>TASK</span><span>SEAT</span><span>WHAT IT IS</span><span>AFTER</span><span></span></div>
      ${rows.map((t) => t.missing ? `<div class="nyT gone"><span class="id">${esc(t.id)}</span><span class="muted">no longer on the board</span></div>`
        : `<div class="nyT ${t.state === "cancelled" ? "gone" : ""}" data-t="${esc(t.id)}">
          <span class="id">${esc(t.id)}</span><span class="tag">${esc(title(t.seat).toUpperCase())}</span>
          <div class="nyTx"><input class="nyTi" data-f="title" value="${esc(t.title)}" ${t.state === "cancelled" ? "disabled" : ""} title="The task's title">
            <textarea class="nyTd" data-f="detail" rows="2" placeholder="Detail: what to make, which tracks and bars, what done sounds like" ${t.state === "cancelled" ? "disabled" : ""}>${esc(t.detail || "")}</textarea></div>
          <span class="dep">${(t.depends || []).length ? esc(t.depends.join(", ")) : "—"}</span>
          ${t.state === "cancelled" ? `<button class="key" data-k="restore" title="Put it back in the plan">RESTORE</button>` : `<button class="key warn" data-k="drop" title="Take this task out of the plan (cancelled)">DROP</button>`}</div>`).join("")}
      <div class="nyT add"><span class="id">+</span><select class="nySeat" title="Which seat does it">${seats.map((s) => `<option value="${esc(s)}">${esc(title(s))}</option>`).join("")}</select>
        <div class="nyTx"><input class="nyTi" data-new="title" placeholder="Add a task to this plan: one outcome, e.g. “A bridge, bars 17-24”">
          <textarea class="nyTd" data-new="detail" rows="1" placeholder="Detail (optional)"></textarea></div>
        <input class="nyDep" data-new="deps" placeholder="after T2…" title="Task ids that must finish first"><button class="key" data-k="add">ADD</button></div>
      ${(a.changes || []).length ? `<div class="nyAlso"><span class="legend">THE PRODUCER ALSO CHANGED THE SESSION · IN THE SONG NOW, UNDOABLE</span>
        <ul class="changes">${a.changes.map((c) => { const i = c.indexOf(": "); return `<li><b>${esc(i > 0 ? c.slice(0, i) : c)}</b> ${esc(i > 0 ? c.slice(i + 2) : "")}</li>`; }).join("")}</ul></div>` : ""}
    </div>`;
    body.querySelectorAll(".nyT[data-t] [data-f]").forEach((f) => f.onchange = async () => {
      const id = f.closest("[data-t]").dataset.t, v = f.value.trim();
      if (f.dataset.f === "title" && !v) { toast("A task needs a title"); f.value = taskOf(id).title; return; }
      try { await api("task_update", { task: id, [f.dataset.f]: f.dataset.f === "title" ? v : f.value }, null); f.classList.add("saved"); setTimeout(() => f.classList.remove("saved"), 900); }
      catch (e) { toast(e.message); }
    });
    body.querySelectorAll(".nyT[data-t] [data-k]").forEach((b) => b.onclick = async () => {
      const id = b.closest("[data-t]").dataset.t;
      try { await api("task_update", { task: id, state: b.dataset.k === "drop" ? "cancelled" : "queued" }, null); N.sig = ""; refresh(true); }
      catch (e) { toast(e.message); }
    });
    body.querySelector('[data-k="add"]').onclick = async () => {
      const f = (k) => body.querySelector(`[data-new="${k}"]`).value.trim();
      if (!f("title")) { toast("Give the task a title"); body.querySelector('[data-new="title"]').focus(); return; }
      try {
        await api("task_add", { seat: body.querySelector(".nySeat").value, title: f("title"), detail: f("detail"), plan: a.id,
          depends: f("deps") ? f("deps").split(/[\s,]+/).filter(Boolean) : [] }, null);
        N.sig = ""; refresh(true);
      } catch (e) { toast(e.message); }
    };
  }

  // ---- options: side by side, hear each, keep one ----------------------------------------------------------------
  function chooseWork(body, a) {
    const ids = a.takes || [];
    body.innerHTML = `<div class="nyBar"><span class="ab"><button class="key" data-ab="session" title="The song as it is now, without any of them">▶ THE SONG NOW</button></span>
        <span class="muted">Play one, then another: switching keeps your place.</span></div>
      <div class="nyChoose" style="grid-template-columns:repeat(${Math.max(1, ids.length)}, minmax(0, 1fr))">${ids.map((id, i) => {
        const tk = takeOf(id) || {}, o = a.options.find((x) => x.take === id);
        return `<div class="nyOpt" data-take="${esc(id)}"><div class="legend">OPTION ${letter(i)} · ${esc(id.toUpperCase())}</div>
          <h4>${esc((tk.name || id).replace(/^option [a-z]:\s*/i, ""))}</h4>${tk.summary ? `<p>${esc(tk.summary)}</p>` : ""}
          <div class="row"><span class="ab"><button class="key" data-ab="${esc(id)}">▶ PLAY ${letter(i)}</button></span>
            <button class="key" data-desk-opt="${esc(id)}" title="Open ${esc(id.toUpperCase())} on the Desk, at its first change">DESK</button><span class="spacer"></span>
            ${o ? `<button class="key go" data-use="${esc(o.id)}">KEEP ${letter(i)}</button>` : ""}</div>
          <ul class="changes"><li>reading…</li></ul></div>`;
      }).join("")}</div>`;
    for (const id of ids) {
      const show = (d) => { const ul = body.querySelector(`.nyOpt[data-take="${CSS.escape(id)}"] ul`); if (ul) changeRows(ul, id, d.changes); };
      if (N.diffs[id]) show(N.diffs[id]);
      else api("take_diff", { take: id }, null).then((d) => { N.diffs[id] = d; if (document.contains(body)) show(d); }).catch(() => {});
    }
    body.querySelectorAll("[data-desk-opt]").forEach((b) => b.onclick = async () => {
      const id = b.dataset.deskOpt;
      try { N.diffs[id] = N.diffs[id] || await api("take_diff", { take: id }, null); } catch { /* open it at the top */ }
      deskAt(id, ...firstChange(N.diffs[id]));
    });
    body.querySelectorAll("[data-use]").forEach((b) => b.onclick = () => answer(a, a.options.find((o) => o.id === b.dataset.use), N.el.querySelector(".nyAns")));
  }

  // ---- the small panel in the Studio room: hear it and answer it there; its title opens the sheet for the rest ----
  const KEY = { pass: "PASS ON", accept: "ACCEPT", discard: "DISCARD", ask: "HEAR AGAIN…", plan_ok: "APPROVE", plan_back: "REVISE…", export: "EXPORT",
    more: "NOTES…", later: "NOT NOW", ok: "CLEAR", seat: "RESEAT…", edit: "REWRITE…", cancel: "CANCEL TASK", stop: "STOP CREW" };
  const SURE = { discard: 1, cancel: 1, stop: 1 };  // these ask for a second press
  function quick(a) {
    const k = kindOf(a), hear = [], acts = [], stop = a.stage || a.take;
    if (k === "choose") (a.takes || []).forEach((id, i) => {
      const o = a.options.find((x) => x.take === id);
      hear.push([id, letter(i), `Hear option ${letter(i)} (${id})`]);
      if (o) acts.push({ label: `KEEP ${letter(i)}`, o, tip: `Keep ${((takeOf(id) || {}).name || id)}; the others are put away` });
    });
    else if (a.take) hear.push([a.take, "HEAR", `Hear the song with ${a.take} in it`], ["session", "NOW", "The song as it is now, without it. Switching keeps your place."]);
    else if (k === "export") hear.push(["session", "HEAR", "Hear the song as it is now"]);
    else if (!stop) {
      const tks = ticketTakes(a).slice(0, 2);
      if (tks.length) tks.forEach((id) => hear.push([id, id.toUpperCase(), `Hear the song with ${id} in it`]));
      else if (a.from !== "you" && LISTEN.test(`${a.title} ${a.detail || ""}`)) hear.push(["session", "HEAR", "Hear the song as it is now"]);
    }
    const file = k === "delivered" && (a.files || []).find((f) => /\.(wav|flac|ogg|mp3)$/i.test(f));
    for (const o of a.options) {
      if (k === "choose" && o.do === "choose") continue;
      const note = !!stop && needsText(a, o);
      acts.push({ label: o.do === "return" ? (k === "choose" ? "NONE…" : note ? "SEND BACK…" : "SEND BACK") : KEY[o.do] || String(o.label).toUpperCase(), o, note,
        hint: k === "choose" ? "What was wrong with all of them" : HINT[o.do], tip: stop ? explain(a, o) : o.detail || o.label });
    }
    if (!stop) {
      if (!a.options.length) for (const [l, say, more] of a.from === "you" ? [["TRY AGAIN", "Sorted. Try again."]] : REPLIES[LISTEN.test(`${a.title} ${a.detail || ""}`) ? "listen" : "ask"])
        acts.push({ label: l, say, note: !!more, hint: "What has to change", tip: say });
      acts.push({ label: "REPLY…", say: "", note: true, hint: "Answer in your own words", tip: "Answer in your own words" });
    }
    return { hear, file, acts };
  }
  // enough to answer on: the plan's tasks, the Producer's reason, the seat's own summary
  function gist(a) {
    const k = kindOf(a), tk = (a.take && takeOf(a.take)) || {};
    if (k === "plan") {
      const ts = (a.tasks || []).map(taskOf).filter((t) => t && t.state !== "cancelled"), n = ts.length > 4 ? 3 : 4;
      return ts.slice(0, n).map((t) => `${title(t.seat)}: ${t.title}`).concat(ts.length > n ? [`+ ${ts.length - n} more`] : []);
    }
    const s = k === "confirm" ? (a.proposal || {}).reason : a.take ? tk.summary : k === "choose" || k === "delivered" ? "" : a.detail;
    return s ? [String(s).split(/\n/)[0]] : [];
  }
  function card(a) {
    const k = kindOf(a), q = quick(a);
    const el = h(`<article class="nyLine k-${k}" data-id="${esc(a.id)}">
      <button class="nqOpen" title="Open it on the Needs You sheet: everything about it, and room to change it"><span class="nqTop"><span class="nyVerb k-${k}">${VERB[k]}</span><span class="nyFrom">${esc(from(a))} · ${esc(a.id)}</span><i>⤢</i></span>
        <b>${esc(a.title)}</b>${gist(a).map((s) => `<span class="nqGist">${esc(s)}</span>`).join("")}</button>
      <div class="nqKeys">${q.hear.length || q.file ? `<span class="nqHear">${q.hear.map(([t, l, tip]) => `<button class="key" data-ab="${esc(t)}" title="${esc(tip)}">▶ ${esc(l)}</button>`).join("")}${q.file ? `<button class="key" data-file title="Play the final mix">▶ PLAY</button>` : ""}</span>` : ""}
        ${q.acts.map((x, i) => `<button class="key ${i === 0 && stopKind(a) && k !== "choose" ? "go" : ""} ${x.o && SURE[x.o.do] ? "warn" : ""}" data-act="${i}" title="${esc(x.tip || "")}"><span>${esc(x.label)}</span></button>`).join("")}</div>
      <div class="nqNote hidden"><textarea rows="2"></textarea><span><button class="key" data-k="no" title="Leave it (Esc)">BACK</button><button class="key go" data-k="send" title="Send it (Enter)">SEND</button></span></div>
      <div class="nqErr hidden"></div></article>`);
    const note = el.querySelector(".nqNote"), text = note.querySelector("textarea"), err = el.querySelector(".nqErr"), keys = el.querySelector(".nqKeys");
    const fail = (m) => { err.textContent = m; err.classList.toggle("hidden", !m); };
    let cur = null;
    const go = async (o, say) => {
      fail(""); el.classList.add("sent"); el.querySelectorAll("button").forEach((b) => b.disabled = true);
      try { await send(a, o, say); }
      catch (e) { fail(e.message); el.classList.remove("sent"); el.querySelectorAll("button").forEach((b) => b.disabled = false); }
    };
    const shut = () => { note.classList.add("hidden"); keys.classList.remove("hidden"); fail(""); const b = cur != null && keys.querySelector(`[data-act="${cur}"]`); cur = null; if (b) b.focus(); };
    const fire = () => {
      const x = q.acts[cur], t = text.value.trim();
      if (!t) { fail((x.hint || "Write a note").replace(/\.$/, "") + "."); text.focus(); return; }
      go(x.o || null, x.say ? `${x.say}${t}` : t);
    };
    el.querySelector(".nqOpen").onclick = () => open(a.id);
    keys.querySelectorAll("[data-act]").forEach((b) => b.onclick = () => {
      const i = +b.dataset.act, x = q.acts[i], lab = b.querySelector("span");
      if (x.note) { cur = i; text.placeholder = `${(x.hint || "Your note").replace(/\.$/, "")}…`; keys.classList.add("hidden"); note.classList.remove("hidden"); text.focus(); note.scrollIntoView({ block: "nearest" }); return; }
      if (x.o && SURE[x.o.do] && !b.classList.contains("armed")) {
        b.classList.add("armed"); lab.textContent = "SURE?";
        setTimeout(() => { b.classList.remove("armed"); lab.textContent = x.label; }, 2600); return;
      }
      if (x.o && !stopKind(a)) optionDo(a, x.o, "", (id, say) => go(x.o, say || ""));
      else go(x.o || null, x.say || "");
    });
    note.querySelector('[data-k="no"]').onclick = shut; note.querySelector('[data-k="send"]').onclick = fire;
    text.onkeydown = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); shut(); }
      else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); fire(); }
    };
    const f = el.querySelector("[data-file]"); if (f) f.onclick = () => { hush(); playFile(q.file); };
    wireAb(el);
    return el;
  }
  const stopKind = (a) => !!(a.stage || a.take);
  const bayOf = (a) => JSON.stringify([a.id, a.title, a.stage, a.kind, a.take, a.takes, a.options, a.files, gist(a)]);
  // cards are kept while their item is the same, so a note you are writing and a held key survive the board's refreshes
  function bay(box) {
    const all = items(), have = new Map([...box.querySelectorAll(":scope > .nyLine")].map((e) => [e.dataset.id, e]));
    const want = all.map((a) => {
      const old = have.get(a.id), sig = bayOf(a);
      if (old && (old._sig === sig || focusedIn(old)) && !old.classList.contains("sent")) return old;
      const el = card(a); el._sig = sig; return el;
    });
    if (!all.length) {
      if (!box.querySelector(".nyClear")) box.innerHTML = `<div class="empty nyClear"><i class="lamp green"></i><span>ALL CLEAR</span><small>Nothing is waiting on you.</small></div>`;
      return;
    }
    const now = [...box.children];
    if (now.length === want.length && now.every((e, i) => e === want[i])) return;
    now.forEach((e) => { if (!want.includes(e)) e.remove(); });
    want.forEach((e, i) => { if (box.children[i] !== e) box.insertBefore(e, box.children[i] || null); });
    wireAb(box);  // and light the one that is playing
  }

  // ---- INVOLVE: how much stops at you ----------------------------------------------------------------------------
  const PRESET = [["hands_off", "HANDS OFF", "Every hand-in goes straight to the Producer. You hear the finished song."],
    ["co_producer", "CO-PRODUCER", "The Producer's decisions on takes, and the plans it hands out, wait for your OK."],
    ["every", "EVERY HAND-IN", "Every seat's work stops at you before the Producer hears it, and so do the Producer's calls."]];
  const SHORT = { hands_off: "HANDS OFF", co_producer: "CO-PRODUCER", every: "EVERY HAND-IN", custom: "YOUR PICK" };
  function renderInvolve() {
    const b = $("#involveBtn"); if (!b) return;
    const bd = ST.board, aw = bd && bd.away && bd.away.on;
    b.disabled = !bd;
    b.querySelector("span").textContent = bd ? SHORT[bd.involve] || "HANDS OFF" : "HANDS OFF";
    b.querySelector(".lamp").className = "lamp" + (aw ? " amber" : bd && bd.involve !== "hands_off" ? " green" : "");
    b.title = (aw ? `AWAY: stops go through after ${bd.away.minutes} min. ` : "") + "How much of the crew's work stops at you";
    const pop = $("#involvePop"); if (pop && !pop.classList.contains("hidden")) drawInvolve(pop);
  }
  function drawInvolve(pop) {
    const bd = ST.board; if (!bd) return;
    const aw = bd.away && bd.away.on, signed = bd.seats.filter((s) => s.signoff).map((s) => s.title);
    pop.innerHTML = `<div class="popH">WHAT STOPS AT YOU</div>
      <div class="invRows">${PRESET.map(([k, l, d]) => `<button data-p="${k}" class="${bd.involve === k ? "on" : ""}"><b>${l}</b><span>${esc(d)}</span></button>`).join("")}</div>
      <p class="popHint">${bd.involve === "custom" ? `Now: ${esc(signed.join(", "))} sign off. ` : ""}Or use SIGN OFF on single seats in the rack.</p>
      <div class="popH">WHILE YOU ARE AWAY</div>
      <div class="invAway"><button class="key toggle ${aw ? "on" : ""}" data-k="away" title="Stops that wait this long go through as if their switch were off">AWAY</button>
        <span>let stops through after</span><select data-k="min">${[5, 10, 20, 45, 90].map((m) => `<option value="${m}" ${(aw ? bd.away.minutes : 20) == m ? "selected" : ""}>${m} min</option>`).join("")}</select></div>
      <p class="popHint">A choice between versions still waits for you, and so does a hand-in when no agent sits in the Producer seat.</p>`;
    pop.querySelectorAll("[data-p]").forEach((x) => x.onclick = () => call("crew_involve", { preset: x.dataset.p }));
    const min = pop.querySelector('[data-k="min"]');
    pop.querySelector('[data-k="away"]').onclick = () => call("away_set", { on_: !aw, minutes: +min.value });
    min.onchange = () => { if (aw) call("away_set", { on_: true, minutes: +min.value }); };
  }
  function wireInvolve() {
    const b = $("#involveBtn"), pop = $("#involvePop"); if (!b || !pop) return;
    b.onclick = (e) => {
      e.stopPropagation();
      if (!pop.classList.contains("hidden")) { pop.classList.add("hidden"); return; }
      const r = b.getBoundingClientRect();
      pop.style.top = `${r.bottom + 6}px`; pop.style.left = `${Math.max(8, Math.min(innerWidth - 348, r.left - 120))}px`;
      pop.classList.remove("hidden"); drawInvolve(pop);
    };
    addEventListener("mousedown", (e) => { if (!pop.classList.contains("hidden") && !pop.contains(e.target) && e.target !== b && !b.contains(e.target)) pop.classList.add("hidden"); });
    addEventListener("keydown", (e) => { if (e.key === "Escape") pop.classList.add("hidden"); });
  }
  wireInvolve();
  return { open, update, bay, renderInvolve, kindOf, VERB, get openId() { return N.el ? N.cur : null; } };
})();
window.TTNeeds = TTNeeds;

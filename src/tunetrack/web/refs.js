// Reference tracks on the Brief tab: recordings the piece takes something from. Each is measured once (reference.py);
// its tiles say what was found, and pressing one chooses whether the crew borrows it.
"use strict";
const Refs = (() => {
  let key = "", data = null, error = "", busy = "";
  const open = new Set();
  const clock = (t) => `${Math.floor(Math.round(t) / 60)}:${String(Math.round(t) % 60).padStart(2, "0")}`;
  const sig = () => JSON.stringify([S.path, S.take || "", (S.doc.brief || {}).reference_tracks || [], (S.doc.brief || {}).reference_file || ""]);
  const listed = () => ((S.doc.brief || {}).reference_tracks || []).length + ((S.doc.brief || {}).reference_file ? 1 : 0);

  // level through the song (0 = its loudest moment), with a line where each section starts
  function curve(r) {
    const W = 600, H = 44, n = r.curve.length, y = (v) => (v == null ? H : Math.min(H, 3 + (-v / 24) * (H - 3)));
    const pts = r.curve.map((v, i) => `${((i + 0.5) / n * W).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
    let at = 0;
    const cuts = r.form.sections.map((s) => { const x = at / r.seconds * W, w = s.seconds / r.seconds * W; at += s.seconds;
      return `<g><title>${esc(`${s.at}, ${s.seconds} s (about ${s.beats} beats)\n${s.level_db} dB under the loudest section\n${s.attacks_per_s} attacks a second`)}</title><rect x="${x}" width="${w}" height="${H}" class="hit"/>${x ? `<path d="M${x} 0V${H}" class="cut"/>` : ""}</g>`; }).join("");
    return `<svg class="rfC" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Level through the song, with its sections"><polygon points="0,${H} ${pts} ${W},${H}"/>${cuts}</svg>`;
  }
  const TILES = [
    ["mix", "Mix", (r) => [`${r.mix.lufs} LUFS`, `loudness range ${r.mix.loudness_range_lu ?? 0} LU`], "Every listen compares the mix with it: tone, dynamics, width"],
    ["form", "Form", (r) => [`${r.form.sections.length} section${r.form.sections.length === 1 ? "" : "s"}`, "where the sound changes"], "The Producer plans the sections and the energy from its shape"],
    ["groove", "Groove", (r) => [`${r.groove.tempo} BPM`, [r.groove.beats_per_bar ? `${r.groove.beats_per_bar} beats a bar` : "", r.groove.also.length ? `or ${r.groove.also.join(", ")}` : `${r.groove.sure} confidence`].filter(Boolean).join("; ")], "Its tempo, and how busy it is"],
    ["key", "Key", (r) => [r.key.keys[0] || "unclear", r.key.keys.length > 1 ? `or ${r.key.keys.slice(1).join(", ")}` : ""], "The likeliest key. A key and its relative hold the same notes, so both are named"],
    ["chords", "Chords", (r) => r.chords.missing ? ["not read", "optional install"] : [r.chords.main.join(" ") || "none found", r.chords.doubtful >= 0.01 ? `${Math.round(r.chords.doubtful * 100)}% doubtful` : "heard clearly"], "The chord progression, section by section, for the crew to move to this piece's key"],
  ];
  // the progression of each section, as the crew reads it
  const chords = (r) => r.chords.missing ? "" : `<details class="rfH"${open.has(r.file) ? " open" : ""} data-rf-open="${esc(r.file)}"><summary>Chords by section</summary><dl>${r.chords.sections.map((s) =>
    `<dt>${esc(s.at)}</dt><dd>${esc(s.chords)}</dd>`).join("")}</dl><p class="hint">${r.chords.by === "bar" ? "One chord a bar; Dm:2 is two beats of it" : "In order. No steady bar was found, so how long each lasts is not told"}. ? is doubtful, x4 is four times.</p></details>`;
  function row(r) {
    const name = String(r.file).split(/[\\/]/).pop();
    const head = `<header><b title="${esc(r.file)}">${esc(name)}</b>${r.seconds ? `<i>${clock(r.seconds)}</i>` : ""}<button class="mini" data-rf-rm="${r.n}" title="Take it off the brief">REMOVE</button></header>`;
    if (r.problem) return `<div class="rf">${head}<p class="hint">${esc(r.problem)}</p></div>`;
    return `<div class="rf">${head}${curve(r)}<div class="rfT">${TILES.map(([k, label, say, tip]) => { const on = r.use.includes(k), [a, b] = say(r);
      return `<button type="button" data-rf="${r.n}" data-use="${k}" aria-pressed="${on}" class="${on ? "on" : ""}" title="${esc(r[k].missing || tip)}"><span>${label}</span><b>${esc(a)}</b><i>${esc(b)}</i></button>`; }).join("")}</div>${chords(r)}
      <input data-rf-note="${r.n}" aria-label="What you like in ${esc(name)}" placeholder="What you like in it (the crew reads this)" value="${esc(r.note || "")}"></div>`;
  }
  const body = () => (busy && !(data && data.length) ? "" : list()) + (busy ? `<p class="hint" role="status">${esc(busy)}</p>` : "");
  const list = () => error ? `<p class="hint">${esc(error)}</p>`
    : data && data.length ? data.map(row).join("") : listed() ? '<p class="hint">measuring…</p>'
    : '<p class="hint">Songs this piece should take something from, in any genre: the sound of the mix, the shape, the groove, the key, the chords. Drop a file here or choose one.</p>';
  const html = () => `<div class="card" id="refCard"><h3>Reference tracks</h3><div id="refList">${body()}</div>
    <div class="rfAdd"><button class="mini" id="rfPick">ADD A SONG…</button><input type="file" id="rfFile" accept=".wav,.flac,.ogg,.mp3,.aif,.aiff" hidden></div></div>`;

  function paint() { const l = $("#refList"); if (l) { l.innerHTML = body(); wire(); } }
  async function load() {
    const k = sig(); if (k === key) return;
    key = k; error = "";
    if (!listed()) { data = null; paint(); return; }
    try { const r = await api("reference"); if (k !== key) return; data = r.references; } catch (e) { if (k !== key) return; error = e.message; key = ""; }
    paint();
  }
  async function add(file) {
    if (!file || busy) return;
    if (!/\.(wav|flac|ogg|mp3|aiff?)$/i.test(file.name)) { toast("A reference track is a wav, flac, ogg, mp3 or aiff file."); return; }
    busy = `measuring ${file.name}… (a few seconds)`; paint();
    try {
      const q = new URLSearchParams({ name: file.name, session: S.path, ...(S.take ? { take: S.take } : {}) });
      const j = await (await fetch("/api/reference?" + q, { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-TuneTrack-Token": TOKEN }, body: file })).json();
      if (j.error) throw new Error(j.error);
      busy = ""; await loadState();
    } catch (e) { toast(e.message); }
    busy = ""; key = ""; load();
  }
  function wire() {
    const card = $("#refCard"); if (!card) return;
    card.querySelectorAll("[data-rf]").forEach((b) => (b.onclick = () => {
      const r = data.find((x) => x.n === +b.dataset.rf), k = b.dataset.use, use = r.use.includes(k) ? r.use.filter((x) => x !== k) : [...r.use, k];
      if (r[k].missing && use.includes(k)) { toast(r[k].missing); return; }
      if (!use.length) { toast("Nothing would be borrowed from it then: choose another first, or remove the song."); return; }
      act("reference", { file: String(r.n), use }).catch(() => {});
    }));
    card.querySelectorAll("[data-rf-open]").forEach((d) => (d.ontoggle = () => (d.open ? open.add(d.dataset.rfOpen) : open.delete(d.dataset.rfOpen))));
    card.querySelectorAll("[data-rf-note]").forEach((i) => (i.onchange = () => act("reference", { file: i.dataset.rfNote, note: i.value }).catch(() => {})));
    card.querySelectorAll("[data-rf-rm]").forEach((b) => (b.onclick = () => act("reference", { remove: b.dataset.rfRm }).catch(() => {})));
    $("#rfPick").onclick = () => $("#rfFile").click();
    $("#rfFile").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; add(f); };
    card.ondragover = (e) => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); card.classList.add("over"); } };
    card.ondragleave = () => card.classList.remove("over");
    card.ondrop = (e) => { e.preventDefault(); card.classList.remove("over"); add(e.dataTransfer.files[0]); };
  }
  return { html, wire: () => { wire(); load(); } };
})();
window.Refs = Refs;

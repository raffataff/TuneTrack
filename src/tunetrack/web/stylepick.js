// The genre guide picker: a main style and a second one to blend in, with a line that says what the genre's words
// came to (styles.style_match). Used on a new project, on the Brief tab and in the Producer's brief box.
"use strict";
window.StylePick = (() => {
  let list = null;
  const seen = new Map();  // answers by what was asked, so a redraw of the Brief tab does not blink
  const sheets = () => list || (list = api("style_list", {}, null).catch((e) => { list = null; throw e; }));

  const html = (id) => `<div class="sty" id="${id}"><div class="styR">
      <select data-sty="style" aria-label="Main style" title="The genre guide every seat works from. It decides tempo, form, band and loudness. Auto: the genre's words pick it."></select>
      <i>with</i>
      <select data-sty="style2" aria-label="Second style" title="A second genre to borrow from. The main one wins where they disagree. Auto: the genre's words pick it."></select>
    </div><p class="hint" role="status"></p></div>`;

  // o: genre() -> its words now; style, style2: what the brief holds; empty: the line while there is no genre;
  // onChange({style, style2}): what was changed, each "auto", "none" or a style's name
  function wire(box, o) {
    const pick = { style: o.style || "auto", style2: o.style2 || "auto" };
    const [main, second] = box.querySelectorAll("select"), note = box.querySelector(".hint");
    let turn = 0;
    const fill = (sel, all, auto, none, skip) => {
      const rows = [["auto", `Auto: ${auto}`, ""], ["none", none, ""], ...all.filter((s) => s.name !== skip || s.name === pick.style2).map((s) => [s.name, s.title, s.about])];
      sel.innerHTML = rows.map(([v, t, tip]) => `<option value="${esc(v)}" title="${esc(tip)}">${esc(t)}</option>`).join("");
    };
    const paint = (all, m) => {
      fill(main, all, m.auto ? m.auto.title : "no guide", "No guide");
      fill(second, all, m.auto2 ? m.auto2.title : "nothing", "Nothing", m.main && m.main.name);
      main.value = pick.style; second.value = pick.style2;
      second.disabled = pick.style === "none";
      note.textContent = o.empty && !m.main && pick.style === "auto" && !o.genre().trim() ? o.empty : m.note;
    };
    async function refresh() {
      const my = ++turn, ask = { genre: o.genre(), style: pick.style, style2: pick.style2 }, key = JSON.stringify(ask);
      const had = seen.get(key);
      if (had) { paint(...had); return; }
      try {
        const [all, m] = await Promise.all([sheets(), api("style_match", ask, null)]);
        if (seen.size > 200) seen.clear();
        seen.set(key, [all, m]);
        if (my === turn) paint(all, m);
      } catch (e) { if (my === turn) note.textContent = "Could not read the guides: " + e.message; }
    }
    for (const sel of [main, second]) sel.onchange = () => {
      const set = { [sel.dataset.sty]: sel.value };
      if (sel === main && sel.value === pick.style2) set.style2 = "auto";  // the second was made the main one
      Object.assign(pick, set);
      if (o.onChange) o.onChange(set);
      refresh();
    };
    let wait = 0;
    refresh();
    return { pick, refresh, soon: () => { clearTimeout(wait); wait = setTimeout(refresh, 180); } };
  }
  return { html, wire };
})();

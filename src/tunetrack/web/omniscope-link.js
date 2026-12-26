// OmniScope links: an "OmniScope" button beside each audio file in the render report's Files card opens that render
// in OmniScope (the vendored analyser under /web/omniscope/) in a new tab. The first file is the latest render.
// Kept apart from app.js: it watches #report and adds the buttons after each redraw, so app.js needs no change.
"use strict";

(() => {
  const AUDIO = /\.(wav|ogg|flac|mp3)$/i;
  const omniUrl = (file) => "/web/omniscope/index.html?src=" + encodeURIComponent("/api/audio?file=" + encodeURIComponent(file))
    + "&name=" + encodeURIComponent(file.split(/[\\/]/).pop());
  const open = (file) => window.open(omniUrl(file), "_blank", "noopener");

  function decorate(box) {
    box.querySelectorAll("[data-play]").forEach((b) => {
      if (b.nextElementSibling?.dataset.omniscope != null) return;
      const file = b.dataset.play;
      if (!AUDIO.test(file)) return;
      const o = document.createElement("button");
      o.className = "small"; o.textContent = "OmniScope"; o.dataset.omniscope = "";
      o.title = "Open this render in OmniScope (spectrum, loudness, stereo) in a new tab";
      o.onclick = () => open(file);
      b.after(" ", o);
    });
  }

  function start() {
    const box = document.getElementById("report");
    if (!box) return;
    decorate(box);
    new MutationObserver(() => decorate(box)).observe(box, { childList: true });
  }
  window.OmniScope = { url: omniUrl, open };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();

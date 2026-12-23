// A custom scene written for one moment of one video: P.html, P.css, P.js (function body with M in scope).
(function () {
  const M = Motion(window.P, window.K), { P, stage, tl } = M;
  const st = document.createElement("style"); st.textContent = "#stage{text-wrap:balance}svg{overflow:visible}" + (P.css || ""); document.head.appendChild(st);
  const holder = document.createElement("div"); holder.innerHTML = P.html || ""; while (holder.firstChild) stage.appendChild(holder.firstChild);
  window.__timelines = window.__timelines || {};
  const go = () => {
    try { new Function("M", "gsap", "tl", "THREE", P.js || "")(M, window.gsap, tl, window.THREE); M.finish(); }
    catch (e) { window.__sceneError = String(e && e.message || e); console.error("SCENE ERROR: " + window.__sceneError); }
    if (tl.duration() < M.D) tl.set({}, {}, M.D);
    window.__timelines.main = tl; tl.seek(0, false);
  };
  // text is measured with the real fonts, pictures are decoded first
  const hf = window.__hf = window.__hf || {}; hf.buildReady = hf.buildReady || {};
  hf.buildReady.scene = Promise.all([document.fonts.ready, ...[...document.fonts].map((f) => f.load().catch(() => {})), ...[...document.images].map((i) => i.decode().catch(() => {}))]).then(go);
})();

/* Runs before first paint so the opening never flashes. The opening itself is
 * CSS and ends by itself; this decides whether to play it (once per visit). */
(() => {
  "use strict";
  const root = document.documentElement;
  let seen = true;
  try { seen = sessionStorage.getItem("opened"); sessionStorage.setItem("opened", "1"); } catch { /* storage blocked: skip it */ }
  if (seen || location.hash || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  root.classList.add("opening");
  const end = () => root.classList.remove("opening");
  ["pointerdown", "keydown", "wheel", "touchmove"].forEach(type => addEventListener(type, end, { once: true, passive: true }));
  addEventListener("animationend", e => { if (e.animationName === "iris") end(); });
  setTimeout(end, 6000);
})();

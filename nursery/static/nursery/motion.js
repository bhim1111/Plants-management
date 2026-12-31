/* Public pages: cards that turn towards the pointer, and plant pictures that
 * travel from the list into the plant's own page. */
(() => {
  "use strict";
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const links = [...document.querySelectorAll(".plants a")];

  links.forEach(link => {
    const card = link.querySelector(".drawing");
    link.addEventListener("pointermove", e => {
      if (still.matches || e.pointerType === "touch") return;
      const box = link.getBoundingClientRect();
      const x = (e.clientX - box.left) / box.width - .5, y = (e.clientY - box.top) / box.height - .5;
      card.style.transform = `perspective(700px) rotateX(${-y * 9}deg) rotateY(${x * 15}deg) scale(1.03)`;
      card.style.setProperty("--shine-x", `${(x + .5) * 100}%`);
      card.style.setProperty("--shine-y", `${(y + .5) * 100}%`);
    });
    link.addEventListener("pointerleave", () => { card.style.transform = ""; });
    link.addEventListener("click", () => {
      if (!still.matches) { card.style.transform = ""; card.style.viewTransitionName = "plant-picture"; }
    });
  });
  // Coming back from the cache, a stale name would clash with the next click.
  addEventListener("pageshow", () => links.forEach(l => { l.querySelector(".drawing").style.viewTransitionName = ""; }));
})();

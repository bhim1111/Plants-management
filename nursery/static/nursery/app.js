/* Page behaviour. Every form here also works without JavaScript. */
(() => {
  "use strict";
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  /* Watering from the Today page, without leaving it. */
  document.querySelectorAll("form[data-water]").forEach(form => {
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const button = form.querySelector("button"), row = form.closest("li");
      button.disabled = true;
      try {
        const response = await fetch(form.action, {
          method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" }, redirect: "error",
        });
        if (!response.ok) throw new Error(response.status);
      } catch {
        button.disabled = false;
        button.textContent = "Not saved. Try again";
        return;
      }
      button.textContent = "Watered";
      row?.classList.add("is-done");
      document.querySelectorAll(`[data-batch="${form.dataset.water}"]`).forEach(pot => {
        pot.classList.remove("is-thirsty");
        pot.querySelector("[data-state]")?.remove();
        pot.querySelector("canvas")?.actor?.water();
        window.Flora?.wake();
      });
      const count = document.querySelector("[data-thirsty-count]");
      if (count) count.textContent = Math.max(0, Number(count.textContent) - 1);
    });
  });

  /* The sale screen: running total, search, plus and minus. */
  const sale = document.querySelector("form[data-sale]");
  if (sale) {
    const currency = sale.dataset.sale, tray = sale.querySelector("[data-tray]"), total = sale.querySelector("[data-total]");
    const submit = sale.querySelector("[data-submit]"), discount = sale.elements.discount, empty = sale.querySelector("[data-empty]");
    const items = [...sale.querySelectorAll("[data-item]")];
    const money = n => `${currency} ${n.toLocaleString("en", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 })}`;

    const refresh = () => {
      let sum = 0;
      tray.replaceChildren();
      items.forEach(item => {
        const input = item.querySelector("input"), n = Number(input.value) || 0;
        item.classList.toggle("is-chosen", n > 0);
        if (n < 1) return;
        const cost = n * Number(item.dataset.price);
        sum += cost;
        const row = document.createElement("li"), name = document.createElement("span"), amount = document.createElement("span");
        name.textContent = `${n} × ${item.dataset.item}`;
        amount.textContent = money(cost);
        row.append(name, amount);
        tray.append(row);
      });
      empty.hidden = sum > 0;
      total.textContent = money(Math.max(0, sum - (Number(discount.value) || 0)));
      submit.disabled = sum === 0;
    };

    const fly = item => {
      if (still.matches) return;
      const canvas = item.querySelector("canvas"), from = canvas.getBoundingClientRect(), to = total.getBoundingClientRect();
      const ghost = document.createElement("canvas");
      ghost.width = canvas.width; ghost.height = canvas.height;
      ghost.getContext("2d").drawImage(canvas, 0, 0);
      ghost.className = "ghost";
      Object.assign(ghost.style, { left: `${from.left}px`, top: `${from.top}px`, width: `${from.width}px`, height: `${from.height}px` });
      document.body.append(ghost);
      const dx = to.left - from.left, dy = to.top - from.top;
      ghost.animate([
        { transform: "none", opacity: 1 },
        { transform: `translate(${dx * .5}px, ${dy * .5 - 110}px) scale(.8) rotate(8deg)`, opacity: 1, offset: .5 },
        { transform: `translate(${dx}px, ${dy}px) scale(.2)`, opacity: 0 },
      ], { duration: 520, easing: "cubic-bezier(.4,0,.3,1)" }).finished.finally(() => ghost.remove());
    };

    items.forEach(item => {
      const input = item.querySelector("input");
      item.querySelectorAll("[data-step]").forEach(button => button.addEventListener("click", () => {
        const step = Number(button.dataset.step), before = Number(input.value) || 0;
        input.value = Math.min(Number(input.max), Math.max(0, before + step));
        if (Number(input.value) > before) fly(item);
        refresh();
      }));
    });
    sale.addEventListener("input", refresh);
    sale.querySelector("[data-search]").addEventListener("input", event => {
      const words = event.target.value.toLowerCase().trim();
      items.forEach(item => { item.hidden = !item.dataset.find.toLowerCase().includes(words); });
    });
    // Enter in the search box should not complete a sale.
    sale.querySelector("[data-search]").addEventListener("keydown", e => { if (e.key === "Enter") e.preventDefault(); });
    refresh();
  }

  /* Hover and keyboard details for the daily chart. */
  document.querySelectorAll("[data-chart]").forEach(chart => {
    const tip = chart.querySelector("[data-tip]");
    const show = bar => {
      tip.textContent = bar.dataset.label;
      tip.hidden = false;
      const box = chart.getBoundingClientRect(), b = bar.getBoundingClientRect();
      const x = b.left + b.width / 2 - box.left, half = tip.offsetWidth / 2;
      tip.style.left = `${Math.min(box.width - half, Math.max(half, x))}px`;
    };
    chart.querySelectorAll("[data-label]").forEach(bar => bar.addEventListener("pointerenter", () => show(bar)));
    chart.addEventListener("pointerleave", () => { tip.hidden = true; });
  });

  /* Petals after a completed sale. */
  const sold = document.querySelector("[data-celebrate]");
  if (sold && !still.matches) {
    const box = sold.getBoundingClientRect(), colours = ["#406fcb", "#9dbdf0", "#f7cf46", "#3b9a5f", "#f27ba6"];
    for (let i = 0; i < 34; i++) {
      const petal = document.createElement("i"), drift = (Math.random() - .5) * 420, rise = 60 + Math.random() * 130;
      petal.className = "petal";
      petal.style.background = colours[i % colours.length];
      petal.style.left = `${box.left + box.width * Math.random()}px`;
      petal.style.top = `${box.top + box.height / 2}px`;
      document.body.append(petal);
      petal.animate([
        { transform: "scale(0)", opacity: 1 },
        { transform: `translate(${drift * .5}px, ${-rise}px) rotate(${drift}deg) scale(1)`, opacity: 1, offset: .28, easing: "ease-in" },
        { transform: `translate(${drift}px, ${innerHeight * .75}px) rotate(${drift * 4}deg) scale(.8)`, opacity: 0 },
      ], { duration: 1700 + Math.random() * 1100, delay: Math.random() * 180, easing: "ease-out", fill: "both" }).finished.finally(() => petal.remove());
    }
  }

  /* Attendance: fill in everyone who has no mark yet. Nothing is saved until Save. */
  document.querySelector("[data-all-present]")?.addEventListener("click", event => {
    event.target.closest("form").querySelectorAll('input[value=""]:checked:enabled').forEach(blank => {
      blank.closest("fieldset").querySelector('input[value="present"]').checked = true;
    });
  });

  /* Paying someone: show the amount to hand over while the boxes are filled in. */
  const payForm = document.querySelector("form[data-pay]");
  if (payForm) {
    const box = payForm.querySelector("[data-net]"), field = name => Number(payForm.elements[name].value) || 0;
    const refresh = () => {
      const net = field("seen") + field("bonus") - field("deduction") - field("advance_taken");
      box.querySelector("output").textContent = `${payForm.dataset.pay} ${net.toLocaleString("en", {
        minimumFractionDigits: Math.round(net * 100) % 100 ? 2 : 0, maximumFractionDigits: 2 })}`;
    };
    box.hidden = false;
    payForm.addEventListener("input", refresh);
    refresh();
  }

  document.querySelectorAll("[data-print]").forEach(b => b.addEventListener("click", () => print()));
  document.querySelectorAll("form[data-confirm]").forEach(f =>
    f.addEventListener("submit", e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
  document.querySelectorAll("select[data-submit-on-change]").forEach(s => s.addEventListener("change", () => s.form.requestSubmit()));
})();

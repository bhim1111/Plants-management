/* The home page opening: one seed, grown by scrolling.
 * The camera starts close on the seed underground and pulls back as it grows. */
(() => {
  "use strict";
  const section = document.querySelector("[data-journey]");
  if (!section || !window.Flora) return;
  const canvas = section.querySelector("canvas");
  const panels = [...section.querySelectorAll("[data-panel]")];
  const tag = section.querySelector("[data-tag]");
  const meter = section.querySelector("[data-meter]");
  const ringPath = new Path2D(document.querySelector("[data-ring]")?.getAttribute("d") || "");
  const { plant, resize, random, smooth, clamp, mix, still } = Flora;
  const TAU = Math.PI * 2;
  document.documentElement.classList.add("has-journey");

  // Roots are laid out once in units of plant height, then revealed by growth.
  const roots = [], rnd = random(5);
  (function root(x, y, angle, length, depth, start) {
    const points = [[x, y]], steps = 16;
    for (let i = 0; i < steps; i++) {
      angle += (rnd() - .5) * .5 - angle * .04;
      x += Math.sin(angle) * length / steps;
      y += Math.cos(angle) * length / steps;
      points.push([x, y]);
      if (depth < 3 && i > 1 && rnd() < .42) {
        root(x, y, angle + (rnd() < .5 ? -1 : 1) * (.7 + rnd() * .5), length * (.4 + rnd() * .25), depth + 1, start + (i / steps) * .61 + .02);
      }
    }
    roots.push({ points, start, width: [.011, .006, .0035, .002][depth] });
  })(0, .06, 0, .5, 0, 0);

  const stones = Array.from({ length: 90 }, () => ({ x: rnd() * 3 - 1.5, y: .03 + rnd() ** .8 * 1.1, r: .003 + rnd() ** 3 * .017, a: rnd() * 3, light: rnd() }));
  const motes = Array.from({ length: 46 }, () => ({ x: rnd(), y: rnd(), s: .4 + rnd(), r: .8 + rnd() * 1.8 }));
  const rain = Array.from({ length: 70 }, () => ({ x: rnd(), y: rnd(), v: .8 + rnd() * .5 }));

  // Three far ridges, each a row of heights; nearer ones move more.
  const ridges = [0, 1, 2].map(layer => Array.from({ length: 41 }, (_, i) =>
    .5 + .32 * Math.sin(i * (.42 + layer * .17) + layer * 2.4) + .18 * Math.sin(i * 1.31 + layer) + rnd() * .14));
  const butterflies = Array.from({ length: 5 }, (_, i) => ({ t: i * 1.27, speed: .5 + rnd() * .22, size: .02 + rnd() * .011, lift: rnd() - .5, yellow: i % 2 }));
  let lookX = 0, lookY = 0, aimX = 0, aimY = 0;
  addEventListener("pointermove", e => {
    if (e.pointerType !== "touch") { aimX = e.clientX / innerWidth - .5; aimY = e.clientY / innerHeight - .5; }
  }, { passive: true });

  /* A sideways figure eight, the shape at the foot of the logo. `z` < 0 is behind the plant. */
  function eight(t, U, lift) {
    const k = 1 + Math.sin(t) ** 2;
    return { x: .66 * U * Math.cos(t) / k, y: -U * (.52 + lift * .22) - U * .5 * Math.sin(t) * Math.cos(t) / k, z: Math.sin(t) };
  }
  function flutter(ctx, U, time, amount, front) {
    if (amount < .01) return;
    for (const b of butterflies) {
      const t = b.t + time * b.speed, colour = b.yellow ? "247,207,70" : "255,255,255";
      for (let i = 22; i > 0; i--) {
        const p = eight(t - i * .045, U, b.lift);
        if ((p.z >= 0) !== front) continue;
        ctx.fillStyle = `rgba(${colour},${amount * .4 * (1 - i / 22)})`;
        ctx.beginPath(); ctx.arc(p.x, p.y, U * .003, 0, TAU); ctx.fill();
      }
      const p = eight(t, U, b.lift), next = eight(t + .02, U, b.lift);
      if ((p.z >= 0) !== front) continue;
      const size = U * b.size * (1 + p.z * .28), flap = .25 + .75 * Math.abs(Math.sin(time * 9 + b.t * 5));
      ctx.save();
      ctx.globalAlpha = amount;
      ctx.translate(p.x, p.y + Math.sin(time * 5 + b.t) * U * .006);
      ctx.rotate(clamp((next.x - p.x) / U * 14, -.6, .6));
      for (const side of [-1, 1]) {
        ctx.save();
        ctx.scale(side * flap, 1);
        ctx.fillStyle = `rgb(${colour})`;
        ctx.beginPath(); ctx.ellipse(size * .62, -size * .42, size * .72, size * .52, -.55, 0, TAU); ctx.fill();
        ctx.fillStyle = b.yellow ? "#dba91c" : "#c9d9f7";
        ctx.beginPath(); ctx.ellipse(size * .46, size * .38, size * .48, size * .38, .5, 0, TAU); ctx.fill();
        ctx.restore();
      }
      ctx.fillStyle = "#14213d";
      ctx.beginPath(); ctx.ellipse(0, 0, size * .1, size * .62, 0, 0, TAU); ctx.fill();
      ctx.restore();
    }
  }

  let shown = null, intro = still.matches ? 1 : 0;

  function progress() {
    const box = section.getBoundingClientRect();
    return clamp(-box.top / Math.max(1, box.height - innerHeight));
  }

  function frame(time, dt) {
    // Hold the sprout until the opening has cleared.
    if (!document.documentElement.classList.contains("opening")) intro = Math.min(1, intro + dt / 2.6);
    const ease = 1 - Math.exp(-dt * 4);
    lookX += ((still.matches ? 0 : aimX) - lookX) * ease;
    lookY += ((still.matches ? 0 : aimY) - lookY) * ease;
    const target = still.matches ? 1 : progress();
    shown = shown === null || still.matches ? target : shown + (target - shown) * (1 - Math.exp(-dt * 7));
    const s = shown, { ctx, w, h } = resize(canvas), wide = w > 820;
    const grow = .2 * smooth(0, 1, intro) + .8 * clamp((s - .03) / .85);
    const U = Math.min(h * .64, w * (wide ? .46 : .78));
    const zoom = mix(wide ? 1.75 : 1.5, 1, smooth(.02, .7, s));
    const groundY = h * mix(wide ? .6 : .74, .8, smooth(.02, .7, s)), x = w * (wide ? .69 : .5) - lookX * 16;

    // The logo's blue, warming at the horizon as the plant matures. The upper
    // part stays dark enough for white text all the way through.
    const sky = ctx.createLinearGradient(0, 0, 0, groundY);
    sky.addColorStop(0, `rgb(${mix(38, 52, s)},${mix(72, 98, s)},${mix(148, 188, s)})`);
    sky.addColorStop(.8, "rgb(64,111,203)");
    sky.addColorStop(1, `rgb(${mix(143, 255, s)},${mix(178, 214, s)},${mix(236, 158, s)})`);
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, w, h);

    ridges.forEach((heights, layer) => {
      const shift = -lookX * (10 + layer * 16), tall = h * (.27 - layer * .06);
      ctx.fillStyle = `rgba(${mix(40, 74, s)},${mix(78, 104, s)},${mix(160, 178, s)},${.32 + layer * .16})`;
      ctx.beginPath();
      ctx.moveTo(-40, groundY + 20);
      heights.forEach((v, i) => ctx.lineTo(-40 + shift + (w + 80) * i / 40, groundY - v * tall));
      ctx.lineTo(w + 40, groundY + 20);
      ctx.fill();
    });

    const midY = groundY - U * zoom * mix(.42, .5, s), halo = U * mix(.52, .6, s) * mix(zoom, 1, .3);
    const glow = ctx.createRadialGradient(x, midY, 0, x, midY, halo * 1.7);
    glow.addColorStop(0, `rgba(255,240,196,${mix(.3, .75, s)})`);
    glow.addColorStop(1, "rgba(255,240,196,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, w, groundY + 20);
    ctx.save();
    ctx.translate(x, midY);
    // Slow rays of light behind the plant.
    ctx.rotate(time * .04);
    for (let i = 0; i < 12; i++) {
      ctx.rotate(TAU / 12);
      const far = halo * 2.1, ray = ctx.createLinearGradient(0, 0, 0, -far);
      ray.addColorStop(0, `rgba(255,246,214,${mix(.05, .2, s)})`);
      ray.addColorStop(1, "rgba(255,246,214,0)");
      ctx.fillStyle = ray;
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(-far * .09, -far); ctx.lineTo(far * .09, -far); ctx.fill();
    }
    ctx.rotate(-time * .04);
    // The ring from the logo, closing as the page is scrolled.
    const sweep = clamp(1.06 * s) * TAU;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.arc(0, 0, halo * 1.4, Math.PI / 2, Math.PI / 2 + sweep);
    ctx.closePath();
    ctx.clip();
    ctx.scale(halo / 140, halo / 140);
    ctx.translate(-237.5, -190);
    ctx.fillStyle = "#fff";
    ctx.fill(ringPath);
    ctx.restore();

    ctx.save();
    ctx.translate(x, groundY);
    ctx.scale(zoom, zoom);
    const left = -x / zoom, soil = ctx.createLinearGradient(0, 0, 0, U * .7);
    soil.addColorStop(0, "#4a3527"); soil.addColorStop(.18, "#38271d"); soil.addColorStop(1, "#21170f");
    ctx.fillStyle = soil;
    ctx.beginPath();
    ctx.moveTo(left, h);
    for (let i = 0; i <= 60; i++) {
      const gx = left + (w / zoom) * i / 60;
      ctx.lineTo(gx, Math.sin(gx * .021) * 3 + Math.sin(gx * .057) * 1.6 - 4 * Math.exp(-((gx / (U * .12)) ** 2)));
    }
    ctx.lineTo(left + w / zoom, h);
    ctx.fill();
    for (const p of stones) {
      ctx.fillStyle = p.light > .75 ? "rgba(222,205,180,.4)" : "rgba(130,100,76,.42)";
      ctx.beginPath(); ctx.ellipse(p.x * U, p.y * U, p.r * U, p.r * U * .7, p.a, 0, TAU); ctx.fill();
    }

    ctx.strokeStyle = "#e6d8bd";
    ctx.lineCap = ctx.lineJoin = "round";
    for (const r of roots) {
      const p = clamp((grow * 1.35 - r.start * .9) / .55) * (r.points.length - 1), whole = Math.floor(p);
      if (p <= 0) continue;
      ctx.lineWidth = Math.max(.7, r.width * U * Math.min(1, .45 + grow));
      ctx.beginPath();
      ctx.moveTo(r.points[0][0] * U, r.points[0][1] * U);
      for (let i = 1; i <= whole; i++) ctx.lineTo(r.points[i][0] * U, r.points[i][1] * U);
      const a = r.points[whole], b = r.points[whole + 1];
      if (b) ctx.lineTo(mix(a[0], b[0], p - whole) * U, mix(a[1], b[1], p - whole) * U);
      ctx.stroke();
    }
    // The shoot from seed to surface, then the seed itself.
    ctx.strokeStyle = "#8fb06a";
    ctx.lineWidth = U * mix(.008, .02, grow);
    ctx.beginPath(); ctx.moveTo(0, U * .06); ctx.lineTo(0, mix(U * .06, -2, clamp(grow * 6))); ctx.stroke();
    ctx.fillStyle = "#c08a4a";
    ctx.beginPath(); ctx.ellipse(-U * .008, U * .062, U * .02, U * .014, .5, 0, TAU); ctx.fill();

    const flying = smooth(.55, .78, s);
    flutter(ctx, U, time, flying, false);
    plant(ctx, U, { form: "broadleaf", lush: true, seed: 4, grow: clamp((grow - .06) / .94), droop: 0, time, gust: Flora.gust() });
    flutter(ctx, U, time, flying, true);
    ctx.restore();

    // Misting, during propagation only.
    const mist = smooth(.16, .27, s) * (1 - smooth(.42, .52, s));
    if (mist > .01) {
      ctx.strokeStyle = `rgba(214,230,255,${.65 * mist})`;
      ctx.lineWidth = 1.3;
      ctx.beginPath();
      for (const d of rain) {
        const y = ((d.y + time * d.v) % 1) * groundY, dx = x + (d.x - .5) * U * 1.7;
        ctx.moveTo(dx, y); ctx.lineTo(dx - 1, y + 11);
      }
      ctx.stroke();
    }
    ctx.fillStyle = "rgba(255,252,228,.85)";
    for (const m of motes) {
      const mx = ((m.x + time * .008 * m.s + Flora.gust() * .12 * m.s) % 1 + 1) % 1 * w;
      const my = ((m.y - time * .012 * m.s) % 1 + 1) % 1 * groundY;
      ctx.globalAlpha = .25 + .5 * Math.abs(Math.sin(time * m.s + m.x * 9));
      ctx.beginPath(); ctx.arc(mx, my, m.r, 0, TAU); ctx.fill();
    }
    ctx.globalAlpha = 1;

    if (still.matches) return;
    panels.forEach((panel, i) => {
      const last = panels.length - 1, centre = i / last, reach = .5 / last;
      const enter = i === 0 ? 1 : smooth(centre - reach, centre - reach * .45, s);
      const leave = i === last ? 0 : smooth(centre + reach * .45, centre + reach * .95, s);
      const alpha = enter * (1 - leave);
      panel.style.opacity = alpha;
      panel.style.transform = `translateY(${(1 - enter) * 34 - leave * 34}px)`;
      panel.inert = alpha < .5;
    });
    const hung = smooth(.84, .97, s);
    tag.style.opacity = hung;
    tag.style.transform = `rotate(${mix(-38, -5, hung) + Math.sin(time * 1.4) * 1.6 + Flora.gust() * 40}deg) scale(${mix(.7, 1, hung)})`;
    meter.style.transform = `scaleX(${s})`;
  }
  Flora.add(canvas, { frame });
  // Reduced motion draws on demand, so nothing needs to follow the scroll.
})();

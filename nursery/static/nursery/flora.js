/* Flora: a small procedural plant engine.
 *
 * Every plant is drawn from four numbers: seed (its individual shape), grow
 * (0-1), droop (0-1) and time (wind). On staff pages grow comes from the batch's
 * stage and droop from how late its watering is, so the drawing is information.
 * One animation loop serves the page and only visible plants are redrawn.
 */
(() => {
  "use strict";
  const TAU = Math.PI * 2;
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const mix = (a, b, t) => a + (b - a) * t;
  const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t); };
  // Overshoots slightly, the way a leaf springs open.
  const spring = t => t <= 0 ? 0 : t >= 1 ? 1 : 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2;
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  const BLOOMS = {
    yellow: ["#f2b90f", "#fbd34a"], orange: ["#e8730c", "#fb9a35"], pink: ["#d9467f", "#f27ba6"],
    red: ["#c22a32", "#e4545a"], violet: ["#6f4bc0", "#9474dc"], white: ["#d9dfdc", "#ffffff"],
  };
  const GREENS = [["#17633d", "#2d8a55"], ["#1d6f45", "#3b9a5f"], ["#235f33", "#4a8f47"], ["#14594a", "#2a8069"]];
  const DRY = ["#8a7a34", "#b09c48"];

  function random(seed) {
    let a = (seed * 2654435761) >>> 0 || 1;
    return () => {
      a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function blend(a, b, t) {
    if (t <= 0) return a;
    const n = [1, 3, 5].map(i => Math.round(mix(parseInt(a.substr(i, 2), 16), parseInt(b.substr(i, 2), 16), t)));
    return `rgb(${n})`;
  }

  /* --- Leaves: unit-size outlines, base at 0,0 and tip at 0,-1 ----------- */
  function outline(width) {
    const side = [];
    for (let i = 0; i <= 48; i++) {
      const u = i / 48;
      side.push([width(u), -u]);
    }
    const half = new Path2D(), full = new Path2D();
    half.moveTo(0, 0); full.moveTo(0, 0);
    side.forEach(([x, y]) => { half.lineTo(x, y); full.lineTo(x, y); });
    side.reverse().forEach(([x, y]) => full.lineTo(-x, y));
    half.closePath(); full.closePath();
    return { half, full };
  }
  /* Monstera: a heart with lobes behind the stem and deep cuts to the midrib. */
  function splitLeaf() {
    const curve = (a, b, c, d, t) => a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * c * t * t * (1 - t) + d * t ** 3;
    const side = [];
    for (let i = 0; i <= 80; i++) {
      const u = i / 80, t = u < .45 ? u / .45 : (u - .45) / .55;
      let [x, y] = u < .45
        ? [curve(0, .1, .6, .56, t), curve(0, .24, .26, -.2, t)]
        : [curve(.56, .53, .24, 0, t), curve(-.2, -.56, -.8, -1, t)];
      for (const cut of [.4, .53, .66, .78]) {
        const depth = Math.max(0, 1 - Math.abs(u - cut) / .028) * .62;
        x *= 1 - depth;
        y += depth * .13;
      }
      side.push([x, y]);
    }
    const half = new Path2D(), full = new Path2D();
    side.forEach(([x, y]) => { half.lineTo(x, y); full.lineTo(x, y); });
    side.reverse().forEach(([x, y]) => full.lineTo(-x, y));
    half.closePath(); full.closePath();
    return { half, full };
  }
  const LEAF = {
    oval: outline(u => .5 * Math.sin(Math.PI * u ** .85)),
    heart: outline(u => .56 * Math.sin(Math.PI * u ** .52) ** .8),
    split: splitLeaf(),
    fleshy: outline(u => .5 * Math.sin(Math.PI * u ** 1.35) ** .8 + .12 * (1 - u)),
    petal: outline(u => .5 * Math.sin(Math.PI * u ** 1.5) ** .7),
  };

  function leaf(ctx, kind, x, y, angle, length, width, colors, vein = true) {
    if (length < .4) return;
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(angle);
    ctx.scale(width, length);
    ctx.fillStyle = colors[0];
    ctx.fill(LEAF[kind].full);
    ctx.fillStyle = colors[1];
    ctx.fill(LEAF[kind].half);
    ctx.restore();
    if (vein && length > 16) {
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(angle);
      ctx.strokeStyle = "rgba(255,255,255,.28)";
      ctx.lineWidth = Math.max(.6, length * .012);
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(0, -length * .93);
      ctx.stroke();
      ctx.restore();
    }
  }

  /* A tapered, curving stem. Returns its points so leaves can attach. */
  function stem(ctx, x, y, angle, length, curve, width, color, steps = 14) {
    const points = [{ x, y, a: angle }];
    for (let i = 1; i <= steps; i++) {
      const a = angle + curve * (i / steps) ** 1.4;
      x += Math.sin(a) * length / steps;
      y -= Math.cos(a) * length / steps;
      points.push({ x, y, a });
    }
    const w = typeof width === "function" ? width : u => width * (1 - .65 * u);
    ctx.fillStyle = color;
    ctx.beginPath();
    points.forEach((p, i) => ctx.lineTo(p.x + Math.cos(p.a) * w(i / steps), p.y + Math.sin(p.a) * w(i / steps)));
    for (let i = steps; i >= 0; i--) {
      const p = points[i];
      ctx.lineTo(p.x - Math.cos(p.a) * w(i / steps), p.y - Math.sin(p.a) * w(i / steps));
    }
    ctx.closePath();
    ctx.fill();
    return points;
  }

  const at = (points, u) => points[Math.round(clamp(u) * (points.length - 1))];

  /* --- Growth habits. `s.p(delay, span)` is one part's own growth, 0-1. --- */
  const HABITS = {
    broadleaf(ctx, U, s) {
      const n = s.lush ? 13 : 7;
      const parts = Array.from({ length: n }, (_, i) => ({
        side: n === 1 ? 0 : (i / (n - 1) - .5) * 2 + (s.r() - .5) * .22, r: s.r(), order: s.r(),
      })).sort((a, b) => Math.abs(b.side) - Math.abs(a.side));
      parts.forEach(({ side, r, order }, i) => {
        const p = s.p((1 - i / n) * .5 + order * .08, .42);
        const dir = side < 0 ? -1 : 1;
        const len = U * mix(.78, .4, Math.abs(side)) * mix(.8, 1.08, r) * p;
        const pts = stem(ctx, side * U * .03, 0, side * .5, len,
          dir * (.06 + Math.abs(side) * .75 + s.droop * 1.25) + s.wind(i), U * .011, s.stalk);
        const tip = pts.at(-1), size = U * mix(.3, .23, Math.abs(side)) * spring(p);
        leaf(ctx, "split", tip.x, tip.y, tip.a + dir * (.12 + Math.abs(side) * .5 + s.droop * .55) + s.wind(i + 3) * 1.6,
          size, size * 1.02, s.greens(r));
      });
    },
    fern(ctx, U, s) {
      const n = s.lush ? 14 : 9;
      for (let i = 0; i < n; i++) {
        const side = (((i * 5) % n) / (n - 1) - .5) * 2, r = s.r();
        const p = s.p(i / n * .5, .5), dir = side < 0 ? -1 : 1, colors = s.greens(r);
        const pts = stem(ctx, 0, 0, side * .55, U * mix(.95, .7, Math.abs(side)) * mix(.85, 1, r) * p,
          dir * (.45 + Math.abs(side) * .75 + s.droop * .95) + s.wind(i), U * .007, s.stalk, 18);
        for (let k = 3; k <= 18; k++) {
          const q = pts[k], size = U * .15 * Math.sin(Math.PI * mix(.16, .96, k / 18)) * spring(clamp(p * 1.7 - k / 18 * .7));
          for (const flip of [-1, 1]) leaf(ctx, "oval", q.x, q.y, q.a + flip * (1.05 + s.droop * .3), size, size * .4, colors, false);
        }
      }
    },
    blade(ctx, U, s) {
      const n = s.lush ? 11 : 7;
      for (let i = 0; i < n; i++) {
        const side = (((i * 3) % n) / (n - 1) - .5) * 2, r = s.r();
        const p = s.p(i / n * .55, .45), len = U * mix(.92, .55, Math.abs(side)) * mix(.75, 1, r) * p;
        const w = U * .036, colors = s.greens(r);
        const body = u => w * Math.sin(Math.PI * mix(.2, 1, u)) ** .7 * Math.min(1, p * 2);
        const x = side * U * .07, curve = side * .16 + (side < 0 ? -1 : 1) * s.droop * .8 + s.wind(i) * .5;
        stem(ctx, x, 0, side * .2, len, curve, u => body(u) * 1.2, blend("#d8c65a", DRY[1], s.droop * .7), 18);
        const pts = stem(ctx, x, 0, side * .2, len, curve, u => body(u) * .82, colors[0], 18);
        ctx.strokeStyle = colors[1];
        ctx.lineWidth = Math.max(.7, U * .008);
        ctx.beginPath();
        for (let k = 2; k < 17; k += 2) {
          const q = pts[k], half = body(k / 18) * .6;
          ctx.moveTo(q.x - Math.cos(q.a) * half, q.y - Math.sin(q.a) * half);
          ctx.quadraticCurveTo(q.x, q.y - U * .014, q.x + Math.cos(q.a) * half, q.y + Math.sin(q.a) * half);
        }
        ctx.stroke();
      }
    },
    rosette(ctx, U, s) {
      const greens = [["#3f8571", "#6bb09a"], ["#4b9079", "#83c2ab"], ["#5b9c86", "#9ad2bd"]];
      for (let ring = 0; ring < 3; ring++) {
        const n = 11 - ring * 3;
        for (let i = 0; i < n; i++) {
          const k = i % 2 ? i : n - 1 - i;
          const side = (k / (n - 1) - .5) * 2, p = spring(s.p(ring * .16 + s.r() * .12, .55));
          const len = U * mix(.52, .3, ring / 2) * mix(1, .84, Math.abs(side)) * p;
          leaf(ctx, "fleshy", side * U * .035, -U * .02 * ring,
            side * (1.42 + s.droop * .3) + s.wind(i) * .3, len * (1 - s.droop * .2), len * .5,
            greens[ring].map((c, j) => blend(c, DRY[j], s.droop * .55)), false);
        }
      }
    },
    flower(ctx, U, s) {
      const n = s.lush ? 6 : 4, petals = (BLOOMS[s.bloom] || BLOOMS.yellow).map((c, j) => blend(c, DRY[j], s.droop * .35));
      const heads = [];
      for (let i = 0; i < n; i++) {
        const side = n === 1 ? 0 : (i / (n - 1) - .5) * 2, r = s.r(), p = s.p(r * .25, .6), dir = side < 0 ? -1 : 1;
        const pts = stem(ctx, side * U * .02, 0, side * .42, U * mix(.8, .55, Math.abs(side)) * mix(.8, 1, r) * p,
          -side * .15 + dir * s.droop * 1.35 + s.wind(i), U * .011, s.stalk, 16);
        for (let k = 0; k < 6; k++) {
          const u = .14 + k * .13, q = at(pts, u), flip = (k + i) % 2 ? 1 : -1;
          const size = U * .19 * (1 - u * .45) * spring(clamp(p * 1.8 - u));
          leaf(ctx, "oval", q.x, q.y, q.a + flip * (.95 + s.droop * .8) + s.wind(k + i), size, size * .56, s.greens((r + k * .3) % 1));
        }
        heads.push({ tip: pts.at(-1), p: spring(smooth(.68, 1, s.grow - r * .06)), r });
      }
      heads.forEach(({ tip, p, r }) => {
        const size = U * mix(.1, .125, r) * p;
        for (let ring = 0; ring < 3; ring++) {
          const count = 11 - ring * 2;
          for (let k = 0; k < count; k++) {
            leaf(ctx, "petal", tip.x, tip.y, tip.a + (k + ring * .5) / count * TAU,
              size * (1 - ring * .27), size * .5, ring % 2 ? [petals[1], petals[0]] : petals, false);
          }
        }
        ctx.fillStyle = blend("#f6d860", DRY[1], s.droop * .4);
        ctx.beginPath(); ctx.arc(tip.x, tip.y, size * .2, 0, TAU); ctx.fill();
      });
    },
    tree(ctx, U, s) {
      const bark = "#6b5440", tips = [];
      const branch = (x, y, angle, len, depth, delay) => {
        const bend = (s.r() - .5) * .35, p = s.p(delay, .34);
        const sag = depth < 3 ? Math.sign(angle || 1) * s.droop * .28 : 0;
        const pts = stem(ctx, x, y, angle, len * p, bend + sag + s.wind(depth) * (4 - depth) * .3, U * .0055 * (depth + .5), bark, 8);
        const kids = depth > 0 ? (depth === 3 ? 3 : 2 + (s.r() > .55)) : 0;
        for (let k = 0; k < 4; k++) tips.push({ q: at(pts, .45 + k * .18), flip: k % 2 ? 1 : -1, r: s.r(), p: depth < 3 ? p : 0, depth });
        for (let k = 0; k < kids; k++) {
          const spread = (k / (kids - 1) - .5) * 1.45 + (s.r() - .5) * .3, q = at(pts, 1 - (k % 2) * .16);
          branch(q.x, q.y, angle * .7 + spread, len * mix(.6, .76, s.r()), depth - 1, delay + .17);
        }
      };
      branch(0, 0, 0, U * .33, 3, 0);
      tips.forEach(({ q, flip, r, p, depth }, i) => {
        const size = U * mix(.085, .12, r) * spring(clamp(p * 1.5 - .4));
        leaf(ctx, "oval", q.x, q.y, q.a + flip * (.8 + r * .5) + flip * s.droop * .9 + s.wind(i % 9) * 2, size, size * .62, s.greens((r + depth * .2) % 1));
      });
    },
  };

  /* Draw one plant with its base at the current origin, about U tall. */
  function plant(ctx, U, o) {
    const r = random(o.seed + 11), grow = clamp(o.grow), droop = clamp(o.droop || 0);
    const span = .35 + .65 * grow;
    HABITS[o.form]?.(ctx, U * span, {
      r, grow, droop, bloom: o.bloom, lush: o.lush,
      stalk: blend("#3d8a4f", DRY[0], droop * .7),
      p: (delay, len) => { const t = clamp((grow * 1.02 - delay * .92) / len); return 1 - (1 - t) ** 3; },
      greens: v => GREENS[Math.floor(v * 3.999)].map((c, j) => blend(c, DRY[j], droop * .6)),
      wind: i => (Math.sin(o.time * 1.3 + i * 1.7 + o.seed) * .035 + Math.sin(o.time * .55 + o.seed * 2) * .025) * (1 - droop * .6)
        + (o.gust || 0) * (.8 + .2 * Math.sin(i * 2.1 + o.time * 5)),
    });
  }

  function pot(ctx, w) {
    const h = w * .74;
    ctx.fillStyle = "#26332f";
    ctx.beginPath(); ctx.moveTo(-w * .44, 0); ctx.lineTo(w * .44, 0); ctx.lineTo(w * .33, h); ctx.lineTo(-w * .33, h); ctx.fill();
    ctx.fillStyle = "#34443f";
    ctx.beginPath(); ctx.moveTo(w * .1, 0); ctx.lineTo(w * .44, 0); ctx.lineTo(w * .33, h); ctx.lineTo(w * .1, h); ctx.fill();
    ctx.fillStyle = "#3d4f49";
    ctx.beginPath(); ctx.roundRect(-w * .5, -w * .07, w, w * .16, w * .03); ctx.fill();
  }

  /* --- Page integration --------------------------------------------------- */
  const actors = new Set();
  let running = false, last = 0, gust = 0, pointerX = null;

  function resize(canvas) {
    const ratio = Math.min(devicePixelRatio || 1, 2), w = canvas.clientWidth, h = canvas.clientHeight;
    const pw = Math.round(w * ratio), ph = Math.round(h * ratio);
    if (canvas.width !== pw || canvas.height !== ph) { canvas.width = pw; canvas.height = ph; }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
  }

  class Potted {
    constructor(canvas) {
      const d = canvas.dataset;
      Object.assign(this, {
        canvas, form: d.flora, bloom: d.bloom, seed: Number(d.seed) || 1, bare: "bare" in d,
        growTo: Number(d.grow), droopTo: Number(d.droop), drops: [],
      });
      this.grow = still.matches ? this.growTo : 0;
      this.droop = this.droopTo;
    }
    water() {
      this.droopTo = 0;
      if (still.matches) { this.droop = 0; return; }
      for (let i = 0; i < 26; i++) this.drops.push({ x: (Math.random() - .5) * .8, y: -Math.random() * .7, v: .9 + Math.random() * .5 });
    }
    frame(time, dt) {
      this.grow += (this.growTo - this.grow) * (1 - Math.exp(-dt * 1.7));
      this.droop += (this.droopTo - this.droop) * (1 - Math.exp(-dt * 1.5));
      const { ctx, w, h } = resize(this.canvas);
      const potWidth = this.bare ? 0 : Math.min(w * .36, h * .3), base = h - 2 - potWidth * .74;
      ctx.translate(w / 2, base);
      plant(ctx, Math.min(base * .94, w * .98), { ...this, time, gust });
      if (potWidth) pot(ctx, potWidth);
      ctx.fillStyle = "#2f8fc4";
      this.drops = this.drops.filter(d => (d.y += d.v * dt) < 1);
      for (const d of this.drops) {
        if (d.y > 0) { ctx.beginPath(); ctx.ellipse(d.x * w, (d.y - 1) * base, 1.4, 4, 0, 0, TAU); ctx.fill(); }
      }
    }
  }

  function loop(now) {
    const dt = Math.min(.05, (now - last) / 1000 || .016);
    last = now;
    gust *= Math.exp(-dt * 2.4);
    actors.forEach(a => a.frame(now / 1000, dt));
    running = actors.size > 0 && !still.matches && !document.hidden;
    if (running) requestAnimationFrame(loop);
  }
  function wake() { if (!running) { running = true; last = performance.now(); requestAnimationFrame(loop); } }

  const watcher = new IntersectionObserver(entries => {
    entries.forEach(({ target, isIntersecting }) => isIntersecting ? actors.add(target.actor) : actors.delete(target.actor));
    wake();
  }, { rootMargin: "40px" });

  function add(canvas, actor) { canvas.actor = actor; watcher.observe(canvas); }

  // Moving the pointer stirs the air.
  addEventListener("pointermove", e => {
    if (pointerX !== null) gust = clamp(gust + (e.clientX - pointerX) * .0009, -.22, .22);
    pointerX = e.clientX;
  }, { passive: true });
  document.addEventListener("visibilitychange", wake);
  addEventListener("resize", wake);
  still.addEventListener("change", wake);

  window.Flora = { plant, resize, random, smooth, clamp, mix, add, wake, still, gust: () => gust };
  document.querySelectorAll("canvas[data-flora]").forEach(c => add(c, new Potted(c)));
})();

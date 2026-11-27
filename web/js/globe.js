// Globo em projeção ortográfica, desenhado em canvas 2D (leve para o Pi 3B, sem WebGL).
// Mostra: linhas de costa, casa, destinos das conexões (arcos) e IPs bloqueados.

const DEG = Math.PI / 180;
const FPS = 15;
const ROTATE_DEG_PER_SEC = 4;

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function toVec(lon, lat) {
  const l = lon * DEG;
  const p = lat * DEG;
  return [Math.cos(p) * Math.cos(l), Math.cos(p) * Math.sin(l), Math.sin(p)];
}

function toLonLat([x, y, z]) {
  return [Math.atan2(y, x) / DEG, Math.asin(Math.max(-1, Math.min(1, z))) / DEG];
}

function slerp(a, b, t) {
  const dot = Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]));
  const omega = Math.acos(dot);
  if (omega < 1e-6) return a;
  const s = Math.sin(omega);
  const k1 = Math.sin((1 - t) * omega) / s;
  const k2 = Math.sin(t * omega) / s;
  return [k1 * a[0] + k2 * b[0], k1 * a[1] + k2 * b[1], k1 * a[2] + k2 * b[2]];
}

export class Globe {
  // `palette` troca as cores (a bancada usa verde; o HUD clássico, o ciano padrão).
  constructor(canvas, tooltip, describe, palette = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.tooltip = tooltip;
    this.describe = describe;
    this.lines = [];
    this.data = { home: null, destinations: [], threats: [] };
    this.center = [-46, -15];
    this.dragging = null;
    this.resumeAt = 0;
    this.running = false;
    this.lastFrame = 0;
    this.points = [];
    this.reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.colors = {
      line: "rgba(127, 220, 255, 0.42)",
      grid: "rgba(127, 220, 255, 0.08)",
      rim: "rgba(127, 220, 255, 0.35)",
      accent: css("--accent") || "#1fa6d6",
      critical: css("--critical") || "#dc3c3d",
      text: css("--text") || "#d6f3ff",
      surface: css("--surface") || "#07131f",
      glowIn: "rgba(31, 166, 214, 0.16)",
      glowOut: "rgba(3, 11, 20, 0.6)",
      ...palette,
    };
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.bindPointer();
    this.resize();
  }

  async load(url) {
    const resp = await fetch(url, { credentials: "same-origin" });
    const data = await resp.json();
    this.lines = data.lines.map((flat) => {
      const pts = [];
      for (let i = 0; i < flat.length; i += 2) pts.push([flat[i], flat[i + 1]]);
      return pts;
    });
    this.draw();
  }

  setData(data) {
    this.data = data;
    if (data.home && !this.centered) {
      this.center = [data.home.lon, Math.max(-35, Math.min(35, data.home.lat))];
      this.centered = true;
    }
    this.draw();
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.lastTick = performance.now();
    const loop = (now) => {
      if (!this.running) return;
      if (now - this.lastFrame >= 1000 / FPS) {
        const dt = (now - this.lastTick) / 1000;
        this.lastTick = now;
        this.lastFrame = now;
        if (!this.dragging && !this.reduceMotion && now > this.resumeAt) {
          this.center[0] = ((this.center[0] + ROTATE_DEG_PER_SEC * dt + 540) % 360) - 180;
        }
        this.draw();
      }
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  }

  stop() {
    this.running = false;
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.width = Math.max(1, rect.width);
    this.height = Math.max(1, rect.height);
    this.canvas.width = Math.round(this.width * dpr);
    this.canvas.height = Math.round(this.height * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.radius = Math.max(10, Math.min(this.width, this.height) / 2 - 10);
    this.draw();
  }

  project(lon, lat, lift = 1) {
    const [l0, p0] = [this.center[0] * DEG, this.center[1] * DEG];
    const l = lon * DEG;
    const p = lat * DEG;
    const cosc = Math.sin(p0) * Math.sin(p) + Math.cos(p0) * Math.cos(p) * Math.cos(l - l0);
    const r = this.radius * lift;
    const x = r * Math.cos(p) * Math.sin(l - l0);
    const y = r * (Math.cos(p0) * Math.sin(p) - Math.sin(p0) * Math.cos(p) * Math.cos(l - l0));
    return { x: this.width / 2 + x, y: this.height / 2 - y, visible: cosc >= 0 };
  }

  strokePath(points, lift = 1) {
    const ctx = this.ctx;
    let drawing = false;
    ctx.beginPath();
    for (const [lon, lat] of points) {
      const p = this.project(lon, lat, lift);
      if (!p.visible) {
        drawing = false;
        continue;
      }
      if (drawing) ctx.lineTo(p.x, p.y);
      else ctx.moveTo(p.x, p.y);
      drawing = true;
    }
    ctx.stroke();
  }

  arc(from, to, color) {
    const a = toVec(from.lon, from.lat);
    const b = toVec(to.lon, to.lat);
    const steps = 40;
    const ctx = this.ctx;
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.globalAlpha = 0.75;
    ctx.beginPath();
    let drawing = false;
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const [lon, lat] = toLonLat(slerp(a, b, t));
      const p = this.project(lon, lat, 1 + 0.12 * Math.sin(Math.PI * t));
      if (!p.visible) {
        drawing = false;
        continue;
      }
      if (drawing) ctx.lineTo(p.x, p.y);
      else ctx.moveTo(p.x, p.y);
      drawing = true;
    }
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  dot(lon, lat, color, item, shape = "circle") {
    const p = this.project(lon, lat);
    if (!p.visible) return;
    const ctx = this.ctx;
    ctx.fillStyle = color;
    ctx.strokeStyle = this.colors.surface;
    ctx.lineWidth = 2;
    ctx.beginPath();
    if (shape === "diamond") {
      ctx.moveTo(p.x, p.y - 6);
      ctx.lineTo(p.x + 6, p.y);
      ctx.lineTo(p.x, p.y + 6);
      ctx.lineTo(p.x - 6, p.y);
      ctx.closePath();
    } else {
      ctx.arc(p.x, p.y, 4.5, 0, Math.PI * 2);
    }
    ctx.fill();
    ctx.stroke();
    this.points.push({ x: p.x, y: p.y, item });
  }

  draw() {
    const { ctx, colors } = this;
    if (!ctx || !this.width) return;
    ctx.clearRect(0, 0, this.width, this.height);
    const cx = this.width / 2;
    const cy = this.height / 2;
    const r = this.radius;

    const glow = ctx.createRadialGradient(cx - r * 0.3, cy - r * 0.3, r * 0.1, cx, cy, r);
    glow.addColorStop(0, colors.glowIn);
    glow.addColorStop(1, colors.glowOut);
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = colors.rim;
    ctx.lineWidth = 1;
    ctx.stroke();

    ctx.strokeStyle = colors.grid;
    ctx.lineWidth = 1;
    for (let lon = -180; lon < 180; lon += 30) {
      const pts = [];
      for (let lat = -90; lat <= 90; lat += 6) pts.push([lon, lat]);
      this.strokePath(pts);
    }
    for (let lat = -60; lat <= 60; lat += 30) {
      const pts = [];
      for (let lon = -180; lon <= 180; lon += 6) pts.push([lon, lat]);
      this.strokePath(pts);
    }

    ctx.strokeStyle = colors.line;
    ctx.lineWidth = 1;
    for (const line of this.lines) this.strokePath(line);

    this.points = [];
    const { home, destinations, threats } = this.data;
    if (home) {
      for (const d of destinations) if (d.location) this.arc(home, d.location, colors.accent);
      for (const t of threats) if (t.location) this.arc(t.location, home, colors.critical);
    }
    for (const d of destinations) if (d.location) this.dot(d.location.lon, d.location.lat, colors.accent, { kind: "dest", ...d });
    for (const t of threats) if (t.location) this.dot(t.location.lon, t.location.lat, colors.critical, { kind: "threat", ...t });
    if (home) {
      this.dot(home.lon, home.lat, colors.text, { kind: "home", ...home }, "diamond");
      const p = this.project(home.lon, home.lat);
      if (p.visible) {
        ctx.fillStyle = colors.text;
        ctx.font = colors.font || "12px system-ui, sans-serif";
        ctx.fillText(home.name, p.x + 10, p.y + 4);
      }
    }
  }

  bindPointer() {
    const c = this.canvas;
    c.tabIndex = 0;
    c.addEventListener("pointerdown", (e) => {
      this.dragging = { x: e.clientX, y: e.clientY, center: [...this.center] };
      c.setPointerCapture(e.pointerId);
      this.hideTip();
    });
    c.addEventListener("pointermove", (e) => {
      if (this.dragging) {
        const k = 90 / this.radius;
        this.center[0] = this.dragging.center[0] - (e.clientX - this.dragging.x) * k;
        this.center[1] = Math.max(-80, Math.min(80, this.dragging.center[1] + (e.clientY - this.dragging.y) * k));
        this.draw();
        return;
      }
      this.hover(e);
    });
    const release = () => {
      this.dragging = null;
      this.resumeAt = performance.now() + 5000;
    };
    c.addEventListener("pointerup", release);
    c.addEventListener("pointercancel", release);
    c.addEventListener("pointerleave", () => this.hideTip());
    c.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: [-10, 0], ArrowRight: [10, 0], ArrowUp: [0, 10], ArrowDown: [0, -10] }[e.key];
      if (!step) return;
      e.preventDefault();
      this.center[0] += step[0];
      this.center[1] = Math.max(-80, Math.min(80, this.center[1] + step[1]));
      this.resumeAt = performance.now() + 8000;
      this.draw();
    });
  }

  hover(e) {
    const rect = this.canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    let best = null;
    let bestDist = 14 * 14;
    for (const p of this.points) {
      const d = (p.x - x) ** 2 + (p.y - y) ** 2;
      if (d < bestDist) {
        best = p;
        bestDist = d;
      }
    }
    if (!best) {
      this.hideTip();
      return;
    }
    this.tooltip.replaceChildren(...this.describe(best.item));
    this.tooltip.hidden = false;
    const left = Math.min(x + 14, this.width - 200);
    this.tooltip.style.setProperty("left", `${Math.max(0, left)}px`);
    this.tooltip.style.setProperty("top", `${Math.max(0, y - 10)}px`);
    this.resumeAt = performance.now() + 4000;
  }

  hideTip() {
    this.tooltip.hidden = true;
  }
}

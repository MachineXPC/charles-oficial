// Controlador do HUD: decide qual tela mostrar e mantém os painéis atualizados.
import { ApiError, api } from "./api.js";
import { $, show } from "./dom.js";
import { clock } from "./format.js";
import { renderAlerts, renderNodes, renderReactor } from "./panels/status.js";
import { initGlobe, renderNetwork, setGlobeRunning } from "./panels/network.js";
import { renderStorage } from "./panels/storage.js";
import { bindTaskForm, renderTasks } from "./panels/tasks.js";
import { configureTerminal, mountTerminal, renderAssistantMeta, unmountTerminal } from "./panels/terminal.js";
import { bindLock, prepareLock, renderLockStatus, tickLockClock } from "./views/lock.js";
import { bindLogin, focusLogin } from "./views/login.js";

const state = { view: null, me: null, thresholds: null, idleTimer: null, lastPing: 0, configured: false };

class Poller {
  constructor() {
    this.jobs = [];
    this.timers = new Map();
    this.gen = 0;
    this.paused = false;
  }

  add(name, fn, everyMs, views) {
    this.jobs.push({ name, fn, everyMs, views });
  }

  clear() {
    this.gen += 1;
    for (const t of this.timers.values()) clearTimeout(t);
    this.timers.clear();
  }

  restart() {
    this.clear();
    if (this.paused) return;
    for (const job of this.jobs) if (job.views.includes(state.view)) this.schedule(job, this.gen, 0);
  }

  schedule(job, gen, delay) {
    this.timers.set(
      job.name,
      setTimeout(async () => {
        if (gen !== this.gen) return;
        try {
          await job.fn();
          setOnline(true);
        } catch (err) {
          handleError(err);
        }
        if (gen === this.gen) this.schedule(job, gen, job.everyMs);
      }, delay),
    );
  }

  refresh(name) {
    const job = this.jobs.find((j) => j.name === name);
    if (!job || !job.views.includes(state.view) || this.paused) return;
    clearTimeout(this.timers.get(name));
    this.schedule(job, this.gen, 0);
  }

  pause() {
    this.paused = true;
    this.clear();
  }

  resume() {
    this.paused = false;
    this.restart();
  }
}

const poller = new Poller();

function setOnline(online) {
  show($("conn-state"), !online);
  for (const panel of document.querySelectorAll(".view--hud .panel")) panel.classList.toggle("is-stale", !online);
}

function handleError(err) {
  if (!(err instanceof ApiError)) {
    console.error(err);
    return;
  }
  if (err.status === 401) {
    state.me = null;
    setView("login");
  } else if (err.status === 423) {
    goLock();
  } else if (err.status === 0) {
    setOnline(false);
  }
}

function setView(view) {
  if (state.view === view) return;
  state.view = view;
  $("boot").hidden = true;
  for (const name of ["login", "lock", "hud"]) show($(`view-${name}`), name === view);
  if (view === "hud") {
    mountTerminal();
    setGlobeRunning(!document.hidden);
    armIdle();
  } else {
    unmountTerminal();
    setGlobeRunning(false);
    disarmIdle();
  }
  if (view === "login") focusLogin();
  poller.restart();
}

function configureOnce(me) {
  if (state.configured) return;
  state.configured = true;
  configureTerminal(me.demo, activity);
  show($("demo-badge"), me.demo);
}

async function boot() {
  try {
    state.me = await api("/api/v1/auth/me");
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      setView("login");
      return;
    }
    $("boot").querySelector(".boot__text").textContent = "Sem conexão com o Charles Core. Tentando de novo…";
    setTimeout(boot, 5000);
    return;
  }
  configureOnce(state.me);
  if (state.me.locked) goLock();
  else setView("hud");
}

function goLock() {
  if (state.view === "lock") return;
  if (state.me) prepareLock(state.me);
  setView("lock");
}

async function lockNow() {
  try {
    await api("/api/v1/auth/lock", { method: "POST" });
  } catch (err) {
    handleError(err);
  }
  goLock();
}

async function logout() {
  try {
    await api("/api/v1/auth/logout", { method: "POST" });
  } catch {
    // mesmo se falhar, voltamos para o login
  }
  state.me = null;
  setView("login");
}

function disarmIdle() {
  clearTimeout(state.idleTimer);
}

function armIdle() {
  disarmIdle();
  const seconds = state.me?.idle_lock_seconds;
  if (seconds) state.idleTimer = setTimeout(lockNow, seconds * 1000);
}

function activity() {
  if (state.view !== "hud") return;
  armIdle();
  const now = Date.now();
  if (now - state.lastPing > 60_000) {
    state.lastPing = now;
    api("/api/v1/auth/activity", { method: "POST" }).catch(handleError);
  }
}

poller.add(
  "overview",
  async () => {
    const data = await api("/api/v1/overview");
    state.thresholds = data.thresholds;
    if (state.view === "lock") {
      renderLockStatus(data);
      return;
    }
    renderReactor(data);
    renderNodes(data);
    renderAlerts(data);
    renderAssistantMeta(data.assistant);
  },
  5000,
  ["hud", "lock"],
);
poller.add("network", async () => renderNetwork(await api("/api/v1/network")), 15000, ["hud"]);
poller.add("storage", async () => renderStorage(await api("/api/v1/storage"), state.thresholds), 30000, ["hud"]);
poller.add("tasks", async () => renderTasks(await api("/api/v1/tasks")), 30000, ["hud"]);

function tick() {
  $("clock").textContent = clock();
  if (state.view === "lock") tickLockClock();
}

function init() {
  bindLogin(async () => {
    state.me = await api("/api/v1/auth/me");
    configureOnce(state.me);
    state.view = null;
    setView(state.me.locked ? "lock" : "hud");
  });
  bindLock({
    onUnlocked: async () => {
      state.me = await api("/api/v1/auth/me");
      state.lastPing = Date.now();
      setView("hud");
    },
    onLogout: logout,
  });
  bindTaskForm(() => poller.refresh("tasks"));
  $("btn-lock").addEventListener("click", lockNow);
  $("btn-logout").addEventListener("click", logout);

  for (const ev of ["keydown", "pointerdown", "wheel", "touchstart"]) {
    document.addEventListener(ev, activity, { passive: true });
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      poller.pause();
      setGlobeRunning(false);
    } else {
      poller.resume();
      setGlobeRunning(state.view === "hud");
    }
  });

  setInterval(tick, 1000);
  tick();
  initGlobe();
  boot();
}

init();

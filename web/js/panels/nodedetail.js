// Janela de detalhes de um nó: histórico (CPU, RAM, temperatura, rede) e tabela por período.
import { api } from "../api.js";
import { lineChart } from "../charts.js";
import { $, h } from "../dom.js";
import { bytes, celsius, pct } from "../format.js";

let current = null;
let currentRole = null;
let hours = 24;
let thresholds = null;
let lastData = null;
let afterLoad = () => {};

// Eixo da rede: "195K" cabe na margem; "195,3 KB/s" seria cortado.
const compactRate = (v) => {
  if (v < 1024) return `${Math.round(v)}`;
  if (v < 1024 ** 2) return `${Math.round(v / 1024)}K`;
  return `${(v / 1024 ** 2).toFixed(1).replace(".", ",")}M`;
};

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function setDetailThresholds(t) {
  thresholds = t;
}

let ligado = false;

/** Idempotente: o cluster 3D (V2 e V3) e a Infra da V3 chamam; os ouvintes entram uma vez só. */
export function bindNodeDetail(onLoaded = null) {
  if (onLoaded) afterLoad = onLoaded;
  if (ligado) return;
  ligado = true;
  $("node-close").addEventListener("click", () => $("node-dialog").close());
  for (const button of document.querySelectorAll("#node-range .chip")) {
    button.addEventListener("click", () => {
      hours = Number(button.dataset.hours);
      load();
    });
  }
  // Redesenha ao mudar o tamanho (o gráfico usa a largura disponível).
  new ResizeObserver(() => lastData && draw(lastData)).observe($("node-charts"));
}

export function openNode(name, label, role) {
  current = name;
  currentRole = role;
  $("node-dialog-title").textContent = `${label} · histórico`;
  $("node-dialog").showModal();
  load();
}

export function currentNode() {
  return $("node-dialog").open ? current : null;
}

async function load() {
  for (const button of document.querySelectorAll("#node-range .chip")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.hours) === hours));
  }
  $("node-msg").textContent = "Carregando…";
  try {
    const data = await api(`/api/v1/nodes/${encodeURIComponent(current)}/history?hours=${hours}`);
    lastData = data;
    $("node-msg").textContent = "";
    draw(data);
    table(data);
  } catch (err) {
    $("node-msg").textContent = err.message;
  }
  await renderServices();
  afterLoad(current);
}

// ------------------------------------------------ serviços (só no nó do assistente: a máquina principal ou o backend)
const STATE = {
  active: { cls: "status-ok", text: "Ativo" },
  activating: { cls: "status-warning", text: "Iniciando" },
  reloading: { cls: "status-warning", text: "Recarregando" },
  deactivating: { cls: "status-warning", text: "Parando" },
  inactive: { cls: "status-critical", text: "Parado" },
  failed: { cls: "status-critical", text: "Falhou" },
  unknown: { cls: "status-unknown", text: "Desconhecido" },
};

async function renderServices() {
  const box = $("node-services");
  if (currentRole !== "backend" && currentRole !== "principal") {
    box.replaceChildren();
    return;
  }
  let data;
  try {
    data = await api("/api/v1/services");
  } catch (err) {
    box.replaceChildren(h("p", { class: "muted", text: `Serviços: ${err.message}` }));
    return;
  }
  const locked = document.body.classList.contains("is-locked");
  const msg = h("p", { class: "form__msg", role: "status" });
  const say = (text, ok) => {
    msg.textContent = text;
    msg.classList.toggle("form__msg--ok", ok);
  };
  const rows = data.services.map((svc) => {
    const st = STATE[svc.state] ?? STATE.unknown;
    const since = svc.since ? `desde ${new Date(svc.since).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}` : "";
    const restarts = svc.restarts ? ` · ${svc.restarts} reinício(s) automático(s)` : "";
    const button = h("button", { class: "btn btn--small", type: "button", text: "Reiniciar" });
    button.disabled = !data.enabled || locked;
    let armed = null;
    button.addEventListener("click", async () => {
      if (!armed) {
        button.textContent = "Confirmar?";
        armed = setTimeout(() => {
          button.textContent = "Reiniciar";
          armed = null;
        }, 3000);
        return;
      }
      clearTimeout(armed);
      armed = null;
      button.disabled = true;
      try {
        const res = await api(`/api/v1/services/${svc.key}/restart`, { method: "POST" });
        say(res.message, true);
        setTimeout(renderServices, 4000);
      } catch (err) {
        say(err.message, false);
        button.disabled = false;
        button.textContent = "Reiniciar";
      }
    });
    return h(
      "li",
      { class: "service" },
      h("span", { class: `tag ${st.cls}`, text: st.text }),
      h("span", { class: "list__main" }, h("b", { text: svc.label }), ` — ${svc.description}`, h("br"), h("span", { class: "muted", text: since + restarts })),
      button,
    );
  });
  const notes = [];
  if (!data.enabled) notes.push(h("p", { class: "muted", text: "Reinícios desativados na configuração ([actions] enabled = false)." }));
  if (locked) notes.push(h("p", { class: "muted", text: "Desbloqueie o painel para reiniciar serviços." }));
  // replaceChildren(null) escreveria "null" na tela: só elementos de verdade entram.
  box.replaceChildren(h("h3", { class: "subtitle", text: "Serviços do Charles" }), h("ul", { class: "list services" }, ...rows), msg, ...notes);
}

function draw(data) {
  const t = thresholds ?? {};
  const accent = css("--accent");
  const s = data.series;
  const span = data.hours;
  lineChart($("chart-cpu"), {
    title: "CPU",
    hours: span,
    yMax: 100,
    format: pct,
    threshold: t.cpu_warning ? { value: t.cpu_warning, label: `atenção ${t.cpu_warning}%` } : undefined,
    series: [{ name: "CPU", color: accent, points: s.cpu }],
  });
  lineChart($("chart-memory"), {
    title: "Memória",
    hours: span,
    yMax: 100,
    format: pct,
    threshold: t.memory_warning ? { value: t.memory_warning, label: `atenção ${t.memory_warning}%` } : undefined,
    series: [{ name: "RAM", color: accent, points: s.memory }],
  });
  lineChart($("chart-temperature"), {
    title: "Temperatura",
    hours: span,
    format: celsius,
    threshold: t.temp_warning ? { value: t.temp_warning, label: `atenção ${t.temp_warning}°C` } : undefined,
    series: [{ name: "Temperatura", color: accent, points: s.temperature }],
  });
  lineChart($("chart-network"), {
    title: "Rede",
    hours: span,
    format: (v) => `${bytes(v)}/s`,
    tickFormat: compactRate,
    niceUnit: 1024,
    series: [
      { name: "Recebido", color: accent, points: s.rx },
      { name: "Enviado", color: css("--series-2"), points: s.tx },
    ],
  });
}

function table(data) {
  // Médias por hora (ou por dia, na janela de 7 dias): a versão em texto dos gráficos.
  const bucket = data.hours > 48 ? 86400 : 3600;
  const groups = new Map();
  for (const [name, points] of Object.entries(data.series)) {
    for (const [ts, v] of points) {
      const key = Math.floor(ts / bucket) * bucket;
      const g = groups.get(key) ?? {};
      (g[name] ??= []).push(v);
      groups.set(key, g);
    }
  }
  const avg = (arr) => (arr && arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null);
  const max = (arr) => (arr && arr.length ? Math.max(...arr) : null);
  const fmt = new Intl.DateTimeFormat("pt-BR", bucket === 3600 ? { day: "2-digit", hour: "2-digit", minute: "2-digit" } : { weekday: "short", day: "2-digit" });
  const rows = [...groups.entries()]
    .sort((a, b) => b[0] - a[0])
    .map(([key, g]) =>
      h(
        "tr",
        {},
        h("td", { text: fmt.format(new Date(key * 1000)) }),
        h("td", { class: "num", text: pct(avg(g.cpu)) }),
        h("td", { class: "num", text: pct(avg(g.memory)) }),
        h("td", { class: "num", text: celsius(max(g.temperature)) }),
        h("td", { class: "num", text: `${bytes(avg(g.rx))}/s` }),
        h("td", { class: "num", text: `${bytes(avg(g.tx))}/s` }),
      ),
    );
  $("history-rows").replaceChildren(...rows);
  $("history-caption").textContent = bucket === 3600 ? "médias por hora" : "médias por dia";
}

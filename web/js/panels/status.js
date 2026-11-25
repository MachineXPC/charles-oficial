import { $, h, svg } from "../dom.js";
import { openNode } from "./nodedetail.js";
import { LEVEL, SEVERITY, ago, bytes, celsius, duration, pct, rate, severityClass } from "../format.js";

const HISTORY = 40;
const cpuHistory = new Map();
const cards = new Map();

function statusTag(levelKey, text) {
  const level = LEVEL[levelKey] ?? LEVEL.unknown;
  return h("span", { class: `tag ${level.cls}` }, text ?? level.label);
}

function iconFor(info) {
  return h("span", { class: `icon ${info.cls}`, "aria-hidden": "true", text: info.icon });
}

export function renderReactor(overview) {
  const level = LEVEL[overview.health.level] ?? LEVEL.unknown;
  const panel = $("reactor-label").closest(".panel");
  panel.classList.remove("status-ok", "status-warning", "status-critical", "status-unknown");
  panel.classList.add(level.cls);
  $("reactor-icon").textContent = level.icon;
  $("reactor-label").textContent = level.label;

  const reasons = overview.health.reasons;
  $("reactor-reasons").replaceChildren(
    ...(reasons.length
      ? reasons.slice(0, 5).map((r) => h("li", {}, iconFor(level), h("span", { text: r })))
      : [h("li", { class: "empty" }, "Todos os sistemas operando normalmente.")]),
  );
  $("topbar-status").textContent = reasons.length
    ? `${level.label}: ${reasons[0]}${reasons.length > 1 ? ` (+${reasons.length - 1})` : ""}`
    : "Todos os sistemas nominais";

  const a = overview.assistant;
  const state = a.running === true ? "ok" : a.running === false ? "warning" : "unknown";
  const label = { ok: "Claude online", warning: "Claude parado", unknown: "Claude: sem dados" }[state];
  $("assistant-line").replaceChildren(
    statusTag(state, label),
    h("span", { class: "muted", text: a.since ? `sessão ativa ${ago(a.since)}` : "" }),
  );
}

function meter(name) {
  const fill = h("i", { class: "meter__fill" });
  const value = h("span", { class: "meter__value" });
  const row = h("div", { class: "meter" }, h("span", { class: "meter__name", text: name }), h("span", { class: "meter__bar" }, fill), value);
  return { row, fill, value };
}

function setMeter(m, fraction, text, sevClass, label) {
  m.fill.style.setProperty("--v", `${Math.max(0, Math.min(100, fraction ?? 0))}%`);
  m.row.className = `meter ${sevClass}`;
  m.value.textContent = text;
  m.row.setAttribute("aria-label", `${label}: ${text}`);
}

function createCard(node) {
  const name = h("button", {
    class: "node__name linklike",
    type: "button",
    title: "Ver histórico deste nó",
    on: { click: () => openNode(node.name, node.label, node.role) },
  });
  const role = h("span", { class: "node__role" });
  const state = h("span");
  const meters = {
    cpu: meter("CPU"),
    mem: meter("RAM"),
    temp: meter("Temp"),
    disk: meter("Disco"),
  };
  const spark = svg("svg", { class: "spark", role: "img", "aria-label": "CPU recente" });
  const foot = h("div", { class: "node__foot" });
  const el = h(
    "article",
    { class: "node", "aria-label": node.label },
    h("div", { class: "node__head" }, name, role, state),
    h("div", { class: "meters" }, meters.cpu.row, meters.mem.row, meters.temp.row, meters.disk.row),
    spark,
    foot,
  );
  return { el, name, role, state, meters, spark, foot };
}

function drawSpark(svgEl, values) {
  const width = svgEl.clientWidth || 240;
  const height = 26;
  svgEl.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svgEl.setAttribute("preserveAspectRatio", "xMaxYMid meet");
  if (values.length < 3) {
    svgEl.replaceChildren();
    return;
  }
  // Ocupa a largura toda já nas primeiras leituras (escala acompanha o histórico disponível).
  const step = (width - 8) / (values.length - 1);
  const y = (v) => height - 4 - (Math.min(100, v) / 100) * (height - 8);
  const pts = values.map((v, i) => `${(4 + i * step).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = values[values.length - 1];
  const min = Math.min(...values);
  const max = Math.max(...values);
  svgEl.setAttribute("aria-label", `CPU nos últimos minutos: mínimo ${Math.round(min)}%, máximo ${Math.round(max)}%`);
  svgEl.replaceChildren(
    svg("title", {}, `CPU recente — mín ${Math.round(min)}%, máx ${Math.round(max)}%, agora ${Math.round(last)}%`),
    svg("polyline", { class: "spark__line", points: pts }),
    svg("circle", { class: "spark__dot", cx: (width - 4).toFixed(1), cy: y(last).toFixed(1), r: 4 }),
  );
}

export function renderNodes(overview) {
  const t = overview.thresholds;
  const container = $("nodes");
  const seen = new Set();
  for (const node of overview.nodes) {
    seen.add(node.name);
    let card = cards.get(node.name);
    if (!card) {
      card = createCard(node);
      cards.set(node.name, card);
      container.append(card.el);
    }
    card.name.textContent = node.label;
    card.role.textContent = node.name;
    const stateKey = node.online === false ? "critical" : node.online == null ? "unknown" : node.health.level;
    const stateText = node.online === false ? "Fora do ar" : node.online == null ? "Sem dados" : (LEVEL[stateKey] ?? LEVEL.unknown).label;
    card.state.replaceChildren(statusTag(stateKey, stateText));

    setMeter(card.meters.cpu, node.cpu_percent, pct(node.cpu_percent), severityClass(node.cpu_percent, t.cpu_warning, 101), "CPU");
    setMeter(card.meters.mem, node.memory_percent, pct(node.memory_percent), severityClass(node.memory_percent, t.memory_warning, t.memory_critical), "Memória");
    setMeter(
      card.meters.temp,
      node.temperature_celsius == null ? 0 : (node.temperature_celsius / 90) * 100,
      celsius(node.temperature_celsius),
      severityClass(node.temperature_celsius, t.temp_warning, t.temp_critical),
      "Temperatura",
    );
    setMeter(card.meters.disk, node.disk_percent, pct(node.disk_percent), severityClass(node.disk_percent, t.disk_warning, t.disk_critical), "Disco");

    if (node.cpu_percent != null) {
      const hist = cpuHistory.get(node.name) ?? [];
      hist.push(node.cpu_percent);
      if (hist.length > HISTORY) hist.shift();
      cpuHistory.set(node.name, hist);
    }
    drawSpark(card.spark, cpuHistory.get(node.name) ?? []);

    if (node.online !== true) {
      card.foot.replaceChildren(
        h("span", {
          class: "muted",
          text:
            node.online === false
              ? "O Prometheus não consegue ler este nó: ele está desligado, sem rede ou com o node_exporter parado."
              : "Ainda sem métricas deste nó.",
        }),
      );
      continue;
    }
    const chips = [h("span", { class: "tag tag--plain", text: `ligado ${duration(node.uptime_seconds)}` })];
    chips.push(h("span", { class: "tag tag--plain", text: `↓ ${rate(node.net_rx_bytes_per_second)} ↑ ${rate(node.net_tx_bytes_per_second)}` }));
    if (node.memory_total_bytes) chips.push(h("span", { class: "tag tag--plain", text: `RAM ${bytes(node.memory_total_bytes)}` }));
    if (node.under_voltage_now) chips.push(statusTag("critical", "Subtensão agora"));
    else if (node.under_voltage_since_boot) chips.push(statusTag("warning", "Subtensão desde o boot"));
    if (node.throttled_now) chips.push(statusTag("warning", "CPU limitada"));
    if (node.upgrades_pending) chips.push(statusTag("unknown", `${node.upgrades_pending} atualização(ões)`));
    if (node.reboot_required) chips.push(statusTag("warning", "Reboot pendente"));
    card.foot.replaceChildren(...chips);
  }
  for (const [name, card] of cards) {
    if (!seen.has(name)) {
      card.el.remove();
      cards.delete(name);
    }
  }
}

export function renderAlerts(overview) {
  const items = overview.alerts.map((a) => {
    const sev = SEVERITY[a.severity] ?? SEVERITY.warning;
    return h(
      "li",
      {},
      iconFor(sev),
      h("span", { class: "list__main" }, h("span", { class: "sr-only", text: `${sev.label}: ` }), a.summary),
      h("span", { class: "list__time", text: ago(a.active_since) }),
    );
  });
  for (const source of overview.sources.filter((s) => !s.ok)) {
    items.push(
      h("li", {}, iconFor(SEVERITY.warning), h("span", { class: "list__main", text: `Fonte indisponível: ${source.name} (${source.detail})` })),
    );
  }
  if (!items.length) {
    items.push(h("li", {}, iconFor(LEVEL.ok), h("span", { class: "list__main empty", text: "Nenhum alerta ativo." })));
  }
  $("alerts").replaceChildren(...items);
}

import { $, h } from "../dom.js";
import { ago } from "../format.js";
import { Globe } from "../globe.js";

let globe = null;

function place(loc, scope) {
  if (!loc) return scope === "lan" ? "Rede local" : "Internet (sem base GeoIP)";
  return [loc.org, loc.city || loc.country].filter(Boolean).join(" · ") || loc.country_code || "—";
}

function describe(item) {
  if (item.kind === "home") return [h("b", { text: item.name }), "Sua casa (origem das conexões)"];
  if (item.kind === "threat") {
    return [
      h("b", { text: `Bloqueado: ${item.ip}` }),
      `${place(item.location, item.scope)}`,
      h("br"),
      `regra ${item.jail} no nó ${item.node}, ${ago(item.banned_at)}`,
    ];
  }
  return [
    h("b", { text: place(item.location, item.scope) }),
    `${item.ip} · ${[item.location?.country].filter(Boolean).join("")}`,
    h("br"),
    `${item.connections} conexão(ões) de ${item.nodes.join(", ")}`,
    item.ports.length ? ` · porta ${item.ports.join(", ")}` : "",
  ];
}

export async function initGlobe() {
  if (globe) return globe;
  globe = new Globe($("globe"), $("globe-tip"), describe);
  try {
    await globe.load("assets/world-110m.json");
  } catch {
    // Sem o mapa o globo ainda mostra a grade e os pontos.
  }
  return globe;
}

export function setGlobeRunning(running) {
  if (!globe) return;
  if (running) globe.start();
  else globe.stop();
}

export function renderNetwork(data) {
  const publicDest = data.destinations.filter((d) => d.scope === "public");
  const lan = data.destinations.filter((d) => d.scope === "lan");
  globe?.setData({ home: data.home, destinations: publicDest, threats: data.threats });

  $("legend-dest").textContent = String(publicDest.length);
  $("legend-threat").textContent = String(data.threats.length);
  $("legend-home").textContent = data.home.name;
  const lanCount = lan.reduce((n, d) => n + d.connections, 0);
  const failed = data.failed_nodes.length ? ` · sem resposta: ${data.failed_nodes.join(", ")}` : "";
  $("network-meta").textContent = `${publicDest.length} destinos públicos · ${lanCount} conexões na LAN${failed}`;

  const rows = data.destinations.slice(0, 9).map((d) =>
    h(
      "tr",
      {},
      h("td", { class: "place", text: place(d.location, d.scope) }),
      h("td", { class: "mono", text: d.ip }),
      h("td", { text: d.nodes.join(", ") }),
      h("td", { class: "num", text: String(d.connections) }),
    ),
  );
  $("dest-rows").replaceChildren(
    ...(rows.length ? rows : [h("tr", {}, h("td", { colspan: "4", class: "empty", text: "Nenhuma conexão ativa." }))]),
  );

  const threats = data.threats.slice(0, 8).map((t) =>
    h(
      "li",
      {},
      h("span", { class: "icon status-critical", "aria-hidden": "true", text: "✕" }),
      h("span", { class: "list__main" }, h("span", { class: "mono", text: t.ip }), ` · ${place(t.location, t.scope)} · ${t.jail} em ${t.node}`),
      h("span", { class: "list__time", text: ago(t.banned_at) }),
    ),
  );
  $("threats").replaceChildren(...(threats.length ? threats : [h("li", { class: "empty", text: "Nenhum bloqueio recente." })]));
}

export function clearNetwork() {
  globe?.setData({ home: null, destinations: [], threats: [] });
  $("dest-rows").replaceChildren();
  $("threats").replaceChildren();
  $("network-meta").textContent = "";
}

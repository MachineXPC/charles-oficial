// Rede: para onde os nós estão falando (tabela) e quem o fail2ban bloqueou.
// O globo fica em paineis/globo.js; aqui é a lista com IPs, nós e quantidades.
import { $, h } from "../dom.js";
import { ago } from "../format.js";

export function place(loc, scope) {
  if (!loc) return scope === "lan" ? "Rede local" : "Internet (sem base GeoIP)";
  return [loc.org, loc.city || loc.country].filter(Boolean).join(" · ") || loc.country_code || "—";
}

export function renderNetwork(data) {
  const publicDest = data.destinations.filter((d) => d.scope === "public");
  const lan = data.destinations.filter((d) => d.scope === "lan");
  const lanCount = lan.reduce((n, d) => n + d.connections, 0);
  const failed = data.failed_nodes.length ? ` · sem resposta: ${data.failed_nodes.join(", ")}` : "";
  $("network-meta").textContent = `${publicDest.length} destinos públicos · ${lanCount} conexões na LAN${failed}`;

  const rows = data.destinations.slice(0, 12).map((d) =>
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

  const threats = data.threats.slice(0, 10).map((t) =>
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

// Bloqueio de tela: some da página, não só da vista.
export function clearNetwork() {
  $("dest-rows").replaceChildren();
  $("threats").replaceChildren();
  $("network-meta").textContent = "";
}

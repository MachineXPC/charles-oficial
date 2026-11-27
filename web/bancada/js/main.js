// Bancada do Charles — etapa 1: painéis independentes, agentes e fila de decisões SOMENTE LEITURA.
// A mesma base serve duas páginas:
//   /bancada/                     → hub (monitor central): a bancada completa
//   /bancada/painel.html?p=<id>   → satélite: um painel solto, numa janela própria
// Todas as janelas ficam em sincronia pelo servidor (SSE), não umas com as outras.
import { api } from "../../js/api.js";
import { $, h, svg } from "../../js/dom.js";
import { clock } from "../../js/format.js";
import agentes from "./paineis/agentes.js";
import atividade from "./paineis/atividade.js";
import cluster from "./paineis/cluster.js";
import decisoes from "./paineis/decisoes.js";
import globo from "./paineis/globo.js";
import { Store } from "./store.js";
import { LOGO, abrirSatelite, chip, plural } from "./ui.js";

const PAINEIS = { decisoes, agentes, atividade, cluster, globo };
const MODOS = [
  ["autonomo", "Autônomo"],
  ["copiloto", "Co-piloto"],
  ["manual", "Manual"],
];
const ICONES = {
  bancada: "M3 3h8v8H3zM13 3h8v5h-8zM13 10h8v11h-8zM3 13h8v8H3z",
  agentes: "M6 8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5M18 8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5M12 20.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5M8 7l3 9M16 7l-3 9M8.5 6h7",
  decisoes: "M12 8v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18",
  atividade: "M3 12h4l3-8 4 16 3-8h4",
  cluster: "M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5L12 12l8-4.5M12 12v9",
  globo: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18",
  classico: "M4 17l6-6-6-6M12 19h8",
  sair: "M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3",
};

function icone(nome) {
  return svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONES[nome] }));
}

// ------------------------------------------------------------------ pedaços comuns
function chipVivo(store) {
  const alvo = h("span");
  const render = () => {
    let c;
    if (store.bloqueada) c = chip("a", "bloqueada", { titulo: "Modo vitrine: só o status aparece" });
    else if (store.vivo === "ao-vivo") c = chip("g", "ao vivo", { vivo: true, titulo: "Atualiza na hora, pelo servidor" });
    else if (store.vivo === "lotado") c = chip("a", "janelas demais", { titulo: "Atualizando a cada 10 s" });
    else if (store.vivo === "conectando") c = chip("n", "conectando…");
    else c = chip("a", "reconectando…", { titulo: "Sem o fluxo ao vivo: atualizando a cada 10 s" });
    alvo.replaceChildren(c);
  };
  store.on("vivo", render);
  store.on("me", render);
  render();
  return alvo;
}

function chipsResumo(store) {
  const alvo = h("span", { class: "chips" });
  store.on("resumo", (r) => {
    if (!r) return;
    alvo.replaceChildren(
      chip("g", plural(r.ativos, "agente ativo", "agentes ativos")),
      " ",
      r.esperando ? chip("a", `${r.esperando} esperando você`) : chip("n", "ninguém esperando"),
    );
    document.title = r.esperando ? `(${r.esperando}) ${document.title.replace(/^\(\d+\) /, "")}` : document.title.replace(/^\(\d+\) /, "");
  });
  return alvo;
}

function relogio() {
  const t = h("time", { class: "clock", text: clock() });
  setInterval(() => {
    t.textContent = clock();
  }, 1000);
  return t;
}

async function bloquear(store) {
  try {
    await api("/api/v1/auth/lock", { method: "POST" });
  } finally {
    await store.lerMe();
  }
}

// ------------------------------------------------------------------ hub
function montarHub() {
  const store = new Store(["resumo", ...Object.values(PAINEIS).flatMap((p) => p.fontes)]);

  const seg = h("div", { class: "seg", role: "group", "aria-label": "Quem dirige (só exibição nesta etapa)", title: "Trocar de modo pelo painel chega na etapa 2. Hoje vem do core.toml ([agentes] modo)." });
  store.on("agentes", (d) => {
    if (!d) return;
    seg.replaceChildren(...MODOS.map(([v, t]) => h("span", { class: v === d.modo ? "on" : "", text: t, "aria-current": v === d.modo ? "true" : null })));
  });
  const avatar = h("span", { class: "avatar", "aria-hidden": "true" });
  store.on("me", (me) => {
    avatar.textContent = (me.subject || "?")[0].toUpperCase();
  });
  const btnBloquear = h("button", { class: "btn", type: "button", text: "Bloquear", on: { click: () => bloquear(store) } });
  store.on("me", (me) => {
    btnBloquear.hidden = me.locked;
  });

  $("top").replaceChildren(
    h("a", { class: "brand", href: "/bancada/", "aria-label": "Charles — bancada" }, LOGO(), h("b", { text: "charles" })),
    seg,
    h("span", { class: "top__note", text: "Etapa 1 · somente leitura — aprovar e negar continuam no terminal de cada agente" }),
    h("span", { class: "top__sp" }),
    chipsResumo(store),
    chipVivo(store),
    relogio(),
    btnBloquear,
    avatar,
  );

  // Barra de ícones: cada um abre o painel numa janela própria (para outro monitor).
  const badge = h("b", { hidden: true });
  store.on("resumo", (r) => {
    if (!r) return;
    badge.hidden = !r.esperando;
    badge.textContent = String(r.esperando);
  });
  const item = (nome, texto, acao, extra) =>
    h(
      typeof acao === "string" ? "a" : "button",
      typeof acao === "string"
        ? { class: "ri", href: acao, title: texto }
        : { class: "ri", type: "button", title: `Abrir “${texto}” numa janela própria`, on: { click: acao } },
      icone(nome),
      texto,
      extra,
    );
  $("rail").replaceChildren(
    h("a", { class: "ri on", href: "/bancada/", "aria-current": "page" }, icone("bancada"), "Bancada"),
    item("decisoes", "Esperando", () => abrirSatelite("decisoes"), badge),
    item("agentes", "Agentes", () => abrirSatelite("agentes")),
    item("atividade", "Atividade", () => abrirSatelite("atividade")),
    item("cluster", "Cluster", () => abrirSatelite("cluster")),
    item("globo", "Rede", () => abrirSatelite("globo")),
    h("a", { class: "ri ri--end", href: "/", title: "HUD clássico (terminal do Claude, tarefas, internet)" }, icone("classico"), "Clássico"),
  );

  $("col-left").replaceChildren(cluster.montar(store, { popout: true }), globo.montar(store, { popout: true }));
  $("col-center").replaceChildren(agentes.montar(store, { popout: true }), atividade.montar(store, { popout: true }));
  $("col-right").replaceChildren(decisoes.montar(store, { popout: true }));

  // Rodapé
  const nos = h("span");
  const alerta = h("span");
  const net = h("span");
  const backup = h("span");
  const modo = h("span");
  store.on("overview", (ov) => {
    if (!ov) return;
    const on = ov.nodes.filter((n) => n.online).length;
    nos.className = on === ov.nodes.length ? "ok" : "warn";
    nos.textContent = `● nós ${on}/${ov.nodes.length}`;
    const motivo = ov.health.reasons[0];
    alerta.className = ov.health.level === "critical" ? "bad" : "warn";
    alerta.textContent = ov.health.level === "ok" || !motivo ? "" : `● ${motivo}`;
  });
  store.on("internet", (d) => {
    const v = d?.uptime?.availability_pct;
    net.textContent = v == null ? "internet —" : `internet ${String(v).replace(".", ",")}%`;
  });
  store.on("storage", (d) => {
    if (d) backup.textContent = `backup ${{ ok: "em dia", stale: "atrasado", failed: "falhou", partial: "parcial" }[d.backup.state] ?? "—"}`;
  });
  store.on("agentes", (d) => {
    if (d) modo.textContent = { autonomo: "autônomo", copiloto: "co-piloto", manual: "manual" }[d.modo];
    modo.className = "ok";
  });
  $("sb").replaceChildren(nos, alerta, net, backup, h("span", { class: "sp" }), h("span", { text: "somente leitura · etapa 1" }), modo);

  store.iniciar();
}

// ------------------------------------------------------------------ satélite (um painel só)
function montarPainel() {
  const id = new URLSearchParams(location.search).get("p") ?? "";
  const painel = Object.hasOwn(PAINEIS, id) ? PAINEIS[id] : null;
  if (!painel) {
    $("slot").replaceChildren(
      h(
        "p",
        { class: "veil" },
        "Painel desconhecido. Opções: ",
        ...Object.keys(PAINEIS).flatMap((k, i) => [i ? ", " : "", h("a", { href: `?p=${k}`, text: k })]),
        ".",
      ),
    );
    return;
  }
  document.title = `Charles · ${painel.titulo}`;
  const store = new Store(["resumo", ...painel.fontes]);
  $("strip").replaceChildren(
    h("a", { class: "brand", href: "/bancada/", title: "Abrir a bancada completa" }, LOGO()),
    h("b", { text: painel.titulo }),
    h("span", { class: "sp" }),
    chipsResumo(store), // a faixa "N esperando você" fica visível em todo monitor
    chipVivo(store),
    relogio(),
  );
  $("slot").replaceChildren(painel.montar(store, { popout: false }));
  store.iniciar();
}

if (document.body.dataset.pagina === "hub") montarHub();
else montarPainel();

// Charles V2 — controlador da página. A mesma base serve duas páginas:
//   /                      → hub (monitor central): login, bloqueio e a bancada completa, com as
//                            visões Bancada, Terminal, Tarefas, Projetos e Infra (barra de ícones)
//   /painel.html?p=<id>    → satélite: um painel da bancada solto, numa janela própria
// Todas as janelas ficam em sincronia pelo servidor (SSE), não umas com as outras.
import { ApiError, api } from "./api.js";
import { $, h, show, svg } from "./dom.js";
import { clock } from "./format.js";
import agentes from "./paineis/agentes.js";
import { confirmarComPin } from "./decidir.js";
import atividade from "./paineis/atividade.js";
import chat from "./paineis/chat.js";
import cluster from "./paineis/cluster.js";
import decisoes from "./paineis/decisoes.js";
import globo from "./paineis/globo.js";
import { bindInternet, renderInternet } from "./panels/internet.js";
import { clearNetwork, renderNetwork } from "./panels/network.js";
import { bindNodeDetail, setDetailThresholds } from "./panels/nodedetail.js";
import { renderAlerts, renderNodes, renderStatus } from "./panels/status.js";
import { renderStorage } from "./panels/storage.js";
import { bindTaskForm, clearTasks, renderTasks } from "./panels/tasks.js";
import { configureTerminal, mountTerminal, renderAssistantMeta, unmountTerminal } from "./panels/terminal.js";
import { abrirWorkspace, bindWorkspace, clearWorkspace } from "./panels/workspace.js";
import { abrirEditor, configurarEditor, fecharEditor, listarPastas } from "./panels/editor.js";
import { Store } from "./store.js";
import { LOGO, chip, plural } from "./ui.js";
import { bindLock, prepareLock, tickLockClock } from "./views/lock.js";
import { bindLogin, focusLogin } from "./views/login.js";

const PAINEIS = { decisoes, chat, agentes, atividade, cluster, globo };
const MODOS = [
  ["autonomo", "Autônomo"],
  ["copiloto", "Co-piloto"],
  ["manual", "Manual"],
];
const MODO_TEXTO = { autonomo: "autônomo", copiloto: "co-piloto", manual: "manual" };
const MODO_EXPLICA = {
  autonomo: "Os agentes só fazem sozinhos o que é somente leitura. Todo o resto de risco, do normal ao irreversível, vem para a fila.",
  copiloto: "Tudo que pede permissão vem para a fila: você aprova aqui ou no terminal.",
  manual: "Você está dirigindo: nada é aprovado nem negado sozinho. Os pedidos dos agentes esperam você na fila.",
};
const ICONES = {
  bancada: "M3 3h8v8H3zM13 3h8v5h-8zM13 10h8v11h-8zM3 13h8v8H3z",
  terminal: "M4 17l6-6-6-6M12 19h8",
  editor: "M8 6l-6 6 6 6M16 6l6 6-6 6M14 4l-4 16",
  tarefas: "M4 6l2 2 3-3M4 13l2 2 3-3M12 7h8M12 14h8M4 20h.01M12 20h8",
  projetos: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  infra: "M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5L12 12l8-4.5M12 12v9",
};
const VISOES = [
  ["bancada", "Bancada"],
  ["terminal", "Terminal"],
  ["editor", "Editor"],
  ["tarefas", "Tarefas"],
  ["projetos", "Projetos"],
  ["infra", "Infra"],
];
// Visões que só existem desbloqueado. Bloqueado (modo vitrine), só a Infra fica.
const SENSIVEIS = new Set(["bancada", "terminal", "editor", "tarefas", "projetos"]);

// Depois do login/desbloqueio, um satélite que mandou para cá volta para a própria janela.
// Só caminhos FIXOS são aceitos (painéis soltos e as telas da V3 com valores de lista fechada):
// nada de redirecionar para outro site.
const VOLTAR_RE = /^\/(painel\.html\?p=[a-z]{1,20}|tela\.html\?s=(missao|cabine|oficina)&t=(esquerda|centro|direita))$/;

function destinoVoltar() {
  const v = new URLSearchParams(location.search).get("voltar");
  return v && VOLTAR_RE.test(v) ? v : null;
}

// Interface V3 (em construção até a etapa 8): ?ui=v3 liga nesta janela, ?ui=v2 força a V2; sem
// parâmetro, vale a preferência "ui" do servidor (padrão v2).
async function querV3() {
  const pedida = new URLSearchParams(location.search).get("ui");
  if (pedida === "v3" || pedida === "v2") return { v3: pedida === "v3", prefs: await lerPreferencias() };
  const prefs = await lerPreferencias();
  return { v3: prefs?.ui === "v3", prefs };
}

async function lerPreferencias() {
  try {
    return await api("/api/v1/preferencias");
  } catch {
    return null;
  }
}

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
  const alvo = h("span", { class: "pills" });
  const titulo = document.title;
  store.on("resumo", (r) => {
    if (!r) return;
    alvo.replaceChildren(
      chip("g", plural(r.ativos, "agente ativo", "agentes ativos")),
      r.esperando ? chip("a", `${r.esperando} esperando você`) : chip("n", "ninguém esperando"),
    );
    document.title = r.esperando ? `(${r.esperando}) ${titulo}` : titulo;
  });
  return alvo;
}

function relogio(extra = () => {}) {
  const t = h("time", { class: "clock", text: clock() });
  setInterval(() => {
    t.textContent = clock();
    extra();
  }, 1000);
  return t;
}

// ------------------------------------------------------------------ hub
async function iniciarHub() {
  bindLogin(() => location.replace(destinoVoltar() ?? "/"));
  let me;
  try {
    me = await api("/api/v1/auth/me");
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      $("boot").hidden = true;
      show($("view-login"), true);
      $("login-logo").replaceChildren(LOGO());
      focusLogin();
      return;
    }
    $("boot").querySelector(".boot__text").textContent = "Sem conexão com o Charles Core. Tentando de novo…";
    setTimeout(iniciarHub, 5000);
    return;
  }
  if (!me.locked && destinoVoltar()) {
    location.replace(destinoVoltar());
    return;
  }
  const { v3, prefs } = await querV3();
  if (v3) {
    const { montarV3 } = await import("./shell/v3.js");
    await montarV3({ me, pagina: "hub", prefs });
    return;
  }
  montarHub(me);
}

// ------------------------------------------------------------------ tela da edição 3 telas (V3)
async function iniciarTela() {
  try {
    await api("/api/v1/auth/me");
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      location.replace(`/?voltar=${encodeURIComponent(location.pathname + location.search)}`);
      return;
    }
    $("boot").querySelector(".boot__text").textContent = "Sem conexão com o Charles Core. Tentando de novo…";
    setTimeout(iniciarTela, 5000);
    return;
  }
  const { lerTela } = await import("./shell/edicao.js");
  if (!lerTela(location.search)) {
    $("boot").querySelector(".boot__text").textContent = "Tela desconhecida. Use /tela.html?s=missao|cabine|oficina&t=esquerda|centro|direita.";
    return;
  }
  const { montarV3 } = await import("./shell/v3.js");
  await montarV3({ me: null, pagina: "tela", prefs: await lerPreferencias() });
}

function montarHub(me) {
  const store = new Store(["resumo", "tasks", ...new Set(Object.values(PAINEIS).flatMap((p) => p.fontes))]);
  const estado = { visao: "bancada", idle: null, ultimoPing: 0, thresholds: null, storage: null, bloqueada: me.locked };

  $("boot").hidden = true;
  show($("view-app"), true);

  // ---------------------------------------------------------------- topo
  // Quem dirige: trocar pede o PIN (o modo muda o que os agentes podem fazer sozinhos).
  const seg = h("div", { class: "seg", role: "group", "aria-label": "Quem dirige" });
  let modoAtual = null;
  const desenharModo = () => {
    const pode = !store.bloqueada && Boolean(store.me?.scopes?.includes("agentes:decide"));
    seg.replaceChildren(
      ...MODOS.map(([v, t]) =>
        h("button", {
          type: "button",
          class: v === modoAtual ? "on" : "",
          text: t,
          title: MODO_EXPLICA[v],
          disabled: !pode || v === modoAtual,
          "aria-pressed": String(v === modoAtual),
          on: {
            click: () =>
              confirmarComPin({
                titulo: `Trocar para o modo ${t}?`,
                aviso: MODO_EXPLICA[v],
                perigo: v === "autonomo",
                temPin: Boolean(store.me?.has_pin),
                botao: "Trocar",
                executar: async (segredo) => {
                  await api("/api/v1/agentes/modo", { method: "PUT", body: { modo: v, segredo } });
                  store.agendar("agentes", 0);
                },
              }),
          },
        }),
      ),
    );
  };
  store.on("agentes", (d) => {
    if (!d) return;
    modoAtual = d.modo;
    desenharModo();
  });
  store.on("me", desenharModo);
  const btnBloquear = h("button", { id: "btn-lock", class: "btn", type: "button", text: "Bloquear", on: { click: bloquear } });
  const btnSair = h("button", { id: "btn-logout", class: "btn btn--ghost", type: "button", text: "Sair", on: { click: sair } });
  $("top").replaceChildren(
    h("a", { class: "brand", href: "/", "aria-label": "Charles 3.0" }, LOGO(), h("b", { text: "charles" }), h("small", { text: "V3" })),
    seg,
    h("p", { id: "topbar-status", class: "top__note", role: "status", "aria-live": "polite" }),
    h("span", { class: "top__sp" }),
    me.demo ? chip("a", "demo · dados sintéticos") : null,
    chipsResumo(store),
    chipVivo(store),
    relogio(() => estado.bloqueada && tickLockClock()),
    btnBloquear,
    btnSair,
    h("span", { class: "avatar", "aria-hidden": "true", text: (me.subject || "?")[0].toUpperCase() }),
  );

  // ---------------------------------------------------------------- barra de visões
  const badge = h("b", { hidden: true });
  store.on("resumo", (r) => {
    if (!r) return;
    badge.hidden = !r.esperando;
    badge.textContent = String(r.esperando);
  });
  const botoes = new Map(
    VISOES.map(([id, texto]) => [
      id,
      h(
        "a",
        { class: "ri", href: `#${id}`, "data-view": id, title: texto },
        icone(id),
        texto,
        id === "bancada" ? badge : null,
      ),
    ]),
  );
  $("rail").replaceChildren(...botoes.values());

  // ---------------------------------------------------------------- painéis
  $("col-left").append(cluster.montar(store, { popout: true }), globo.montar(store, { popout: true }));
  $("v-bancada").append(agentes.montar(store, { popout: true }), atividade.montar(store, { popout: true }));
  $("col-right").append(decisoes.montar(store, { popout: true }), chat.montar(store, { popout: true }));

  bindInternet();
  bindNodeDetail();
  bindTaskForm(() => store.agendar("tasks", 0));
  bindWorkspace(
    () => store.agendar("tasks", 0),
    (err) => err?.status === 423 && store.lerMe(),
  );
  configureTerminal(me.demo, atividadeDoUsuario);
  configurarEditor(me.demo);
  store.on("agentes", (d) => d && listarPastas(d.agentes));
  // "Abrir no editor" num agente (painel Agentes): vai para a visão Editor já na pasta dele.
  window.addEventListener("charles:abrir-editor", (e) => {
    location.hash = "#editor";
    abrirEditor(e.detail, true);
  });
  bindLock({
    onUnlocked: async () => {
      estado.ultimoPing = Date.now();
      await store.lerMe();
      store.recarregarTudo();
      const voltar = destinoVoltar();
      if (voltar) location.replace(voltar);
    },
    onLogout: sair,
  });

  store.on("overview", (ov) => {
    if (!ov) return;
    estado.thresholds = ov.thresholds;
    setDetailThresholds(ov.thresholds);
    renderStatus(ov);
    renderNodes(ov);
    renderAlerts(ov);
    renderAssistantMeta(ov.assistant);
    if (estado.storage) renderStorage(estado.storage, ov.thresholds);
  });
  store.on("storage", (d) => {
    estado.storage = d;
    if (d && estado.thresholds) renderStorage(d, estado.thresholds);
  });
  store.on("internet", (d) => d && renderInternet(d));
  store.on("network", (d) => (d ? renderNetwork(d) : clearNetwork()));
  store.on("tasks", (d) => (d ? renderTasks(d) : clearTasks()));

  // ---------------------------------------------------------------- rodapé
  const nos = h("span");
  const alerta = h("span");
  const net = h("span");
  const backup = h("span");
  const modo = h("span", { class: "ok" });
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
    if (d) modo.textContent = MODO_TEXTO[d.modo] ?? d.modo;
  });
  $("sb").replaceChildren(
    nos,
    alerta,
    net,
    backup,
    h("span", { class: "sp" }),
    h("span", { text: "Charles 3.0 · decida aqui (PIN) ou no terminal" }),
    modo,
  );

  // ---------------------------------------------------------------- visões
  function aplicarVisao() {
    const pedida = location.hash.slice(1);
    let visao = botoes.has(pedida) ? pedida : estado.visao;
    if (estado.bloqueada && SENSIVEIS.has(visao)) visao = "infra";
    estado.visao = botoes.has(pedida) ? pedida : estado.visao;
    for (const sec of document.querySelectorAll(".view")) sec.hidden = sec.dataset.view !== visao;
    for (const [id, b] of botoes) {
      const ativa = id === visao;
      b.classList.toggle("on", ativa);
      if (ativa) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
      b.classList.toggle("is-off", estado.bloqueada && SENSIVEIS.has(id));
    }
    if (estado.bloqueada) return;
    if (visao === "terminal") mountTerminal();
    if (visao === "editor") abrirEditor();
    if (visao === "projetos") abrirWorkspace();
  }
  window.addEventListener("hashchange", aplicarVisao);

  // ---------------------------------------------------------------- bloqueio / sessão
  function aplicarSessao(sessao) {
    const bloqueada = Boolean(sessao.locked);
    const mudou = bloqueada !== estado.bloqueada;
    estado.bloqueada = bloqueada;
    document.body.classList.toggle("is-locked", bloqueada);
    $("lock-card").hidden = !bloqueada;
    btnBloquear.hidden = bloqueada;
    if (bloqueada) {
      // O terminal sai da página (fecha o WebSocket) e o conteúdo sensível é apagado.
      prepareLock(sessao);
      unmountTerminal();
      fecharEditor();
      clearWorkspace();
      clearTasks();
      clearNetwork();
      for (const d of document.querySelectorAll("dialog[open]")) d.close();
      clearTimeout(estado.idle);
    } else {
      armarInatividade();
    }
    if (mudou || !bloqueada) aplicarVisao();
  }
  store.on("me", aplicarSessao);

  async function bloquear() {
    try {
      await api("/api/v1/auth/lock", { method: "POST" });
    } finally {
      await store.lerMe();
    }
  }

  async function sair() {
    try {
      await api("/api/v1/auth/logout", { method: "POST" });
    } catch {
      // mesmo se falhar, volta para o login
    }
    location.replace("/");
  }

  // Bloqueio automático por inatividade (o servidor também confere).
  function armarInatividade() {
    clearTimeout(estado.idle);
    const segundos = store.me?.idle_lock_seconds;
    if (segundos) estado.idle = setTimeout(bloquear, segundos * 1000);
  }

  function atividadeDoUsuario() {
    if (estado.bloqueada) return;
    armarInatividade();
    const agora = Date.now();
    if (agora - estado.ultimoPing > 60_000) {
      estado.ultimoPing = agora;
      api("/api/v1/auth/activity", { method: "POST" }).catch(() => {});
    }
  }
  for (const ev of ["keydown", "pointerdown", "wheel", "touchstart"]) {
    document.addEventListener(ev, atividadeDoUsuario, { passive: true });
  }

  document.body.classList.toggle("is-locked", estado.bloqueada);
  aplicarVisao();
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
    h("a", { class: "brand", href: "/", title: "Abrir a bancada completa" }, LOGO()),
    h("b", { text: painel.titulo }),
    h("span", { class: "sp" }),
    chipsResumo(store), // a faixa "N esperando você" fica visível em todo monitor
    chipVivo(store),
    relogio(),
  );
  $("slot").replaceChildren(painel.montar(store, { popout: false }));
  // V3 ligada: a barra global (PARAR, chat, fila, selo) também fica neste monitor (regra R1).
  querV3().then(async ({ v3, prefs }) => {
    if (v3) (await import("./shell/v3.js")).barraNoPainel(store, prefs);
    store.iniciar();
  });
}

const PAGINA = document.body.dataset.pagina;
if (PAGINA === "hub") iniciarHub();
else if (PAGINA === "tela") iniciarTela();
else montarPainel();

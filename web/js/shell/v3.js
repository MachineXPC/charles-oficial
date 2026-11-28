// Shell do Charles 3.0. Carregado por import() dinâmico SÓ quando a V3 está ligada (?ui=v3 ou a
// preferência ui=v3), e cada sistema/edição carrega só o próprio manifesto (peso do front, R12).
//   hub (/)                       → 1 tela: o sistema inteiro; 3 telas: a tela do CENTRO
//   /tela.html?s=<sistema>&t=<tela> → uma tela da edição 3 telas
//   /painel.html?p=<id>           → painel solto da V2, agora com a barra global em cima (R1)
import { api } from "../api.js";
import { carregar, fontesDe } from "../componentes/index.js";
import { $, h } from "../dom.js";
import { Store } from "../store.js";
import { bindLock, prepareLock, tickLockClock } from "../views/lock.js";
import { criarRegistro } from "./acoes.js";
import { combinar, detectorEscDuplo, ehCampoDeTexto, teclaDoEvento } from "./atalhos.js";
import { montarBarra } from "./barra.js";
import { gravadorDaPagina, ligarExecutor, rodarMacro } from "./macros.js";
import { enderecoTela, lerTela, NOMES, resolverEdicao, rotuloEdicao, SISTEMA_DO_MODO, TELAS } from "./edicao.js";
import { componentesDoManifesto } from "./layout.js";
import { montarLayout } from "./motor.js";
import { criarPaleta } from "./paleta.js";
import { aplicar, gravar } from "./preferencias.js";
import { selecionar } from "./selecao.js";

const BASE = ["resumo", "agentes", "controle", "preferencias"];

function carregarCss() {
  for (const arq of ["tokens.css", "shell.css"]) {
    if (document.querySelector(`link[data-v3="${arq}"]`)) continue;
    document.head.append(h("link", { rel: "stylesheet", href: `/css/${arq}`, "data-v3": arq }));
  }
  document.body.classList.add("v3");
}

async function carregarManifesto(sistema, edicao, tela) {
  // Só nomes de uma lista fechada chegam aqui (lerTela/SISTEMA_DO_MODO): nada de caminho vindo de fora.
  if (!Object.hasOwn(NOMES, sistema)) throw new Error("sistema desconhecido");
  if (edicao === "3telas") return (await import(`../sistemas/${sistema}/manifesto.3telas.js`))[tela];
  return (await import(`../sistemas/${sistema}/manifesto.1tela.js`)).default;
}

function criarAviso() {
  const el = h("div", { class: "v3-aviso", role: "status", "aria-live": "polite", hidden: true });
  let timer = null;
  const avisar = (texto, tom = "n") => {
    el.textContent = texto;
    el.dataset.tom = tom;
    el.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => (el.hidden = true), 6000);
  };
  return { el, avisar };
}

/** Ações globais + atalhos de teclado + paleta. Serve ao hub, à tela.html e ao painel solto. */
function montarComandos({ store, sistema, edicao, tela, layout, prefs, aviso, aoBloquear, aoTrocarEdicao, abrirTelas, aoTrocarTema }) {
  const registro = criarRegistro();
  const paleta = criarPaleta({ registro, sistema, store });
  const barra = montarBarra({ store, sistema, edicao, tela, paleta, aviso, aoBloquear, aoTrocarEdicao, abrirTelas, aoTrocarTema });
  let atalhos = combinar(prefs?.atalhos);
  const tecla = (id) => atalhos.porAcao[id];

  const fixas = [
    { id: "paleta", grupo: "Charles", titulo: "Abrir a paleta de comandos", executar: () => paleta.abrir() },
    { id: "parar.pausar", grupo: "PARAR", titulo: "PARAR: pausar o selecionado (ou todos)", palavras: "stop pausa", executar: () => barra.parar() },
    { id: "panico", grupo: "PARAR", titulo: "Pânico: pausar todos e travar as janelas", palavras: "emergencia", executar: () => barra.panico() },
    { id: "chat.focar", grupo: "Charles", titulo: "Falar com o Charles (chat)", executar: () => barra.focarChat() },
    { id: "bloquear", grupo: "Sessão", titulo: "Bloquear o painel (modo vitrine)", executar: aoBloquear },
    { id: "tema", grupo: "Exibição", titulo: "Alternar tema claro/escuro", executar: aoTrocarTema },
    { id: "foco", grupo: "Charles", titulo: "Modo Foco: ligar/desligar (Telegram só com bloqueios e risco)", palavras: "silencio silenciar", executar: () => barra.alternarFoco() },
    { id: "edicao.1tela", grupo: "Exibição", titulo: "Usar a edição 1 tela", executar: () => aoTrocarEdicao("1tela") },
    { id: "edicao.3telas", grupo: "Exibição", titulo: "Usar a edição 3 telas", executar: () => aoTrocarEdicao("3telas") },
    { id: "telas.abrir", grupo: "Exibição", titulo: "Abrir as telas esquerda e direita (3 telas)", executar: abrirTelas },
    ...Object.keys(NOMES).map((s) => ({
      id: `modo.${s}`,
      grupo: "Sistema",
      titulo: `Trocar para ${NOMES[s]}`,
      exigePin: s === "missao",
      executar: () => barra.trocarModo(s),
    })),
  ];
  for (const a of fixas) registro.registrar({ ...a, atalho: tecla(a.id) });
  (layout?.visoes ?? []).forEach((v, i) =>
    registro.registrar({ id: `visao.${i + 1}`, grupo: "Visão", titulo: `Ir para ${v.titulo}`, atalho: tecla(`visao.${i + 1}`), executar: () => (location.hash = `#${v.id}`) }),
  );
  // Agentes entram e saem da paleta conforme aparecem.
  let doAgente = [];
  store.on("agentes", (d) => {
    for (const tirar of doAgente) tirar();
    doAgente = (d?.agentes ?? [])
      .filter((a) => a.estado !== "encerrado")
      .flatMap((a) => [
        registro.registrar({ id: `agente.${a.nome}`, grupo: "Agente", titulo: `Selecionar @${a.nome}`, executar: () => selecionar({ tipo: "agente", id: a.nome }) }),
        registro.registrar({
          id: `agente.${a.nome}.pausar`,
          grupo: "PARAR",
          titulo: `Pausar @${a.nome}`,
          executar: () => {
            selecionar({ tipo: "agente", id: a.nome });
            return barra.parar();
          },
        }),
      ]);
  });
  // OFI-14: macros. Cada execução grava a auditoria antes do 1º passo (rodarMacro); o gravador
  // anota o que o Daniel executa pela paleta e pelos atalhos enquanto estiver ligado.
  const rodar = async (m) => {
    const r = await rodarMacro(m, {
      obter: (id) => registro.obter(id),
      auditar: (x) => api("/api/v1/auditoria/macro", { method: "POST", body: { nome: x.nome, passos: x.passos } }),
    });
    aviso(r.erro ?? `Macro “${m.nome}”: ${r.feitos} passo(s) feito(s).`, r.erro ? "r" : "g");
    return r;
  };
  ligarExecutor(rodar);
  registro.aoExecutar((id) => gravadorDaPagina.anotar(id));
  let doMacro = [];
  const registrarMacros = (lista) => {
    for (const tirar of doMacro) tirar();
    doMacro = (lista ?? []).map((m, i) =>
      registro.registrar({ id: `macro.${i}`, grupo: "Macro", titulo: `Macro: ${m.nome}`, palavras: m.passos.join(" "), sistemas: ["oficina"], executar: () => rodar(m) }),
    );
  };
  registrarMacros(prefs?.macros);
  store.on("preferencias", (p) => {
    if (!p) return;
    atalhos = combinar(p.atalhos);
    registrarMacros(p.macros);
  });

  const escDuplo = detectorEscDuplo();
  document.addEventListener("keydown", (e) => {
    if (document.querySelector("dialog[open]")) {
      escDuplo("", 0); // Esc para fechar janela não conta para o PARAR
      return;
    }
    const emCampo = ehCampoDeTexto(e.target);
    if (!emCampo && !e.repeat && escDuplo(e.key, performance.now())) {
      e.preventDefault();
      barra.parar();
      return;
    }
    const id = atalhos.porTecla[teclaDoEvento(e)];
    if (!id || (emCampo && !e.ctrlKey && !e.metaKey)) return;
    if (!registro.obter(id)) return;
    e.preventDefault();
    registro.executar(id);
  });
  return { registro, paleta, barra };
}

function sessao(store, { aoMudar }) {
  // Bloqueio automático por inatividade (o servidor também confere) e aviso de atividade.
  let idle = null;
  let ultimoPing = 0;
  const bloquear = async () => {
    try {
      await api("/api/v1/auth/lock", { method: "POST" });
    } finally {
      await store.lerMe();
    }
  };
  const armar = () => {
    clearTimeout(idle);
    const s = store.me?.idle_lock_seconds;
    if (s && !store.bloqueada) idle = setTimeout(bloquear, s * 1000);
  };
  const atividade = () => {
    if (store.bloqueada) return;
    armar();
    if (Date.now() - ultimoPing > 60_000) {
      ultimoPing = Date.now();
      api("/api/v1/auth/activity", { method: "POST" }).catch(() => {});
    }
  };
  // "charles:atividade": digitação dentro do editor/terminal embutidos (iframes da mesma origem).
  for (const ev of ["keydown", "pointerdown", "wheel", "touchstart", "charles:atividade"]) document.addEventListener(ev, atividade, { passive: true });
  store.on("me", (me) => {
    aoMudar(Boolean(me?.locked));
    armar();
  });
  return { bloquear };
}

/** Hub (/) e tela.html: o sistema inteiro (1 tela) ou uma das 3 telas. */
export async function montarV3({ me, pagina, prefs }) {
  carregarCss();
  const pedidaTela = pagina === "tela" ? lerTela(location.search) : null;
  const resumo = await api("/api/v1/agentes/resumo").catch(() => null);
  const modo = resumo?.modo ?? "copiloto";
  const doModo = SISTEMA_DO_MODO[modo];
  // A tela segue o modo (ADR-24): aberta com outro sistema (link velho, app recém-ligado), vai
  // para o certo antes de montar qualquer coisa.
  if (pedidaTela && resumo?.modo && doModo && pedidaTela.sistema !== doModo) {
    location.replace(enderecoTela(doModo, pedidaTela.tela));
    return null;
  }
  const sistema = pedidaTela?.sistema ?? doModo ?? "cabine";
  // No app (Electron), quem abre as janelas é o app: a edição dele vale (preload, só leitura). No
  // navegador, a preferência do Daniel.
  const telasDoApp = await globalThis.charlesApp?.telas?.().catch(() => null);
  const doApp = telasDoApp?.edicao === "1tela" || telasDoApp?.edicao === "3telas" ? telasDoApp.edicao : null;
  const edicao = pedidaTela ? "3telas" : (doApp ?? resolverEdicao(prefs?.edicao, null));
  const tela = pedidaTela?.tela ?? (edicao === "3telas" ? "centro" : null);
  aplicar(prefs, { sistema, edicao });

  const manifesto = await carregarManifesto(sistema, edicao, tela);
  await carregar(componentesDoManifesto(manifesto)); // só o JavaScript deste sistema/tela (R12)
  const store = new Store([...BASE, ...componentesDoManifesto(manifesto).flatMap(fontesDe)]);
  document.title = `Charles · ${NOMES[sistema]}${tela ? ` · ${tela}` : ""}`;

  const layout = montarLayout(manifesto, store);
  const aviso = criarAviso();
  const travado = h("div", { class: "v3-trava", hidden: true });
  const lockCard = $("lock-card");
  if (lockCard) travado.append(lockCard);

  const ses = sessao(store, {
    aoMudar: (bloqueada) => {
      document.body.classList.toggle("is-locked", bloqueada);
      travado.hidden = !bloqueada;
      if (lockCard) lockCard.hidden = !bloqueada;
      if (bloqueada) {
        prepareLock(store.me);
        for (const d of document.querySelectorAll("dialog[open]")) d.close();
      }
    },
  });
  if (lockCard) {
    bindLock({
      onUnlocked: async () => {
        await store.lerMe();
        store.recarregarTudo();
      },
      onLogout: async () => {
        await api("/api/v1/auth/logout", { method: "POST" }).catch(() => {});
        location.replace("/");
      },
    });
    setInterval(() => store.bloqueada && tickLockClock(), 1000);
  }

  const abrirTelas = () => {
    for (const t of TELAS.filter((x) => x !== "centro")) window.open(enderecoTela(sistema, t), `charles-${t}`, "popup,width=1600,height=900");
    aviso.avisar("Telas esquerda e direita abertas: arraste cada uma para o seu monitor (F11 = tela cheia).", "g");
  };
  const trocarEdicao = async (e) => {
    try {
      await gravar("edicao", e);
      if (pagina === "hub") location.reload();
      else aviso.avisar(`Edição ${rotuloEdicao(e)} salva. As outras janelas seguem pelo servidor.`, "g");
    } catch (err) {
      aviso.avisar(err.message, "r");
    }
  };
  const trocarTema = async () => {
    const novo = document.documentElement.dataset.tema === "claro" ? "escuro" : "claro";
    try {
      await gravar("tema", novo);
    } catch (err) {
      aviso.avisar(err.message, "r");
    }
  };
  const focarDesbloqueio = () => {
    if (store.bloqueada) $("unlock-secret")?.focus();
    else ses.bloquear();
  };

  const { barra } = montarComandos({
    store,
    sistema,
    edicao,
    tela,
    layout,
    prefs,
    aviso: aviso.avisar,
    aoBloquear: focarDesbloqueio,
    aoTrocarEdicao: trocarEdicao,
    abrirTelas,
    aoTrocarTema: trocarTema,
  });

  const raiz = h(
    "div",
    { id: "v3", class: "v3-app", "data-sistema": sistema, "data-edicao": edicao },
    barra.el,
    h("main", { class: "v3-main", "aria-label": `${NOMES[sistema]} · ${manifesto.titulo}` }, layout.el),
    travado,
    aviso.el,
  );
  $("boot")?.setAttribute("hidden", "");
  $("view-app")?.setAttribute("hidden", "");
  document.body.append(raiz);

  const rotear = () => layout.mostrar(location.hash);
  window.addEventListener("hashchange", rotear);
  rotear();

  // Trocou o modo (aqui ou em outra janela): o sistema muda junto; os agentes seguem rodando no
  // servidor (nada se perde). Mudou a edição ou o tema: aplica.
  let modoVisto = modo;
  store.on("resumo", (r) => {
    if (!r?.modo || r.modo === modoVisto) return;
    modoVisto = r.modo;
    const novo = SISTEMA_DO_MODO[r.modo];
    if (novo === sistema) return;
    if (pagina === "tela") location.replace(enderecoTela(novo, tela));
    else location.reload();
  });
  store.on("preferencias", (p) => {
    if (!p) return;
    aplicar(p, { sistema, edicao });
    // No app, a edição é do app (ele pergunta ao trocar monitores): a preferência não recarrega.
    if (pagina === "hub" && !doApp && resolverEdicao(p.edicao, null) !== edicao) location.reload();
  });
  store.iniciar();
  return { store, sistema, edicao, tela };
}

/** Painel solto (painel.html) com a V3 ligada: só a barra global por cima do painel da V2. */
export function barraNoPainel(store, prefs) {
  carregarCss();
  const sistema = "cabine";
  aplicar(prefs, {});
  const aviso = criarAviso();
  for (const f of BASE) if (!store.fontes.includes(f)) store.fontes.push(f);
  const irAoHub = () => (location.href = `/?voltar=${encodeURIComponent(location.pathname + location.search)}`);
  const { barra } = montarComandos({
    store,
    sistema,
    edicao: "1tela",
    tela: null,
    layout: null,
    prefs,
    aviso: aviso.avisar,
    aoBloquear: () => (store.bloqueada ? irAoHub() : api("/api/v1/auth/lock", { method: "POST" }).finally(() => store.lerMe())),
    aoTrocarEdicao: (e) => gravar("edicao", e).catch((err) => aviso.avisar(err.message, "r")),
    abrirTelas: () => aviso.avisar("Abra as telas pelo hub.", "n"),
    aoTrocarTema: () => gravar("tema", document.documentElement.dataset.tema === "claro" ? "escuro" : "claro").catch(() => {}),
  });
  // O selo mostra o sistema real, que o painel solto só descobre pelo resumo.
  store.on("resumo", (r) => {
    const s = SISTEMA_DO_MODO[r?.modo];
    const selo = document.getElementById("barra-selo");
    if (s && selo && selo.dataset.sistema !== s) {
      selo.dataset.sistema = s;
      selo.querySelector("b").textContent = NOMES[s];
    }
  });
  store.on("preferencias", (p) => p && aplicar(p, {}));
  document.body.prepend(barra.el);
  document.body.append(aviso.el);
}

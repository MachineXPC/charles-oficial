// Barra global da V3 (regra R1): fica no topo de TODA janela, em todos os sistemas e edições.
// [PARAR ▾] [Ctrl+K] [chat do Charles] [N esperando você] [selo sistema · edição] [modo ▾] [ao vivo]
// [relógio] [bloquear]. Em janela estreita ela compacta, mas PARAR e o chat nunca somem (CSS).
import { api } from "../api.js";
import { confirmarComPin } from "../decidir.js";
import { h, svg } from "../dom.js";
import { clock } from "../format.js";
import { chip } from "../ui.js";
import { interpretar } from "./comandos.js";
import { gravar } from "./preferencias.js";
import { encerrar, panico, pausar, podeControlar, retomar, situacao } from "./controle.js";
import { EXPLICA, MODO_DO_SISTEMA, NOMES, SISTEMA_DO_MODO, rotuloEdicao } from "./edicao.js";
import { aoMudar, selecionado } from "./selecao.js";

export const ICONES = {
  missao: "M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 11a1 1 0 1 0 1 1M12 12l8-8M17 4h3v3",
  cabine: "M4 6h16v10H4zM8 20h8M12 16v4M8 10l2 2-2 2M13 14h3",
  oficina: "M14 6a4 4 0 0 0-5 5l-6 6 3 3 6-6a4 4 0 0 0 5-5l-2 2-2-1-1-2z",
};

export function icone(nome) {
  return svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", class: "ico" }, svg("path", { d: ICONES[nome] }));
}

// Menu suspenso simples e acessível: botão com aria-expanded + lista; fecha com Esc ou clique fora.
function menu(rotulo, classe, itensFn) {
  const lista = h("div", { class: "barra__menu", role: "menu", hidden: true });
  const botao = h("button", { type: "button", class: classe, "aria-haspopup": "menu", "aria-expanded": "false", title: rotulo, "aria-label": rotulo });
  const fechar = () => {
    lista.hidden = true;
    botao.setAttribute("aria-expanded", "false");
  };
  botao.addEventListener("click", () => {
    if (!lista.hidden) return fechar();
    lista.replaceChildren(
      ...itensFn().map((it) =>
        it === "-"
          ? h("hr")
          : h("button", {
              type: "button",
              role: "menuitem",
              class: `barra__item${it.perigo ? " barra__item--perigo" : ""}`,
              disabled: it.desligado,
              "data-item": it.id,
              text: it.texto,
              title: it.dica,
              on: {
                click: async () => {
                  fechar();
                  await it.fazer();
                },
              },
            }),
      ),
    );
    lista.hidden = false;
    botao.setAttribute("aria-expanded", "true");
    lista.querySelector("button:not([disabled])")?.focus();
  });
  lista.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      fechar();
      botao.focus();
    }
  });
  document.addEventListener("pointerdown", (e) => {
    if (!lista.hidden && !lista.contains(e.target) && e.target !== botao) fechar();
  });
  return { botao, lista, envolto: h("span", { class: "barra__menuwrap" }, botao, lista), fechar };
}

/**
 * @param {{store: any, sistema: string, edicao: string, tela: string|null, paleta: any,
 *          aviso: (texto: string, tom?: string) => void, aoBloquear: () => void,
 *          aoTrocarEdicao: (e: string) => void, abrirTelas: () => void, aoTrocarTema: () => void}} o
 */
export function montarBarra(o) {
  const { store, sistema, edicao, tela } = o;
  const executar = async (fn) => {
    try {
      await fn();
    } catch (err) {
      o.aviso(err.message, "r");
    }
  };

  // ---------------------------------------------------------------- PARAR
  const escopo = h("small", { class: "parar__escopo" });
  const btnParar = h("button", { id: "barra-parar", type: "button", class: "parar", title: "PARAR: pausa o agente selecionado (ou todos). Esc Esc ou Ctrl+Shift+." }, h("b", { text: "PARAR" }), escopo);
  const alvo = () => selecionado("agente");
  const desenharEscopo = () => {
    escopo.textContent = alvo() ? `@${alvo()}` : "todos";
  };
  aoMudar(desenharEscopo);
  desenharEscopo();

  async function parar() {
    if (!podeControlar(store)) {
      o.aviso("Painel bloqueado: desbloqueie com o PIN para parar os agentes.", "a");
      o.aoBloquear();
      return;
    }
    await executar(async () => {
      await pausar(store, alvo());
      o.aviso(alvo() ? `@${alvo()} pausado: para na próxima ferramenta.` : "Todos pausados: param na próxima ferramenta.", "a");
    });
  }
  async function disparaPanico() {
    if (!podeControlar(store)) return o.aviso("Painel já bloqueado.", "a");
    await executar(async () => {
      await panico(store);
      o.aviso("PÂNICO: todos pausados e todas as janelas travadas. Retomar pede o PIN.", "r");
    });
  }
  btnParar.addEventListener("click", parar);
  const menuParar = menu("Mais opções do PARAR", "parar__mais", () => {
    const s = situacao(store.dados.controle);
    const pode = podeControlar(store);
    const a = alvo();
    return [
      { id: "pausar-todos", texto: "Pausar todos", desligado: !pode, fazer: () => executar(() => pausar(store)) },
      a ? { id: "pausar-este", texto: `Pausar @${a}`, desligado: !pode, fazer: () => executar(() => pausar(store, a)) } : null,
      "-",
      { id: "retomar-todos", texto: s.panico ? "Retomar todos (PIN)" : "Retomar todos", desligado: !pode, fazer: () => executar(() => retomar(store)) },
      ...s.pausados.map((n) => ({ id: `retomar-${n}`, texto: `Retomar @${n}`, desligado: !pode, fazer: () => executar(() => retomar(store, n)) })),
      "-",
      a ? { id: "encerrar", texto: `Encerrar @${a}…`, perigo: true, desligado: !pode, fazer: () => executar(() => encerrar(store, a)) } : null,
      { id: "panico", texto: "Pânico (Ctrl+Shift+P)", perigo: true, desligado: !pode, dica: "Pausa todos, trava todas as janelas e avisa no Telegram", fazer: disparaPanico },
    ].filter(Boolean);
  });
  const estadoParar = h("span", { class: "parar__estado", role: "status", "aria-live": "polite" });
  store.on("controle", (c) => {
    const s = situacao(c);
    btnParar.classList.toggle("is-ativo", s.geral || s.panico || s.pausados.length > 0);
    estadoParar.replaceChildren(
      s.panico
        ? chip("r", "pânico")
        : s.geral
          ? chip("a", "todos pausados")
          : s.pausados.length
            ? chip("a", `${s.pausados.length} pausado${s.pausados.length > 1 ? "s" : ""}`, { titulo: s.pausados.map((n) => `@${n}`).join(", ") })
            : "",
    );
  });

  // ---------------------------------------------------------------- Ctrl+K
  const btnK = h("button", { id: "barra-paleta", type: "button", class: "btn barra__k", title: "Buscar ações e comandos (Ctrl+K)", on: { click: () => o.paleta.abrir() } }, h("kbd", { text: "Ctrl K" }));

  // ---------------------------------------------------------------- chat do Charles (só propõe)
  const campo = h("input", {
    id: "barra-chat",
    class: "barra__chat",
    autocomplete: "off",
    spellcheck: "false",
    maxlength: "2000",
    placeholder: "Fale com o Charles: @agente texto, /parar, /ajuda…",
    "aria-label": "Chat do Charles",
    "aria-describedby": "barra-proposta",
  });
  const proposta = h("div", { id: "barra-proposta", class: "barra__proposta", role: "status", "aria-live": "polite", hidden: true });
  const fecharProposta = () => {
    proposta.hidden = true;
    proposta.replaceChildren();
  };
  const nomesAgentes = () => (store.dados.agentes?.agentes ?? []).filter((a) => a.estado !== "encerrado").map((a) => a.nome);
  const fazerProposta = (r) => {
    if (r.tipo === "mensagem") {
      return async () => {
        await api("/api/v1/agentes/mensagens", { method: "POST", body: { agente: r.agente, texto: r.texto } });
        store.agendar("mensagens", 0);
        o.aviso(`Mensagem na fila de @${r.agente} (chega quando ele terminar a vez).`, "g");
      };
    }
    const mapa = {
      parar: () => pausar(store, r.agente),
      "parar-tudo": () => pausar(store),
      retomar: () => retomar(store, r.agente),
      "retomar-tudo": () => retomar(store),
      encerrar: () => encerrar(store, r.agente),
      panico: () => panico(store),
    };
    return mapa[r.acao];
  };
  campo.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      fecharProposta();
      return;
    }
    if (e.key !== "Enter") return;
    e.preventDefault();
    const r = interpretar(campo.value, nomesAgentes(), alvo());
    if (r.tipo === "vazio") return fecharProposta();
    proposta.hidden = false;
    if (r.tipo === "erro") return proposta.replaceChildren(h("p", { class: "bad", text: r.mensagem }));
    if (r.tipo === "ajuda") return proposta.replaceChildren(h("ul", { class: "barra__ajuda" }, r.linhas.map((l) => h("li", { text: l }))));
    const sim = h("button", {
      type: "button",
      class: `btn btn--small ${r.acao === "panico" || r.acao === "encerrar" ? "btn--perigo" : "btn--primary"}`,
      "data-proposta": r.tipo === "acao" ? r.acao : "mensagem",
      text: "Confirmar",
      on: {
        click: async () => {
          fecharProposta();
          await executar(fazerProposta(r));
          campo.value = "";
        },
      },
    });
    const nao = h("button", { type: "button", class: "btn btn--small btn--ghost", text: "Cancelar", on: { click: fecharProposta } });
    proposta.replaceChildren(h("p", {}, h("b", { text: "Charles: " }), r.rotulo), r.tipo === "mensagem" ? h("p", { class: "muted barra__texto", text: r.texto }) : null, h("div", { class: "barra__acoes" }, sim, nao));
    sim.focus();
  });

  // ---------------------------------------------------------------- N esperando você
  const esperando = h("a", { id: "barra-esperando", class: "barra__esperando", href: "#", title: "Ir para a fila de decisões" });
  esperando.addEventListener("click", (e) => {
    e.preventDefault();
    document.querySelector('[data-componente="decisoes"]')?.scrollIntoView({ block: "nearest" });
    document.querySelector('[data-componente="decisoes"] button')?.focus();
  });
  const titulo = document.title;
  store.on("resumo", (r) => {
    if (!r) return;
    esperando.replaceChildren(r.esperando ? chip("a", `${r.esperando} esperando você`) : chip("n", "ninguém esperando"));
    document.title = r.esperando ? `(${r.esperando}) ${titulo}` : titulo;
  });

  // ---------------------------------------------------------------- selo (sistema · edição) e menu de exibição
  // MIS-18 Modo Foco: o Telegram só traz bloqueios e risco. Não muda a fila, o PARAR nem a política.
  let focoLigado = false;
  const focoChip = h("span", { class: "barra__foco", hidden: true });
  const alternarFoco = () => executar(() => gravar("foco", !focoLigado));
  store.on("preferencias", (p) => {
    focoLigado = p?.foco === true;
    focoChip.hidden = !focoLigado;
    focoChip.replaceChildren(focoLigado ? chip("n", "foco", { titulo: "Modo Foco: o Telegram só avisa bloqueios e risco" }) : "");
  });

  const selo = menu(`Sistema ${NOMES[sistema]}, edição ${rotuloEdicao(edicao)}`, "selo", () => [
    { id: "edicao-1tela", texto: edicao === "1tela" ? "✓ Edição 1 tela" : "Edição 1 tela", desligado: store.bloqueada, fazer: () => o.aoTrocarEdicao("1tela") },
    { id: "edicao-3telas", texto: edicao === "3telas" ? "✓ Edição 3 telas" : "Edição 3 telas", desligado: store.bloqueada, fazer: () => o.aoTrocarEdicao("3telas") },
    edicao === "3telas" ? { id: "abrir-telas", texto: "Abrir as 3 telas (janelas)", fazer: o.abrirTelas } : null,
    "-",
    { id: "tema", texto: "Alternar tema claro/escuro", desligado: store.bloqueada, fazer: o.aoTrocarTema },
    { id: "foco", texto: focoLigado ? "✓ Modo Foco (só bloqueios e risco)" : "Modo Foco (só bloqueios e risco)", desligado: store.bloqueada, fazer: alternarFoco },
  ].filter(Boolean));
  selo.botao.id = "barra-selo";
  selo.botao.dataset.sistema = sistema;
  selo.botao.replaceChildren(icone(sistema), h("b", { text: NOMES[sistema] }), h("span", { text: tela ? `3 telas · ${tela}` : rotuloEdicao(edicao) }));

  // ---------------------------------------------------------------- modo ▾ (matriz de PIN 6.7)
  let modoAtual = null;
  const modo = menu("Trocar de sistema (modo)", "btn barra__modo", () => {
    const pode = !store.bloqueada && Boolean(store.me?.scopes?.includes("agentes:decide"));
    return Object.keys(NOMES).map((s) => ({
      id: `modo-${s}`,
      texto: `${SISTEMA_DO_MODO[modoAtual] === s ? "✓ " : ""}${NOMES[s]}${s === "missao" ? " (PIN)" : ""}`,
      dica: EXPLICA[s],
      desligado: !pode || SISTEMA_DO_MODO[modoAtual] === s,
      fazer: () => trocarModo(s),
    }));
  });
  modo.botao.id = "barra-modo";
  modo.botao.textContent = "modo ▾";
  async function trocarModo(s) {
    const v = MODO_DO_SISTEMA[s];
    if (s === "missao") {
      // Menos controle para o Daniel: pede o PIN.
      confirmarComPin({
        titulo: "Trocar para Missão?",
        aviso: EXPLICA.missao,
        perigo: true,
        temPin: Boolean(store.me?.has_pin),
        botao: "Trocar",
        executar: async (segredo) => {
          await api("/api/v1/agentes/modo", { method: "PUT", body: { modo: v, segredo } });
          store.agendar("agentes", 0);
        },
      });
      return;
    }
    // Mais controle: sem PIN (dar controle ao Daniel nunca deve ser difícil).
    await executar(async () => {
      await api("/api/v1/agentes/modo", { method: "PUT", body: { modo: v } });
      store.agendar("agentes", 0);
    });
  }
  store.on("agentes", (d) => {
    if (d) modoAtual = d.modo;
  });

  // ---------------------------------------------------------------- ao vivo, relógio, bloquear
  const vivo = h("span", { class: "barra__vivo" });
  const desenharVivo = () => {
    let c;
    if (store.bloqueada) c = chip("a", "bloqueada", { titulo: "Modo vitrine: só o status aparece" });
    else if (store.vivo === "ao-vivo") c = chip("g", "ao vivo", { vivo: true });
    else if (store.vivo === "lotado") c = chip("a", "janelas demais");
    else if (store.vivo === "conectando") c = chip("n", "conectando…");
    else c = chip("a", "reconectando…");
    vivo.replaceChildren(c);
  };
  store.on("vivo", desenharVivo);
  store.on("me", desenharVivo);
  const relogio = h("time", { class: "clock", text: clock() });
  setInterval(() => (relogio.textContent = clock()), 1000);
  const btnBloquear = h("button", { id: "barra-bloquear", type: "button", class: "btn", text: "Bloquear", on: { click: o.aoBloquear } });
  store.on("me", () => (btnBloquear.hidden = store.bloqueada));

  const barra = h(
    "header",
    { class: "barra", id: "barra", role: "banner" },
    h("span", { class: "barra__parar" }, btnParar, menuParar.envolto),
    estadoParar,
    btnK,
    h("span", { class: "barra__chatwrap" }, campo, proposta),
    esperando,
    selo.envolto,
    focoChip,
    modo.envolto,
    vivo,
    relogio,
    btnBloquear,
  );
  return { el: barra, parar, panico: disparaPanico, focarChat: () => campo.focus(), trocarModo, alternarFoco };
}

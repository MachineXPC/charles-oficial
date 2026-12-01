// MIS-01/02/05: a missão em foco — objetivo, critérios, coleira, plano (proposto ou aprovado), linha
// do tempo e SÓ os botões que a transição permite. Aprovar o plano e reverter abrem a janela do PIN
// (matriz 6.7); reverter e cancelar pedem confirmação antes.
import { api } from "../api.js";
import { confirmarComPin } from "../decidir.js";
import { h } from "../dom.js";
import { hhmm } from "../format.js";
import { confirmar } from "../shell/confirmar.js";
import { moldura, vazio } from "../ui.js";
import { seguirMissoes } from "./missoes/base.js";
import { acoesPara, candidatasADependencia, corpoDaAcao, dependenciasDe, fraseRecorrencia, horarioDaRecorrencia, recorrenciasDe, rotuloEstado } from "./missoes/regras.js";
import { botao } from "./revisao/base.js";

const linha = (rotulo, valor) => (valor ? h("div", { class: "cartao__linha" }, h("dt", { text: rotulo }), h("dd", {}, valor)) : null);

async function executar(store, mid, acao, texto) {
  const url = `/api/v1/missoes/${mid}/${acao.rota}`;
  if (acao.confirmar && !acao.pin) {
    const ok = await confirmar({ titulo: `${acao.rotulo}?`, aviso: "A worktree e a branch ficam (para descartar, use Reverter).", botao: acao.rotulo });
    if (!ok) return;
  }
  if (acao.pin) {
    await new Promise((resolve) =>
      confirmarComPin({
        titulo: `${acao.rotulo} da missão #${mid}?`,
        aviso: acao.perigo
          ? "Descarta a worktree e a branch DESTA missão (fica guardada em refs/charles/missoes/). A main não é tocada."
          : "O agente sai do modo plano e começa a executar o plano aprovado. Os pedidos de risco continuam vindo para a fila.",
        perigo: Boolean(acao.perigo),
        temPin: Boolean(store.me?.has_pin),
        botao: acao.rotulo,
        executar: async (segredo) => {
          await api(url, { method: "POST", body: corpoDaAcao(acao, { segredo }) });
          resolve();
        },
      }),
    );
    return;
  }
  await api(url, { method: "POST", body: corpoDaAcao(acao, { texto }) });
}

// MIS-11: repetir esta missão num horário. Cada vez só cria uma cópia no backlog (planejar e
// aprovar o plano continuam seus); se a cópia anterior não terminou, a vez é pulada.
async function blocoRepetir(mid, msg) {
  let lista = [];
  try {
    lista = recorrenciasDe((await api("/api/v1/missoes/recorrencias")).recorrencias, mid);
  } catch (err) {
    return vazio(err.message);
  }
  const campo = h("input", { class: "input", maxlength: "40", placeholder: "semanal seg 08:00", "aria-label": "Horário da recorrência" });
  const criar = botao("Repetir", msg, async () => {
    const { erro, horario } = horarioDaRecorrencia(campo.value);
    if (erro) throw new Error(erro);
    await api("/api/v1/missoes/recorrencias", { method: "POST", body: { modelo_id: mid, horario } });
  });
  const itens = lista.map((r) =>
    h(
      "li",
      { "data-recorrencia": String(r.id) },
      h("span", { text: fraseRecorrencia(r) }),
      botao(r.ativa ? "Desligar" : "Ligar", msg, () => api(`/api/v1/missoes/recorrencias/${r.id}`, { method: "PUT", body: { ativa: !r.ativa } })),
      botao("Apagar", msg, async () => {
        if (await confirmar({ titulo: "Apagar a recorrência?", aviso: "As missões já criadas por ela ficam.", botao: "Apagar" })) {
          await api(`/api/v1/missoes/recorrencias/${r.id}`, { method: "DELETE" });
        }
      }),
    ),
  );
  return h(
    "div",
    { "data-repetir": String(mid) },
    h("h3", { class: "subhead", text: "Repetir" }),
    itens.length ? h("ul", { class: "passos" }, itens) : null,
    h("div", { class: "passos__acoes" }, campo, criar),
    h("p", { class: "muted", text: "Cada vez cria uma cópia no backlog; você ainda planeja e aprova o plano." }),
  );
}

// MIS-08: de quais missões esta depende (só planeja depois que elas forem entregues) e quem a espera.
function blocoDependencias(lista, mid, msg) {
  const { antes, depois } = dependenciasDe(lista.dependencias, lista.missoes, mid);
  const nome = (x) => `#${x.id} ${x.titulo} (${rotuloEstado(x.estado)})`;
  const candidatas = candidatasADependencia(lista.dependencias, lista.missoes, mid);
  const escolha = h(
    "select",
    { class: "input", "aria-label": "Missão de que esta depende" },
    h("option", { value: "", text: "escolha a missão…" }),
    ...candidatas.map((x) => h("option", { value: String(x.id), text: nome(x) })),
  );
  const ligar = botao("Depender", msg, async () => {
    if (!escolha.value) throw new Error("Escolha a missão.");
    await api(`/api/v1/missoes/${mid}/dependencias`, { method: "POST", body: { depende_de: Number(escolha.value) } });
  });
  return h(
    "div",
    { "data-dependencias": String(mid) },
    h("h3", { class: "subhead", text: "Depende de" }),
    antes.length
      ? h(
          "ul",
          { class: "passos" },
          antes.map((x) =>
            h(
              "li",
              { "data-depende": String(x.id) },
              h("span", { text: nome(x) }),
              botao("Tirar", msg, () => api(`/api/v1/missoes/${mid}/dependencias/${x.id}`, { method: "DELETE" })),
            ),
          ),
        )
      : h("p", { class: "muted", text: "Nenhuma: pode planejar quando quiser." }),
    candidatas.length ? h("div", { class: "passos__acoes" }, escolha, ligar) : null,
    depois.length ? h("p", { class: "muted", text: `Esperam esta: ${depois.map((x) => `#${x.id}`).join(", ")}` }) : null,
  );
}

export default {
  id: "detalhe-missao",
  titulo: "Missão aberta",
  fontes: [],
  montar(store) {
    const m = moldura({ id: "detalhe-missao", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    seguirMissoes(store, m.corpo, async (lista, foco) => {
      if (foco === null) {
        m.meta.textContent = "";
        m.corpo.replaceChildren(vazio("Nenhuma missão. Crie uma no quadro."));
        return;
      }
      let d;
      try {
        d = await api(`/api/v1/missoes/${foco}`);
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      const x = d.missao;
      m.meta.textContent = `#${x.id} · ${rotuloEstado(x.estado)}`;
      const ajuste = h("input", { class: "input", maxlength: "2000", placeholder: "o que ajustar", "aria-label": "Ajuste" });
      const acoes = acoesPara(x.estado);
      const botoes = acoes.map((a) =>
        botao(a.rotulo, msg, () => executar(store, x.id, a, ajuste.value), {
          classe: `btn ${a.perigo ? "btn--perigo" : a.primaria ? "btn--primary" : "btn--ghost"}`,
        }),
      );
      for (const b of botoes) b.dataset.acao = acoes[botoes.indexOf(b)].id;
      const c = x.coleira;
      const repetir = await blocoRepetir(x.id, msg);
      m.corpo.replaceChildren(
        h("h3", { class: "subhead", text: x.titulo }),
        h(
          "dl",
          { class: "cartao" },
          linha("Estado", rotuloEstado(x.estado) + (x.motivo_pausa ? ` — ${x.motivo_pausa}` : "")),
          linha("Objetivo", x.objetivo),
          linha("Critérios", x.criterios.length ? h("ul", {}, x.criterios.map((t) => h("li", { text: t }))) : null),
          linha("Agente", x.agente ? `${x.agente} · ${x.branch}` : null),
          linha("Orçamento", [x.orcamento.max_acoes && `${x.orcamento.max_acoes} ações`, x.orcamento.max_minutos && `${x.orcamento.max_minutos} min`].filter(Boolean).join(" · ") || "sem limite"),
          linha("Coleira", [c.pastas.join(", "), c.ferramentas.join(", "), c.horario].filter(Boolean).join(" · ") || "sem coleira"),
        ),
        h("h3", { class: "subhead", text: d.plano_aprovado ? "Plano aprovado" : "Plano proposto" }),
        d.plano.length ? h("ol", { class: "passos" }, d.plano.map((p) => h("li", { text: p }))) : vazio("Ainda sem plano."),
        acoes.length ? h("div", { class: "passos__acoes", "data-missao-acoes": String(x.id) }, ...botoes, acoes.some((a) => a.pedirTexto) ? ajuste : null) : null,
        msg,
        blocoDependencias(lista, x.id, msg),
        repetir,
        h("h3", { class: "subhead", text: "Linha do tempo" }),
        h("ol", { class: "feed" }, d.eventos.slice(0, 30).map((e) => h("li", {}, h("time", { datetime: e.em, text: hhmm(new Date(e.em)) }), h("span", { class: "who", text: e.por }), h("span", { class: "what", text: e.texto ? `${e.tipo}: ${e.texto}` : e.tipo })))),
      );
    });
    return m.sec;
  },
};

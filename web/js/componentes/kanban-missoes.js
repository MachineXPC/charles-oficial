// MIS-01: quadro de missões (uma coluna por estado) e o formulário de missão nova. Clicar num
// cartão seleciona a missão em todas as janelas (o detalhe segue a seleção).
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio } from "../ui.js";
import { seguirMissoes, selecionarMissao } from "./missoes/base.js";
import { gravar } from "../shell/preferencias.js";
import { COLUNAS, agrupar, comModelo, corpoDaMissao, frasesDeConflito, valoresDoModelo } from "./missoes/regras.js";
import { botao } from "./revisao/base.js";

function campo(rotulo, el) {
  return h("label", { class: "field" }, h("span", { text: rotulo }), el);
}

// MIS-12: escolher um modelo preenche o formulário (você revisa antes de criar); "salvar como
// modelo" guarda o que está no formulário. Os modelos são seus (preferências), nunca de agente.
function modelos(store, f, msg) {
  const lista = () => store.dados.preferencias?.modelos_missao ?? [];
  const escolha = h("select", { class: "input", "aria-label": "Modelo de missão" });
  const nome = h("input", { class: "input", maxlength: "40", placeholder: "nome do modelo", "aria-label": "Nome do modelo" });
  const pintar = () => {
    const atual = escolha.value;
    escolha.replaceChildren(h("option", { value: "", text: "sem modelo" }), ...lista().map((x) => h("option", { value: x.nome, text: x.nome })));
    escolha.value = lista().some((x) => x.nome === atual) ? atual : "";
  };
  escolha.addEventListener("change", () => {
    const mod = lista().find((x) => x.nome === escolha.value);
    if (!mod) return;
    for (const [k, v] of Object.entries(valoresDoModelo(mod))) if (f[k]) f[k].value = v || (f[k].tagName === "SELECT" ? f[k].value : "");
    nome.value = mod.nome;
    msg.textContent = `Modelo “${mod.nome}” aplicado. Revise e crie.`;
  });
  const salvar = botao("Salvar como modelo", msg, async () => {
    const valores = Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
    const r = comModelo(lista(), nome.value, valores);
    if (r.erros.length) throw new Error(r.erros.join(" "));
    await gravar("modelos_missao", r.modelos);
    msg.textContent = `Modelo “${nome.value.trim()}” salvo.`;
  });
  const apagar = botao("Apagar modelo", msg, async () => {
    if (!escolha.value || !window.confirm(`Apagar o modelo “${escolha.value}”?`)) return;
    await gravar("modelos_missao", lista().filter((x) => x.nome !== escolha.value));
  });
  store.on("preferencias", pintar);
  pintar();
  return h("div", { class: "log__filtros" }, escolha, nome, salvar, apagar);
}

function formulario(store, repositorios, msg, aoCriar) {
  const f = {
    titulo: h("input", { class: "input", maxlength: "120" }),
    objetivo: h("textarea", { class: "input", rows: "3", maxlength: "4000" }),
    criterios: h("textarea", { class: "input", rows: "2", placeholder: "um critério por linha" }),
    prioridade: h("select", { class: "input" }, ["media", "alta", "baixa"].map((p) => h("option", { value: p, text: p }))),
    repositorio: h("select", { class: "input" }, h("option", { value: "", text: "escolha depois" }), repositorios.map((r) => h("option", { value: r, text: r }))),
    max_acoes: h("input", { class: "input", inputmode: "numeric", placeholder: "sem limite" }),
    max_minutos: h("input", { class: "input", inputmode: "numeric", placeholder: "sem limite" }),
    pastas: h("input", { class: "input", placeholder: "pastas da coleira (vazio = todas)" }),
    ferramentas: h("input", { class: "input", placeholder: "ex.: Read, Edit, Bash (vazio = qualquer)" }),
    horario: h("input", { class: "input", placeholder: "HH:MM-HH:MM (vazio = qualquer hora)" }),
  };
  const valores = () => Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
  const criar = botao("Criar missão", msg, async () => {
    const { erros, corpo } = corpoDaMissao(valores());
    if (erros.length) {
      msg.textContent = erros.join(" ");
      return;
    }
    const m = await api("/api/v1/missoes", { method: "POST", body: corpo });
    for (const el of Object.values(f)) if (el.tagName !== "SELECT") el.value = "";
    msg.textContent = `Missão #${m.id} criada no backlog. Ela só roda depois que você aprovar o plano.`;
    aoCriar(m.id);
  }, { classe: "btn btn--primary" });
  return h(
    "details",
    { class: "missoes__nova" },
    h("summary", { text: "Nova missão" }),
    h(
      "form",
      { class: "form", on: { submit: (e) => e.preventDefault() } },
      campo("Modelo", modelos(store, f, msg)),
      campo("Título", f.titulo),
      campo("Objetivo", f.objetivo),
      campo("Critérios de aceite", f.criterios),
      campo("Prioridade", f.prioridade),
      campo("Repositório", f.repositorio),
      h("div", { class: "log__filtros" }, campo("Máx. ações", f.max_acoes), campo("Máx. minutos", f.max_minutos)),
      campo("Coleira: pastas", f.pastas),
      campo("Coleira: ferramentas", f.ferramentas),
      campo("Coleira: horário", f.horario),
      criar,
    ),
  );
}

function cartao(m, foco) {
  return h(
    "li",
    {},
    h(
      "button",
      {
        class: `missao${m.id === foco ? " missao--foco" : ""}`,
        type: "button",
        "data-missao": String(m.id),
        "aria-pressed": String(m.id === foco),
        on: { click: () => selecionarMissao(m.id) },
      },
      h("span", { class: "missao__titulo", text: `#${m.id} ${m.titulo}` }),
      h("span", { class: "muted", text: [m.prioridade, m.agente, m.motivo_pausa].filter(Boolean).join(" · ") }),
    ),
  );
}

export default {
  id: "kanban-missoes",
  titulo: "Quadro de missões",
  fontes: ["preferencias"],
  montar(store) {
    const m = moldura({ id: "kanban-missoes", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    let form = null;
    const quadro = h("div", { class: "kanban" });
    // MIS-13: um git diff por missão ativa no servidor — por isso só quando você pede.
    const listaConflitos = h("ul", { class: "rlist", "aria-live": "polite" });
    const verConflitos = botao("Ver conflitos entre missões", msg, async () => {
      const frases = frasesDeConflito(await api("/api/v1/missoes/conflitos"));
      listaConflitos.replaceChildren(...(frases.length ? frases.map((f) => h("li", { text: f })) : [h("li", { class: "muted", text: "Nenhum arquivo mexido por duas missões." })]));
    });
    const conflitos = h("div", {}, verConflitos, listaConflitos);
    const { recarregar } = seguirMissoes(store, m.corpo, (lista, foco) => {
      m.meta.textContent = `${lista.missoes.length} missões`;
      const g = agrupar(lista.missoes);
      quadro.replaceChildren(
        ...COLUNAS.map((c) =>
          h(
            "section",
            { class: "kanban__coluna", "data-estado": c.estado, "aria-label": c.titulo },
            h("h3", { class: "subhead", text: `${c.titulo} · ${g[c.estado].length}` }),
            g[c.estado].length ? h("ol", { class: "kanban__lista" }, g[c.estado].map((x) => cartao(x, foco))) : vazio("—"),
          ),
        ),
      );
      form ??= formulario(store, lista.repositorios, msg, (id) => {
        selecionarMissao(id);
        recarregar();
      });
      if (!m.corpo.contains(quadro)) m.corpo.replaceChildren(form, msg, quadro, conflitos);
    });
    return m.sec;
  },
};

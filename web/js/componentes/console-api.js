// OFI-11: console da API do Core — GET de rotas de leitura conhecidas, com a sessão do Daniel. O token
// da sessão é um cookie HttpOnly (o JS nunca o vê) e a resposta passa por `esconder` antes da tela.
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, veuBloqueado } from "../ui.js";
import { EXEMPLOS, conferirCaminho, textoDaResposta } from "./console-api/regras.js";

const HISTORICO_MAX = 10;

export default {
  id: "console-api",
  titulo: "Console da API",
  fontes: [],
  montar(store) {
    const m = moldura({ id: "console-api", titulo: this.titulo, popout: false });
    m.meta.textContent = "só leitura (GET)";
    const caminho = h("input", { class: "input input--mono", list: "console-api-exemplos", maxlength: "300", value: EXEMPLOS[0], spellcheck: "false", "aria-label": "Endereço da API" });
    const exemplos = h("datalist", { id: "console-api-exemplos" });
    const saida = h("pre", { class: "log", "aria-live": "polite", "aria-label": "Resposta" });
    const historico = [];
    const pintarExemplos = () =>
      exemplos.replaceChildren(...[...historico, ...EXEMPLOS.filter((e) => !historico.includes(e))].map((v) => h("option", { value: v })));
    const enviar = async () => {
      if (store.bloqueada) {
        saida.replaceChildren(veuBloqueado());
        return;
      }
      const c = conferirCaminho(caminho.value);
      if (!c.ok) {
        saida.textContent = c.erro;
        return;
      }
      caminho.value = c.caminho;
      const inicio = performance.now();
      try {
        const corpo = await api(c.caminho);
        m.meta.textContent = `200 · ${Math.round(performance.now() - inicio)} ms`;
        saida.textContent = textoDaResposta(corpo);
      } catch (err) {
        m.meta.textContent = `${err.status ?? "?"} · ${err.code ?? "erro"}`;
        saida.textContent = err.message;
      }
      historico.splice(0, historico.length, c.caminho, ...historico.filter((x) => x !== c.caminho).slice(0, HISTORICO_MAX - 1));
      pintarExemplos();
    };
    pintarExemplos();
    m.corpo.append(
      h(
        "form",
        { class: "log__filtros", on: { submit: (e) => { e.preventDefault(); enviar(); } } },
        h("span", { class: "muted", text: "GET" }),
        caminho,
        exemplos,
        h("button", { class: "btn btn--primary", type: "submit", text: "Enviar" }),
      ),
      saida,
    );
    return m.sec;
  },
};

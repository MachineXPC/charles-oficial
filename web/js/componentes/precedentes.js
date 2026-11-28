// CAB-09 + CAB-08: "da última vez você…" para a decisão que está esperando, e as regras que você
// ensina. Precedente só mostra; regra só pode PERGUNTAR ou NEGAR (R2) — não existe "sempre aprovar".
import { api } from "../api.js";
import { h } from "../dom.js";
import { chip, moldura, vazio, veuBloqueado } from "../ui.js";
import { aoMudar, selecionado } from "../shell/selecao.js";
import { confirmar } from "../shell/confirmar.js";
import { botao, enc } from "./revisao/base.js";
import { agenteDaCabine, decisaoDoCartao } from "./revisao/regras.js";
import { frasePrecedente, pedidoDeRegra } from "./conhecimento/regras.js";

const CASAMENTO = { contem: "contém", comeca: "começa com", regex: "expressão regular" };

function campo(rotulo, el) {
  return h("label", { class: "field" }, h("span", { text: rotulo }), el);
}

export default {
  id: "precedentes",
  titulo: "Decisões passadas e regras",
  fontes: ["decisoes", "agentes"],
  montar(store) {
    const m = moldura({ id: "precedentes", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const blocoPrecedentes = h("section", { "aria-label": "Precedentes" });
    const blocoRegras = h("section", { class: "regras", "aria-label": "Regras que você ensinou" });

    const efeito = h("select", { class: "input" }, h("option", { value: "perguntar", text: "perguntar sempre" }), h("option", { value: "negar", text: "negar" }));
    const casamento = h("select", { class: "input" }, Object.entries(CASAMENTO).map(([v, t]) => h("option", { value: v, text: t })));
    const padrao = h("input", { class: "input input--mono", maxlength: "200", placeholder: "git push" });
    const ferramenta = h("input", { class: "input", maxlength: "64", placeholder: "Bash (opcional)" });
    const motivo = h("input", { class: "input", maxlength: "300", placeholder: "o agente recebe este texto" });
    const form = h(
      "details",
      { class: "missoes__nova" },
      h("summary", { text: "Ensinar uma regra" }),
      h("form", { class: "regras__form" }, campo("Efeito", efeito), campo("Casamento", casamento), campo("Padrão", padrao), campo("Ferramenta", ferramenta), campo("Motivo", motivo), h("button", { class: "btn btn--primary", type: "submit", text: "Criar regra" })),
      h("p", { class: "muted", text: "Regras só fazem perguntar ou negar. Nada aprova sozinho além do que é só leitura." }),
    );
    form.querySelector("form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const { erros, pedido } = pedidoDeRegra({ efeito: efeito.value, casamento: casamento.value, padrao: padrao.value, motivo: motivo.value, ferramenta: ferramenta.value });
      if (erros.length) {
        msg.textContent = erros.join(" ");
        return;
      }
      try {
        await api("/api/v1/regras", { method: "POST", body: pedido });
        padrao.value = motivo.value = ferramenta.value = "";
        form.open = false;
        msg.textContent = "Regra criada: vale a partir do próximo pedido.";
        await regras();
      } catch (err) {
        msg.textContent = err.message;
      }
    });

    let mostrando = null;
    const precedentes = async () => {
      if (store.bloqueada) return;
      const agente = agenteDaCabine(selecionado("agente"), store.dados.agentes?.agentes);
      const d = decisaoDoCartao(store.dados.decisoes?.pendentes, agente);
      if (!d) {
        mostrando = null;
        blocoPrecedentes.replaceChildren(h("h3", { text: "Da última vez" }), vazio("Nada esperando você agora."));
        return;
      }
      if (d.id === mostrando) return;
      mostrando = d.id;
      try {
        const r = await api(`/api/v1/agentes/decisoes/${enc(d.id)}/precedentes`);
        blocoPrecedentes.replaceChildren(
          h("h3", { text: `Da última vez — pedido #${d.id} de ${d.agente}` }),
          r.precedentes.length ? h("ul", { class: "notas__lista" }, r.precedentes.map((p) => h("li", { class: "nota", text: frasePrecedente(p) }))) : vazio("Sem precedentes para este pedido."),
          h("p", { class: "muted", text: "Só para lembrar: um precedente nunca decide. Aprovar ou negar continua na fila, com PIN." }),
        );
      } catch (err) {
        mostrando = null;
        blocoPrecedentes.replaceChildren(vazio(err.message));
      }
    };

    const regras = async () => {
      let r;
      try {
        r = await api("/api/v1/regras");
      } catch (err) {
        blocoRegras.replaceChildren(vazio(err.message));
        return;
      }
      m.meta.textContent = `${r.regras.filter((x) => x.ativa).length} regras ativas`;
      blocoRegras.replaceChildren(
        h("h3", { text: "Regras que você ensinou" }),
        form,
        r.regras.length
          ? h(
              "ul",
              { class: "regras__lista" },
              r.regras.map((x) =>
                h(
                  "li",
                  { class: `regra${x.ativa ? "" : " regra--inativa"}` },
                  h(
                    "div",
                    { class: "regra__cabeca" },
                    chip(x.efeito === "negar" ? "r" : "a", x.efeito),
                    h("span", { class: "meta", text: CASAMENTO[x.casamento] ?? x.casamento }),
                    h("code", { text: x.padrao }),
                    x.ferramenta ? h("span", { class: "meta", text: x.ferramenta }) : null,
                    x.agente ? h("span", { class: "meta", text: `só ${x.agente}` }) : null,
                  ),
                  h("p", { class: "nota__texto", text: x.motivo }),
                  h(
                    "div",
                    { class: "passos__acoes" },
                    botao(x.ativa ? "Desativar" : "Ativar", msg, async () => {
                      await api(`/api/v1/regras/${x.id}/ativa`, { method: "PUT", body: { ativa: !x.ativa } });
                      await regras();
                    }),
                    botao("Apagar", msg, async () => {
                      if (!(await confirmar({ titulo: "Apagar esta regra?", aviso: x.motivo, botao: "Apagar", perigo: true }))) return;
                      await api(`/api/v1/regras/${x.id}`, { method: "DELETE" });
                      await regras();
                    }),
                  ),
                ),
              ),
            )
          : vazio("Nenhuma regra ainda."),
      );
    };

    const tudo = () => {
      if (store.bloqueada) {
        mostrando = null;
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (!m.corpo.contains(blocoRegras)) m.corpo.replaceChildren(h("div", { class: "regras" }, blocoPrecedentes, msg, blocoRegras));
      precedentes();
      regras();
    };
    store.on("me", tudo);
    store.on("decisoes", precedentes);
    store.on("agentes", precedentes);
    aoMudar(() => {
      mostrando = null;
      precedentes();
    });
    return m.sec;
  },
};

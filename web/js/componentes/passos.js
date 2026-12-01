// CAB-03: plano do agente (TodoWrite) e o modo passo a passo — ligado, o agente para depois de cada
// passo concluído até você liberar o próximo.
import { api } from "../api.js";
import { h } from "../dom.js";
import { chip, moldura, vazio } from "../ui.js";
import { botao, buscar, enc, seguirAgente } from "./revisao/base.js";
import { progressoPlano } from "./revisao/regras.js";

const MARCA = { feito: "✓", fazendo: "▸", pendente: "○" };

export default {
  id: "passos",
  titulo: "Passo a passo",
  fontes: ["agentes", "controle"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const desenhar = async (nome) => {
      const estado = await buscar(`/api/v1/agentes/${enc(nome)}/passo-a-passo`, m.corpo);
      if (!estado) return;
      const agente = store.dados.agentes?.agentes?.find((a) => a.nome === nome);
      const plano = agente?.plano ?? [];
      const p = progressoPlano(plano);
      m.meta.textContent = `${nome} · ${p.feitos}/${p.total} feitos`;
      const base = `/api/v1/agentes/${enc(nome)}/passo-a-passo`;
      const recarregar = () => desenhar(nome);
      const acoes = estado.ativo
        ? [
            chip("a", "passo a passo ligado"),
            botao("Liberar o próximo", msg, async () => {
              await api(`${base}/liberar`, { method: "POST" });
              await recarregar();
            }, { classe: "btn btn--primary" }),
            botao("Liberar todos", msg, async () => {
              await api(`${base}/liberar-todos`, { method: "POST" });
              await recarregar();
            }),
          ]
        : [
            botao("Ligar passo a passo", msg, async () => {
              await api(base, { method: "PUT" });
              await recarregar();
            }, { titulo: "O agente para depois de cada passo concluído do plano" }),
          ];
      m.corpo.replaceChildren(
        h("div", { class: "passos__acoes" }, ...acoes),
        msg,
        plano.length
          ? h(
              "ol",
              { class: "passos" },
              plano.map((x, i) =>
                h("li", { class: `passo passo--${x.estado}${i === p.atual ? " passo--atual" : ""}` }, h("span", { "aria-hidden": "true", text: MARCA[x.estado] ?? "○" }), " ", x.texto),
              ),
            )
          : vazio("O agente ainda não mandou um plano (TodoWrite). Sem plano, o passo a passo não tem onde parar."),
      );
    };
    seguirAgente(store, m.corpo, { topicos: ["controle", "agentes"], desenhar });
    return m.sec;
  },
};

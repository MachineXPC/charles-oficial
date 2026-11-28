// CAB-05: testes, lint e tipos — só quando VOCÊ aperta (rodar código do agente é risco). Os comandos
// são os do core.toml; aqui só se escolhe o nome.
import { api } from "../api.js";
import { h } from "../dom.js";
import { chip, moldura, vazio } from "../ui.js";
import { botao, buscar, enc, seguirAgente } from "./revisao/base.js";
import { situacaoVerificacao } from "./revisao/regras.js";

export default {
  id: "testes",
  titulo: "Testes · lint · tipos",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const desenhar = async (nome) => {
      const v = await buscar(`/api/v1/agentes/${enc(nome)}/verificacoes`, m.corpo);
      if (!v) return;
      m.meta.textContent = v.rodando ? `rodando: ${v.rodando}` : nome;
      if (!v.nomes.length) {
        m.corpo.replaceChildren(vazio("Nenhuma verificação configurada ([agentes.verificacoes] no core.toml)."));
        return;
      }
      const ultimos = new Map(v.ultimos.map((r) => [r.nome, r]));
      m.corpo.replaceChildren(
        v.disponivel ? null : h("p", { class: "muted", text: "Desligadas: falta executor_prefixo no core.toml (o código do agente não roda como o Core)." }),
        msg,
        h(
          "ul",
          { class: "verificacoes" },
          v.nomes.map((n) => {
            const r = ultimos.get(n);
            const s = situacaoVerificacao(r);
            const rodar = botao(`Rodar ${n}`, msg, async () => {
              msg.textContent = `Rodando ${n}…`;
              await api(`/api/v1/agentes/${enc(nome)}/verificacoes/${enc(n)}`, { method: "POST" });
              msg.textContent = "";
              await desenhar(nome);
            });
            rodar.disabled = !v.disponivel || Boolean(v.rodando);
            return h(
              "li",
              {},
              h("div", { class: "verificacoes__linha" }, rodar, chip(s.tom, s.texto)),
              r ? h("details", {}, h("summary", { text: `saída (${r.linhas.length} linhas${r.cortado ? ", cortada" : ""})` }), h("pre", { class: "log", text: r.linhas.join("\n") })) : null,
            );
          }),
        ),
      );
    };
    seguirAgente(store, m.corpo, { desenhar });
    return m.sec;
  },
};

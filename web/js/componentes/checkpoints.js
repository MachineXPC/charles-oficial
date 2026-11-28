// CAB-06: checkpoints da worktree do agente (refs/charles/checkpoints/...). Restaurar grava antes um
// checkpoint do estado atual: nada se perde.
import { api } from "../api.js";
import { h } from "../dom.js";
import { hhmm } from "../format.js";
import { confirmar } from "../shell/confirmar.js";
import { moldura, vazio } from "../ui.js";
import { botao, buscar, enc, seguirAgente } from "./revisao/base.js";

export default {
  id: "checkpoints",
  titulo: "Checkpoints",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const desenhar = async (nome) => {
      const r = await buscar(`/api/v1/agentes/${enc(nome)}/checkpoints`, m.corpo);
      if (!r) return;
      m.meta.textContent = `${nome} · ${r.checkpoints.length}`;
      const base = `/api/v1/agentes/${enc(nome)}/checkpoints`;
      const gravar = botao("Gravar checkpoint agora", msg, async () => {
        const c = await api(base, { method: "POST", body: {} });
        msg.textContent = `Checkpoint ${c.checkpoint.numero} gravado.`;
        await desenhar(nome);
      });
      m.corpo.replaceChildren(
        gravar,
        msg,
        r.checkpoints.length
          ? h(
              "ol",
              { class: "checkpoints" },
              r.checkpoints.map((c) =>
                h(
                  "li",
                  {},
                  h("strong", { text: `#${c.numero}` }),
                  " ",
                  h("time", { datetime: c.em, text: hhmm(new Date(c.em)) }),
                  " · ",
                  c.rotulo,
                  " ",
                  h("code", { text: c.sha }),
                  " ",
                  botao("Restaurar", msg, async () => {
                    const ok = await confirmar({
                      titulo: `Voltar a worktree de ${nome} ao checkpoint ${c.numero}?`,
                      aviso: "O estado atual vira um checkpoint novo antes, e o agente fica pausado durante.",
                      botao: "Restaurar",
                      perigo: true,
                    });
                    if (!ok) return;
                    const res = await api(`${base}/${enc(c.numero)}/restaurar`, { method: "POST" });
                    msg.textContent = `Restaurado. O estado anterior ficou no checkpoint ${res.antes.numero}.`;
                    await desenhar(nome);
                  }),
                ),
              ),
            )
          : vazio("Nenhum checkpoint ainda. Rejeitar um trecho grava um automaticamente."),
      );
    };
    seguirAgente(store, m.corpo, { desenhar });
    return m.sec;
  },
};

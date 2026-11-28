// OFI-08: Git da worktree do agente — status, preparar/despreparar por trecho, commit (com
// confirmação; só o que está preparado; sem push) e log.
import { api } from "../api.js";
import { h } from "../dom.js";
import { confirmar } from "../shell/confirmar.js";
import { moldura, vazio } from "../ui.js";
import { botao, buscar, enc, seguirAgente } from "./revisao/base.js";
import { classeLinha, resumoDiff } from "./revisao/regras.js";
import { rotuloStatus } from "./oficina/regras.js";

function trechos(nome, diff, acao, rotulo, msg, recarregar) {
  if (!diff.arquivos.length) return vazio("Nada aqui.");
  return diff.arquivos.map((a) =>
    h(
      "details",
      { class: "diff__arquivo" },
      h("summary", {}, h("code", { text: a.caminho })),
      a.trechos.map((t) =>
        h(
          "div",
          { class: "diff__trecho" },
          h(
            "div",
            { class: "diff__cab" },
            h("code", { text: t.cabecalho }),
            botao(rotulo, msg, async () => {
              await api(`/api/v1/agentes/${enc(nome)}/git/trechos/${enc(t.id)}/${acao}`, { method: "POST" });
              await recarregar();
            }),
          ),
          h("pre", { class: "diff__corpo" }, t.linhas.map((l) => h("span", { class: classeLinha(l), text: `${l}\n` }))),
        ),
      ),
    ),
  );
}

export default {
  id: "git",
  titulo: "Git",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const desenhar = async (nome) => {
      const g = await buscar(`/api/v1/agentes/${enc(nome)}/git`, m.corpo);
      if (!g) return;
      const log = await buscar(`/api/v1/agentes/${enc(nome)}/git/log?limite=15`, m.corpo);
      if (!log) return;
      m.meta.textContent = `${nome} · ${g.branch ?? "sem branch"}`;
      const recarregar = () => desenhar(nome);
      const mensagem = h("textarea", { class: "input", rows: "2", maxlength: "2000", placeholder: "Mensagem do commit (sua)" });
      const commit = botao("Commit do que está preparado", msg, async () => {
        if (!mensagem.value.trim()) {
          msg.textContent = "Escreva a mensagem.";
          return;
        }
        const ok = await confirmar({
          titulo: `Commit em ${g.branch ?? nome}?`,
          aviso: "Só o que está preparado, com você como autor. Os hooks do repositório não rodam e nada é enviado (sem push).",
          botao: "Fazer commit",
        });
        if (!ok) return;
        const r = await api(`/api/v1/agentes/${enc(nome)}/git/commit`, { method: "POST", body: { mensagem: mensagem.value } });
        msg.textContent = `Commit ${r.sha.slice(0, 10)} feito.`;
        await recarregar();
      }, { classe: "btn btn--primary" });
      m.corpo.replaceChildren(
        msg,
        h("h3", { class: "subhead", text: "Status" }),
        g.arquivos.length
          ? h("ul", { class: "rlist" }, g.arquivos.map((a) => h("li", {}, h("code", { text: a.caminho }), " ", h("span", { class: "muted", text: rotuloStatus(a.indice, a.worktree) }))))
          : vazio("Worktree limpa."),
        h("h3", { class: "subhead", text: `Preparado · ${resumoDiff(g.preparado)}` }),
        ...[trechos(nome, g.preparado, "despreparar", "Tirar", msg, recarregar)].flat(),
        h("div", { class: "diff__comentar" }, mensagem, commit),
        h("h3", { class: "subhead", text: `Não preparado · ${resumoDiff(g.nao_preparado)}` }),
        ...[trechos(nome, g.nao_preparado, "preparar", "Preparar", msg, recarregar)].flat(),
        h("h3", { class: "subhead", text: "Log" }),
        h("ol", { class: "rlist" }, log.commits.map((c) => h("li", {}, h("code", { text: c.sha.slice(0, 8) }), ` ${c.assunto} · ${c.autor}`))),
      );
    };
    seguirAgente(store, m.corpo, { desenhar });
    return m.sec;
  },
};

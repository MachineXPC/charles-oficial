// Cabine: árvore dos arquivos que o agente leu, editou ou mudou na worktree. Junta três fontes que
// já existem (o log da caixa-preta, o diff e as travas); nada novo no servidor. "Mudou sem
// Edit/Write" é o sinal mais útil: o arquivo mudou por um comando (Bash), não por uma edição vista.
// Clicar num arquivo NÃO mexe na seleção compartilhada (ela é do agente; trocar faria a Cabine pular
// para outro agente). Travar/destravar seguem a matriz 6.7: sessão desbloqueada, sem PIN.
import { api } from "../api.js";
import { h } from "../dom.js";
import { chip, moldura, vazio } from "../ui.js";
import { botao, buscar, enc, seguirAgente } from "./revisao/base.js";
import { marcarArquivos, marcasDe, montarArvore } from "./revisao/regras.js";

export default {
  id: "arvore-marcada",
  titulo: "Arquivos que o agente tocou",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });

    const linhaArquivo = (nome, a, agente, recarregar) => {
      const acao = a.fora
        ? null
        : botao(a.travado ? "Destravar" : "Travar", msg, async () => {
            const caminho = a.travado ? `/api/v1/agentes/${enc(agente)}/travas/remover` : `/api/v1/agentes/${enc(agente)}/travas`;
            await api(caminho, { method: "POST", body: { caminho: a.caminho } });
            msg.textContent = a.travado ? `${a.caminho} destravado.` : `${a.caminho} travado: o agente recebe "negar" ao tentar editar.`;
            await recarregar();
          }, { titulo: a.travado ? "Tirar a trava deste arquivo" : "Proibir o agente de editar este arquivo" });
      return h(
        "li",
        { class: "arvore__arquivo", title: a.caminho },
        h("code", { text: nome }),
        ...marcasDe(a).map((x) => chip(x.tom, x.texto)),
        acao,
      );
    };

    const pasta = (no, agente, recarregar) =>
      h(
        "li",
        { class: "arvore__pasta" },
        h("details", { open: true }, h("summary", { text: `${no.nome}/` }), lista(no, agente, recarregar)),
      );

    const lista = (no, agente, recarregar) =>
      h(
        "ul",
        { class: "arvore" },
        no.pastas.map((p) => pasta(p, agente, recarregar)),
        no.arquivos.map((f) => linhaArquivo(f.nome, f.arquivo, agente, recarregar)),
      );

    const desenhar = async (nome) => {
      const base = `/api/v1/agentes/${enc(nome)}`;
      const [log, diff, travas] = await Promise.all([
        buscar(`/api/v1/log?agente=${enc(nome)}&tipo=acao&tipo=permissao&limite=500`, m.corpo),
        buscar(`${base}/diff`, m.corpo),
        buscar(`${base}/travas`, m.corpo),
      ]);
      if (!log || !diff || !travas) return;
      const { arquivos, cortado } = marcarArquivos({ linhas: log.linhas, diff, travas: travas.travas });
      m.meta.textContent = `${nome} · ${arquivos.length} arquivo${arquivos.length === 1 ? "" : "s"}`;
      if (!arquivos.length) {
        m.corpo.replaceChildren(botao("Atualizar", msg, () => desenhar(nome)), vazio("O agente ainda não leu nem mudou nenhum arquivo."));
        return;
      }
      const arvore = montarArvore(arquivos);
      const recarregar = () => desenhar(nome);
      m.corpo.replaceChildren(
        botao("Atualizar", msg, recarregar, { titulo: "Reler log, diff e travas (cada leitura roda git diff)" }),
        msg,
        lista(arvore, nome, recarregar),
        arvore.fora.length
          ? h("div", {}, h("p", { class: "muted", text: "Fora da worktree:" }), h("ul", { class: "arvore" }, arvore.fora.map((f) => linhaArquivo(f.nome, f.arquivo, nome, recarregar))))
          : null,
        cortado ? h("p", { class: "muted", text: "Lista cortada: mostrando os primeiros 300 arquivos." }) : null,
        diff.cortado ? h("p", { class: "muted", text: "O diff foi cortado no servidor: pode haver mais arquivos alterados." }) : null,
      );
    };
    // Só o aviso "revisao" (trecho rejeitado, trava, checkpoint…): reler a cada "atividade" rodaria
    // um git diff por ferramenta do agente (R12). Para o que o agente acabou de ler, há o Atualizar.
    seguirAgente(store, m.corpo, { desenhar });
    return m.sec;
  },
};

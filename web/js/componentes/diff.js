// CAB-01/02: diff do agente por trecho — aceitar (marca), rejeitar (desfaz só o trecho; o agente é
// pausado durante e um checkpoint é gravado antes) e comentar (vira mensagem ao agente).
// O texto já vem sanitizado do servidor e entra na página só como texto.
import { api } from "../api.js";
import { h } from "../dom.js";
import { confirmar } from "../shell/confirmar.js";
import { moldura, vazio } from "../ui.js";
import { botao, buscar, enc, seguirAgente } from "./revisao/base.js";
import { classeLinha, resumoDiff } from "./revisao/regras.js";

function trecho(nome, arq, t, msg, recarregar) {
  const base = `/api/v1/agentes/${enc(nome)}/trechos/${enc(t.id)}`;
  const comentario = h("textarea", { class: "input", rows: "2", maxlength: "2000", "aria-label": "Comentário para o agente" });
  const form = h("form", { class: "diff__comentar", hidden: true }, comentario);
  form.append(
    botao("Enviar ao agente", msg, async () => {
      if (!comentario.value.trim()) return;
      await api(`${base}/comentar`, { method: "POST", body: { texto: comentario.value } });
      comentario.value = "";
      form.hidden = true;
      msg.textContent = "Comentário enviado: o agente recebe quando terminar a vez.";
    }, { classe: "btn btn--primary" }),
  );
  form.addEventListener("submit", (e) => e.preventDefault());
  const acoes = h(
    "div",
    { class: "diff__acoes" },
    botao(t.aceito ? "✓ aceito" : "Aceitar", msg, async () => {
      await api(`${base}/aceitar`, { method: "POST" });
      await recarregar();
    }, { titulo: "Só marca como revisado: não faz stage nem commit" }),
    botao("Rejeitar", msg, async () => {
      const ok = await confirmar({
        titulo: `Desfazer este trecho de ${arq.caminho}?`,
        aviso: "O agente fica pausado enquanto o Charles desfaz o trecho, e um checkpoint é gravado antes (dá para restaurar).",
        botao: "Rejeitar trecho",
        perigo: true,
      });
      if (!ok) return;
      const r = await api(`${base}/rejeitar`, { method: "POST" });
      msg.textContent = `Trecho desfeito. Checkpoint ${r.checkpoint.numero} gravado antes.`;
      await recarregar();
    }),
    botao("Comentar", msg, async () => {
      form.hidden = !form.hidden;
      if (!form.hidden) comentario.focus();
    }),
    botao("Por quê?", msg, async () => {
      await api(`/api/v1/agentes/${enc(nome)}/cabine/por-que`, { method: "POST", body: { trecho: t.id } });
      msg.textContent = "Pergunta enviada: a resposta chega no chat quando o agente terminar a vez.";
    }, { titulo: "Pergunta ao agente o motivo desta mudança (CAB-10)" }),
  );
  return h(
    "div",
    { class: `diff__trecho${t.aceito ? " diff__trecho--aceito" : ""}` },
    h("div", { class: "diff__cab" }, h("code", { text: t.cabecalho }), acoes),
    h("pre", { class: "diff__corpo" }, t.linhas.map((l) => h("span", { class: classeLinha(l), text: `${l}\n` }))),
    form,
  );
}

// Pedidos prontos (modelos fixos no servidor): viram mensagem comum ao agente.
const PEDIDOS = [
  ["alternativas", "Duas alternativas", "Pede duas abordagens com prós e contras antes de seguir (CAB-07)"],
  ["commit", "Mensagem de commit", "Pede uma sugestão de mensagem — sem commitar (CAB-15)"],
  ["aula", "Modo aula", "Pede que explique o porquê de cada mudança (CAB-18)"],
];

function pedidos(nome, msg) {
  const pergunta = h("input", { class: "input", maxlength: "1500", placeholder: "Pergunta rápida ao agente (não interrompe)", "aria-label": "Pergunta lateral" });
  const enviar = async (pedido, texto) => {
    await api(`/api/v1/agentes/${enc(nome)}/cabine/${pedido}`, { method: "POST", body: texto ? { texto } : {} });
    msg.textContent = "Enviado: chega ao agente quando ele terminar a vez.";
  };
  return h(
    "div",
    { class: "diff__pedidos" },
    ...PEDIDOS.map(([p, rotulo, titulo]) => botao(rotulo, msg, () => enviar(p), { titulo })),
    pergunta,
    botao("Perguntar", msg, async () => {
      if (!pergunta.value.trim()) return;
      await enviar("lateral", pergunta.value);
      pergunta.value = "";
    }),
  );
}

export default {
  id: "diff",
  titulo: "Diff por trecho",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const desenhar = async (nome) => {
      const d = await buscar(`/api/v1/agentes/${enc(nome)}/diff`, m.corpo);
      if (!d) return;
      m.meta.textContent = `${nome} · ${resumoDiff(d)}${d.cortado ? " · cortado" : ""}`;
      if (!d.arquivos.length) {
        m.corpo.replaceChildren(pedidos(nome, msg), msg, vazio("Nenhuma mudança na worktree deste agente."));
        return;
      }
      const recarregar = () => desenhar(nome);
      m.corpo.replaceChildren(
        pedidos(nome, msg),
        msg,
        ...d.arquivos.map((a) =>
          h(
            "details",
            { class: "diff__arquivo", open: true },
            h("summary", {}, h("code", { text: a.caminho }), a.novo ? " · novo" : "", a.apagado ? " · apagado" : "", a.binario ? " · binário" : ""),
            a.binario ? vazio("Arquivo binário: sem trechos.") : a.trechos.map((t) => trecho(nome, a, t, msg, recarregar)),
          ),
        ),
      );
    };
    seguirAgente(store, m.corpo, { desenhar });
    return m.sec;
  },
};

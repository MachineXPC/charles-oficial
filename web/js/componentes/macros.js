// OFI-14: macros do Daniel. "Gravar" liga o gravador; tudo que você executar pela paleta (Ctrl+K) ou
// por atalho entra como passo (menos PIN, pânico, bloquear e outra macro). "Parar e guardar" salva
// nas preferências (todas as janelas). Rodar grava a auditoria antes do 1º passo; cada passo segue
// pedindo o que já pedia. As macros também aparecem na paleta como "Macro: <nome>".
import { h } from "../dom.js";
import { executorAtual, gravadorDaPagina, comMacro, semMacro, PASSOS_MAX } from "../shell/macros.js";
import { gravar } from "../shell/preferencias.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { botao } from "./revisao/base.js";

export default {
  id: "macros",
  titulo: "Macros",
  fontes: ["preferencias"],
  montar(store) {
    const m = moldura({ id: "macros", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const lista = h("ul", { class: "rlist" });
    const estado = h("p", { class: "muted" });
    const nome = h("input", { class: "input", maxlength: "40", placeholder: "nome da macro", "aria-label": "Nome da macro" });
    const todas = () => store.dados.preferencias?.macros ?? [];
    const g = gravadorDaPagina;

    const linha = (mac) =>
      h(
        "li",
        {},
        h(
          "div",
          { class: "row" },
          h("strong", { text: mac.nome }),
          botao("Rodar", msg, async () => {
            const rodar = executorAtual();
            if (!rodar) throw new Error("Macros só rodam com o shell V3 carregado.");
            const r = await rodar(mac);
            msg.textContent = r.erro ?? `${r.feitos} passo(s) feito(s).`;
          }),
          botao("Apagar", msg, async () => {
            if (!window.confirm(`Apagar a macro “${mac.nome}”?`)) return;
            await gravar("macros", semMacro(todas(), mac.nome));
          }),
        ),
        h("p", { class: "mono muted", text: mac.passos.join(" → ") }),
      );

    const gravarBtn = botao("Gravar", msg, async () => {
      g.iniciar();
      pintarEstado();
      msg.textContent = "Gravando: use a paleta (Ctrl+K) ou os atalhos. Cliques nos painéis não entram.";
    });
    const pararBtn = botao(
      "Parar e guardar",
      msg,
      async () => {
        const passos = g.passos();
        const { lista: nova, erros } = comMacro(todas(), { nome: nome.value, passos });
        if (erros.length) throw new Error(erros.join(" "));
        g.parar();
        await gravar("macros", nova);
        nome.value = "";
        msg.textContent = "Macro guardada.";
        pintarEstado();
      },
      { classe: "btn" },
    );
    const descartarBtn = botao("Descartar", msg, async () => {
      g.parar();
      pintarEstado();
    });

    function pintarEstado() {
      const on = g.gravando();
      gravarBtn.hidden = on;
      pararBtn.hidden = !on;
      descartarBtn.hidden = !on;
      nome.hidden = !on;
      estado.textContent = on ? `Gravando — ${g.passos().length}/${PASSOS_MAX}: ${g.passos().join(" → ") || "nenhum passo ainda"}` : "";
    }
    // A paleta fecha depois de executar: repinta o estado no próximo foco da janela.
    const tick = () => g.gravando() && pintarEstado();
    document.addEventListener("keyup", tick);
    document.addEventListener("click", tick);

    const desenhar = () => {
      if (store.bloqueada) {
        g.parar(); // bloqueou no meio: a gravação não sobrevive ao bloqueio
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (!m.corpo.contains(lista)) m.corpo.replaceChildren(lista, h("div", { class: "row" }, gravarBtn, nome, pararBtn, descartarBtn), estado, msg);
      m.meta.textContent = `${todas().length}`;
      lista.replaceChildren(...(todas().length ? todas().map(linha) : [vazio("Nenhuma macro ainda. Grave uma sequência de ações da paleta.")]));
      pintarEstado();
    };
    store.on("me", desenhar);
    store.on("preferencias", desenhar);
    desenhar();
    return m.sec;
  },
};

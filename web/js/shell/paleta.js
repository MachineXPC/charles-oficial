// Paleta Ctrl+K (NUC-04): busca difusa sobre o registro de ações (+ agentes e visões, que o shell
// registra como ações). Mostra o atalho e se a ação pede PIN. Os recentes ficam no servidor.
import { h } from "../dom.js";
import { buscar, lembrar } from "./acoes.js";
import { gravar } from "./preferencias.js";

export function criarPaleta({ registro, sistema, store }) {
  const campo = h("input", {
    id: "paleta-busca",
    type: "search",
    autocomplete: "off",
    spellcheck: "false",
    placeholder: "Buscar ações, agentes, visões…",
    "aria-label": "Buscar ações",
    "aria-controls": "paleta-lista",
  });
  const lista = h("ul", { id: "paleta-lista", class: "paleta__lista", role: "listbox", "aria-label": "Resultados" });
  const dica = h("p", { class: "paleta__dica", text: "↑↓ escolher · Enter executar · Esc fechar" });
  const dialog = h("dialog", { class: "dialog paleta", id: "paleta", "aria-label": "Paleta de comandos" }, campo, lista, dica);
  document.body.append(dialog);

  let itens = [];
  let foco = 0;

  const recentes = () => store.dados.preferencias?.recentes ?? [];

  const desenhar = () => {
    itens = buscar(campo.value, registro.todas(), { sistema, recentes: recentes(), limite: 14 });
    foco = Math.min(foco, Math.max(0, itens.length - 1));
    lista.replaceChildren(
      ...(itens.length
        ? itens.map((a, i) =>
            h(
              "li",
              {
                role: "option",
                class: "paleta__item",
                id: `paleta-${i}`,
                "data-acao": a.id,
                "aria-selected": String(i === foco),
                on: { click: () => executar(a), mousemove: () => i !== foco && ((foco = i), marcar()) },
              },
              h("span", { class: "paleta__grupo", text: a.grupo ?? "" }),
              h("span", { class: "paleta__titulo", text: a.titulo }),
              a.exigePin ? h("span", { class: "pill pill--a", text: "PIN" }) : null,
              a.atalho ? h("kbd", { text: a.atalho }) : null,
            ),
          )
        : [h("li", { class: "empty", text: "Nada encontrado." })]),
    );
    marcar();
  };

  const marcar = () => {
    for (const [i, li] of [...lista.children].entries()) li.setAttribute("aria-selected", String(i === foco));
    campo.setAttribute("aria-activedescendant", itens.length ? `paleta-${foco}` : "");
    lista.children[foco]?.scrollIntoView?.({ block: "nearest" });
  };

  async function executar(acao) {
    dialog.close();
    if (!store.bloqueada) {
      const novos = lembrar(recentes(), acao.id);
      if (store.dados.preferencias) store.dados.preferencias.recentes = novos;
      gravar("recentes", novos).catch(() => {}); // lembrar é conveniência: falhar não atrapalha a ação
    }
    await registro.executar(acao.id);
  }

  campo.addEventListener("input", () => {
    foco = 0;
    desenhar();
  });
  campo.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!itens.length) return;
      foco = (foco + (e.key === "ArrowDown" ? 1 : itens.length - 1)) % itens.length;
      marcar();
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (itens[foco]) executar(itens[foco]);
    }
  });

  return {
    abrir() {
      if (dialog.open) return;
      campo.value = "";
      foco = 0;
      desenhar();
      dialog.showModal();
      campo.focus();
    },
    fechar: () => dialog.open && dialog.close(),
    aberta: () => dialog.open,
  };
}

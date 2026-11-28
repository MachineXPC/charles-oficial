// Tarefas (kanban) e Projetos (workspace) da V2 dentro da V3 — o mesmo código e os mesmos testes.
// A marcação da V2 está na página (index.html e uma cópia em tela.html, escondidas; um teste Node
// confere que as duas são iguais): o componente ADOTA essas duas seções em vez de reescrever o
// kanban (menos código novo = menos risco de perder função na virada). Sem a marcação (painel.html),
// aparece um aviso com o caminho.
import { $, h } from "../dom.js";
import { bindTaskForm, clearTasks, renderTasks } from "../panels/tasks.js";
import { abrirWorkspace, bindWorkspace, clearWorkspace } from "../panels/workspace.js";
import { moldura, veuBloqueado } from "../ui.js";

let ligado = false; // os binds da V2 usam ids fixos: uma vez por página

export default {
  id: "tarefas",
  titulo: "Tarefas e projetos",
  fontes: ["tasks"],
  montar(store) {
    const tarefas = $("v-tarefas")?.querySelector("section.panel");
    const projetos = $("v-projetos")?.querySelector("section.panel");
    if (!tarefas || !projetos) {
      const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
      m.corpo.append(
        h("p", { class: "empty", text: "Esta janela não tem o kanban. " }),
        h("a", { class: "btn btn--ghost", href: "/?ui=v2#tarefas", target: "_blank", rel: "noopener", text: "Abrir Tarefas" }),
      );
      return m.sec;
    }
    const veu = h("div", { class: "pbody", hidden: true }, veuBloqueado());
    const sec = h("section", { class: "v3-tarefas", "aria-label": this.titulo }, veu, tarefas, projetos);
    if (!ligado) {
      ligado = true;
      bindTaskForm(() => store.agendar("tasks", 0));
      bindWorkspace(
        () => store.agendar("tasks", 0),
        (err) => err?.status === 423 && store.lerMe(),
      );
    }
    store.on("tasks", (d) => (d && !store.bloqueada ? renderTasks(d) : clearTasks()));
    store.on("me", () => {
      const travada = Boolean(store.bloqueada);
      veu.hidden = !travada;
      tarefas.hidden = travada;
      projetos.hidden = travada;
      if (travada) {
        clearTasks();
        clearWorkspace();
      } else {
        abrirWorkspace();
      }
    });
    return sec;
  },
};

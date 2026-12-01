import { api } from "../api.js";
import { $, h } from "../dom.js";

const ORDER = ["someday", "next", "doing", "done"];
const LABEL = { someday: "Algum dia", next: "Próximo", doing: "Fazendo", done: "Feito" };
const LANES = ["doing", "next", "someday", "done"];
const PRIO = { urgent: "Urgente", high: "Alta", low: "Baixa" };
const DONE_PREVIEW = 5;
const FILTER_KEY = "charles.taskFilter";

let expandedDone = false;
let onChange = () => {};
let lastData = null;
let editing = null;
let filter = loadFilter();

function loadFilter() {
  try {
    return localStorage.getItem(FILTER_KEY) || null;
  } catch {
    return null; // armazenamento local indisponível: sem filtro lembrado
  }
}

function saveFilter(value) {
  try {
    if (value) localStorage.setItem(FILTER_KEY, value);
    else localStorage.removeItem(FILTER_KEY);
  } catch {
    // ignora: o filtro só não é lembrado
  }
}

function message(text) {
  $("task-msg").textContent = text ?? "";
}

async function act(fn) {
  message("");
  try {
    await fn();
  } catch (err) {
    message(err.message);
  }
  onChange();
}

const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

function dueTag(task) {
  if (!task.due_date) return null;
  const when = ddmm(task.due_date);
  switch (task.due_state) {
    case "overdue":
      return h("span", { class: "tag status-critical", text: `Atrasada · ${when}` });
    case "today":
      return h("span", { class: "tag status-warning", text: "Vence hoje" });
    case "soon":
      return h("span", { class: "tag tag--plain", text: `até ${when}` });
    default:
      return h("span", { class: "tag tag--plain", text: when });
  }
}

function moveButton(task, column, symbol) {
  return h("button", {
    class: "btn btn--icon btn--ghost",
    type: "button",
    title: `Mover para ${LABEL[column]}`,
    "aria-label": `Mover "${task.title}" para ${LABEL[column]}`,
    text: symbol,
    on: { click: () => act(() => api(`/api/v1/tasks/${task.id}/move`, { method: "POST", body: { column } })) },
  });
}

function taskRow(task) {
  const idx = ORDER.indexOf(task.column);
  const actions = h("div", { class: "task__actions" });
  if (idx > 0) actions.append(moveButton(task, ORDER[idx - 1], "◀"));
  if (idx < ORDER.length - 1) actions.append(moveButton(task, ORDER[idx + 1], ORDER[idx + 1] === "done" ? "✓" : "▶"));
  const del = h("button", {
    class: "btn btn--icon btn--ghost",
    type: "button",
    title: "Excluir",
    "aria-label": `Excluir "${task.title}"`,
    text: "✕",
  });
  let armed = null;
  del.addEventListener("click", () => {
    if (armed) {
      clearTimeout(armed);
      act(() => api(`/api/v1/tasks/${task.id}`, { method: "DELETE" }));
      return;
    }
    del.textContent = "Excluir?";
    armed = setTimeout(() => {
      del.textContent = "✕";
      armed = null;
    }, 3000);
  });
  actions.append(del);

  const meta = [
    PRIO[task.priority] ? h("span", { class: `prio prio--${task.priority}`, text: PRIO[task.priority] }) : null,
    task.project ? h("span", { class: "proj", text: task.project }) : null,
    task.subtasks?.total
      ? h("span", {
          class: "tag tag--plain",
          text: `☑ ${task.subtasks.done}/${task.subtasks.total}`,
          title: "Subtarefas concluídas (veja em Projetos)",
        })
      : null,
    dueTag(task),
  ].filter(Boolean);

  return h(
    "li",
    { class: `task${task.column === "done" ? " task--done" : ""}` },
    h(
      "div",
      { class: "task__body" },
      h("button", {
        class: "task__title linklike",
        type: "button",
        text: task.title,
        title: task.notes ? `${task.notes}\n\n(clique para editar)` : "Clique para editar",
        on: { click: () => openEditor(task) },
      }),
      meta.length ? h("div", { class: "task__meta" }, ...meta) : null,
    ),
    actions,
  );
}

function renderFilter(data) {
  const chip = (label, value, extra = "") =>
    h("button", {
      class: "chip",
      type: "button",
      "aria-pressed": String(filter === value),
      text: label + extra,
      on: {
        click: () => {
          filter = value;
          saveFilter(value);
          renderTasks(lastData);
        },
      },
    });
  const chips = [chip("Todos", null)];
  for (const p of data.projects) {
    chips.push(chip(p.name, p.name, ` · ${p.open}${p.overdue ? ` (${p.overdue} atrasada)` : ""}`));
  }
  $("project-filter").replaceChildren(...(data.projects.length ? chips : []));
  $("project-list").replaceChildren(...data.projects.map((p) => h("option", { value: p.name })));
}

export function renderTasks(data) {
  lastData = data;
  if (filter && !data.projects.some((p) => p.name === filter)) filter = null;
  const tasks = filter ? data.tasks.filter((t) => t.project === filter) : data.tasks;
  const doing = data.tasks.filter((t) => t.column === "doing").length;
  const overdue = data.overdue ? ` · ${data.overdue} atrasada${data.overdue > 1 ? "s" : ""}` : "";
  $("wip").textContent = `foco: ${doing}/${data.wip_limit}${overdue}`;
  renderFilter(data);

  const lanes = [];
  for (const column of LANES) {
    let items = tasks.filter((t) => t.column === column);
    const total = items.length;
    if (column === "done") {
      items = items.sort((a, b) => (b.completed_at ?? "").localeCompare(a.completed_at ?? ""));
      if (!expandedDone) items = items.slice(0, DONE_PREVIEW);
    }
    const head = h(
      "div",
      { class: "lane__head" },
      h("h3", { class: "lane__title", text: LABEL[column] }),
      h("span", { class: "lane__count", text: column === "doing" ? `${doing}/${data.wip_limit}` : String(total) }),
    );
    if (column === "done" && total > DONE_PREVIEW) {
      head.append(
        h("button", {
          class: "btn btn--small btn--ghost lane__toggle",
          type: "button",
          text: expandedDone ? "Mostrar menos" : `Ver todas (${total})`,
          on: {
            click: () => {
              expandedDone = !expandedDone;
              renderTasks(lastData);
            },
          },
        }),
      );
    }
    // Cada coluna do kanban é uma seção própria (na V2 elas ficam lado a lado).
    lanes.push(
      h(
        "section",
        { class: `lane lane--${column}` },
        head,
        h("ul", { class: "list", "aria-label": LABEL[column] }, items.length ? items.map(taskRow) : h("li", { class: "empty", text: "—" })),
      ),
    );
  }
  $("kanban").replaceChildren(...lanes);
}

// ------------------------------------------------------------ edição
function openEditor(task) {
  editing = task;
  $("edit-title").value = task.title;
  $("edit-notes").value = task.notes;
  $("edit-project").value = task.project ?? "";
  $("edit-due").value = task.due_date ?? "";
  $("edit-priority").value = task.priority;
  $("edit-msg").textContent = "";
  $("task-dialog").showModal();
  $("edit-title").focus();
}

function bindEditor() {
  $("edit-cancel").addEventListener("click", () => $("task-dialog").close());
  $("task-edit").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!editing) return;
    const title = $("edit-title").value.trim();
    if (!title) {
      $("edit-msg").textContent = "O título não pode ficar vazio.";
      return;
    }
    try {
      await api(`/api/v1/tasks/${editing.id}`, {
        method: "PATCH",
        body: {
          title,
          notes: $("edit-notes").value,
          priority: $("edit-priority").value,
          project: $("edit-project").value.trim() || null,
          due_date: $("edit-due").value || null,
        },
      });
      $("task-dialog").close();
      editing = null;
      onChange();
    } catch (err) {
      $("edit-msg").textContent = err.message;
    }
  });
}

export function bindTaskForm(changed) {
  onChange = changed;
  bindEditor();
  $("task-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const title = $("task-title").value.trim();
    if (!title) {
      message("Escreva o título da tarefa.");
      return;
    }
    act(async () => {
      await api("/api/v1/tasks", {
        method: "POST",
        body: {
          title,
          column: $("task-column").value,
          priority: $("task-priority").value,
          project: $("task-project").value.trim() || filter || null,
          due_date: $("task-due").value || null,
        },
      });
      $("task-title").value = "";
      $("task-due").value = "";
    });
  });
}

export function clearTasks() {
  $("kanban").replaceChildren();
  $("project-filter").replaceChildren();
  $("wip").textContent = "";
  $("task-msg").textContent = "";
  if ($("task-dialog").open) $("task-dialog").close();
  editing = null;
}

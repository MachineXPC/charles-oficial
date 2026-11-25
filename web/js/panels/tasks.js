import { api } from "../api.js";
import { $, h } from "../dom.js";

const ORDER = ["someday", "next", "doing", "done"];
const LABEL = { someday: "Algum dia", next: "Próximo", doing: "Fazendo", done: "Feito" };
const LANES = ["doing", "next", "someday", "done"];
const PRIO = { urgent: "Urgente", high: "Alta", low: "Baixa" };
const DONE_PREVIEW = 5;

let expandedDone = false;
let onChange = () => {};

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

function taskRow(task) {
  const idx = ORDER.indexOf(task.column);
  const actions = h("div", { class: "task__actions" });
  if (idx > 0) {
    actions.append(
      h("button", {
        class: "btn btn--icon btn--ghost",
        type: "button",
        title: `Mover para ${LABEL[ORDER[idx - 1]]}`,
        "aria-label": `Mover "${task.title}" para ${LABEL[ORDER[idx - 1]]}`,
        text: "◀",
        on: { click: () => act(() => api(`/api/v1/tasks/${task.id}/move`, { method: "POST", body: { column: ORDER[idx - 1] } })) },
      }),
    );
  }
  if (idx < ORDER.length - 1) {
    const next = ORDER[idx + 1];
    actions.append(
      h("button", {
        class: "btn btn--icon btn--ghost",
        type: "button",
        title: `Mover para ${LABEL[next]}`,
        "aria-label": `Mover "${task.title}" para ${LABEL[next]}`,
        text: next === "done" ? "✓" : "▶",
        on: { click: () => act(() => api(`/api/v1/tasks/${task.id}/move`, { method: "POST", body: { column: next } })) },
      }),
    );
  }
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

  return h(
    "li",
    { class: `task${task.column === "done" ? " task--done" : ""}` },
    PRIO[task.priority] ? h("span", { class: `prio prio--${task.priority}`, text: PRIO[task.priority] }) : null,
    h("span", { class: "task__title", text: task.title, title: task.notes || task.title }),
    actions,
  );
}

export function renderTasks(data) {
  const tasks = data.tasks;
  const doing = tasks.filter((t) => t.column === "doing").length;
  $("wip").textContent = `foco: ${doing}/${data.wip_limit} em andamento`;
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
      h("span", { class: "lane__count", text: column === "doing" ? `${total}/${data.wip_limit}` : String(total) }),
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
              renderTasks(data);
            },
          },
        }),
      );
    }
    lanes.push(head);
    lanes.push(
      h(
        "ul",
        { class: "list", "aria-label": LABEL[column] },
        items.length ? items.map(taskRow) : h("li", { class: "empty", text: "—" }),
      ),
    );
  }
  $("kanban").replaceChildren(...lanes);
}

export function bindTaskForm(changed) {
  onChange = changed;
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
        body: { title, column: $("task-column").value, priority: $("task-priority").value },
      });
      $("task-title").value = "";
    });
  });
}

export function clearTasks() {
  $("kanban").replaceChildren();
  $("wip").textContent = "";
  $("task-msg").textContent = "";
}

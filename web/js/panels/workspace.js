// Workspace: projetos, tarefas/subtarefas, cronograma, registros e atividade.
// Tudo que vem da API vira texto (h() nunca interpreta HTML); só links http(s) viram <a>.
import { api } from "../api.js";
import { $, h } from "../dom.js";
import { ago } from "../format.js";

const SELECTED_KEY = "charles.workspaceProject";
const STATUS = { active: "Ativo", paused: "Pausado", done: "Concluído", archived: "Arquivado" };
const STATUS_CLASS = { active: "status-ok", paused: "status-warning", done: "status-unknown", archived: "status-unknown" };
const COLUMN = { someday: "Algum dia", next: "Próximo", doing: "Fazendo", done: "Feito" };

const ws = {
  projects: [],
  kinds: [],
  selected: loadSelected(),
  detail: null,
  entries: [],
  kindFilter: null,
  open: { about: null, add: false }, // seções abertas sobrevivem ao redesenho
};
let onTasksChanged = () => {};
let onError = () => {};

function loadSelected() {
  try {
    return Number(localStorage.getItem(SELECTED_KEY)) || null;
  } catch {
    return null; // armazenamento local indisponível: só não lembra o projeto aberto
  }
}

function saveSelected(id) {
  try {
    if (id) localStorage.setItem(SELECTED_KEY, String(id));
    else localStorage.removeItem(SELECTED_KEY);
  } catch {
    // ignora
  }
}

function message(text) {
  $("ws-msg").textContent = text ?? "";
}

async function act(fn) {
  message("");
  try {
    await fn();
  } catch (err) {
    message(err.message);
    // Dado recusado (422 etc.): não redesenha, para não apagar o que foi digitado.
    if (![401, 404, 409, 423].includes(err.status)) return;
  }
  try {
    await refresh();
  } catch (err) {
    message(err.message);
    onError(err); // 401/423: o app volta ao login ou ao bloqueio
  }
}

const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
const kindLabel = (kind) => ws.kinds.find((k) => k.kind === kind)?.label ?? kind;
const statusOptions = (kind) => ws.kinds.find((k) => k.kind === kind)?.statuses ?? {};

function option(value, label, selected) {
  return h("option", { value, text: label, selected: selected ? "" : null });
}

function select(id, options, label) {
  return h("select", { id, "aria-label": label }, ...options);
}

function meter(label, done, total) {
  const value = total ? Math.round((100 * done) / total) : 0;
  return h(
    "div",
    { class: "meter" },
    h("span", { class: "meter__name", text: label }),
    h("span", { class: "meter__bar" }, h("span", { class: "meter__fill", vars: { "--v": `${value}%` } })),
    h("span", { class: "meter__value", text: total ? `${done}/${total}` : "—" }),
  );
}

// ------------------------------------------------------------ lista
function renderList() {
  const items = ws.projects.map((p) => {
    const pr = p.progress;
    const facts = [
      pr.percent == null ? "sem tarefas" : `${pr.percent}%`,
      pr.open_issues ? `${pr.open_issues} problema(s)` : null,
      pr.tasks_overdue ? `${pr.tasks_overdue} atrasada(s)` : null,
    ].filter(Boolean);
    return h(
      "li",
      {},
      h(
        "button",
        {
          class: "ws__item linklike",
          type: "button",
          "aria-current": p.id === ws.selected ? "true" : null,
          on: { click: () => select_(p.id) },
        },
        h("span", { class: "ws__item-name", text: p.name }),
        h("span", { class: `tag ${STATUS_CLASS[p.status]}`, text: STATUS[p.status] }),
        h("span", { class: "ws__item-meta", text: facts.join(" · ") }),
      ),
    );
  });
  $("ws-list").replaceChildren(...(items.length ? items : [h("li", { class: "empty", text: "Nenhum projeto ainda." })]));
}

async function select_(id) {
  ws.selected = id;
  ws.kindFilter = null;
  ws.open = { about: null, add: false };
  saveSelected(id);
  await act(async () => {});
}

// ------------------------------------------------------------ detalhe
function header(d) {
  const statusSelect = select(
    "ws-status",
    Object.entries(STATUS).map(([v, l]) => option(v, l, v === d.status)),
    "Situação do projeto",
  );
  statusSelect.addEventListener("change", () =>
    act(() => api(`/api/v1/projects/${d.id}`, { method: "PATCH", body: { status: statusSelect.value } })),
  );
  const pr = d.progress;
  return h(
    "div",
    { class: "ws__head" },
    h("h3", { class: "ws__name", text: d.name }),
    statusSelect,
    h(
      "div",
      { class: "meters ws__meters" },
      meter("Tarefas", pr.tasks_done, pr.tasks_total),
      meter("Subtar.", pr.subtasks_done, pr.subtasks_total),
      meter("Etapas", pr.milestones_done, pr.milestones_total),
    ),
    h("p", {
      class: "muted",
      text: [
        pr.open_issues ? `${pr.open_issues} problema(s) aberto(s)` : "nenhum problema aberto",
        pr.tasks_overdue ? `${pr.tasks_overdue} tarefa(s) atrasada(s)` : null,
        pr.last_activity_at ? `última atividade ${ago(pr.last_activity_at)}` : null,
      ]
        .filter(Boolean)
        .join(" · "),
    }),
  );
}

function about(d) {
  const field = (id, label, value, rows, max) =>
    h(
      "label",
      { class: "field" },
      h("span", { class: "field__label", text: label }),
      rows
        ? h("textarea", { id, rows, maxlength: max }, value)
        : h("input", { id, value: value ?? "", maxlength: max }),
    );
  const form = h(
    "form",
    { class: "form", novalidate: true },
    field("ws-f-name", "Nome", d.name, 0, 30),
    field("ws-f-description", "Descrição", d.description, 2, 1000),
    field("ws-f-objectives", "Objetivos (o que define “pronto”)", d.objectives, 4, 4000),
    field("ws-f-context", "Contexto (o que o Charles precisa saber antes de trabalhar aqui)", d.context, 5, 8000),
    field("ws-f-repo", "Repositório (link)", d.repo_url, 0, 300),
    h("div", { class: "dialog__actions" }, h("button", { class: "btn btn--small btn--primary", type: "submit", text: "Salvar" })),
  );
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    act(() =>
      api(`/api/v1/projects/${d.id}`, {
        method: "PATCH",
        body: {
          name: $("ws-f-name").value,
          description: $("ws-f-description").value,
          objectives: $("ws-f-objectives").value,
          context: $("ws-f-context").value,
          repo_url: $("ws-f-repo").value.trim() || null,
        },
      }),
    );
  });
  const open = ws.open.about ?? (!d.description && !d.objectives && !d.context);
  const box = h("details", { class: "ws__box", open: open ? "" : null }, h("summary", { text: "Sobre o projeto" }), form);
  box.addEventListener("toggle", () => {
    ws.open.about = box.open;
  });
  return box;
}

function toggleDone(task) {
  const column = task.column === "done" ? "next" : "done";
  return act(async () => {
    await api(`/api/v1/tasks/${task.id}/move`, { method: "POST", body: { column } });
    onTasksChanged();
  });
}

function taskItem(task) {
  const check = h("input", {
    type: "checkbox",
    checked: task.column === "done" ? "" : null,
    "aria-label": `Concluir "${task.title}"`,
    on: { change: () => toggleDone(task) },
  });
  const sub = task.subtasks.total ? ` · ${task.subtasks.done}/${task.subtasks.total} subtarefas` : "";
  const due = task.due_date ? ` · prazo ${ddmm(task.due_date)}${task.due_state === "overdue" ? " (atrasada)" : ""}` : "";
  const children = task.items?.length
    ? h(
        "ul",
        { class: "ws__subtasks" },
        ...task.items.map((s) =>
          h(
            "li",
            { class: s.column === "done" ? "is-done" : "" },
            h(
              "label",
              { class: "check" },
              h("input", {
                type: "checkbox",
                checked: s.column === "done" ? "" : null,
                on: { change: () => toggleDone(s) },
              }),
              h("span", { text: s.title }),
            ),
          ),
        ),
      )
    : null;
  return h(
    "li",
    { class: `ws__task${task.column === "done" ? " is-done" : ""}` },
    h(
      "label",
      { class: "check" },
      check,
      h("span", {}, h("b", { text: task.title }), h("span", { class: "muted", text: ` · ${COLUMN[task.column]}${sub}${due}` })),
    ),
    children,
  );
}

function tasksBox(d) {
  const parentSelect = select(
    "ws-task-parent",
    [option("", "tarefa principal", true), ...d.tasks.map((t) => option(String(t.id), `subtarefa de: ${t.title.slice(0, 40)}`))],
    "Tipo da tarefa",
  );
  const form = h(
    "form",
    { class: "ws__inline", novalidate: true },
    h("input", { id: "ws-task-title", maxlength: 200, placeholder: "Nova tarefa neste projeto…", "aria-label": "Título da tarefa" }),
    parentSelect,
    h("button", { class: "btn btn--small", type: "submit", text: "Adicionar" }),
  );
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const title = $("ws-task-title").value.trim();
    if (!title) return message("Escreva o título da tarefa.");
    const parent = Number(parentSelect.value) || null;
    act(async () => {
      await api("/api/v1/tasks", {
        method: "POST",
        body: parent ? { title, parent_id: parent } : { title, project: d.name },
      });
      onTasksChanged();
    });
  });
  const open = d.tasks.filter((t) => t.column !== "done");
  const done = d.tasks.filter((t) => t.column === "done");
  return h(
    "section",
    { class: "ws__box" },
    h("h4", { class: "subtitle", text: `Tarefas (${open.length} abertas)` }),
    form,
    h("ul", { class: "ws__tasks" }, ...[...open, ...done].map(taskItem)),
  );
}

function timeline(d) {
  const items = [
    ...ws.entries
      .filter((e) => e.kind === "milestone" && e.happens_on)
      .map((e) => ({ day: e.happens_on, text: `Etapa: ${e.title}`, state: e.status_label, done: e.status === "done" })),
    ...d.tasks
      .filter((t) => t.due_date)
      .map((t) => ({ day: t.due_date, text: `Tarefa: ${t.title}`, state: COLUMN[t.column], done: t.column === "done" })),
  ].sort((a, b) => a.day.localeCompare(b.day));
  if (!items.length) return null;
  return h(
    "section",
    { class: "ws__box" },
    h("h4", { class: "subtitle", text: "Cronograma" }),
    h(
      "ol",
      { class: "ws__timeline" },
      ...items.map((i) =>
        h(
          "li",
          { class: `${i.done ? "is-done" : ""}${!i.done && i.day < d.today ? " is-late" : ""}` },
          h("time", { datetime: i.day, text: ddmm(i.day) }),
          h("span", { text: i.text }),
          h("span", { class: "muted", text: i.state }),
        ),
      ),
    ),
  );
}

function entryItem(e) {
  const statuses = statusOptions(e.kind);
  const statusSelect = select(
    `ws-entry-status-${e.id}`,
    Object.entries(statuses).map(([v, l]) => option(v, l, v === e.status)),
    `Situação de "${e.title}"`,
  );
  statusSelect.addEventListener("change", () =>
    act(() => api(`/api/v1/entries/${e.id}`, { method: "PATCH", body: { status: statusSelect.value } })),
  );
  const del = h("button", { class: "btn btn--icon btn--ghost", type: "button", text: "✕", "aria-label": `Apagar "${e.title}"` });
  let armed = null;
  del.addEventListener("click", () => {
    if (armed) {
      clearTimeout(armed);
      act(() => api(`/api/v1/entries/${e.id}`, { method: "DELETE" }));
      return;
    }
    del.textContent = "Apagar?";
    armed = setTimeout(() => {
      del.textContent = "✕";
      armed = null;
    }, 3000);
  });
  const link = e.url
    ? /^https?:\/\//i.test(e.url)
      ? h("a", { href: e.url, target: "_blank", rel: "noopener noreferrer", text: e.url })
      : h("code", { class: "mono", text: e.url })
    : null;
  const meta = [
    `#${e.id}`,
    e.happens_on ? ddmm(e.happens_on) : null,
    e.parent_id ? `ligado a #${e.parent_id}` : null,
    `${e.author} · ${ago(e.updated_at)}`,
  ].filter(Boolean);
  return h(
    "li",
    { class: "ws__entry" },
    h(
      "div",
      { class: "ws__entry-head" },
      h("span", { class: "tag tag--plain", text: e.kind_label }),
      h("b", { class: "ws__entry-title", text: e.title }),
      statusSelect,
      del,
    ),
    h("p", { class: "muted", text: meta.join(" · ") }),
    link,
    e.body ? h("details", {}, h("summary", { text: "Texto" }), h("p", { class: "ws__body", text: e.body })) : null,
  );
}

function addBox(form) {
  const box = h("details", { class: "ws__add", open: ws.open.add ? "" : null }, h("summary", { text: "Novo registro" }), form);
  box.addEventListener("toggle", () => {
    ws.open.add = box.open;
  });
  return box;
}

function entriesBox(d) {
  const counts = d.entry_counts;
  const chip = (label, value) =>
    h("button", {
      class: "chip",
      type: "button",
      "aria-pressed": String(ws.kindFilter === value),
      text: label,
      on: {
        click: () => {
          ws.kindFilter = value;
          renderDetail();
        },
      },
    });
  const chips = [chip("Todos", null), ...ws.kinds.filter((k) => counts[k.kind]).map((k) => chip(`${k.label} · ${counts[k.kind]}`, k.kind))];

  const kindSelect = select("ws-entry-kind", ws.kinds.map((k) => option(k.kind, k.label, k.kind === "note")), "Tipo do registro");
  const statusSelect = select("ws-entry-status", [], "Situação do registro");
  const fillStatuses = () =>
    statusSelect.replaceChildren(...Object.entries(statusOptions(kindSelect.value)).map(([v, l]) => option(v, l, v === "open")));
  kindSelect.addEventListener("change", fillStatuses);
  fillStatuses();
  const form = h(
    "form",
    { class: "form ws__entry-form", novalidate: true },
    h("div", { class: "ws__inline" }, kindSelect, h("input", { id: "ws-entry-title", maxlength: 200, placeholder: "Título…", "aria-label": "Título do registro" }), statusSelect),
    h(
      "div",
      { class: "ws__inline" },
      h("input", { id: "ws-entry-date", type: "date", "aria-label": "Data (etapas e experimentos)" }),
      h("input", { id: "ws-entry-url", maxlength: 500, placeholder: "Link https://… ou caminho /…", "aria-label": "Link ou caminho" }),
    ),
    h("textarea", { id: "ws-entry-body", rows: 3, maxlength: 20000, placeholder: "Texto (decisão: o quê e por quê; resultado: o que aconteceu)…", "aria-label": "Texto do registro" }),
    h("div", { class: "dialog__actions" }, h("button", { class: "btn btn--small btn--primary", type: "submit", text: "Registrar" })),
  );
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const title = $("ws-entry-title").value.trim();
    if (!title) return message("Escreva o título do registro.");
    act(() =>
      api(`/api/v1/projects/${d.id}/entries`, {
        method: "POST",
        body: {
          kind: kindSelect.value,
          title,
          status: statusSelect.value,
          body: $("ws-entry-body").value,
          url: $("ws-entry-url").value.trim() || null,
          happens_on: $("ws-entry-date").value || null,
        },
      }),
    );
  });
  const shown = ws.kindFilter ? ws.entries.filter((e) => e.kind === ws.kindFilter) : ws.entries;
  return h(
    "section",
    { class: "ws__box" },
    h("h4", { class: "subtitle", text: "Registros (documentação, decisões, pesquisas, laboratório, problemas)" }),
    addBox(form),
    h("div", { class: "chips", role: "toolbar", "aria-label": "Filtrar registros por tipo" }, ...chips),
    h("ul", { class: "ws__entries" }, ...(shown.length ? shown.map(entryItem) : [h("li", { class: "empty", text: "Nenhum registro." })])),
  );
}

function activityBox(d) {
  if (!d.activity.length) return null;
  return h(
    "section",
    { class: "ws__box" },
    h("h4", { class: "subtitle", text: "Atividade recente" }),
    h(
      "ul",
      { class: "list list--compact" },
      ...d.activity.map((a) =>
        h(
          "li",
          {},
          h("span", { class: "list__main", text: `${a.actor} ${a.action_label}: ${a.detail}` }),
          h("span", { class: "list__time", text: ago(a.at) }),
        ),
      ),
    ),
  );
}

function renderDetail() {
  const d = ws.detail;
  if (!d) {
    $("ws-detail").replaceChildren(h("p", { class: "muted", text: "Escolha um projeto à esquerda ou crie um novo." }));
    return;
  }
  $("ws-detail").replaceChildren(
    ...[header(d), about(d), tasksBox(d), timeline(d), entriesBox(d), activityBox(d)].filter(Boolean),
  );
}

// ------------------------------------------------------------ dados
async function refresh() {
  const archived = $("ws-show-archived").checked;
  const data = await api(`/api/v1/projects${archived ? "?include_archived=true" : ""}`);
  ws.projects = data.projects;
  ws.kinds = data.entry_kinds;
  ws.detail = null;
  ws.entries = [];
  if (ws.selected) {
    try {
      const [detail, entries] = await Promise.all([
        api(`/api/v1/projects/${ws.selected}`),
        api(`/api/v1/projects/${ws.selected}/entries?limit=200`),
      ]);
      ws.detail = detail;
      ws.entries = entries.entries;
    } catch (err) {
      if (err.status !== 404) throw err;
      ws.selected = null; // o projeto lembrado não existe mais
      saveSelected(null);
    }
  }
  renderList();
  renderDetail();
}

async function open() {
  message("");
  $("projects-dialog").showModal();
  await act(async () => {});
}

export function bindWorkspace(tasksChanged, errorHandler) {
  onTasksChanged = tasksChanged;
  onError = errorHandler;
  $("btn-projects").addEventListener("click", open);
  $("projects-close").addEventListener("click", () => $("projects-dialog").close());
  $("ws-show-archived").addEventListener("change", () => act(async () => {}));
  $("ws-new").addEventListener("submit", (e) => {
    e.preventDefault();
    const name = $("ws-new-name").value.trim();
    if (!name) return message("Dê um nome ao projeto.");
    act(async () => {
      const project = await api("/api/v1/projects", { method: "POST", body: { name } });
      $("ws-new-name").value = "";
      ws.selected = project.id;
      saveSelected(project.id);
    });
  });
}

// Bloqueio de tela: fecha e apaga da página tudo que é do Workspace.
export function clearWorkspace() {
  if ($("projects-dialog").open) $("projects-dialog").close();
  $("ws-list").replaceChildren();
  $("ws-detail").replaceChildren();
  message("");
  ws.projects = [];
  ws.detail = null;
  ws.entries = [];
}

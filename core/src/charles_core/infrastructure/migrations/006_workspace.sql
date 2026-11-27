-- Workspace: projetos genéricos, registros (documentação, decisões, pesquisas, experimentos...),
-- subtarefas e histórico de atividade. Só ADICIONA tabelas e colunas: nenhum dado é apagado.
-- Os tipos e situações dos registros são validados no domínio (domain/projects.py), não por CHECK:
-- assim um tipo novo não exige reconstruir a tabela.
CREATE TABLE projects (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(name) BETWEEN 1 AND 30),
    description TEXT NOT NULL DEFAULT '' CHECK (length(description) <= 1000),
    objectives  TEXT NOT NULL DEFAULT '' CHECK (length(objectives) <= 4000),
    context     TEXT NOT NULL DEFAULT '' CHECK (length(context) <= 8000),
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'done', 'archived')),
    repo_url    TEXT CHECK (repo_url IS NULL OR length(repo_url) <= 300),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- Cada rótulo de projeto que já existia nas tarefas vira um projeto. Rótulos que só diferem em
-- maiúsculas/minúsculas (ex.: "ADS" e "ads") viram um projeto só (vence o mais antigo).
INSERT OR IGNORE INTO projects (name, created_at, updated_at)
    SELECT project, MIN(created_at), MAX(updated_at) FROM tasks
    WHERE project IS NOT NULL GROUP BY project ORDER BY MIN(created_at);

ALTER TABLE tasks ADD COLUMN project_id INTEGER REFERENCES projects(id) ON DELETE RESTRICT;
ALTER TABLE tasks ADD COLUMN parent_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE;

-- name tem COLLATE NOCASE: "ads" encontra o projeto "ADS".
UPDATE tasks SET project_id = (SELECT p.id FROM projects p WHERE p.name = tasks.project)
    WHERE project IS NOT NULL;
-- A coluna antiga (texto) continua espelhando o nome do projeto: permite voltar à versão anterior
-- do Core sem perder o rótulo das tarefas.
UPDATE tasks SET project = (SELECT p.name FROM projects p WHERE p.id = tasks.project_id)
    WHERE project_id IS NOT NULL;

CREATE INDEX tasks_project_id ON tasks(project_id);
CREATE INDEX tasks_parent ON tasks(parent_id);

CREATE TABLE project_entries (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 20),
    title       TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    body        TEXT NOT NULL DEFAULT '' CHECK (length(body) <= 20000),
    status      TEXT NOT NULL CHECK (length(status) BETWEEN 1 AND 20),
    url         TEXT CHECK (url IS NULL OR length(url) <= 500),
    happens_on  TEXT CHECK (happens_on IS NULL OR length(happens_on) = 10),
    parent_id   INTEGER REFERENCES project_entries(id) ON DELETE SET NULL,
    author      TEXT NOT NULL CHECK (length(author) BETWEEN 1 AND 60),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX project_entries_project ON project_entries(project_id, kind, updated_at);

CREATE TABLE project_activity (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    at          TEXT NOT NULL,
    actor       TEXT NOT NULL CHECK (length(actor) BETWEEN 1 AND 60),
    action      TEXT NOT NULL CHECK (length(action) BETWEEN 1 AND 40),
    detail      TEXT NOT NULL DEFAULT '' CHECK (length(detail) <= 300)
);
CREATE INDEX project_activity_project ON project_activity(project_id, id)

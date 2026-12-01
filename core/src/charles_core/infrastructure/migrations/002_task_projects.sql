ALTER TABLE tasks ADD COLUMN project TEXT CHECK (project IS NULL OR length(project) BETWEEN 1 AND 30);
ALTER TABLE tasks ADD COLUMN due_date TEXT;
CREATE INDEX tasks_project ON tasks(project);
CREATE INDEX tasks_due ON tasks(due_date)

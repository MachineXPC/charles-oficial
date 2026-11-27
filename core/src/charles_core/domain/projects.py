"""Workspace: projetos genéricos e seus registros.

Nada aqui é específico de um tipo de projeto (computador ternário, IA, rede...): um projeto é um
espaço com contexto, objetivos, tarefas e registros tipados. Tipos novos de registro entram só
nesta lista (o banco não restringe o tipo), sem migração."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum, StrEnum
from urllib.parse import urlsplit

from .errors import ValidationFailedError
from .tasks import clean_project

DESCRIPTION_MAX = 1000
OBJECTIVES_MAX = 4000
CONTEXT_MAX = 8000
ENTRY_TITLE_MAX = 200
ENTRY_BODY_MAX = 20000
URL_MAX = 500
REPO_URL_MAX = 300
ACTOR_MAX = 60
ACTIVITY_DETAIL_MAX = 300
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE = re.compile(r"\s+")


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    DONE = "done"
    ARCHIVED = "archived"


PROJECT_STATUS_LABEL = {
    ProjectStatus.ACTIVE: "ativo",
    ProjectStatus.PAUSED: "pausado",
    ProjectStatus.DONE: "concluído",
    ProjectStatus.ARCHIVED: "arquivado",
}


class EntryKind(StrEnum):
    NOTE = "note"  # documentação, anotações
    DECISION = "decision"  # histórico de decisões (o quê, por quê, resultado)
    RESEARCH = "research"  # pesquisas realizadas
    REFERENCE = "reference"  # referências externas, links, caminhos de arquivos
    HYPOTHESIS = "hypothesis"  # laboratório: o que se quer provar
    EXPERIMENT = "experiment"  # laboratório: como testar
    RESULT = "result"  # laboratório: o que aconteceu
    ISSUE = "issue"  # problemas conhecidos
    MILESTONE = "milestone"  # etapas de desenvolvimento / cronograma
    IDEA = "idea"  # ideias para depois


ENTRY_KIND_LABEL = {
    EntryKind.NOTE: "Anotação",
    EntryKind.DECISION: "Decisão",
    EntryKind.RESEARCH: "Pesquisa",
    EntryKind.REFERENCE: "Referência",
    EntryKind.HYPOTHESIS: "Hipótese",
    EntryKind.EXPERIMENT: "Experimento",
    EntryKind.RESULT: "Resultado",
    EntryKind.ISSUE: "Problema",
    EntryKind.MILESTONE: "Etapa",
    EntryKind.IDEA: "Ideia",
}


class EntryStatus(StrEnum):
    """Quatro estados universais; cada tipo dá a eles um nome que faz sentido (ENTRY_STATUS_LABEL)."""

    OPEN = "open"
    ACTIVE = "active"
    DONE = "done"
    DROPPED = "dropped"


_GENERIC_STATUS = {
    EntryStatus.OPEN: "aberto",
    EntryStatus.ACTIVE: "em andamento",
    EntryStatus.DONE: "concluído",
    EntryStatus.DROPPED: "descartado",
}
_STATUS_BY_KIND: dict[EntryKind, dict[EntryStatus, str]] = {
    EntryKind.ISSUE: {
        EntryStatus.OPEN: "aberto",
        EntryStatus.ACTIVE: "investigando",
        EntryStatus.DONE: "resolvido",
        EntryStatus.DROPPED: "descartado",
    },
    EntryKind.DECISION: {
        EntryStatus.OPEN: "proposta",
        EntryStatus.ACTIVE: "em teste",
        EntryStatus.DONE: "aceita",
        EntryStatus.DROPPED: "rejeitada/substituída",
    },
    EntryKind.HYPOTHESIS: {
        EntryStatus.OPEN: "a testar",
        EntryStatus.ACTIVE: "testando",
        EntryStatus.DONE: "confirmada",
        EntryStatus.DROPPED: "refutada",
    },
    EntryKind.EXPERIMENT: {
        EntryStatus.OPEN: "planejado",
        EntryStatus.ACTIVE: "rodando",
        EntryStatus.DONE: "concluído",
        EntryStatus.DROPPED: "cancelado",
    },
    EntryKind.MILESTONE: {
        EntryStatus.OPEN: "planejada",
        EntryStatus.ACTIVE: "em andamento",
        EntryStatus.DONE: "concluída",
        EntryStatus.DROPPED: "cancelada",
    },
}


def entry_status_label(kind: EntryKind, status: EntryStatus) -> str:
    return _STATUS_BY_KIND.get(kind, _GENERIC_STATUS)[status]


class _Unset(Enum):
    UNSET = "unset"


UNSET = _Unset.UNSET  # "não mexer neste campo" (None significa "apagar")


@dataclass(frozen=True, slots=True)
class Project:
    id: int
    name: str
    description: str
    objectives: str
    context: str
    status: ProjectStatus
    repo_url: str | None
    created_at: datetime
    updated_at: datetime

    @property
    def accepts_work(self) -> bool:
        """Projeto arquivado fica congelado: reative antes de criar tarefas ou registros."""
        return self.status is not ProjectStatus.ARCHIVED


@dataclass(frozen=True, slots=True)
class ProjectDraft:
    name: str
    description: str = ""
    objectives: str = ""
    context: str = ""
    repo_url: str | None = None


@dataclass(frozen=True, slots=True)
class ProjectPatch:
    name: str | None = None
    description: str | None = None
    objectives: str | None = None
    context: str | None = None
    status: ProjectStatus | None = None
    repo_url: str | _Unset | None = UNSET


@dataclass(frozen=True, slots=True)
class Entry:
    id: int
    project_id: int
    kind: EntryKind
    title: str
    body: str
    status: EntryStatus
    url: str | None
    happens_on: date | None
    parent_id: int | None
    author: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class EntryDraft:
    kind: EntryKind
    title: str
    body: str = ""
    status: EntryStatus = EntryStatus.OPEN
    url: str | None = None
    happens_on: date | None = None
    parent_id: int | None = None


@dataclass(frozen=True, slots=True)
class EntryPatch:
    title: str | None = None
    body: str | None = None
    status: EntryStatus | None = None
    url: str | _Unset | None = UNSET
    happens_on: date | _Unset | None = UNSET


@dataclass(frozen=True, slots=True)
class Activity:
    id: int
    project_id: int
    at: datetime
    actor: str
    action: str
    detail: str


# ------------------------------------------------------------------ validação
def clean_project_name(raw: str) -> str:
    name = clean_project(raw)  # mesmas regras do rótulo de projeto das tarefas (compatível)
    if name is None:
        raise ValidationFailedError("O nome do projeto não pode ficar vazio.")
    return name


def clean_text(raw: str, limit: int, label: str) -> str:
    text = _CONTROL_CHARS.sub("", raw).strip()
    if len(text) > limit:
        raise ValidationFailedError(f"{label}: no máximo {limit} caracteres.")
    return text


def clean_line(raw: str, limit: int, label: str) -> str:
    """Texto de uma linha (títulos): espaços repetidos viram um, sem caracteres de controle."""
    text = _WHITESPACE.sub(" ", _CONTROL_CHARS.sub("", raw)).strip()
    if not text:
        raise ValidationFailedError(f"{label} não pode ficar vazio.")
    if len(text) > limit:
        raise ValidationFailedError(f"{label}: no máximo {limit} caracteres.")
    return text


def clean_url(raw: str | None, limit: int = URL_MAX) -> str | None:
    """Link (http/https) ou caminho de arquivo. Recusa javascript:, data: e afins — o painel
    transforma http(s) em link clicável, e um esquema perigoso viraria XSS."""
    if raw is None:
        return None
    value = _CONTROL_CHARS.sub("", raw).strip()
    if not value:
        return None
    if len(value) > limit:
        raise ValidationFailedError(f"Link: no máximo {limit} caracteres.")
    if any(c.isspace() for c in value):
        raise ValidationFailedError("Link ou caminho não pode ter espaços (use %20).")
    scheme = urlsplit(value).scheme.lower()
    if scheme in ("http", "https"):
        if not urlsplit(value).netloc:
            raise ValidationFailedError("Link incompleto.")
        return value
    if value.startswith(("/", "~/", "./")):
        return value  # caminho de arquivo (só texto: o Core não abre arquivos)
    raise ValidationFailedError("Use um link http(s):// ou um caminho de arquivo (/..., ~/..., ./...).")


def clean_actor(raw: str) -> str:
    actor = _WHITESPACE.sub(" ", _CONTROL_CHARS.sub("", raw)).strip()[:ACTOR_MAX]
    return actor or "desconhecido"


def validate_entry_date(day: date | None, today: date) -> date | None:
    if day is not None and not (date(today.year - 50, 1, 1) <= day <= date(today.year + 20, 12, 31)):
        raise ValidationFailedError("Data fora do intervalo aceitável.")
    return day


def ensure_accepts_work(project: Project) -> None:
    if not project.accepts_work:
        raise ValidationFailedError(f"O projeto '{project.name}' está arquivado. Reative-o antes de adicionar algo.")


@dataclass(frozen=True, slots=True)
class Progress:
    """Indicadores calculados (nunca digitados à mão)."""

    tasks_total: int
    tasks_done: int
    tasks_doing: int
    tasks_overdue: int
    subtasks_total: int
    subtasks_done: int
    milestones_total: int
    milestones_done: int
    open_issues: int
    entries_total: int
    last_activity_at: datetime | None

    @property
    def percent(self) -> int | None:
        """% das tarefas principais concluídas (subtarefas contam à parte). None = projeto sem tarefas."""
        if self.tasks_total == 0:
            return None
        return round(100 * self.tasks_done / self.tasks_total)


_ACTION_LABEL = {
    "project_created": "criou o projeto",
    "project_updated": "editou",
    "project_renamed": "renomeou",
    "project_activated": "reativou",
    "project_paused": "pausou",
    "project_done": "concluiu o projeto",
    "project_archived": "arquivou",
    "task_created": "criou a tarefa",
    "subtask_created": "criou a subtarefa",
    "task_updated": "editou a tarefa",
    "task_moved": "moveu a tarefa",
    "task_done": "concluiu a tarefa",
    "task_deleted": "apagou a tarefa",
}
_ENTRY_VERB = {"added": "registrou", "updated": "atualizou", "deleted": "apagou"}


def activity_label(action: str) -> str:
    """Texto curto em português para o histórico ("registrou decisão", "concluiu a tarefa")."""
    if action in _ACTION_LABEL:
        return _ACTION_LABEL[action]
    kind, _, verb = action.rpartition("_")
    try:
        return f"{_ENTRY_VERB[verb]} {ENTRY_KIND_LABEL[EntryKind(kind)].lower()}"
    except (KeyError, ValueError):
        return action

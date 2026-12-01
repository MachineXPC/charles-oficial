"""Formatos de entrada validados. extra='forbid' recusa campos inesperados."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..domain.agentes import Escolha, Modo, TipoEvento
from ..domain.projects import (
    CONTEXT_MAX,
    DESCRIPTION_MAX,
    ENTRY_BODY_MAX,
    ENTRY_TITLE_MAX,
    OBJECTIVES_MAX,
    REPO_URL_MAX,
    URL_MAX,
    EntryKind,
    EntryStatus,
    ProjectStatus,
)
from ..domain.tasks import NOTES_MAX, PROJECT_MAX, TITLE_MAX, Column, Priority


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=4096)


class LoginRequest(_In):
    username: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=256)]
    kiosk: bool = False


class TotpRequest(_In):
    challenge: Annotated[str, Field(min_length=10, max_length=100)]
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class UnlockRequest(_In):
    secret: Annotated[str, Field(min_length=1, max_length=256)]


class TaskCreateRequest(_In):
    title: Annotated[str, Field(min_length=1, max_length=TITLE_MAX * 2)]
    notes: Annotated[str, Field(max_length=NOTES_MAX * 2)] = ""
    column: Column = Column.NEXT
    priority: Priority = Priority.NORMAL
    project: Annotated[str | None, Field(max_length=PROJECT_MAX * 2)] = None
    due_date: date | None = None
    parent_id: Annotated[int | None, Field(ge=1, le=2**31)] = None  # cria como subtarefa desta tarefa


class TaskUpdateRequest(_In):
    """Campos ausentes não mudam; project/due_date = null apagam o valor."""

    title: Annotated[str | None, Field(min_length=1, max_length=TITLE_MAX * 2)] = None
    notes: Annotated[str | None, Field(max_length=NOTES_MAX * 2)] = None
    priority: Priority | None = None
    project: Annotated[str | None, Field(max_length=PROJECT_MAX * 2)] = None
    due_date: date | None = None


class TaskMoveRequest(_In):
    column: Column


# ------------------------------------------------------------------ agentes (hook → Core)
class PassoRequest(_In):
    texto: Annotated[str, Field(min_length=1, max_length=400)]
    estado: Annotated[str, Field(pattern=r"^[a-z_]{1,20}$")]


class EventoAgenteRequest(_In):
    """O que o hook do Claude Code manda (scripts/agentes/charles_hook.py). Os textos são limpos
    e cortados no Core (segredos escondidos) antes de gravar ou mostrar."""

    agente: Annotated[str, Field(min_length=1, max_length=40)]
    sessao: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    tipo: TipoEvento
    ferramenta: Annotated[str | None, Field(pattern=r"^[A-Za-z0-9_.:-]{1,64}$")] = None
    resumo: Annotated[str | None, Field(max_length=2000)] = None
    detalhe: Annotated[str | None, Field(max_length=8000)] = None
    worktree: Annotated[str | None, Field(max_length=1000)] = None
    branch: Annotated[str | None, Field(max_length=300)] = None
    modo_permissao: Annotated[str | None, Field(pattern=r"^[A-Za-z]{1,30}$")] = None
    chave: Annotated[str | None, Field(pattern=r"^[0-9a-f]{16,64}$")] = None
    plano: Annotated[list[PassoRequest] | None, Field(max_length=100)] = None
    opcoes: Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]], Field(max_length=20)] = []


class _LongIn(BaseModel):
    """Textos longos (contexto, registros): o limite de cada campo vem do domínio."""

    model_config = ConfigDict(extra="forbid", str_max_length=ENTRY_BODY_MAX * 2)


class ProjectCreateRequest(_LongIn):
    name: Annotated[str, Field(min_length=1, max_length=PROJECT_MAX * 2)]
    description: Annotated[str, Field(max_length=DESCRIPTION_MAX * 2)] = ""
    objectives: Annotated[str, Field(max_length=OBJECTIVES_MAX * 2)] = ""
    context: Annotated[str, Field(max_length=CONTEXT_MAX * 2)] = ""
    repo_url: Annotated[str | None, Field(max_length=REPO_URL_MAX * 2)] = None


class ProjectUpdateRequest(_LongIn):
    """Campos ausentes não mudam; repo_url = null apaga o link."""

    name: Annotated[str | None, Field(min_length=1, max_length=PROJECT_MAX * 2)] = None
    description: Annotated[str | None, Field(max_length=DESCRIPTION_MAX * 2)] = None
    objectives: Annotated[str | None, Field(max_length=OBJECTIVES_MAX * 2)] = None
    context: Annotated[str | None, Field(max_length=CONTEXT_MAX * 2)] = None
    status: ProjectStatus | None = None
    repo_url: Annotated[str | None, Field(max_length=REPO_URL_MAX * 2)] = None


class EntryCreateRequest(_LongIn):
    kind: EntryKind
    title: Annotated[str, Field(min_length=1, max_length=ENTRY_TITLE_MAX * 2)]
    body: Annotated[str, Field(max_length=ENTRY_BODY_MAX * 2)] = ""
    status: EntryStatus = EntryStatus.OPEN
    url: Annotated[str | None, Field(max_length=URL_MAX * 2)] = None
    happens_on: date | None = None
    parent_id: Annotated[int | None, Field(ge=1, le=2**31)] = None


class EntryUpdateRequest(_LongIn):
    """Campos ausentes não mudam; url/happens_on = null apagam o valor."""

    title: Annotated[str | None, Field(min_length=1, max_length=ENTRY_TITLE_MAX * 2)] = None
    body: Annotated[str | None, Field(max_length=ENTRY_BODY_MAX * 2)] = None
    status: EntryStatus | None = None
    url: Annotated[str | None, Field(max_length=URL_MAX * 2)] = None
    happens_on: date | None = None


# ------------------------------------------------------------------ agentes (painel → Core, etapa 2)
class DecidirRequest(_In):
    """Aprovar/negar/responder pela bancada. Sempre com o PIN (ou a senha, sem PIN)."""

    escolha: Escolha
    resposta: Annotated[str | None, Field(max_length=1000)] = None
    segredo: Annotated[str, Field(min_length=1, max_length=256)]


class ModoRequest(_In):
    """Trocar para o autônomo (MISSÃO, menos controle) pede o PIN; para co-piloto ou manual, não."""

    modo: Modo
    segredo: Annotated[str | None, Field(min_length=1, max_length=256)] = None


class PararRequest(_In):
    motivo: Annotated[str | None, Field(max_length=400)] = None


class RetomarRequest(_In):
    """Depois do pânico, retomar exige o PIN; numa pausa comum, não."""

    segredo: Annotated[str | None, Field(min_length=1, max_length=256)] = None


class EncerrarRequest(_In):
    confirmar: bool


_TagsCampo = Annotated[list[Annotated[str, Field(max_length=30)]], Field(max_length=10)]


class NotaEdicaoRequest(_In):
    titulo: Annotated[str, Field(min_length=1, max_length=200)]
    texto: Annotated[str, Field(max_length=4000)] = ""
    tags: _TagsCampo = []


class NotaRequest(NotaEdicaoRequest):
    escopo: Literal["global", "projeto", "agente"] = "global"
    alvo: Annotated[str | None, Field(max_length=40)] = None
    contexto: bool = False


class NotaSugestaoRequest(NotaEdicaoRequest):
    """Um agente sugere uma nota (token do hook). Ela espera o Daniel; nunca vira contexto sozinha."""

    agente: Annotated[str, Field(min_length=1, max_length=40)]


class NotaContextoRequest(_In):
    usar: bool


class RegraRequest(_In):
    """Regra que o Daniel ensina. Não existe efeito "aprovar" (R2): o campo recusa."""

    efeito: Literal["perguntar", "negar"]
    casamento: Literal["contem", "comeca", "regex"] = "contem"
    padrao: Annotated[str, Field(min_length=1, max_length=200)]
    motivo: Annotated[str, Field(min_length=1, max_length=300)]
    ferramenta: Annotated[str | None, Field(max_length=64)] = None
    agente: Annotated[str | None, Field(max_length=40)] = None


class RegraAtivaRequest(_In):
    ativa: bool


class PlanoRequest(_In):
    """O plano que o Daniel quer para um agente (até 30 passos; cada um é cortado em 200 caracteres)."""

    passos: Annotated[list[Annotated[str, Field(max_length=1000)]], Field(min_length=1, max_length=30)]


class PreferenciaRequest(_In):
    valor: object


class MensagemRequest(_In):
    agente: Annotated[str, Field(min_length=1, max_length=40)]
    texto: Annotated[str, Field(min_length=1, max_length=4000)]


class RetirarRequest(_In):
    agente: Annotated[str, Field(min_length=1, max_length=40)]


# ------------------------------------------------------------------ ferramentas Nemotron
class FerramentaAprovarRequest(_In):
    """Aprovar execução de ferramenta pelo Nemotron. Exige PIN da sessão do painel."""

    ferramenta: Annotated[str, Field(min_length=1, max_length=64)]
    argumentos: Annotated[dict[str, Any], Field(default_factory=dict)]
    agente: Annotated[str | None, Field(max_length=40)] = None
    missao: Annotated[int | None, Field(ge=1)] = None
    segredo: Annotated[str, Field(min_length=1, max_length=256)]


class FerramentaExecutarRequest(_In):
    """Executa uma ferramenta já aprovada. Não exige PIN (a aprovação já foi dada)."""

    ferramenta: Annotated[str, Field(min_length=1, max_length=64)]
    argumentos: Annotated[dict[str, Any], Field(default_factory=dict)]
    agente: Annotated[str | None, Field(max_length=40)] = None
    missao: Annotated[int | None, Field(ge=1)] = None
    aprovacao_id: Annotated[str, Field(min_length=1, max_length=64)]

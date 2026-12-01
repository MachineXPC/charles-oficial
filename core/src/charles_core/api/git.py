"""Git da Oficina (V3, OFI-08) na worktree de um agente.

Ler: agentes:read (saída sanitizada). Preparar/despreparar trecho e commit: agentes:decide (só o
painel desbloqueado). Nenhuma rota faz push, merge ou troca de branch (R10)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from ..domain.auth import Principal, Scope
from .deps import ContainerDep, require
from .revisao import diff_json

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesDecide = Annotated[Principal, Depends(require(Scope.AGENTES_DECIDE))]
Nome = Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9._-]{0,39}$")]
TrechoId = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")]

git_router = APIRouter(prefix="/api/v1", tags=["git"])


class CommitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mensagem: str = Field(min_length=1, max_length=2000)


@git_router.get("/agentes/{nome}/git")
def estado(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    e = container.git_oficina.estado(nome)
    return {
        "branch": e.branch,
        "branches": list(e.branches),
        "arquivos": [{"indice": a.indice, "worktree": a.worktree, "caminho": a.caminho} for a in e.arquivos],
        "preparado": diff_json(e.preparado, frozenset()),
        "nao_preparado": diff_json(e.nao_preparado, frozenset()),
    }


@git_router.get("/agentes/{nome}/git/log")
def log(
    nome: Nome, _: AgentesRead, container: ContainerDep, limite: Annotated[int, Query(ge=1, le=200)] = 50
) -> dict[str, Any]:
    return {
        "commits": [
            {"sha": c.sha, "quando": c.quando, "autor": c.autor, "assunto": c.assunto}
            for c in container.git_oficina.log(nome, limite)
        ]
    }


@git_router.get("/agentes/{nome}/git/blame")
def blame(
    nome: Nome, _: AgentesRead, container: ContainerDep, caminho: Annotated[str, Query(min_length=1, max_length=300)]
) -> dict[str, list[str]]:
    return {"linhas": container.git_oficina.blame(nome, caminho)}


@git_router.get("/agentes/{nome}/git/worktrees")
def worktrees(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return {
        "worktrees": [
            {"caminho": w.caminho, "head": w.head, "branch": w.branch} for w in container.git_oficina.worktrees(nome)
        ]
    }


@git_router.post("/agentes/{nome}/git/trechos/{trecho}/preparar", status_code=204)
def preparar(nome: Nome, trecho: TrechoId, principal: AgentesDecide, container: ContainerDep) -> None:
    container.git_oficina.preparar(nome, trecho, container.auth.describe(principal)[0])


@git_router.post("/agentes/{nome}/git/trechos/{trecho}/despreparar", status_code=204)
def despreparar(nome: Nome, trecho: TrechoId, principal: AgentesDecide, container: ContainerDep) -> None:
    container.git_oficina.preparar(nome, trecho, container.auth.describe(principal)[0], desfazer=True)


@git_router.post("/agentes/{nome}/git/commit", status_code=201)
def commit(nome: Nome, body: CommitRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, str]:
    return {"sha": container.git_oficina.commit(nome, body.mensagem, container.auth.describe(principal)[0])}

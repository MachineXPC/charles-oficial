"""Oficina (V3, OFI-03/04): iniciar, assumir, devolver e digitar na sessão de um agente.

Tudo com agentes:controle (só o painel desbloqueado; nenhum token tem), sem PIN pela matriz 6.7
("chamar agente, assumir controle: não; os pedidos de permissão do agente continuam na fila")."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from ..domain.auth import Principal, Scope
from ..domain.inspetor import tabela_permitida, tabelas_visiveis
from .auditoria import painel_desbloqueado
from .deps import ContainerDep, require

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesControle = Annotated[Principal, Depends(require(Scope.AGENTES_CONTROLE))]
Nome = Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9._-]{0,39}$")]

oficina_router = APIRouter(prefix="/api/v1", tags=["oficina"])


class _Corpo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IniciarRequest(_Corpo):
    nome: str = Field(min_length=1, max_length=40)
    repositorio: str = Field(min_length=1, max_length=400)
    tarefa: str = Field(min_length=1, max_length=4000)
    escopo: list[str] = Field(default_factory=list, max_length=20)
    travados: list[str] = Field(default_factory=list, max_length=20)
    modelo: str | None = Field(default=None, max_length=60)
    ensaio: bool = False


class TextoRequest(_Corpo):
    texto: str = Field(min_length=1, max_length=2000)


Painel = Annotated[Principal, Depends(painel_desbloqueado)]


@oficina_router.get("/oficina/inspetor")
def inspetor(_: Painel, container: ContainerDep) -> dict[str, Any]:
    """OFI-10: processos (sem linha de comando), portas escutando, memória, carga e discos."""
    i = container.inspetor
    total, livre = i.memoria()
    return {
        "memoria": {"total_mb": total, "disponivel_mb": livre},
        "carga": list(i.carga()),
        "processos": [{"pid": p.pid, "nome": p.nome, "usuario": p.usuario, "rss_mb": p.rss_mb} for p in i.processos()],
        "portas": [{"protocolo": p.protocolo, "endereco": p.endereco, "porta": p.porta} for p in i.portas()],
        "discos": [{"ponto": d, "total_mb": t, "usado_mb": u} for d, t, u in i.discos()],
    }


@oficina_router.get("/oficina/banco")
def banco(_: Painel, container: ContainerDep) -> dict[str, list[str]]:
    """OFI-12: só as tabelas permitidas (lista fechada; tokens, sessões, usuários e TOTP nunca)."""
    return {"tabelas": tabelas_visiveis(container.banco.tabelas())}


@oficina_router.get("/oficina/banco/{tabela}")
def banco_tabela(
    tabela: Annotated[str, Path(pattern=r"^[a-z_]{1,40}$")],
    _: Painel,
    container: ContainerDep,
    pagina: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> dict[str, Any]:
    nome = tabela_permitida(tabela, container.banco.tabelas())
    colunas, linhas, total = container.banco.linhas(nome, pagina)
    return {"tabela": nome, "colunas": colunas, "linhas": linhas, "total": total, "pagina": pagina}


@oficina_router.get("/oficina")
def estado(_: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    o = container.oficina
    return {
        "disponivel": o.disponivel,
        "repositorios": o.repositorios(),
        "modelos": o.modelos(),
        "sessoes": o.sessoes(),
        "limite": container.agentes.limite,
        "ativos": container.agentes.ativos(),
    }


@oficina_router.post("/oficina/agentes", status_code=201)
def iniciar(body: IniciarRequest, principal: AgentesControle, container: ContainerDep) -> dict[str, Any]:
    r = container.oficina.iniciar(
        body.nome,
        body.repositorio,
        body.tarefa,
        container.auth.describe(principal)[0],
        escopo=body.escopo,
        travados=body.travados,
        modelo=body.modelo,
        ensaio=body.ensaio,
    )
    return {"nome": r.pedido.nome, "branch": r.pedido.branch, "worktree": r.worktree, "ensaio": r.pedido.ensaio}


@oficina_router.post("/oficina/agentes/{nome}/assumir")
def assumir(nome: Nome, principal: AgentesControle, container: ContainerDep) -> dict[str, str]:
    return {"comando": container.oficina.assumir(nome, container.auth.describe(principal)[0])}


@oficina_router.post("/oficina/agentes/{nome}/devolver", status_code=204)
def devolver(nome: Nome, principal: AgentesControle, container: ContainerDep) -> None:
    container.oficina.devolver(nome, container.auth.describe(principal)[0])


@oficina_router.post("/oficina/agentes/{nome}/enviar")
def enviar(nome: Nome, body: TextoRequest, principal: AgentesControle, container: ContainerDep) -> dict[str, bool]:
    return {"entregue": container.oficina.enviar(nome, body.texto, container.auth.describe(principal)[0])}

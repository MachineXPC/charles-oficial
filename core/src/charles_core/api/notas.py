"""Notas e memória do Charles (NUC-12).

Ler: agentes:read. Escrever (criar, editar, promover, rejeitar, "usar como contexto", apagar):
agentes:decide, só a sessão do painel desbloqueada, sem PIN (matriz 6.7). O agente só sugere, pelo
token do hook (agentes:report), e a sugestão espera o Daniel (R11)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, status

from ..domain.auth import Principal, Scope
from ..domain.notas import Escopo, EstadoNota, Nota
from .deps import ContainerDep, require
from .presenters import iso
from .schemas import NotaContextoRequest, NotaEdicaoRequest, NotaRequest, NotaSugestaoRequest

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesDecide = Annotated[Principal, Depends(require(Scope.AGENTES_DECIDE))]
AgentesReport = Annotated[Principal, Depends(require(Scope.AGENTES_REPORT))]
Id = Annotated[int, Path(ge=1)]

notas_router = APIRouter(prefix="/api/v1", tags=["notas"])


def nota_json(n: Nota) -> dict[str, Any]:
    return {
        "id": n.id,
        "escopo": n.escopo.value,
        "alvo": n.alvo,
        "titulo": n.titulo,
        "texto": n.texto,
        "tags": list(n.tags),
        "origem": n.origem.value,
        "estado": n.estado.value,
        "contexto": n.contexto,
        "autor": n.autor,
        "criada_em": iso(n.criada_em),
        "atualizada_em": iso(n.atualizada_em),
    }


@notas_router.get("/notas")
def listar(
    _: AgentesRead,
    container: ContainerDep,
    escopo: Escopo | None = None,
    alvo: Annotated[str | None, Query(max_length=40)] = None,
    estado: EstadoNota | None = None,
    tag: Annotated[str | None, Query(max_length=24)] = None,
    limite: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict[str, Any]:
    return {"notas": [nota_json(n) for n in container.notas.listar(escopo, alvo, estado, tag, limite)]}


@notas_router.get("/notas/{nid}")
def obter(nid: Id, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return nota_json(container.notas.obter(nid))


@notas_router.post("/notas", status_code=status.HTTP_201_CREATED)
def criar(body: NotaRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    quem = container.auth.describe(principal)[0]
    n = container.notas.criar(Escopo(body.escopo), body.alvo, body.titulo, body.texto, body.tags, quem, body.contexto)
    return nota_json(n)


@notas_router.put("/notas/{nid}")
def editar(nid: Id, body: NotaEdicaoRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    quem = container.auth.describe(principal)[0]
    return nota_json(container.notas.editar(nid, body.titulo, body.texto, body.tags, quem))


@notas_router.post("/notas/{nid}/promover")
def promover(nid: Id, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    return nota_json(container.notas.promover(nid, container.auth.describe(principal)[0]))


@notas_router.post("/notas/{nid}/rejeitar")
def rejeitar(nid: Id, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    return nota_json(container.notas.rejeitar(nid, container.auth.describe(principal)[0]))


@notas_router.put("/notas/{nid}/contexto")
def contexto(nid: Id, body: NotaContextoRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    quem = container.auth.describe(principal)[0]
    return nota_json(container.notas.usar_como_contexto(nid, body.usar, quem))


@notas_router.delete("/notas/{nid}", status_code=status.HTTP_204_NO_CONTENT)
def apagar(nid: Id, principal: AgentesDecide, container: ContainerDep) -> None:
    container.notas.apagar(nid, container.auth.describe(principal)[0])


@notas_router.post("/agentes/notas/sugerir", status_code=status.HTTP_201_CREATED)
def sugerir(body: NotaSugestaoRequest, _: AgentesReport, container: ContainerDep) -> dict[str, Any]:
    return nota_json(container.notas.sugerir(body.agente, body.titulo, body.texto, body.tags))

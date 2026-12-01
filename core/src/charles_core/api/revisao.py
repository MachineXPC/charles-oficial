"""Revisão da Cabine (V3, CAB-01/02/06): diff do agente por trecho e checkpoints.

Ler: agentes:read (o diff já sai sanitizado). Rejeitar, aceitar, comentar, gravar e restaurar
checkpoint: agentes:decide (só a sessão do painel desbloqueada; nenhum token tem), sem PIN — matriz
6.7: o agente fica pausado durante a mudança e um checkpoint é gravado antes (nada se perde)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field

from ..application.ports import Checkpoint
from ..domain.agentes import limpar_linha
from ..domain.auth import Principal, Scope
from ..domain.git import Diff
from ..domain.pedidos_cabine import Pedido
from ..domain.verificacoes import Resultado
from .auditoria import Painel
from .deps import ContainerDep, require
from .presenters import iso

AgentesRead = Annotated[Principal, Depends(require(Scope.AGENTES_READ))]
AgentesDecide = Annotated[Principal, Depends(require(Scope.AGENTES_DECIDE))]
Nome = Annotated[str, Path(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9._-]{0,39}$")]
TrechoId = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")]
Numero = Annotated[int, Path(ge=1, le=1_000_000)]

revisao_router = APIRouter(prefix="/api/v1", tags=["revisao"])


class _Corpo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ComentarioRequest(_Corpo):
    texto: str = Field(min_length=1, max_length=2000)


class CheckpointRequest(_Corpo):
    rotulo: str | None = Field(default=None, max_length=80)


@revisao_router.get("/agentes/{nome}/diff")
def diff(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    d, aceitos = container.revisao.diff(nome)
    corpo = diff_json(d, aceitos)
    # OFI-05, camada 3: arquivo travado que mudou mesmo assim (por Bash, ou com acceptEdits).
    corpo["travados_tocados"] = container.travas.tocados(nome, [a.caminho for a in d.arquivos])
    return corpo


class TravaRequest(_Corpo):
    caminho: str = Field(min_length=1, max_length=300)


@revisao_router.get("/agentes/{nome}/grafo-codigo")
def grafo_codigo(nome: Nome, _: Painel, container: ContainerDep) -> dict[str, Any]:
    """CAB-12: quem importa quem na worktree. Só o painel desbloqueado: cada chamada percorre a
    worktree (um token de leitura do MCP não pode ficar pedindo isso). Só caminhos, nunca conteúdo;
    os nomes de arquivo vêm do agente, então passam por limpar_linha (R4)."""
    g, parou, lidos = container.grafo_codigo.grafo(nome)

    def limpo(caminho: str) -> str:
        return limpar_linha(caminho, 400)

    return {
        "nos": [{"caminho": limpo(n.caminho), "entra": n.entra, "sai": n.sai} for n in g.nos],
        "arestas": [[limpo(de), limpo(para)] for de, para in g.arestas],
        "cortado": g.cortado,
        "parou_no_teto": parou,
        "com_erro": g.com_erro,
        "arquivos_lidos": lidos,
    }


@revisao_router.get("/agentes/{nome}/travas")
def travas(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return {
        "travas": [
            {"caminho": t.caminho, "regra": t.regra_id, "por": t.por, "em": iso(t.em)}
            for t in container.travas.listar(nome)
        ]
    }


@revisao_router.post("/agentes/{nome}/travas", status_code=201)
def travar(nome: Nome, body: TravaRequest, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    t = container.travas.travar(nome, body.caminho, _quem(principal, container))
    return {"caminho": t.caminho, "regra": t.regra_id}


@revisao_router.post("/agentes/{nome}/travas/remover", status_code=204)
def destravar(nome: Nome, body: TravaRequest, principal: AgentesDecide, container: ContainerDep) -> None:
    container.travas.destravar(nome, body.caminho, _quem(principal, container))


@revisao_router.post("/agentes/{nome}/trechos/{trecho}/rejeitar")
def rejeitar(nome: Nome, trecho: TrechoId, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    cp = container.revisao.rejeitar(nome, trecho, _quem(principal, container))
    return {"checkpoint": _cp(cp)}


@revisao_router.post("/agentes/{nome}/trechos/{trecho}/aceitar", status_code=204)
def aceitar(nome: Nome, trecho: TrechoId, principal: AgentesDecide, container: ContainerDep) -> None:
    container.revisao.aceitar(nome, trecho, _quem(principal, container))


@revisao_router.post("/agentes/{nome}/trechos/{trecho}/comentar", status_code=204)
def comentar(
    nome: Nome, trecho: TrechoId, body: ComentarioRequest, principal: AgentesDecide, container: ContainerDep
) -> None:
    container.revisao.comentar(nome, trecho, body.texto, _quem(principal, container))


@revisao_router.get("/agentes/{nome}/checkpoints")
def checkpoints(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    return {"checkpoints": [_cp(c) for c in container.revisao.checkpoints(nome)]}


@revisao_router.post("/agentes/{nome}/checkpoints", status_code=201)
def criar_checkpoint(
    nome: Nome, body: CheckpointRequest, principal: AgentesDecide, container: ContainerDep
) -> dict[str, Any]:
    return {"checkpoint": _cp(container.revisao.criar_checkpoint(nome, _quem(principal, container), body.rotulo))}


@revisao_router.post("/agentes/{nome}/checkpoints/{numero}/restaurar")
def restaurar(nome: Nome, numero: Numero, principal: AgentesDecide, container: ContainerDep) -> dict[str, Any]:
    antes = container.revisao.restaurar(nome, numero, _quem(principal, container))
    return {"antes": _cp(antes)}


class PedidoRequest(_Corpo):
    texto: str | None = Field(default=None, max_length=1500)
    trecho: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")


@revisao_router.post("/agentes/{nome}/cabine/{pedido}", status_code=204)
def pedir(nome: Nome, pedido: Pedido, body: PedidoRequest, principal: AgentesDecide, container: ContainerDep) -> None:
    """Pedido pronto ao agente (por-que, alternativas, lateral, commit, aula): vira mensagem comum."""
    container.revisao.pedir(nome, pedido, body.texto, body.trecho, _quem(principal, container))


AgentesControle = Annotated[Principal, Depends(require(Scope.AGENTES_CONTROLE))]


@revisao_router.get("/agentes/{nome}/passo-a-passo")
def passo_a_passo(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, bool]:
    return {"ativo": container.passos.ativo(nome)}


@revisao_router.put("/agentes/{nome}/passo-a-passo", status_code=204)
def ligar_passo_a_passo(nome: Nome, principal: AgentesControle, container: ContainerDep) -> None:
    container.passos.ligar(nome, _quem(principal, container))


@revisao_router.post("/agentes/{nome}/passo-a-passo/liberar", status_code=204)
def liberar_um(nome: Nome, principal: AgentesControle, container: ContainerDep) -> None:
    container.passos.liberar_um(nome, _quem(principal, container))


@revisao_router.post("/agentes/{nome}/passo-a-passo/liberar-todos", status_code=204)
def liberar_todos(nome: Nome, principal: AgentesControle, container: ContainerDep) -> None:
    container.passos.liberar_todos(nome, _quem(principal, container))


Verificacao = Annotated[str, Path(pattern=r"^[a-z][a-z0-9-]{0,19}$")]


@revisao_router.get("/agentes/{nome}/verificacoes")
def verificacoes(nome: Nome, _: AgentesRead, container: ContainerDep) -> dict[str, Any]:
    v = container.verificacoes
    return {
        "disponivel": v.disponivel,
        "nomes": v.nomes(),
        "rodando": v.rodando(),
        "ultimos": [_resultado(r) for r in v.ultimos(nome)],
    }


@revisao_router.post("/agentes/{nome}/verificacoes/{verificacao}")
def rodar_verificacao(
    nome: Nome, verificacao: Verificacao, principal: AgentesDecide, container: ContainerDep
) -> dict[str, Any]:
    """Roda e espera (até o tempo limite do core.toml). Nunca é chamado sozinho: só pelo botão."""
    return _resultado(container.verificacoes.rodar(nome, verificacao, _quem(principal, container)))


def _resultado(r: Resultado) -> dict[str, Any]:
    return {
        "nome": r.nome,
        "inicio": iso(r.inicio),
        "segundos": r.segundos,
        "codigo": r.codigo,
        "ok": r.ok,
        "tempo_esgotado": r.codigo is None,
        "linhas": list(r.linhas),
        "cortado": r.cortado,
    }


def _quem(principal: Principal, container: ContainerDep) -> str:
    return container.auth.describe(principal)[0]


def _cp(c: Checkpoint) -> dict[str, Any]:
    numero = c.ref.rsplit("/", 1)[-1]
    return {"numero": int(numero) if numero.isdigit() else None, "sha": c.sha[:12], "em": iso(c.em), "rotulo": c.rotulo}


def diff_json(d: Diff, aceitos: frozenset[str]) -> dict[str, Any]:
    return {
        "cortado": d.cortado,
        "arquivos": [
            {
                "caminho": a.caminho,
                "novo": a.novo,
                "apagado": a.apagado,
                "binario": a.binario,
                "trechos": [
                    {
                        "id": t.id,
                        "cabecalho": t.cabecalho,
                        "linhas": list(t.linhas),
                        "inicio_antigo": t.inicio_antigo,
                        "inicio_novo": t.inicio_novo,
                        "adicionadas": t.adicionadas,
                        "removidas": t.removidas,
                        "aceito": t.id in aceitos,
                    }
                    for t in a.trechos
                ],
            }
            for a in d.arquivos
        ],
    }

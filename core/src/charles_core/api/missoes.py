"""Missões (V3, sistema MISSÃO, MIS-01…08).

Ler: missoes:read (o MCP somente leitura pode ter). Escrever: missoes:write, que só a sessão do
painel desbloqueada tem (nenhum token, R3). Matriz de PIN (6.7): aprovar o plano e reverter pedem
o PIN; reverter e cancelar pedem confirmação explícita; o resto não pede (sessão desbloqueada)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from ..domain.auth import Principal, Scope
from ..domain.errors import AuthenticationFailedError, ValidationFailedError
from ..domain.missoes import EstadoMissao, Missao, relatorio_markdown, validar_coleira
from ..domain.recorrencias import Recorrencia
from ..domain.uso import Orcamento
from .deps import ContainerDep, client_ip, require
from .presenters import iso

MissoesRead = Annotated[Principal, Depends(require(Scope.MISSOES_READ))]
MissoesWrite = Annotated[Principal, Depends(require(Scope.MISSOES_WRITE))]
Mid = Annotated[int, Path(ge=1, le=10**9)]

missoes_router = APIRouter(prefix="/api/v1", tags=["missoes"])


class _Corpo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ColeiraRequest(_Corpo):
    pastas: list[str] = Field(default_factory=list, max_length=20)
    ferramentas: list[str] = Field(default_factory=list, max_length=30)
    horario: str | None = Field(default=None, max_length=11)


class CriarRequest(_Corpo):
    titulo: str = Field(min_length=1, max_length=200)
    objetivo: str = Field(min_length=1, max_length=4000)
    criterios: list[str] = Field(default_factory=list, max_length=20)
    prioridade: str = Field(default="media", max_length=10)
    prazo: date | None = None
    max_acoes: int | None = Field(default=None, ge=1, le=100_000)
    max_minutos: int | None = Field(default=None, ge=1, le=100_000)
    coleira: ColeiraRequest = Field(default_factory=ColeiraRequest)
    repositorio: str | None = Field(default=None, max_length=400)
    projeto_id: int | None = Field(default=None, ge=1)


class PinRequest(_Corpo):
    segredo: str = Field(min_length=1, max_length=128)


class ReverterRequest(PinRequest):
    confirmar: bool = False


class ConfirmarRequest(_Corpo):
    confirmar: bool = False


class AjustarRequest(_Corpo):
    instrucao: str = Field(min_length=1, max_length=2000)


class PausarRequest(_Corpo):
    motivo: str | None = Field(default=None, max_length=300)


class DependenciaRequest(_Corpo):
    depende_de: int = Field(ge=1)


class RecorrenciaRequest(_Corpo):
    modelo_id: int = Field(ge=1, le=10**9)
    horario: str = Field(min_length=1, max_length=40)


class AtivarRequest(_Corpo):
    ativa: bool


def _hhmm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def missao_json(m: Missao) -> dict[str, Any]:
    d = m.dados
    c = d.coleira
    return {
        "id": m.id,
        "titulo": d.titulo,
        "objetivo": d.objetivo,
        "criterios": list(d.criterios),
        "prioridade": d.prioridade.value,
        "prazo": d.prazo.isoformat() if d.prazo else None,
        "orcamento": {"max_acoes": d.orcamento.max_acoes, "max_minutos": d.orcamento.max_minutos},
        "coleira": {
            "pastas": list(c.pastas),
            "ferramentas": list(c.ferramentas),
            "horario": f"{_hhmm(c.horario[0])}-{_hhmm(c.horario[1])}" if c.horario else None,
        },
        "repositorio": d.repositorio,
        "projeto_id": d.projeto_id,
        "estado": m.estado.value,
        "antes_da_pausa": m.antes_da_pausa.value if m.antes_da_pausa else None,
        "motivo_pausa": m.motivo_pausa,
        "agente": m.agente,
        "branch": m.branch,
        "criada_em": iso(m.criada_em),
        "atualizada_em": iso(m.atualizada_em),
    }


def _quem(principal: Principal, container: ContainerDep) -> str:
    return container.auth.describe(principal)[0]


def _pin(principal: Principal, segredo: str, request: Request, container: ContainerDep) -> str:
    if principal.session_id is None:  # pragma: no cover - o escopo já impede tokens
        raise AuthenticationFailedError("Disponível apenas para sessões do painel.")
    return container.auth.confirmar(principal.session_id, segredo, client_ip(request))


# ------------------------------------------------------------------ leitura
@missoes_router.get("/missoes")
def listar(
    _: MissoesRead, container: ContainerDep, estado: Annotated[list[EstadoMissao] | None, Query()] = None
) -> dict[str, Any]:
    ms = container.missoes.listar(frozenset(estado) if estado else None)
    return {
        "missoes": [missao_json(m) for m in ms],
        "dependencias": [list(x) for x in container.missoes.dependencias()],
        "estados": [e.value for e in EstadoMissao],
        "repositorios": container.oficina.repositorios(),
        "disponivel": container.oficina.disponivel,
        "janela_execucao": container.oficina.janela,
    }


@missoes_router.get("/missoes/resumo")
def resumo(_: MissoesRead, container: ContainerDep, desde: datetime | None = None) -> dict[str, Any]:
    """MIS-07: o que aconteceu desde `desde` (a tela manda a última visita; sem ela, 24 h)."""
    r = container.missoes.resumo(desde)

    def trio(xs: tuple[tuple[int, str, str], ...], chave: str) -> list[dict[str, Any]]:
        return [{"id": i, "titulo": t, chave: v} for i, t, v in xs]

    return {
        "desde": iso(r.desde),
        "andaram": trio(r.andaram, "estado"),
        "pausas": trio(r.pausas, "motivo"),
        "esperando_voce": trio(r.esperando_voce, "estado"),
        "entregues": r.entregues,
        "pedidos_na_fila": r.pedidos_na_fila,
    }


@missoes_router.get("/missoes/conflitos")
def conflitos(_: MissoesRead, container: ContainerDep) -> dict[str, Any]:
    """MIS-13: só avisa. Caminhos já saem sanitizados do diff da Cabine."""
    lista, sem_leitura = container.missoes.conflitos()
    return {
        "conflitos": [{"arquivo": c.arquivo, "missoes": list(c.missoes)} for c in lista],
        "sem_leitura": sem_leitura,
    }


def recorrencia_json(r: Recorrencia) -> dict[str, Any]:
    return {
        "id": r.id,
        "modelo_id": r.modelo_id,
        "horario": str(r.horario),
        "ativa": r.ativa,
        "ultima_em": iso(r.ultima_em),
        "ultima_missao": r.ultima_missao,
        "autor": r.autor,
        "criada_em": iso(r.criada_em),
    }


@missoes_router.get("/missoes/recorrencias")
def recorrencias(_: MissoesRead, container: ContainerDep) -> dict[str, Any]:
    """MIS-11: cada vez só cria a missão no backlog; o portão do plano continua."""
    return {"recorrencias": [recorrencia_json(r) for r in container.recorrencias.listar()]}


@missoes_router.get("/missoes/placar")
def placar(_: MissoesRead, container: ContainerDep, dias: Annotated[int, Query(ge=1, le=90)] = 30) -> dict[str, Any]:
    """MIS-16: só contagens reais da linha do tempo das missões."""
    p = container.missoes.placar(dias)
    return {"dias": dias, **asdict(p)}


@missoes_router.get("/missoes/linha-do-tempo")
def linha_do_tempo(
    _: MissoesRead, container: ContainerDep, dias: Annotated[int, Query(ge=1, le=60)] = 14
) -> dict[str, Any]:
    """Gantt: quanto tempo cada missão passou em cada estado (só transições gravadas)."""
    inicio, agora, linhas = container.missoes.linha_do_tempo(dias)
    return {
        "inicio": iso(inicio),
        "agora": iso(agora),
        "missoes": [
            {
                "id": linha.missao_id,
                "titulo": linha.titulo,
                "prazo": linha.prazo.isoformat() if linha.prazo else None,
                "trechos": [
                    {"estado": t.estado.value, "de": iso(t.de), "ate": iso(t.ate), "aberto": t.aberto}
                    for t in linha.trechos
                ],
            }
            for linha in linhas
        ],
    }


_NOMES_TAREFAS = {
    "resumo-agentes": "Resumo dos agentes no Telegram (diário)",
    "resumo-agentes-semanal": "Resumo dos agentes no Telegram (semanal)",
}


@missoes_router.get("/missoes/agenda")
def agenda(_: MissoesRead, container: ContainerDep) -> dict[str, Any]:
    """O que o agendador vai rodar e quando. Só nomes e horários (nada de conteúdo)."""
    fixas = [
        (_NOMES_TAREFAS.get(t.nome, t.nome), t.horario)
        for t in (container.agenda.tarefas() if container.agenda else [])
    ]
    return {
        "itens": [
            {"nome": i.nome, "horario": i.horario, "proxima": iso(i.proxima), "missao": i.missao}
            for i in container.recorrencias.agenda(fixas)
        ]
    }


@missoes_router.post("/missoes/recorrencias", status_code=201)
def criar_recorrencia(body: RecorrenciaRequest, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    r = container.recorrencias.criar(body.modelo_id, body.horario, _quem(principal, container))
    return recorrencia_json(r)


@missoes_router.put("/missoes/recorrencias/{rid}", status_code=204)
def ativar_recorrencia(rid: Mid, body: AtivarRequest, principal: MissoesWrite, container: ContainerDep) -> None:
    container.recorrencias.ativar(rid, body.ativa, _quem(principal, container))


@missoes_router.delete("/missoes/recorrencias/{rid}", status_code=204)
def apagar_recorrencia(rid: Mid, principal: MissoesWrite, container: ContainerDep) -> None:
    container.recorrencias.apagar(rid, _quem(principal, container))


@missoes_router.get("/missoes/{mid}")
def detalhe(mid: Mid, _: MissoesRead, container: ContainerDep) -> dict[str, Any]:
    s = container.missoes
    m = s.obter(mid)
    return {
        "missao": missao_json(m),
        "plano": s.plano(mid),
        "plano_aprovado": s.plano_aprovado(mid),
        "eventos": [{**e, "em": iso(e["em"])} for e in s.eventos(mid)],
    }


@missoes_router.get("/missoes/{mid}/relatorio")
def relatorio(mid: Mid, _: MissoesRead, container: ContainerDep) -> dict[str, Any]:
    r = container.missoes.relatorio(mid)
    if r is None:
        return {"relatorio": None}
    return {"relatorio": {**r, "em": iso(r["em"])}}


@missoes_router.get("/missoes/{mid}/relatorio.md", response_class=PlainTextResponse)
def relatorio_md(mid: Mid, _: MissoesRead, container: ContainerDep) -> PlainTextResponse:
    r = container.missoes.relatorio(mid)
    if r is None:
        raise ValidationFailedError("A missão ainda não chegou à revisão: sem relatório.")
    return PlainTextResponse(
        relatorio_markdown(r),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="missao-{mid}.md"'},
    )


# ------------------------------------------------------------------ escrita (painel)
@missoes_router.post("/missoes", status_code=201)
def criar(body: CriarRequest, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    c = body.coleira
    m = container.missoes.criar(
        _quem(principal, container),
        body.titulo,
        body.objetivo,
        body.criterios,
        body.prioridade,
        body.prazo,
        Orcamento(body.max_acoes, body.max_minutos),
        validar_coleira(c.pastas, c.ferramentas, c.horario),
        body.repositorio,
        body.projeto_id,
    )
    return missao_json(m)


@missoes_router.post("/missoes/{mid}/planejar")
def planejar(mid: Mid, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    return missao_json(container.missoes.planejar(mid, _quem(principal, container)))


@missoes_router.post("/missoes/{mid}/aprovar-plano")
def aprovar_plano(
    mid: Mid, body: PinRequest, principal: MissoesWrite, request: Request, container: ContainerDep
) -> dict[str, Any]:
    quem = _pin(principal, body.segredo, request, container)
    return missao_json(container.missoes.aprovar_plano(mid, quem))


@missoes_router.post("/missoes/{mid}/ajustar")
def ajustar(mid: Mid, body: AjustarRequest, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    return missao_json(container.missoes.ajustar(mid, body.instrucao, _quem(principal, container)))


@missoes_router.post("/missoes/{mid}/aceitar")
def aceitar(mid: Mid, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    return missao_json(container.missoes.aceitar(mid, _quem(principal, container)))


@missoes_router.post("/missoes/{mid}/pausar")
def pausar(mid: Mid, body: PausarRequest, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    return missao_json(container.missoes.pausar(mid, _quem(principal, container), body.motivo))


@missoes_router.post("/missoes/{mid}/retomar")
def retomar(mid: Mid, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    return missao_json(container.missoes.retomar(mid, _quem(principal, container)))


@missoes_router.post("/missoes/{mid}/cancelar")
def cancelar(mid: Mid, body: ConfirmarRequest, principal: MissoesWrite, container: ContainerDep) -> dict[str, Any]:
    if not body.confirmar:
        raise ValidationFailedError("Confirme para cancelar a missão.")
    return missao_json(container.missoes.cancelar(mid, _quem(principal, container)))


@missoes_router.post("/missoes/{mid}/reverter")
def reverter(
    mid: Mid, body: ReverterRequest, principal: MissoesWrite, request: Request, container: ContainerDep
) -> dict[str, Any]:
    if not body.confirmar:
        raise ValidationFailedError("Confirme para reverter: a branch da missão será descartada (fica guardada).")
    quem = _pin(principal, body.segredo, request, container)
    return missao_json(container.missoes.reverter(mid, quem))


@missoes_router.post("/missoes/{mid}/dependencias", status_code=204)
def depender(mid: Mid, body: DependenciaRequest, principal: MissoesWrite, container: ContainerDep) -> None:
    container.missoes.depender(mid, body.depende_de, _quem(principal, container))


@missoes_router.delete("/missoes/{mid}/dependencias/{outra}", status_code=204)
def independer(mid: Mid, outra: Mid, principal: MissoesWrite, container: ContainerDep) -> None:
    container.missoes.independer(mid, outra, _quem(principal, container))

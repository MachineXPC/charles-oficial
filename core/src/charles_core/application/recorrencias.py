"""Missões recorrentes (V3, MIS-11). Regras em domain/recorrencias.py.

O agendador (application/agenda.py) chama `tick` a cada volta de 30 s: uma leitura de até 20
linhas, e trabalho só quando uma vez chega (R12). Cada vez só CRIA a missão no backlog, pela mesma
porta do Daniel (MissoesService.criar): planejar e aprovar o plano (PIN) continuam sendo dele."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, tzinfo

from ..domain.agenda import Horario, ler_horario, proxima_ocorrencia
from ..domain.errors import DomainError, NotFoundError, ValidationFailedError
from ..domain.recorrencias import RECORRENCIAS_MAX, Recorrencia, dados_da_vez, pular, vez_chegou
from .barramento import Barramento
from .missoes import MissoesService
from .ports import AuditLog, Clock, RecorrenciasRepository

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ItemAgenda:
    nome: str
    horario: str
    proxima: datetime
    missao: int | None  # a missão-modelo, quando é uma recorrência


class RecorrenciasService:
    def __init__(
        self,
        repo: RecorrenciasRepository,
        missoes: MissoesService,
        clock: Clock,
        fuso: tzinfo,
        barramento: Barramento,
        auditoria: AuditLog,
    ) -> None:
        self._repo = repo
        self._missoes = missoes
        self._clock = clock
        self._fuso = fuso
        self._barramento = barramento
        self._auditoria = auditoria

    def listar(self) -> list[Recorrencia]:
        return self._repo.listar()

    def agenda(self, outras: list[tuple[str, Horario]]) -> list[ItemAgenda]:
        """A tela "Agenda" da Missão: o que vai rodar e quando (recorrências ligadas + `outras`,
        as tarefas fixas do agendador, como os resumos). Só lê; ordenado pela próxima vez."""
        agora = self._clock.now()
        itens = [ItemAgenda(nome, str(h), proxima_ocorrencia(h, agora, self._fuso), None) for nome, h in outras]
        for r in self._repo.listar():
            if not r.ativa:
                continue
            try:
                titulo = self._missoes.obter(r.modelo_id).dados.titulo
            except NotFoundError:
                titulo = f"missão #{r.modelo_id}"
            proxima = proxima_ocorrencia(r.horario, agora, self._fuso)
            itens.append(ItemAgenda(f"Recorrência #{r.id}: {titulo}", str(r.horario), proxima, r.modelo_id))
        return sorted(itens, key=lambda i: i.proxima)

    def criar(self, modelo_id: int, horario: str, quem: str) -> Recorrencia:
        self._missoes.obter(modelo_id)  # NotFound se não existe
        h = ler_horario(horario)
        if sum(r.ativa for r in self._repo.listar()) >= RECORRENCIAS_MAX:
            raise ValidationFailedError(f"No máximo {RECORRENCIAS_MAX} recorrências ativas.")
        r = self._repo.criar(modelo_id, h, quem, self._clock.now())
        self._registrar(f"{quem}: recorrência #{r.id} da missão #{modelo_id} ({h})")
        return r

    def ativar(self, rid: int, ativa: bool, quem: str) -> None:
        if ativa and sum(r.ativa for r in self._repo.listar() if r.id != rid) >= RECORRENCIAS_MAX:
            raise ValidationFailedError(f"No máximo {RECORRENCIAS_MAX} recorrências ativas.")
        if not self._repo.ativar(rid, ativa):
            raise NotFoundError(f"Recorrência #{rid} não encontrada.")
        if ativa:
            # Religar não dispara as vezes perdidas enquanto estava desligada.
            self._repo.marcar(rid, self._clock.now(), None)
        self._registrar(f"{quem}: recorrência #{rid} {'ligada' if ativa else 'desligada'}")

    def apagar(self, rid: int, quem: str) -> None:
        if not self._repo.apagar(rid):
            raise NotFoundError(f"Recorrência #{rid} não encontrada.")
        self._registrar(f"{quem}: recorrência #{rid} apagada")

    def tick(self, agora: datetime) -> list[int]:
        """Trata as vezes que chegaram. Devolve os ids das missões criadas (para teste e log)."""
        criadas: list[int] = []
        for r in self._repo.listar():
            if not vez_chegou(r, agora, self._fuso):
                continue
            self._repo.marcar(r.id, agora, None)  # marca antes: um erro não vira repetição a cada 30 s
            try:
                mid = self._vez(r, agora)
            except DomainError as e:
                self._registrar(f"charles: recorrência #{r.id} não criou a missão ({e})")
                continue
            if mid is not None:
                self._repo.marcar(r.id, agora, mid)
                criadas.append(mid)
        return criadas

    def _vez(self, r: Recorrencia, agora: datetime) -> int | None:
        anterior = None
        if r.ultima_missao is not None:
            try:
                anterior = self._missoes.obter(r.ultima_missao).estado
            except NotFoundError:
                anterior = None
        if pular(anterior):
            self._registrar(f"charles: recorrência #{r.id} pulou a vez (missão #{r.ultima_missao} ainda aberta)")
            return None
        d = dados_da_vez(self._missoes.obter(r.modelo_id).dados, agora, self._fuso)
        m = self._missoes.criar(
            f"recorrência #{r.id}",
            d.titulo,
            d.objetivo,
            list(d.criterios),
            d.prioridade.value,
            None,
            d.orcamento,
            d.coleira,
            d.repositorio,
            d.projeto_id,
        )
        log.info("recorrência #%s criou a missão #%s", r.id, m.id)
        return m.id

    def _registrar(self, detalhe: str) -> None:
        self._auditoria.record("missao_recorrencia", self._clock.now(), None, detalhe[:300])
        self._barramento.publicar("missoes")

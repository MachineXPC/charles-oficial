"""Plano de passos (V3, OFI-06 / etapa 2): o plano do agente + a camada "plano do Daniel".

O plano do AGENTE vem do TodoWrite (hook) e é a fonte do progresso real. O Daniel pode escrever o
plano que ele quer: fica guardado como uma camada à parte e o agente o recebe como MENSAGEM (pelo
chat da bancada). O Charles não edita a lista de tarefas do Claude Code por dentro: não há um jeito
documentado de fazer isso, e uma mensagem deixa o agente explicar se discordar."""

from __future__ import annotations

from dataclasses import dataclass

from ..domain.agentes import (
    PLANO_MAX,
    Agente,
    EstadoPasso,
    OrigemPasso,
    Passo,
    PlanoDaniel,
    limpar_texto,
    mensagem_do_plano,
    validar_nome,
)
from ..domain.errors import NotFoundError, ValidationFailedError
from .agentes import AgentesService
from .barramento import Barramento
from .ports import AuditLog, Clock, PlanoRepository

PASSO_MAX = 200


@dataclass(frozen=True, slots=True)
class Planos:
    agente: tuple[Passo, ...]
    daniel: PlanoDaniel | None


class PlanoService:
    def __init__(
        self,
        repo: PlanoRepository,
        agentes: AgentesService,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
    ) -> None:
        self._repo = repo
        self._agentes = agentes
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria

    def ler(self, nome: str) -> Planos:
        a = self._existente(nome)
        return Planos(a.plano, self._repo.plano(a.nome))

    def editar(self, nome: str, textos: list[str], quem: str) -> Planos:
        a = self._existente(nome)
        if len(textos) > PLANO_MAX:
            raise ValidationFailedError(f"No máximo {PLANO_MAX} passos.")
        passos = tuple(
            Passo(t, EstadoPasso.PENDENTE, OrigemPasso.DANIEL)
            for t in (limpar_texto(x, PASSO_MAX, uma_linha=True) for x in textos)
            if t
        )
        if not passos:
            raise ValidationFailedError("Escreva pelo menos um passo.")
        plano = PlanoDaniel(a.nome, passos, quem, self._clock.now())
        self._repo.salvar(plano)
        # O agente fica sabendo pelo caminho normal das mensagens (chega quando ele terminar a vez;
        # pausado, espera a retomada).
        self._agentes.enviar_mensagem(a.nome, mensagem_do_plano(passos), quem)
        self._auditoria.record("agentes_plano", plano.em, None, f"{quem}: plano de {a.nome} ({len(passos)} passos)")
        self._barramento.publicar("agentes")
        return Planos(a.plano, plano)

    def limpar(self, nome: str, quem: str) -> Planos:
        a = self._existente(nome)
        if self._repo.apagar(a.nome):
            self._auditoria.record("agentes_plano", self._clock.now(), None, f"{quem}: tirou o plano de {a.nome}")
            self._barramento.publicar("agentes")
        return Planos(a.plano, None)

    def _existente(self, nome: str) -> Agente:
        a = self._agentes.agente(validar_nome(nome))
        if a is None:
            raise NotFoundError(f"Agente '{nome}' não encontrado.")
        return a

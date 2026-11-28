"""Verificações acionadas pelo Daniel (V3, CAB-05). Nunca automáticas (rodar código do agente é
risco); uma por vez no Core inteiro (hardware pequeno, R12); o último resultado de cada uma fica em
memória para a tela mostrar."""

from __future__ import annotations

import threading
from datetime import timedelta

from ..domain.errors import ConflictError, NotFoundError, ValidationFailedError
from ..domain.verificacoes import Resultado, resumir_saida
from .barramento import Barramento
from .ports import AuditLog, Clock, ExecutorPort
from .revisao import RevisaoService

SEM_PREFIXO = (
    "Verificações desligadas: configure [agentes] executor_prefixo (ex.: sudo -n -u agentes --). "
    "Rodar o código do agente com o usuário do Core daria a ele os segredos do Core."
)


class VerificacoesService:
    def __init__(
        self,
        executor: ExecutorPort,
        revisao: RevisaoService,
        comandos: dict[str, list[str]],
        timeout: float,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
    ) -> None:
        self._executor = executor
        self._revisao = revisao
        self._comandos = dict(comandos)
        self._timeout = timeout
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._rodando: str | None = None
        self._trava = threading.Lock()
        self._ultimos: dict[tuple[str, str], Resultado] = {}

    def nomes(self) -> list[str]:
        return sorted(self._comandos)

    @property
    def disponivel(self) -> bool:
        return self._executor.disponivel and bool(self._comandos)

    def ultimos(self, agente: str) -> list[Resultado]:
        with self._trava:
            return [r for (a, _), r in sorted(self._ultimos.items()) if a == agente]

    def rodando(self) -> str | None:
        return self._rodando

    def rodar(self, agente: str, nome: str, quem: str) -> Resultado:
        if nome not in self._comandos:
            raise NotFoundError(f"Verificação '{nome}' não configurada.")
        if not self._executor.disponivel:
            raise ValidationFailedError(SEM_PREFIXO)
        agente_ok, repo = self._revisao.localizar(agente)
        with self._trava:
            if self._rodando is not None:
                raise ConflictError(f"Já tem uma verificação rodando ({self._rodando}). Espere ela terminar.")
            self._rodando = f"{nome} em {agente_ok}"
        self._barramento.publicar("revisao")
        inicio = self._clock.now()
        try:
            ex = self._executor.rodar(repo, self._comandos[nome], self._timeout)
        finally:
            with self._trava:
                self._rodando = None
        linhas, cortado = resumir_saida(ex.saida, ex.cortada)
        r = Resultado(agente_ok, nome, inicio, round(ex.segundos, 2), ex.codigo, linhas, cortado)
        with self._trava:
            self._ultimos[(agente_ok, nome)] = r
        situacao = "passou" if r.ok else "tempo esgotado" if r.codigo is None else f"falhou ({r.codigo})"
        self._auditoria.record(
            "revisao_verificacao",
            inicio + timedelta(seconds=r.segundos),
            None,
            f"{quem} rodou {nome} em {agente_ok}: {situacao}",
        )
        self._barramento.publicar("revisao")
        return r

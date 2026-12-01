"""Passo a passo da Cabine (V3, CAB-03).

Ligado para um agente, cada passo concluído do plano dele (TodoWrite) o PAUSA (pausa cooperativa:
o hook recusa a próxima ferramenta com o motivo). "Liberar um" retoma até o próximo passo acabar;
"liberar todos" desliga o modo e retoma. Pausar é o lado seguro, então o Charles pode pausar sozinho
aqui; retomar é sempre o Daniel. Limite honesto: a pausa vale na PRÓXIMA ferramenta, então o agente
pode já ter começado o passo seguinte no mesmo turno antes de o plano chegar (documentado)."""

from __future__ import annotations

import threading

from ..domain.agentes import TipoEvento, validar_nome
from ..domain.errors import NotFoundError
from .agentes import AgentesService
from .barramento import Barramento
from .controle import ControleService
from .ports import AuditLog, Clock, PassoAPassoRepository


class PassoAPassoService:
    def __init__(
        self,
        repo: PassoAPassoRepository,
        agentes: AgentesService,
        controle: ControleService,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
    ) -> None:
        self._repo = repo
        self._agentes = agentes
        self._controle = controle
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._trava = threading.Lock()
        self._ativos = repo.ativos()  # lido a cada evento de plano: fica em memória (o banco é a fonte)
        agentes.ligar_passos(self.ativo, controle.pausar_pelo_charles)

    def ativo(self, agente: str) -> bool:
        with self._trava:
            return agente in self._ativos

    def ativos(self) -> list[str]:
        with self._trava:
            return sorted(self._ativos)

    def ligar(self, agente: str, quem: str) -> None:
        nome = self._existente(agente)
        self._repo.ligar(nome, quem, self._clock.now())
        with self._trava:
            self._ativos.add(nome)
        self._registrar("passo_a_passo_ligar", f"{quem} ligou o passo a passo de {nome}", nome)

    def liberar_um(self, agente: str, quem: str) -> None:
        """Retoma até o próximo passo concluído (o modo continua ligado)."""
        nome = self._existente(agente)
        self._controle.retomar(nome, quem)
        self._registrar("passo_a_passo_liberar", f"{quem} liberou o próximo passo de {nome}", nome)

    def liberar_todos(self, agente: str, quem: str) -> None:
        """Desliga o passo a passo e retoma."""
        nome = self._existente(agente)
        self._repo.desligar(nome)
        with self._trava:
            self._ativos.discard(nome)
        self._controle.retomar(nome, quem)
        self._registrar("passo_a_passo_desligar", f"{quem} liberou todos os passos de {nome}", nome)

    def _existente(self, agente: str) -> str:
        nome = validar_nome(agente)
        if self._agentes.agente(nome) is None:
            raise NotFoundError(f"Agente '{nome}' não encontrado.")
        return nome

    def _registrar(self, evento: str, texto: str, agente: str) -> None:
        self._auditoria.record(evento, self._clock.now(), None, texto[:300])
        self._agentes.anotar(agente, TipoEvento.AVISO, texto)
        self._barramento.publicar("controle", "agentes", "atividade")

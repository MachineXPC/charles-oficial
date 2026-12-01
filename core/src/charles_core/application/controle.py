"""PARAR, retomar, encerrar e pânico (NUC-01, NUC-02).

Quem chama é sempre o Daniel, pelo painel desbloqueado (escopo agentes:controle, que nenhum token
recebe). PARAR não pede PIN de propósito: precisa ser instantâneo. Sair do pânico pede (a rota confere).
Tudo vai para a auditoria e para a linha do tempo dos agentes, e publica "controle" no SSE."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace

from ..domain.agentes import Estado, TipoEvento, limpar_texto, validar_nome
from ..domain.controle import (
    MOTIVO_MAX,
    Comando,
    ControleAgente,
    EstadoGeral,
    Veredito,
    retomar_exige_pin,
    veredito,
)
from ..domain.errors import NotFoundError, ValidationFailedError
from .agentes import AgentesService
from .barramento import Barramento
from .ports import AuditLog, Clock, ControleRepository, RuntimeAgentes


@dataclass(frozen=True, slots=True)
class Resultado:
    """O que aconteceu, para a tela dizer a verdade ("pausado; a ação atual termina antes")."""

    agentes: tuple[str, ...]
    imediato: bool  # o runtime conseguiu interromper a ação em andamento


@dataclass(frozen=True, slots=True)
class EstadoControle:
    geral: EstadoGeral
    agentes: tuple[ControleAgente, ...]
    runtime: bool


class ControleService:
    def __init__(
        self,
        repo: ControleRepository,
        agentes: AgentesService,
        runtime: RuntimeAgentes,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
        travar_janelas: Callable[[], int],
        avisar: Callable[[str], None] | None = None,
    ) -> None:
        self._repo = repo
        self._agentes = agentes
        self._runtime = runtime
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._travar_janelas = travar_janelas
        self._avisar = avisar
        self._trava = threading.Lock()
        agentes.ligar_controle(self.pausado, self._nova_sessao)

    # ------------------------------------------------------------ leitura
    def veredito(self, agente: str) -> Veredito:
        """O que o hook de pausa consulta antes de cada ferramenta. Duas leituras pequenas no SQLite."""
        nome = validar_nome(agente)
        return veredito(self._repo.geral(), self._repo.controle(nome))

    def pausado(self, agente: str) -> bool:
        return self.veredito(agente).pausado

    def estado(self) -> EstadoControle:
        return EstadoControle(self._repo.geral(), tuple(self._repo.controles()), self._runtime.disponivel)

    def retomar_exige_pin(self) -> bool:
        return retomar_exige_pin(self._repo.geral())

    # ------------------------------------------------------------ PARAR
    def parar(self, agente: str, quem: str, motivo: str | None = None) -> Resultado:
        nome = self._existente(agente)
        texto = limpar_texto(motivo, MOTIVO_MAX, uma_linha=True)
        with self._trava:
            self._repo.mandar(ControleAgente(nome, Comando.PAUSAR, texto, quem, self._clock.now()))
            imediato = self._runtime.interromper(nome)
        self._registrar("agente_parar", f"{quem} pausou {nome}" + (f": {texto}" if texto else ""), nome)
        return Resultado((nome,), imediato)

    def parar_tudo(self, quem: str) -> Resultado:
        with self._trava:
            nomes = self._pausar_todos(quem, None)
            g = self._repo.geral()
            self._repo.salvar_geral(replace(g, pausa_geral=True, desde=g.desde or self._clock.now(), por=quem))
            imediato = self._interromper_todos(nomes)
        self._registrar("agentes_parar_tudo", f"{quem} pausou todos ({len(nomes)})", "charles")
        return Resultado(tuple(nomes), imediato)

    def encerrar(self, agente: str, quem: str) -> Resultado:
        """Pede para o agente terminar a vez; com runtime, a sessão é encerrada. A worktree fica."""
        nome = self._existente(agente)
        with self._trava:
            self._repo.mandar(ControleAgente(nome, Comando.ENCERRAR, None, quem, self._clock.now()))
            imediato = self._runtime.encerrar(nome)
        self._registrar("agente_encerrar", f"{quem} encerrou {nome}", nome)
        return Resultado((nome,), imediato)

    # ------------------------------------------------------------ retomar
    def retomar(self, agente: str, quem: str) -> Resultado:
        nome = validar_nome(agente)
        with self._trava:
            g = self._repo.geral()
            if g.panico:
                raise ValidationFailedError("Pânico ativo: use 'retomar todos' (com PIN) para sair dele.")
            if g.pausa_geral:
                # Retomar UM durante a pausa geral: a pausa geral vira pausa individual dos outros.
                # (este agente também é pausado aqui e liberado logo abaixo.)
                self._pausar_todos(g.por or quem, None)
                self._repo.salvar_geral(EstadoGeral())
            atual = self._repo.controle(nome)
            if atual is not None and atual.comando is Comando.ENCERRAR:
                raise ValidationFailedError("Este agente foi encerrado; inicie uma sessão nova.")
            self._repo.liberar(nome)
        self._registrar("agente_retomar", f"{quem} retomou {nome}", nome)
        return Resultado((nome,), False)

    def retomar_tudo(self, quem: str, *, confirmado: bool) -> Resultado:
        """Tira a pausa geral e as pausas individuais. Depois do pânico, só com PIN (confirmado)."""
        with self._trava:
            g = self._repo.geral()
            if g.panico and not confirmado:
                raise ValidationFailedError("Depois do pânico, retomar exige o PIN.")
            pausados = [c.agente for c in self._repo.controles() if c.comando is Comando.PAUSAR]
            self._repo.liberar_pausados()
            self._repo.salvar_geral(EstadoGeral())
        evento = "agentes_sair_panico" if g.panico else "agentes_retomar_tudo"
        self._registrar(evento, f"{quem} retomou todos" + (" (fim do pânico, com PIN)" if g.panico else ""), "charles")
        return Resultado(tuple(pausados), False)

    # ------------------------------------------------------------ pânico
    def panico(self, quem: str, ip: str | None) -> Resultado:
        """Pausa todos, trava o painel em todas as janelas (modo vitrine) e avisa no Telegram."""
        agora = self._clock.now()
        with self._trava:
            nomes = self._pausar_todos(quem, "Botão de pânico")
            self._repo.salvar_geral(EstadoGeral(pausa_geral=True, panico=True, desde=agora, por=quem))
            imediato = self._interromper_todos(nomes)
        travadas = self._travar_janelas()
        self._auditoria.record("agentes_panico", agora, ip, f"{quem}: {len(nomes)} agente(s), {travadas} janela(s)")
        self._agentes.anotar("charles", TipoEvento.AVISO, f"{quem} apertou o PÂNICO: todos parados, painel travado")
        if self._avisar is not None:
            # Só o fato, nunca detalhes de agentes ou comandos.
            self._avisar(
                f"🛑 Pânico acionado no Charles por {quem}: {len(nomes)} agente(s) pausado(s) e painel travado."
            )
        self._barramento.publicar("controle", "agentes", "atividade")
        return Resultado(tuple(nomes), imediato)

    # ------------------------------------------------------------ interno
    def _existente(self, agente: str) -> str:
        nome = validar_nome(agente)
        if self._agentes.agente(nome) is None:
            raise NotFoundError(f"Agente '{nome}' não encontrado.")
        return nome

    def _pausar_todos(self, quem: str, motivo: str | None) -> list[str]:
        agora = self._clock.now()
        nomes: list[str] = []
        for a in self._agentes.lista():
            if a.estado is Estado.ENCERRADO:
                continue
            atual = self._repo.controle(a.nome)
            if atual is None or atual.comando is not Comando.ENCERRAR:
                self._repo.mandar(ControleAgente(a.nome, Comando.PAUSAR, motivo, quem, agora))
            nomes.append(a.nome)
        return nomes

    def _interromper_todos(self, nomes: list[str]) -> bool:
        # Um laço de propósito (não all(...)): all pararia no primeiro False e deixaria os outros rodando.
        resultados = [self._runtime.interromper(n) for n in nomes]
        return bool(resultados) and all(resultados)

    @contextmanager
    def pausa_temporaria(self, agente: str, quem: str, motivo: str) -> Iterator[None]:
        """Pausa o agente enquanto o Charles mexe na worktree dele (aceitar/rejeitar trecho,
        restaurar checkpoint). Na saída, só libera se a pausa ainda for ESTA: se o Daniel apertou
        PARAR no meio, ou se já estava pausado antes, continua pausado."""
        nome = self._existente(agente)
        with self._trava:
            if self.veredito(nome).pausado:
                minha = None
            else:
                minha = ControleAgente(
                    nome, Comando.PAUSAR, limpar_texto(motivo, MOTIVO_MAX, uma_linha=True), quem, self._clock.now()
                )
                self._repo.mandar(minha)
        try:
            yield
        finally:
            if minha is not None:
                with self._trava:
                    if self._repo.controle(nome) == minha and not self._repo.geral().pausa_geral:
                        self._repo.liberar(nome)
                self._barramento.publicar("controle", "agentes")

    def pausar_pelo_charles(self, agente: str, motivo: str) -> None:
        """Mesma pausa sem trava de pausar_por_limite, para outros motivos do próprio Charles
        (passo a passo). Pausar é o lado seguro; retomar continua sendo só o Daniel."""
        self.pausar_por_limite(agente, motivo)

    def pausar_por_limite(self, agente: str, motivo: str) -> None:
        """Chamado de DENTRO da trava do AgentesService (sessão nova além do limite). Por isso não
        pega a trava daqui nem anota na atividade (quem chamou anota): só grava a pausa, que é um
        UPDATE atômico. Pegar as duas travas em ordem inversa a outro caminho travaria o Core."""
        self._repo.mandar(ControleAgente(agente, Comando.PAUSAR, motivo, "charles", self._clock.now()))

    def _nova_sessao(self, agente: str) -> None:
        """Sessão nova com o mesmo nome: o "encerrar" da sessão anterior não vale para ela."""
        atual = self._repo.controle(agente)
        if atual is not None and atual.comando is Comando.ENCERRAR:
            self._repo.liberar(agente)
            self._barramento.publicar("controle")

    def _registrar(self, evento: str, texto: str, agente: str) -> None:
        self._auditoria.record(evento, self._clock.now(), None, texto[:300])
        self._agentes.anotar(agente, TipoEvento.AVISO, texto)
        self._barramento.publicar("controle", "agentes", "atividade")

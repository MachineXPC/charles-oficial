"""Casos de uso dos agentes: registrar o que os hooks relatam e montar o que o painel mostra.

Etapa 1 (somente leitura): o painel só VÊ. Quem aprova ou nega ainda é você, no terminal do
próprio agente; o hook relata o resultado e a decisão sai da fila."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from ..domain.agentes import (
    Agente,
    Atividade,
    Decisao,
    Estado,
    EstadoPasso,
    Evento,
    Modo,
    Resumo,
    Risco,
    StatusDecisao,
    TipoDecisao,
    TipoEvento,
    classificar_risco,
)
from ..domain.errors import ValidationFailedError
from .barramento import Barramento
from .ports import AgentesRepository, Clock

# Só para a ordem da lista: quem espera você primeiro.
_ORDEM = {
    Estado.AGUARDANDO: 0,
    Estado.TRABALHANDO: 1,
    Estado.SEM_SINAL: 2,
    Estado.OCIOSO: 3,
    Estado.ENCERRADO: 4,
}
# Sem mudança de estado, gravar de novo só para atualizar o "visto por último" no máximo 1×/min
# (cada ação de um agente seria uma escrita no cartão SD).
_REGRAVAR_APOS = timedelta(seconds=60)


@dataclass(frozen=True, slots=True)
class AgenteVisto:
    agente: Agente
    estado: Estado  # o que mostrar (pode ser SEM_SINAL)
    pendentes: int


@dataclass(frozen=True, slots=True)
class Painel:
    modo: Modo
    agentes: tuple[AgenteVisto, ...]
    resumo: Resumo


class AgentesService:
    ATIVIDADE_MAX = 300

    def __init__(
        self,
        repo: AgentesRepository,
        clock: Clock,
        barramento: Barramento,
        modo: Modo = Modo.COPILOTO,
        avisar: Callable[[Decisao], None] | None = None,
        aviso_intervalo: timedelta = timedelta(minutes=10),
    ) -> None:
        self._repo = repo
        self._clock = clock
        self._barramento = barramento
        self.modo = modo
        self._avisar = avisar
        self._aviso_intervalo = aviso_intervalo
        self._ultimo_aviso: dict[str, datetime] = {}
        # A atividade (cada ação) fica só na memória: some ao reiniciar o Core, e tudo bem.
        self._atividade: deque[Atividade] = deque(maxlen=self.ATIVIDADE_MAX)
        self._seq = 0
        # Um evento é ler-o-agente → decidir → gravar; dois eventos do mesmo agente ao mesmo tempo
        # não podem se atropelar. Os hooks mandam poucos eventos por segundo: uma trava basta.
        self._trava = threading.Lock()

    # ------------------------------------------------------------ escrita (hooks)
    def registrar(self, ev: Evento) -> None:
        with self._trava:
            topicos = self._registrar(ev)
        self._barramento.publicar(*topicos)

    def _registrar(self, ev: Evento) -> set[str]:
        agora = self._clock.now()
        topicos = {"agentes"}
        atual = self._repo.agente(ev.agente)
        novo_registro = atual is None or atual.sessao != ev.sessao
        if atual is None or atual.sessao != ev.sessao:
            # Agente novo, ou o mesmo nome numa sessão nova: o que estava pendente da sessão
            # anterior não vai mais ser respondido.
            if atual is not None:
                self._expirar(ev.agente, agora, "nova sessão", topicos)
            atual = Agente(
                nome=ev.agente,
                estado=Estado.OCIOSO,
                sessao=ev.sessao,
                worktree=None,
                branch=None,
                modo_permissao=None,
                ultima_acao=None,
                plano=(),
                iniciado_em=agora,
                atualizado_em=agora,
            )
        novo = replace(
            atual,
            worktree=ev.worktree or atual.worktree,
            branch=ev.branch or atual.branch,
            modo_permissao=ev.modo_permissao or atual.modo_permissao,
        )
        tratar = self._tratadores[ev.tipo]
        novo, texto = tratar(ev, novo, agora, topicos)

        if novo.estado in (Estado.TRABALHANDO, Estado.AGUARDANDO):
            tem_pendente = any(d.agente == ev.agente for d in self._repo.pendentes())
            novo = replace(novo, estado=Estado.AGUARDANDO if tem_pendente else Estado.TRABALHANDO)

        mudou = replace(novo, atualizado_em=atual.atualizado_em) != atual
        if novo_registro or mudou or agora - atual.atualizado_em >= _REGRAVAR_APOS:
            self._repo.salvar(replace(novo, atualizado_em=agora))
        if texto:
            self._seq += 1
            self._atividade.append(Atividade(self._seq, ev.agente, agora, ev.tipo, texto))
            topicos.add("atividade")
        return topicos

    # ------------------------------------------------------------ um tratador por tipo de evento
    # Cada um recebe o agente já atualizado com worktree/branch e devolve (agente novo, texto da
    # atividade). Quando mexe na fila, acrescenta "decisoes" em `topicos`.
    Tratador = Callable[[Evento, Agente, datetime, set[str]], tuple[Agente, str | None]]

    @property
    def _tratadores(self) -> dict[TipoEvento, Tratador]:
        return {
            TipoEvento.INICIO: self._inicio,
            TipoEvento.PEDIDO: self._pedido,
            TipoEvento.ACAO: self._acao,
            TipoEvento.ACAO_OK: self._acao_terminou,
            TipoEvento.ACAO_FALHOU: self._acao_terminou,
            TipoEvento.PLANO: self._plano,
            TipoEvento.PERMISSAO: self._decisao,
            TipoEvento.PERGUNTA: self._decisao,
            TipoEvento.NEGADA: self._negada,
            TipoEvento.PARADO: self._parado,
            TipoEvento.AVISO: self._aviso,
            TipoEvento.FIM: self._fim,
        }

    def _expirar(self, agente: str, agora: datetime, motivo: str, topicos: set[str]) -> None:
        if self._repo.expirar(agente, agora, motivo):
            topicos.add("decisoes")

    def _inicio(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        texto = "sessão iniciada" + (f" em {a.branch}" if a.branch else "")
        return replace(a, estado=Estado.OCIOSO, ultima_acao="Sessão iniciada"), texto

    def _pedido(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        # Você mandou um pedido novo: o que estava pendente ficou para trás.
        self._expirar(ev.agente, agora, "novo pedido", topicos)
        novo = replace(a, estado=Estado.TRABALHANDO, ultima_acao=_com_prefixo("Pedido", ev.resumo))
        return novo, _com_prefixo("recebeu um pedido", ev.resumo)

    def _acao(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        return replace(a, estado=Estado.TRABALHANDO, ultima_acao=ev.resumo or a.ultima_acao), ev.resumo

    def _acao_terminou(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        # A ação rodou: se ela esperava sua permissão, você aprovou no terminal.
        if ev.chave and self._repo.resolver(ev.agente, ev.chave, StatusDecisao.APROVADA, "terminal", agora):
            topicos.add("decisoes")
        texto = _com_prefixo("falhou", ev.resumo) if ev.tipo is TipoEvento.ACAO_FALHOU else None
        return replace(a, estado=Estado.TRABALHANDO), texto

    def _plano(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        plano = ev.plano or ()
        fazendo = next((p.texto for p in plano if p.estado is EstadoPasso.FAZENDO), None)
        feitos = sum(p.estado is EstadoPasso.FEITO for p in plano)
        novo = replace(a, estado=Estado.TRABALHANDO, plano=plano, ultima_acao=fazendo or a.ultima_acao)
        return novo, f"plano atualizado ({feitos}/{len(plano)} feitos)"

    def _decisao(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        if not ev.chave or not ev.resumo:
            raise ValidationFailedError("Pedido de decisão sem chave ou sem resumo.")
        pergunta = ev.tipo is TipoEvento.PERGUNTA
        risco = Risco.NORMAL if pergunta else classificar_risco(ev.ferramenta, ev.detalhe or ev.resumo)
        decisao = self._repo.abrir(
            ev.agente,
            ev.chave,
            TipoDecisao.PERGUNTA if pergunta else TipoDecisao.PERMISSAO,
            ev.ferramenta,
            ev.resumo,
            ev.detalhe,
            risco,
            ev.opcoes,
            agora,
        )
        if decisao is not None:
            topicos.add("decisoes")
            self._talvez_avisar(decisao, agora)
        return replace(a, estado=Estado.AGUARDANDO), _com_prefixo(
            "pergunta" if pergunta else "pede permissão", ev.resumo
        )

    def _negada(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        if ev.chave and self._repo.resolver(ev.agente, ev.chave, StatusDecisao.NEGADA, "terminal", agora):
            topicos.add("decisoes")
        return a, _com_prefixo("permissão negada", ev.resumo)

    def _parado(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        self._expirar(ev.agente, agora, "terminou a vez", topicos)
        return replace(a, estado=Estado.OCIOSO), "terminou a vez"

    def _aviso(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        return a, ev.resumo

    def _fim(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        self._expirar(ev.agente, agora, "sessão encerrada", topicos)
        return replace(a, estado=Estado.ENCERRADO, ultima_acao="Sessão encerrada"), "sessão encerrada"

    def _talvez_avisar(self, decisao: Decisao, agora: datetime) -> None:
        if self._avisar is None:
            return
        ultimo = self._ultimo_aviso.get(decisao.agente)
        # Um agente que pede 5 permissões seguidas gera 1 aviso, não 5.
        if ultimo is not None and agora - ultimo < self._aviso_intervalo and decisao.risco is not Risco.IRREVERSIVEL:
            return
        self._ultimo_aviso[decisao.agente] = agora
        self._avisar(decisao)

    # ------------------------------------------------------------ leitura (painel)
    def painel(self) -> Painel:
        agora = self._clock.now()
        pendentes = self._repo.pendentes()
        por_agente: dict[str, int] = {}
        for d in pendentes:
            por_agente[d.agente] = por_agente.get(d.agente, 0) + 1
        vistos = [AgenteVisto(a, a.estado_em(agora), por_agente.get(a.nome, 0)) for a in self._repo.agentes()]
        vistos.sort(key=lambda v: (_ORDEM[v.estado], -v.agente.atualizado_em.timestamp()))
        return Painel(self.modo, tuple(vistos), _resumo(vistos, pendentes))

    def resumo(self) -> Resumo:
        agora = self._clock.now()
        vistos = [AgenteVisto(a, a.estado_em(agora), 0) for a in self._repo.agentes()]
        return _resumo(vistos, self._repo.pendentes())

    def pendentes(self) -> list[Decisao]:
        return self._repo.pendentes()

    def resolvidas(self, limite: int = 20) -> list[Decisao]:
        return self._repo.resolvidas(limite)

    def atividade(self, limite: int = 50, agente: str | None = None) -> list[Atividade]:
        with self._trava:
            itens = [a for a in self._atividade if agente is None or a.agente == agente]
        return list(reversed(itens[-limite:]))


def _resumo(vistos: list[AgenteVisto], pendentes: list[Decisao]) -> Resumo:
    ativos = sum(v.estado in (Estado.TRABALHANDO, Estado.AGUARDANDO) for v in vistos)
    mais_antiga = min((d.criada_em for d in pendentes), default=None)
    return Resumo(ativos=ativos, esperando=len(pendentes), mais_antiga_em=mais_antiga)


def _com_prefixo(prefixo: str, texto: str | None) -> str:
    return f"{prefixo}: {texto}" if texto else prefixo

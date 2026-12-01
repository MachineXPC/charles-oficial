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
    MENSAGEM_MAX,
    RESPOSTA_MAX,
    Acao,
    Agente,
    Atividade,
    Decisao,
    Escolha,
    Estado,
    EstadoPasso,
    Evento,
    Mensagem,
    Modo,
    Resumo,
    Risco,
    StatusDecisao,
    TipoDecisao,
    TipoEvento,
    classificar_risco,
    limpar_texto,
    politica,
    validar_nome,
)
from ..domain.errors import ConflictError, NotFoundError, ValidationFailedError
from ..domain.passos import passo_concluido
from ..domain.regras import Regra, combinar
from ..domain.uso import acima_do_limite
from .barramento import Barramento
from .ports import AgentesRepository, AuditLog, Clock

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
_VIVOS = frozenset({Estado.TRABALHANDO, Estado.AGUARDANDO, Estado.OCIOSO})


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
        auditoria: AuditLog | None = None,
    ) -> None:
        self._auditoria = auditoria
        self._repo = repo
        self._clock = clock
        self._barramento = barramento
        self._modo_padrao = modo
        self._acao_hook: Acao | None = None
        self._avisar = avisar
        self._aviso_intervalo = aviso_intervalo
        self._ultimo_aviso: dict[str, datetime] = {}
        # A atividade (cada ação) fica só na memória: some ao reiniciar o Core, e tudo bem.
        self._atividade: deque[Atividade] = deque(maxlen=self.ATIVIDADE_MAX)
        self._seq = 0
        # Um evento é ler-o-agente → decidir → gravar; dois eventos do mesmo agente ao mesmo tempo
        # não podem se atropelar. Os hooks mandam poucos eventos por segundo: uma trava basta.
        self._trava = threading.Lock()
        # Ligados pelo ControleService (PARAR). Sem ele, ninguém está pausado.
        self._pausado: Callable[[str], bool] = lambda _nome: False
        self._ao_nova_sessao: Callable[[str], None] = lambda _nome: None
        self._caixa_preta: Callable[[str, str, str], object] = lambda _a, _t, _x: None
        # Ligado pelo RegrasService (regras que o Daniel ensina). Sem ele, nenhuma regra.
        self._regra: Callable[[str, str | None, str], Regra | None] = lambda _a, _f, _t: None
        self._motivo_hook: str | None = None
        # Limite de agentes simultâneos (NUC-15). None = sem limite (só nos testes de unidade).
        self._limite: int | None = None
        self._pausar_por_limite: Callable[[str, str], None] = lambda _n, _m: None
        # Passo a passo da Cabine (CAB-03). Ligado pelo PassoAPassoService.
        self._passo_a_passo: Callable[[str], bool] = lambda _n: False
        self._pausar_passo: Callable[[str, str], None] = lambda _n, _m: None
        # Missões (MIS-02/06): quem quer saber de cada evento já registrado. Devolve um aviso para a
        # atividade, ou None. Roda DENTRO da trava daqui: não pode chamar métodos públicos deste
        # serviço nem pegar a trava do ControleService (use pausar_pelo_charles).
        self._observadores: list[Callable[[Evento, Agente, datetime], str | None]] = []

    def ligar_observador(self, fn: Callable[[Evento, Agente, datetime], str | None]) -> None:
        self._observadores.append(fn)

    def ligar_passos(self, ativo: Callable[[str], bool], pausar: Callable[[str, str], None]) -> None:
        """`pausar` é chamado DENTRO da trava daqui: não pode pegar a trava do ControleService."""
        self._passo_a_passo = ativo
        self._pausar_passo = pausar

    def ligar_limite(self, limite: int, pausar: Callable[[str, str], None]) -> None:
        """NUC-15: o Charles não impede o Claude Code de abrir, mas uma sessão além do limite já
        nasce PAUSADA (pausa cooperativa: o hook recusa a próxima ferramenta). Pausar é o lado seguro."""
        self._limite = limite
        self._pausar_por_limite = pausar

    def ativos(self, exceto: str | None = None) -> int:
        """Sessões vivas (trabalhando, esperando você ou ociosas). Sem sinal e encerradas não contam."""
        agora = self._clock.now()
        return sum(1 for a in self._repo.agentes() if a.nome != exceto and a.estado_em(agora) in _VIVOS)

    @property
    def limite(self) -> int | None:
        return self._limite

    def _conferir_limite(self, nome: str, agora: datetime, topicos: set[str]) -> None:
        if self._limite is None or not acima_do_limite(self.ativos(exceto=nome), self._limite):
            return
        motivo = f"limite de {self._limite} agentes simultâneos"
        self._pausar_por_limite(nome, motivo)
        if self._auditoria is not None:
            self._auditoria.record("agente_limite", agora, None, f"{nome} pausado: {motivo}")
        self._anotar(nome, TipoEvento.AVISO, f"sessão nova pausada: {motivo} (retome quando liberar uma vaga)")
        topicos.update({"controle", "atividade"})

    def decisao(self, decisao_id: int) -> Decisao:
        d = self._repo.decisao(decisao_id)
        if d is None:
            raise NotFoundError("Decisão não encontrada.")
        return d

    def ligar_regras(self, avaliar: Callable[[str, str | None, str], Regra | None]) -> None:
        self._regra = avaliar

    def ligar_caixa_preta(self, gravar: Callable[[str, str, str], object]) -> None:
        """Cada linha da atividade também vai para a caixa-preta (que sobrevive a reinício)."""
        self._caixa_preta = gravar

    def ligar_controle(self, pausado: Callable[[str], bool], ao_nova_sessao: Callable[[str], None]) -> None:
        self._pausado = pausado
        self._ao_nova_sessao = ao_nova_sessao

    def agente(self, nome: str) -> Agente | None:
        return self._repo.agente(nome)

    def lista(self) -> list[Agente]:
        return self._repo.agentes()

    def anotar(self, agente: str, tipo: TipoEvento, texto: str) -> None:
        """Uma linha na linha do tempo (atividade), vinda do próprio Charles (PARAR, pânico...)."""
        with self._trava:
            self._anotar(agente, tipo, texto)

    # ------------------------------------------------------------ modo
    @property
    def modo(self) -> Modo:
        salvo = self._repo.config("modo")
        try:
            return Modo(salvo) if salvo else self._modo_padrao
        except ValueError:
            return self._modo_padrao

    def trocar_modo(self, modo: Modo, quem: str) -> None:
        anterior = self.modo
        self._repo.salvar_config("modo", modo.value)
        if self._auditoria is not None and anterior is not modo:
            self._auditoria.record("agentes_modo", self._clock.now(), None, f"{quem}: {anterior.value} -> {modo.value}")
        if anterior is not modo:
            self._anotar("charles", TipoEvento.AVISO, f"{quem} trocou o modo: {anterior.value} → {modo.value}")
        self._barramento.publicar("agentes", "atividade")

    # ------------------------------------------------------------ escrita (hooks)
    def registrar(self, ev: Evento) -> Acao | None:
        """Registra o relato do hook. Para pedidos de permissão/pergunta, devolve o que o hook deve
        fazer (esperar você, aprovar leitura no autônomo, ou negar por uma regra sua); senão, None."""
        return self.registrar_com_motivo(ev)[0]

    def registrar_com_motivo(self, ev: Evento) -> tuple[Acao | None, str | None]:
        """Igual a registrar(), mais o motivo para o agente quando uma regra sua negou."""
        with self._trava:
            self._acao_hook = None
            self._motivo_hook = None
            topicos = self._registrar(ev)
            acao, motivo = self._acao_hook, self._motivo_hook
        self._barramento.publicar(*topicos)
        return acao, motivo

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
                self._ao_nova_sessao(ev.agente)
            if ev.tipo is not TipoEvento.FIM:
                self._conferir_limite(ev.agente, agora, topicos)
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
            self._caixa_preta(ev.agente, ev.tipo.value, texto)
            topicos.add("atividade")
        for observar in self._observadores:
            aviso = observar(ev, novo, agora)
            if aviso:
                self._anotar(ev.agente, TipoEvento.AVISO, aviso)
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
        if self._passo_a_passo(ev.agente) and (concluido := passo_concluido(a.plano, plano)) is not None:
            motivo = limpar_texto(f"passo a passo: concluiu “{concluido}”; espere o Daniel liberar o próximo", 300)
            self._pausar_passo(ev.agente, motivo or "passo a passo")
            topicos.add("controle")
            return novo, f"plano atualizado ({feitos}/{len(plano)} feitos) · pausado no passo a passo"
        return novo, f"plano atualizado ({feitos}/{len(plano)} feitos)"

    def _decisao(self, ev: Evento, a: Agente, agora: datetime, topicos: set[str]) -> tuple[Agente, str | None]:
        if not ev.chave or not ev.resumo:
            raise ValidationFailedError("Pedido de decisão sem chave ou sem resumo.")
        pergunta = ev.tipo is TipoEvento.PERGUNTA
        risco = Risco.NORMAL if pergunta else classificar_risco(ev.ferramenta, ev.detalhe or ev.resumo)
        tipo = TipoDecisao.PERGUNTA if pergunta else TipoDecisao.PERMISSAO
        decisao = self._repo.abrir(
            ev.agente, ev.chave, tipo, ev.ferramenta, ev.resumo, ev.detalhe, risco, ev.opcoes, agora
        )
        if decisao is None:  # o hook relatou a mesma ação de novo: continua esperando
            self._acao_hook = Acao.ESPERAR
            return replace(a, estado=Estado.AGUARDANDO), None
        topicos.add("decisoes")
        # Suas regras vêm ANTES do modo e só deixam mais restrito (perguntar ou negar, nunca aprovar).
        regra = None if pergunta else self._regra(ev.agente, ev.ferramenta, ev.detalhe or ev.resumo)
        acao = combinar(politica(self.modo, tipo, risco), regra)
        self._acao_hook = acao
        if acao is Acao.NEGAR and regra is not None:
            motivo = f"Regra do Daniel #{regra.id}: {regra.motivo}"
            self._motivo_hook = motivo
            self._repo.resolver(ev.agente, ev.chave, StatusDecisao.NEGADA, f"regra #{regra.id}", agora, motivo)
            return replace(a, estado=Estado.TRABALHANDO), _com_prefixo(f"negado pela regra #{regra.id}", ev.resumo)
        if acao is Acao.APROVAR:  # só leitura reconhecida com certeza, e só no modo autônomo
            self._repo.resolver(ev.agente, ev.chave, StatusDecisao.APROVADA, "modo autônomo (leitura)", agora)
            return replace(a, estado=Estado.TRABALHANDO), _com_prefixo("leitura aprovada sozinha", ev.resumo)
        self._talvez_avisar(decisao, agora)
        texto = _com_prefixo("pergunta" if pergunta else "pede permissão", ev.resumo)
        return replace(a, estado=Estado.AGUARDANDO), texto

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

    # ------------------------------------------------------------ decisões pelo painel (etapa 2)
    def decidir(self, decisao_id: int, escolha: Escolha, resposta: str | None, quem: str) -> Decisao:
        """Você decidiu na bancada. O primeiro a decidir vence (painel, outro monitor ou terminal):
        quem chega depois recebe ConflictError. O hook do agente, que está esperando, lê o resultado."""
        d = self._repo.decisao(decisao_id)
        if d is None:
            raise NotFoundError("Decisão não encontrada.")
        texto = limpar_texto(resposta, RESPOSTA_MAX, uma_linha=True)
        if escolha is Escolha.RESPONDER:
            if d.tipo is not TipoDecisao.PERGUNTA:
                raise ValidationFailedError("Só perguntas recebem resposta; use aprovar ou negar.")
            if not texto:
                raise ValidationFailedError("Escreva ou escolha uma resposta.")
            status = StatusDecisao.APROVADA
        else:
            if d.tipo is TipoDecisao.PERGUNTA and escolha is Escolha.APROVAR:
                raise ValidationFailedError("Pergunta se responde; não se aprova.")
            status = StatusDecisao.APROVADA if escolha is Escolha.APROVAR else StatusDecisao.NEGADA
        agora = self._clock.now()
        with self._trava:
            feita = self._repo.resolver(d.agente, d.chave, status, f"painel ({quem})", agora, texto)
            if feita is None:
                atual = self._repo.decisao(decisao_id)
                quem_foi = atual.resolvida_por if atual else "outra tela"
                raise ConflictError(f"Essa decisão já foi resolvida ({quem_foi}).")
            verbo = {Escolha.APROVAR: "aprovou", Escolha.NEGAR: "negou", Escolha.RESPONDER: "respondeu"}[escolha]
            if self._auditoria is not None:
                self._auditoria.record("agente_decisao", agora, None, f"{quem} {verbo} {d.agente}: {d.resumo}"[:300])
            self._anotar(d.agente, TipoEvento.AVISO, f"{quem} {verbo} pela bancada: {texto or d.resumo}")
        self._barramento.publicar("decisoes", "agentes", "atividade")
        return feita

    def resposta_para(self, agente: str, chave: str) -> Decisao | None:
        """O que o hook consulta enquanto espera: a decisão mais recente daquela ação."""
        return self._repo.ultima(validar_nome(agente), chave)

    # ------------------------------------------------------------ chat
    def enviar_mensagem(self, agente: str, texto: str, quem: str) -> Mensagem:
        nome = validar_nome(agente)
        limpo = limpar_texto(texto, MENSAGEM_MAX)
        if not limpo:
            raise ValidationFailedError("A mensagem está vazia.")
        if self._repo.agente(nome) is None:
            raise NotFoundError(f"Agente '{nome}' não encontrado.")
        msg = self._repo.enviar(nome, limpo, quem, self._clock.now())
        with self._trava:
            self._anotar(nome, TipoEvento.AVISO, f"mensagem de {quem}: {limpo}")
        self._barramento.publicar("atividade", "mensagens")
        return msg

    def retirar_mensagens(self, agente: str) -> list[Mensagem]:
        nome = validar_nome(agente)
        if self._pausado(nome):
            # Pausado não recebe mensagens: elas fariam o agente continuar. Ficam guardadas para depois.
            return []
        msgs = self._repo.retirar(nome, self._clock.now())
        if msgs:
            with self._trava:
                self._anotar(nome, TipoEvento.AVISO, f"recebeu {len(msgs)} mensagem(ns) da bancada")
            self._barramento.publicar("atividade", "mensagens")
        return msgs

    def mensagens(self, limite: int = 50) -> list[Mensagem]:
        return self._repo.mensagens(limite)

    def _anotar(self, agente: str, tipo: TipoEvento, texto: str) -> None:
        self._seq += 1
        self._atividade.append(Atividade(self._seq, agente, self._clock.now(), tipo, texto[:300]))
        self._caixa_preta(agente, tipo.value, texto)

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

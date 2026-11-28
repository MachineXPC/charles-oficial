"""O maestro das missões (V3, sistema MISSÃO, MIS-01…07).

Caminho de uma missão (cada seta é uma ação do Daniel, menos as marcadas com *):
  criar → planejar (agente `missao-<id>` em modo plan, worktree própria) →* plano pronto (o agente
  parou: `Stop`) → aprovar o plano (PIN) → executar (sessão nova, modo default, plano no prompt) →*
  terminou (`Stop`) → em revisão (relatório) → aceitar (não faz merge) | ajustar | reverter (PIN).

Garantias:
- R2: nada aqui aprova ou nega pedido do agente; eles continuam indo para a fila. O Charles só
  PAUSA (coleira, loop, trava, orçamento) — pausar é sempre o lado seguro; retomar é do Daniel.
- R10: nenhum push, merge ou PR. Reverter apaga só a branch `agent/missao-<id>`, guardando antes um
  ref em refs/charles/missoes/<id>/ (nada se perde).
- R11: a tarefa do agente vem de modelo fixo + campos do Daniel (domain/missoes.montar_tarefa)."""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from ..domain.agentes import Agente, Estado, Evento, TipoEvento, limpar_texto
from ..domain.errors import ConflictError, DomainError, NotFoundError, ValidationFailedError
from ..domain.missoes import (
    ESTADOS_COM_MUDANCA,
    TRAVA_MINUTOS,
    ArquivoMudado,
    Coleira,
    Conflito,
    EstadoMissao,
    EventoMissao,
    LinhaGantt,
    Missao,
    Placar,
    ResumoMissoes,
    conflitos,
    criaria_ciclo,
    linha_do_tempo,
    montar_placar,
    montar_relatorio,
    montar_tarefa,
    problema,
    resumir,
    transicao,
    validar_dados,
)
from ..domain.missoes import Atividade as AtividadeMissao
from ..domain.uso import Orcamento
from .agentes import AgentesService
from .barramento import Barramento
from .controle import ControleService
from .oficina import OficinaService
from .ports import AuditLog, Clock, MissoesRepository, RuntimeAgentes
from .revisao import RevisaoService
from .verificacoes import VerificacoesService

PREFIXO = "missao-"
ATIVIDADES_MAX = 400  # por missão, em memória (o detector só olha o fim da lista)
_FERRAMENTAS_DE_ARQUIVO = frozenset({"Read", "Edit", "Write", "MultiEdit", "NotebookEdit"})
E = EstadoMissao
V = EventoMissao


def id_do_agente(nome: str) -> int | None:
    if not nome.startswith(PREFIXO):
        return None
    resto = nome.removeprefix(PREFIXO)
    return int(resto) if resto.isdigit() else None


class MissoesService:
    def __init__(
        self,
        repo: MissoesRepository,
        oficina: OficinaService,
        controle: ControleService,
        agentes: AgentesService,
        runtime: RuntimeAgentes,
        revisao: RevisaoService,
        verificacoes: VerificacoesService | None,
        clock: Clock,
        barramento: Barramento,
        auditoria: AuditLog,
        *,
        fuso: tzinfo = UTC,
    ) -> None:
        self._fuso = fuso
        self._repo = repo
        self._oficina = oficina
        self._controle = controle
        self._agentes = agentes
        self._runtime = runtime
        self._revisao = revisao
        self._verificacoes = verificacoes
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._trava = threading.Lock()
        # Detector (MIS-06): ações recentes e minutos ativos, só em memória (reinício zera: o pior
        # caso é detectar um pouco mais tarde).
        self._atividades: dict[int, deque[AtividadeMissao]] = {}
        agentes.ligar_observador(self._observar)

    # ------------------------------------------------------------ leitura
    def listar(self, estados: frozenset[EstadoMissao] | None = None) -> list[Missao]:
        self.verificar_travas()
        return self._repo.listar(estados)

    def obter(self, mid: int) -> Missao:
        m = self._repo.obter(mid)
        if m is None:
            raise NotFoundError(f"Missão #{mid} não encontrada.")
        return m

    def eventos(self, mid: int) -> list[dict[str, Any]]:
        self.obter(mid)
        return self._repo.eventos(mid)

    def plano(self, mid: int) -> list[str]:
        """Aprovado (se já foi) ou o que o agente propôs pelo TodoWrite (enquanto aguarda)."""
        m = self.obter(mid)
        aprovado = self._repo.plano(mid)
        if aprovado or m.agente is None:
            return aprovado
        a = self._agentes.agente(m.agente)
        return [p.texto for p in a.plano] if a else []

    def resumo(self, desde: datetime | None = None) -> ResumoMissoes:
        """MIS-07: desde a última visita (ou 24 h). Só lê."""
        inicio = desde or self._clock.now() - timedelta(hours=24)
        return resumir(self._repo.listar(), self._repo.eventos_desde(inicio), len(self._agentes.pendentes()), inicio)

    def conflitos(self) -> tuple[list[Conflito], list[int]]:
        """MIS-13: arquivos que 2+ missões ativas mudaram (mudanças não commitadas da worktree, as
        mesmas que a Cabine mostra). Um `git diff` por missão ativa, só quando alguém pede — nada
        em segundo plano (R12). Devolve também as missões cuja worktree não deu para ler."""
        por_missao: dict[int, list[str]] = {}
        sem_leitura: list[int] = []
        for m in self._repo.listar(ESTADOS_COM_MUDANCA):
            if m.agente is None:
                continue
            try:
                diff, _ = self._revisao.diff(m.agente)
            except DomainError:
                sem_leitura.append(m.id)
                continue
            por_missao[m.id] = [a.caminho for a in diff.arquivos]
        return conflitos(por_missao), sem_leitura

    def placar(self, dias: int) -> Placar:
        """MIS-16: os últimos `dias` da linha do tempo (até 5000 eventos; só lê, só quando pedem)."""
        return montar_placar(self._repo.eventos_desde(self._clock.now() - timedelta(days=dias), 5000))

    def linha_do_tempo(self, dias: int) -> tuple[datetime, datetime, list[LinhaGantt]]:
        """Gantt: estados de cada missão nos últimos `dias` (só lê, só quando pedem)."""
        agora = self._clock.now()
        inicio = agora - timedelta(days=dias)
        return inicio, agora, linha_do_tempo(self._repo.listar(), self._repo.eventos_desde(inicio, 5000), inicio, agora)

    def plano_aprovado(self, mid: int) -> bool:
        return bool(self._repo.plano(mid))

    def dependencias(self) -> list[tuple[int, int]]:
        return self._repo.dependencias()

    # ------------------------------------------------------------ escrita do Daniel
    def criar(
        self,
        quem: str,
        titulo: str,
        objetivo: str,
        criterios: list[str],
        prioridade: str,
        prazo: date | None,
        orcamento: Orcamento,
        coleira: Coleira,
        repositorio: str | None,
        projeto_id: int | None = None,
    ) -> Missao:
        if repositorio is not None and repositorio not in self._oficina.repositorios():
            raise ValidationFailedError("Repositório fora da lista do core.toml.")
        d = validar_dados(titulo, objetivo, criterios, prioridade, prazo, orcamento, coleira, repositorio, projeto_id)
        m = self._repo.criar(d, quem, self._clock.now())
        self._evento(m, "criada", quem, None, E.BACKLOG, d.titulo)
        return m

    def planejar(self, mid: int, quem: str) -> Missao:
        """BACKLOG → PLANEJANDO (agente novo, modo plan) ou AGUARDANDO_PLANO → PLANEJANDO de novo."""
        with self._trava:
            m = self.obter(mid)
            if m.dados.repositorio is None:
                raise ValidationFailedError("Escolha o repositório da missão antes de planejar.")
            evento = V.REPLANEJAR if m.estado is E.AGUARDANDO_PLANO else V.PLANEJAR
            novo = transicao(m.estado, evento)
            if self._bloqueada_por_dependencia(m):
                raise ConflictError("Esta missão depende de outra que ainda não foi entregue.")
            self._oficina.conferir_janela()  # antes de encerrar a sessão do plano anterior (MIS-17)
            nome = m.nome_agente
            tarefa = montar_tarefa(m, E.PLANEJANDO)
            escopo = list(m.dados.coleira.pastas)
            if evento is V.PLANEJAR:
                inicio = self._oficina.iniciar(nome, m.dados.repositorio, tarefa, quem, escopo=escopo, ensaio=True)
            else:
                self._encerrar_sessao(nome, quem)
                inicio = self._oficina.continuar(nome, m.dados.repositorio, tarefa, quem, escopo=escopo, ensaio=True)
            branch = inicio.pedido.branch
            m2 = replace(m, estado=novo, agente=nome, branch=branch, atualizada_em=self._clock.now())
            self._atividades.pop(mid, None)
            self._salvar(m2, evento.value, quem, m.estado)
            return m2

    def aprovar_plano(self, mid: int, quem: str) -> Missao:
        """MIS-02, com PIN (quem chama já confirmou). Copia o TodoWrite e reinicia em modo default."""
        with self._trava:
            m = self.obter(mid)
            novo = transicao(m.estado, V.APROVAR_PLANO)
            a = self._agentes.agente(m.agente or "")
            passos = [p.texto for p in a.plano] if a else []
            if not passos or m.agente is None or m.dados.repositorio is None:
                raise ValidationFailedError("O agente ainda não montou um plano (TodoWrite): peça outro plano.")
            self._oficina.conferir_janela()  # fora da janela: nada muda (nem o plano salvo, nem a sessão)
            self._repo.salvar_plano(mid, passos)
            self._encerrar_sessao(m.agente, quem)
            tarefa = montar_tarefa(m, E.EXECUTANDO, passos)
            self._oficina.continuar(
                m.agente, m.dados.repositorio, tarefa, quem, escopo=list(m.dados.coleira.pastas), ensaio=False
            )
            m2 = replace(m, estado=novo, atualizada_em=self._clock.now())
            self._atividades.pop(mid, None)
            self._salvar(m2, V.APROVAR_PLANO.value, quem, m.estado, f"plano com {len(passos)} passos")
            return m2

    def ajustar(self, mid: int, instrucao: str, quem: str) -> Missao:
        """Revisão → execução de novo, com uma instrução do Daniel (vai como texto na sessão)."""
        with self._trava:
            m = self.obter(mid)
            novo = transicao(m.estado, V.AJUSTAR)
            texto = limpar_texto(instrucao, 2000, uma_linha=True)
            if not texto or m.agente is None:
                raise ValidationFailedError("Diga o que ajustar.")
            if not self._oficina.enviar(m.agente, f"Ajuste pedido pelo Daniel (missão #{mid}): {texto}", quem):
                raise ConflictError("A sessão do agente não está aberta: peça outro plano para recomeçar.")
            m2 = replace(m, estado=novo, atualizada_em=self._clock.now())
            self._salvar(m2, V.AJUSTAR.value, quem, m.estado, texto[:300])
            return m2

    def aceitar(self, mid: int, quem: str) -> Missao:
        """Aceitar não faz merge (R10): fecha a sessão e deixa a branch para o Daniel."""
        with self._trava:
            m = self.obter(mid)
            novo = transicao(m.estado, V.ACEITAR)
            self.relatorio(mid)  # garante o relatório gravado com o estado final do diff
            if m.agente:
                self._encerrar_sessao(m.agente, quem)
            m2 = replace(m, estado=novo, atualizada_em=self._clock.now())
            self._salvar(m2, V.ACEITAR.value, quem, m.estado)
            return m2

    def pausar(self, mid: int, quem: str, motivo: str | None = None) -> Missao:
        with self._trava:
            m = self.obter(mid)
            novo = transicao(m.estado, V.PAUSAR)
            if m.agente:
                self._controle.parar(m.agente, quem, motivo or f"missão #{mid} pausada pelo Daniel")
            m2 = replace(m, estado=novo, antes_da_pausa=m.estado, motivo_pausa=motivo, atualizada_em=self._clock.now())
            self._salvar(m2, V.PAUSAR.value, quem, m.estado, motivo)
            return m2

    def retomar(self, mid: int, quem: str) -> Missao:
        with self._trava:
            m = self.obter(mid)
            novo = transicao(m.estado, V.RETOMAR, m.antes_da_pausa)
            if m.agente:
                self._controle.retomar(m.agente, quem)
            m2 = replace(m, estado=novo, antes_da_pausa=None, motivo_pausa=None, atualizada_em=self._clock.now())
            self._atividades.pop(mid, None)  # recomeça a contar o laço
            self._salvar(m2, V.RETOMAR.value, quem, m.estado)
            return m2

    def cancelar(self, mid: int, quem: str) -> Missao:
        """Encerra a sessão; a worktree e a branch ficam (para descartar, use reverter)."""
        with self._trava:
            m = self.obter(mid)
            novo = transicao(m.estado, V.CANCELAR)
            if m.agente and m.estado.com_agente:
                self._encerrar_sessao(m.agente, quem)
            m2 = replace(m, estado=novo, antes_da_pausa=None, atualizada_em=self._clock.now())
            self._salvar(m2, V.CANCELAR.value, quem, m.estado)
            return m2

    def reverter(self, mid: int, quem: str) -> Missao:
        """MIS-05, com PIN + confirmação (quem chama conferiu os dois). Descarta SÓ a branch da
        missão, guardando antes refs/charles/missoes/<id>/{branch,wip}. Nunca toca a main."""
        with self._trava:
            m = self.obter(mid)
            novo = transicao(m.estado, V.REVERTER)
            if m.agente is None or m.branch is None or m.dados.repositorio is None:
                raise ValidationFailedError("Esta missão não criou branch: use Cancelar.")
            self._encerrar_sessao(m.agente, quem)
            worktree = self._oficina.worktree_de(m.agente)
            guardar = f"refs/charles/missoes/{mid}"
            if worktree is None or not self._runtime.descartar(m.dados.repositorio, m.branch, worktree, guardar):
                raise ConflictError("Não deu para descartar a branch (nada foi apagado). Veja os logs do Core.")
            m2 = replace(m, estado=novo, antes_da_pausa=None, atualizada_em=self._clock.now())
            self._salvar(m2, V.REVERTER.value, quem, m.estado, f"branch {m.branch} descartada; guardada em {guardar}")
            return m2

    def depender(self, mid: int, depende_de: int, quem: str) -> None:
        """MIS-08: `mid` só pode ser planejada depois que `depende_de` for entregue. Sem ciclos."""
        self.obter(mid)
        self.obter(depende_de)
        if criaria_ciclo(self._repo.dependencias(), (mid, depende_de)):
            raise ValidationFailedError("Essa dependência criaria um ciclo entre missões.")
        self._repo.adicionar_dependencia(mid, depende_de)
        self._auditoria.record(
            "missao_dependencia", self._clock.now(), None, f"{quem}: #{mid} depende de #{depende_de}"
        )
        self._barramento.publicar("missoes")

    def independer(self, mid: int, depende_de: int, quem: str) -> bool:
        ok = self._repo.remover_dependencia(mid, depende_de)
        if ok:
            self._auditoria.record("missao_dependencia", self._clock.now(), None, f"{quem}: #{mid} sem #{depende_de}")
            self._barramento.publicar("missoes")
        return ok

    # ------------------------------------------------------------ relatório (MIS-04)
    def relatorio(self, mid: int) -> dict[str, Any] | None:
        """Gerado (e gravado) quando a missão chega em revisão; antes disso, None."""
        m = self.obter(mid)
        if m.estado not in (E.EM_REVISAO, E.ENTREGUE) and self._repo.relatorio(mid) is None:
            return None
        if m.estado is E.EM_REVISAO or self._repo.relatorio(mid) is None:
            self._repo.salvar_relatorio(mid, self._clock.now(), self._montar_relatorio(m))
        return self._repo.relatorio(mid)

    def _montar_relatorio(self, m: Missao) -> dict[str, Any]:
        arquivos: list[ArquivoMudado] = []
        if m.agente:
            try:
                diff, _ = self._revisao.diff(m.agente)
                arquivos = [
                    ArquivoMudado(
                        a.caminho,
                        sum(t.adicionadas for t in a.trechos),
                        sum(t.removidas for t in a.trechos),
                        a.novo,
                        a.apagado,
                    )
                    for a in diff.arquivos
                ]
            except DomainError:
                arquivos = []  # sem worktree legível: o relatório diz o que sabe
        testes: list[tuple[str, bool]] = []
        if self._verificacoes is not None and m.agente:
            testes = [(r.nome, r.ok) for r in self._verificacoes.ultimos(m.agente)]
        decisoes = [
            (d.resumo, d.risco.value, d.status.value) for d in self._agentes.resolvidas(200) if d.agente == m.agente
        ]
        pastas = m.dados.coleira.pastas
        fora = [
            a.caminho
            for a in arquivos
            if pastas and not any(p in (".", a.caminho) or a.caminho.startswith(p + "/") for p in pastas)
        ]
        return montar_relatorio(m, self._repo.plano(m.id), arquivos, testes, decisoes, fora)

    # ------------------------------------------------------------ eventos dos agentes
    def _observar(self, ev: Evento, agente: Agente, agora: datetime) -> str | None:
        """Chamado DENTRO da trava do AgentesService (ver ligar_observador): só lê/grava missões e
        pausa pela via sem trava do ControleService. NÃO pega a trava daqui: as ações do Daniel
        seguram esta trava e, dentro dela, iniciam agentes (o que registra eventos na trava do
        AgentesService) — pegar as duas em ordem inversa travaria o Core."""
        mid = id_do_agente(ev.agente)
        if mid is None:
            return None
        m = self._repo.obter(mid)
        if m is None or m.agente != ev.agente:
            return None
        if ev.tipo is TipoEvento.PARADO and m.estado in (E.PLANEJANDO, E.EXECUTANDO):
            evento = V.PLANO_PRONTO if m.estado is E.PLANEJANDO else V.TERMINOU
            m2 = replace(m, estado=transicao(m.estado, evento), atualizada_em=agora)
            self._salvar(m2, evento.value, "charles", m.estado)
            if m2.estado is E.AGUARDANDO_PLANO:
                return f"missão #{mid}: plano pronto, esperando você aprovar"
            return f"missão #{mid}: execução terminou, esperando sua revisão"
        if ev.tipo is TipoEvento.ACAO and m.estado in (E.PLANEJANDO, E.EXECUTANDO):
            return self._detectar(m, ev, agente, agora)
        return None

    def _detectar(self, m: Missao, ev: Evento, agente: Agente, agora: datetime) -> str | None:
        lista = self._atividades.setdefault(m.id, deque(maxlen=ATIVIDADES_MAX))
        caminho = None
        if ev.ferramenta in _FERRAMENTAS_DE_ARQUIVO and ev.resumo and " " in ev.resumo:
            caminho = ev.resumo.split(" ", 1)[1].split("\n", 1)[0].strip() or None
        # Hora LOCAL: o horário da coleira ("08:00-18:00") é o do relógio do Daniel, não o UTC do banco.
        # (Datas com fuso continuam comparáveis entre si, então a trava e o laço não mudam.)
        em = agora.astimezone(self._fuso)
        lista.append(AtividadeMissao(em, f"{ev.ferramenta}:{(ev.resumo or '')[:200]}", ev.ferramenta, caminho))
        # Minutos desde o início da sessão (aproximação do tempo ativo; o uso exato vem da caixa-preta).
        ativo = agora - agente.iniciado_em
        # A trava ("sem evento há X min") NÃO é olhada aqui: um intervalo grande antes desta ação pode
        # ser só o agente esperando a sua decisão. Ela fica em verificar_travas.
        motivo = problema(m, list(lista), agora, ativo, trava_minutos=10**9)
        if motivo is None:
            return None
        self._controle.pausar_pelo_charles(ev.agente, f"missão #{m.id}: {motivo}")
        m2 = replace(m, estado=E.PAUSADA, antes_da_pausa=m.estado, motivo_pausa=motivo[:300], atualizada_em=agora)
        self._salvar(m2, "pausa_automatica", "charles", m.estado, motivo)
        return f"missão #{m.id} pausada: {motivo} (retome quando conferir)"

    def verificar_travas(self) -> None:
        """MIS-06, a parte "sem evento há X min": não chega evento nenhum para disparar, então é
        conferida quando alguém olha as missões (sem laço de fundo, R12). Esperando o Daniel (pedido
        na fila) não é trava. Depois de reiniciar o Core, vale o último registro do agente."""
        agora = self._clock.now()
        for m in self._repo.listar(frozenset({E.PLANEJANDO, E.EXECUTANDO})):
            a = self._agentes.agente(m.agente) if m.agente else None
            if a is None or m.agente is None or a.estado is Estado.AGUARDANDO:
                continue
            lista = self._atividades.get(m.id)
            ultimo = max([m.atualizada_em, a.atualizado_em, *([lista[-1].em] if lista else [])])
            if agora - ultimo >= timedelta(minutes=TRAVA_MINUTOS):
                motivo = f"sem nenhum evento há {TRAVA_MINUTOS} min (travado?)"
                self._controle.pausar_pelo_charles(m.agente, f"missão #{m.id}: {motivo}")
                m2 = replace(m, estado=E.PAUSADA, antes_da_pausa=m.estado, motivo_pausa=motivo, atualizada_em=agora)
                self._salvar(m2, "pausa_automatica", "charles", m.estado, motivo)
                self._agentes.anotar(m.agente, TipoEvento.AVISO, f"missão #{m.id} pausada: {motivo}")

    # ------------------------------------------------------------ apoio
    def _bloqueada_por_dependencia(self, m: Missao) -> bool:
        antes = [b for a, b in self._repo.dependencias() if a == m.id]
        return any((x := self._repo.obter(b)) is not None and x.estado is not E.ENTREGUE for b in antes)

    def _encerrar_sessao(self, agente: str, quem: str) -> None:
        if agente in self._runtime.sessoes():
            self._controle.encerrar(agente, quem)

    def _salvar(self, m: Missao, tipo: str, por: str, de: EstadoMissao | None, texto: str | None = None) -> None:
        self._repo.salvar(m)
        self._evento(m, tipo, por, de, m.estado, texto)

    def _evento(
        self, m: Missao, tipo: str, por: str, de: EstadoMissao | None, para: EstadoMissao, texto: str | None
    ) -> None:
        agora = self._clock.now()
        self._repo.registrar_evento(m.id, agora, tipo, por, de, para, texto[:1000] if texto else None)
        detalhe = f"{por}: missão #{m.id} {tipo}" + (f" ({de.value} → {para.value})" if de and de is not para else "")
        self._auditoria.record("missao_" + tipo[:30], agora, None, detalhe[:300])
        self._barramento.publicar("missoes")

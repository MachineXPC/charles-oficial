"""Missões (V3, sistema MISSÃO, MIS-01/02/03/05/06/08): regras puras.

Uma missão é um objetivo do Daniel que um agente planeja e executa. O caminho é sempre:
backlog → planejando (modo plan) → aguardando_plano → [Daniel aprova com PIN] → executando →
em_revisao → entregue (aceitar não faz merge) | cancelada (reverter descarta só a branch).

Nada aqui decide risco (R2): os pedidos de permissão do agente continuam indo para a fila. As
regras de "pausar" (trava, loop, orçamento, coleira) só pausam — pausar é sempre o lado seguro."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum

from .agentes import limpar_texto
from .errors import ValidationFailedError
from .git import validar_caminho_relativo
from .uso import Orcamento, estourou

TITULO_MAX = 120
OBJETIVO_MAX = 4000
CRITERIOS_MAX = 20
CRITERIO_MAX = 300
PASTAS_MAX = 20
FERRAMENTAS_MAX = 30
LOOP_REPETICOES = 5  # a mesma ação N vezes seguidas = provável laço
TRAVA_MINUTOS = 15  # executando sem nenhum evento por X min = provavelmente travado


class EstadoMissao(StrEnum):
    BACKLOG = "backlog"
    PLANEJANDO = "planejando"
    AGUARDANDO_PLANO = "aguardando_plano"
    EXECUTANDO = "executando"
    EM_REVISAO = "em_revisao"
    ENTREGUE = "entregue"
    PAUSADA = "pausada"
    CANCELADA = "cancelada"

    @property
    def final(self) -> bool:
        return self in (EstadoMissao.ENTREGUE, EstadoMissao.CANCELADA)

    @property
    def com_agente(self) -> bool:
        """Estados em que um agente está (ou pode estar) rodando pela missão."""
        return self in (EstadoMissao.PLANEJANDO, EstadoMissao.EXECUTANDO, EstadoMissao.PAUSADA)


class EventoMissao(StrEnum):
    PLANEJAR = "planejar"  # Daniel: começar o planejamento (agente em modo plan)
    PLANO_PRONTO = "plano_pronto"  # o agente terminou a vez no modo plan
    APROVAR_PLANO = "aprovar_plano"  # Daniel, com PIN (MIS-02)
    REPLANEJAR = "replanejar"  # Daniel: pedir outro plano
    TERMINOU = "terminou"  # o agente terminou a execução
    AJUSTAR = "ajustar"  # Daniel: voltar a executar depois da revisão
    ACEITAR = "aceitar"  # Daniel: aceitar a entrega (não faz merge)
    PAUSAR = "pausar"  # Daniel ou o detector/coleira
    RETOMAR = "retomar"  # Daniel
    CANCELAR = "cancelar"  # Daniel: parar de vez (a branch fica)
    REVERTER = "reverter"  # Daniel, PIN + confirmação: descarta a branch da missão (MIS-05)


E = EstadoMissao
V = EventoMissao
_TRANSICOES: dict[tuple[EstadoMissao, EventoMissao], EstadoMissao] = {
    (E.BACKLOG, V.PLANEJAR): E.PLANEJANDO,
    (E.PLANEJANDO, V.PLANO_PRONTO): E.AGUARDANDO_PLANO,
    (E.AGUARDANDO_PLANO, V.APROVAR_PLANO): E.EXECUTANDO,
    (E.AGUARDANDO_PLANO, V.REPLANEJAR): E.PLANEJANDO,
    (E.EXECUTANDO, V.TERMINOU): E.EM_REVISAO,
    (E.EM_REVISAO, V.AJUSTAR): E.EXECUTANDO,
    (E.EM_REVISAO, V.ACEITAR): E.ENTREGUE,
}
_PAUSAVEIS = (E.PLANEJANDO, E.EXECUTANDO)
_REVERSIVEIS = (E.PLANEJANDO, E.AGUARDANDO_PLANO, E.EXECUTANDO, E.EM_REVISAO, E.PAUSADA)

# Matriz de PIN (6.7): aprovar o plano e reverter a missão inteira. O resto não pede.
EXIGE_PIN = frozenset({V.APROVAR_PLANO, V.REVERTER})
EXIGE_CONFIRMACAO = frozenset({V.REVERTER, V.CANCELAR})


def transicao(atual: EstadoMissao, evento: EventoMissao, antes_da_pausa: EstadoMissao | None = None) -> EstadoMissao:
    """Próximo estado, ou ValidationFailedError com uma frase que o Daniel entende."""
    if atual.final:
        raise ValidationFailedError(f"A missão já está {atual.value}: nada mais muda.")
    if evento is V.CANCELAR:
        return E.CANCELADA
    if evento is V.REVERTER:
        if atual not in _REVERSIVEIS:
            raise ValidationFailedError("Só dá para reverter uma missão que já criou a branch.")
        return E.CANCELADA
    if evento is V.PAUSAR:
        if atual not in _PAUSAVEIS:
            raise ValidationFailedError(f"Uma missão {atual.value} não tem agente para pausar.")
        return E.PAUSADA
    if evento is V.RETOMAR:
        if atual is not E.PAUSADA or antes_da_pausa is None or antes_da_pausa not in _PAUSAVEIS:
            raise ValidationFailedError("Só dá para retomar uma missão pausada.")
        return antes_da_pausa
    novo = _TRANSICOES.get((atual, evento))
    if novo is None:
        raise ValidationFailedError(f"Não dá para '{evento.value}' uma missão {atual.value}.")
    return novo


class Prioridade(StrEnum):
    BAIXA = "baixa"
    MEDIA = "media"
    ALTA = "alta"


@dataclass(frozen=True, slots=True)
class Coleira:
    """MIS-03: o que o agente da missão pode. Estourou ⇒ pausa e avisa (nunca nega sozinho, R2).

    `pastas` vazio = o repositório todo; `ferramentas` vazio = qualquer uma (os pedidos de risco
    continuam indo à fila); `horario` = janela "HH:MM-HH:MM" (pode cruzar a meia-noite) ou None."""

    pastas: tuple[str, ...] = ()
    ferramentas: tuple[str, ...] = ()
    horario: tuple[int, int] | None = None  # minutos desde 00:00 (início, fim)


@dataclass(frozen=True, slots=True)
class DadosMissao:
    titulo: str
    objetivo: str
    criterios: tuple[str, ...] = ()
    prioridade: Prioridade = Prioridade.MEDIA
    prazo: date | None = None
    orcamento: Orcamento = field(default_factory=Orcamento)
    coleira: Coleira = field(default_factory=Coleira)
    repositorio: str | None = None
    projeto_id: int | None = None


@dataclass(frozen=True, slots=True)
class Missao:
    id: int
    dados: DadosMissao
    estado: EstadoMissao
    criada_em: datetime
    atualizada_em: datetime
    agente: str | None = None
    branch: str | None = None
    antes_da_pausa: EstadoMissao | None = None
    motivo_pausa: str | None = None

    @property
    def nome_agente(self) -> str:
        """Nome fixo do agente da missão: dá para achar a missão pelo agente e vice-versa."""
        return f"missao-{self.id}"


_HORARIO = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")
_FERRAMENTA = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")


def validar_horario(texto: str | None) -> tuple[int, int] | None:
    if texto is None or not texto.strip():
        return None
    m = _HORARIO.fullmatch(texto.strip())
    if not m:
        raise ValidationFailedError("Horário da coleira no formato HH:MM-HH:MM (ex.: 08:00-18:00).")
    ini, fim = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])
    if ini == fim:
        raise ValidationFailedError("A janela de horário precisa ter duração.")
    return ini, fim


def validar_coleira(pastas: Sequence[str] = (), ferramentas: Sequence[str] = (), horario: str | None = None) -> Coleira:
    if len(pastas) > PASTAS_MAX or len(ferramentas) > FERRAMENTAS_MAX:
        raise ValidationFailedError(f"Coleira: até {PASTAS_MAX} pastas e {FERRAMENTAS_MAX} ferramentas.")
    ps = tuple(dict.fromkeys(validar_caminho_relativo(p.strip().rstrip("/")) for p in pastas if p.strip()))
    fs = tuple(dict.fromkeys(f.strip() for f in ferramentas if f.strip()))
    if not all(_FERRAMENTA.fullmatch(f) for f in fs):
        raise ValidationFailedError("Coleira: nome de ferramenta inválido (ex.: Read, Edit, Bash).")
    return Coleira(ps, fs, validar_horario(horario))


def validar_dados(
    titulo: str,
    objetivo: str,
    criterios: Sequence[str] = (),
    prioridade: str = "media",
    prazo: date | None = None,
    orcamento: Orcamento | None = None,
    coleira: Coleira | None = None,
    repositorio: str | None = None,
    projeto_id: int | None = None,
) -> DadosMissao:
    """Campos do Daniel, limpos (R4). Viram parte do prompt do agente: por isso passam por
    `limpar_texto` e têm tamanho máximo."""
    t = limpar_texto(titulo, TITULO_MAX, uma_linha=True)
    if not t:
        raise ValidationFailedError("Dê um título à missão.")
    o = limpar_texto(objetivo, OBJETIVO_MAX)
    if not o or not o.strip():
        raise ValidationFailedError("Descreva o objetivo da missão.")
    if len(criterios) > CRITERIOS_MAX:
        raise ValidationFailedError(f"No máximo {CRITERIOS_MAX} critérios de aceite.")
    cs = tuple(c for c in (limpar_texto(x, CRITERIO_MAX, uma_linha=True) for x in criterios) if c)
    try:
        p = Prioridade(prioridade)
    except ValueError:
        raise ValidationFailedError("Prioridade: baixa, media ou alta.") from None
    orc = orcamento or Orcamento()
    for v in (orc.max_acoes, orc.max_minutos):
        if v is not None and not 1 <= v <= 100_000:
            raise ValidationFailedError("Orçamento: um número entre 1 e 100000 (ou vazio = sem limite).")
    return DadosMissao(t, o.strip(), cs, p, prazo, orc, coleira or Coleira(), repositorio, projeto_id)


# ------------------------------------------------------------------ prompt (R11)
def montar_tarefa(m: Missao, fase: EstadoMissao, plano_aprovado: Sequence[str] = ()) -> str:
    """Tarefa entregue ao agente, de um MODELO FIXO + campos da missão (já limpos). Nunca leva notas
    nem saída de outro agente (R11). O cabeçalho com as regras vem de `runtime.montar_prompt`."""
    d = m.dados
    linhas = [f"Missão #{m.id}: {d.titulo}", "", "Objetivo:", d.objetivo]
    if d.criterios:
        linhas += ["", "Critérios de aceite:", *(f"- {c}" for c in d.criterios)]
    if fase is EstadoMissao.PLANEJANDO:
        linhas += [
            "",
            "Fase: PLANEJAMENTO. Monte o plano com o TodoWrite (passos curtos e verificáveis) e pare.",
            "O Daniel vai aprovar o plano antes de qualquer execução.",
        ]
    else:
        linhas += ["", "Fase: EXECUÇÃO do plano aprovado pelo Daniel:"]
        linhas += [f"{i}. {p}" for i, p in enumerate(plano_aprovado, 1)] or ["(sem plano registrado)"]
        linhas += ["Siga o plano; se precisar mudar, explique e peça antes."]
    return "\n".join(linhas)


# ------------------------------------------------------------------ detector (MIS-06) e coleira (MIS-03)
@dataclass(frozen=True, slots=True)
class Atividade:
    em: datetime
    assinatura: str  # ex.: "Bash:make test" — o que conta para "mesma ação"
    ferramenta: str | None = None
    caminho: str | None = None


def dentro_do_horario(janela: tuple[int, int] | None, agora: datetime) -> bool:
    if janela is None:
        return True
    ini, fim = janela
    m = agora.hour * 60 + agora.minute
    return ini <= m < fim if ini < fim else (m >= ini or m < fim)


def fora_da_coleira(c: Coleira, a: Atividade) -> str | None:
    if c.ferramentas and a.ferramenta and a.ferramenta not in c.ferramentas:
        return f"ferramenta {a.ferramenta} fora da coleira"
    if c.pastas and a.caminho:
        dentro = any(p in (".", a.caminho) or a.caminho.startswith(p + "/") for p in c.pastas)
        if not dentro:
            return f"{a.caminho} fora das pastas da coleira"
    if not dentro_do_horario(c.horario, a.em):
        return "fora do horário da coleira"
    return None


def em_loop(atividades: Sequence[Atividade], repeticoes: int = LOOP_REPETICOES) -> str | None:
    """A mesma ação `repeticoes` vezes seguidas no fim da lista (a mais recente por último)."""
    if len(atividades) < repeticoes:
        return None
    ultimas = {a.assinatura for a in atividades[-repeticoes:]}
    if len(ultimas) == 1:
        return f"a mesma ação {repeticoes} vezes seguidas ({next(iter(ultimas))[:80]})"
    return None


def problema(
    m: Missao,
    atividades: Sequence[Atividade],
    agora: datetime,
    ativo: timedelta,
    trava_minutos: int = TRAVA_MINUTOS,
) -> str | None:
    """Motivo para pausar a missão agora, ou None. Só vale com um agente trabalhando por ela."""
    if m.estado not in (EstadoMissao.PLANEJANDO, EstadoMissao.EXECUTANDO):
        return None
    motivo = estourou(len(atividades), ativo, m.dados.orcamento)
    if motivo:
        return motivo
    if atividades:
        fora = fora_da_coleira(m.dados.coleira, atividades[-1])
        if fora:
            return fora
    loop = em_loop(atividades)
    if loop:
        return loop
    ultimo = atividades[-1].em if atividades else m.atualizada_em
    if agora - ultimo >= timedelta(minutes=trava_minutos):
        return f"sem nenhum evento há {trava_minutos} min (travado?)"
    return None


# ------------------------------------------------------------------ relatório de entrega (MIS-04)
@dataclass(frozen=True, slots=True)
class ArquivoMudado:
    caminho: str
    adicionadas: int
    removidas: int
    novo: bool = False
    apagado: bool = False


def montar_relatorio(
    m: Missao,
    plano: Sequence[str],
    arquivos: Sequence[ArquivoMudado],
    testes: Sequence[tuple[str, bool]],
    decisoes: Sequence[tuple[str, str, str]],
    fora_das_pastas: Sequence[str] = (),
) -> dict[str, object]:
    """O que mudou, testes que o DANIEL rodou (nada roda sozinho, R2), riscos e como desfazer.

    `testes` = (nome, passou); `decisoes` = (resumo, risco, status) dos pedidos do agente. Tudo
    já veio sanitizado de quem chama (diff e decisões passam por limpar_texto na entrada)."""
    riscos: list[str] = []
    altos = [r for r, risco, _ in decisoes if risco in ("alto", "irreversivel")]
    if altos:
        riscos.append(f"{len(altos)} pedido(s) de risco alto/irreversível durante a missão.")
    negados = [r for r, _, status in decisoes if status == "negada"]
    if negados:
        riscos.append(f"{len(negados)} pedido(s) negado(s): confira se o agente contornou.")
    if fora_das_pastas:
        riscos.append("Arquivos fora das pastas da coleira: " + ", ".join(fora_das_pastas[:10]) + ".")
    if not testes:
        riscos.append("Nenhuma verificação foi rodada (testes/lint/tipos são acionados por você).")
    elif not all(ok for _, ok in testes):
        riscos.append("Há verificação falhando.")
    return {
        "missao": m.id,
        "titulo": m.dados.titulo,
        "criterios": list(m.dados.criterios),
        "plano": list(plano),
        "arquivos": [
            {
                "caminho": a.caminho,
                "adicionadas": a.adicionadas,
                "removidas": a.removidas,
                "novo": a.novo,
                "apagado": a.apagado,
            }
            for a in arquivos
        ],
        "total": {
            "arquivos": len(arquivos),
            "adicionadas": sum(a.adicionadas for a in arquivos),
            "removidas": sum(a.removidas for a in arquivos),
        },
        "testes": [{"nome": n, "ok": ok} for n, ok in testes],
        "riscos": riscos,
        "desfazer": (
            f"Aceitar não faz merge: o trabalho está na branch {m.branch or 'da missão'}. Para jogar fora, "
            "use Reverter (PIN): a worktree e a branch saem, mas ficam guardadas em "
            f"refs/charles/missoes/{m.id}/ (dá para recuperar com git branch <nome> <ref>)."
        ),
    }


def relatorio_markdown(r: dict[str, object]) -> str:
    """Exportação (NUC-32). Recebe o que `montar_relatorio` devolveu (já sanitizado)."""
    linhas = [f"# Missão #{r['missao']}: {r['titulo']}", ""]
    criterios = r.get("criterios") or []
    if isinstance(criterios, list) and criterios:
        linhas += ["## Critérios de aceite", *(f"- {c}" for c in criterios), ""]
    total = r.get("total")
    if isinstance(total, dict):
        linhas += [
            "## O que mudou",
            f"{total['arquivos']} arquivo(s), +{total['adicionadas']} −{total['removidas']}",
        ]
    arquivos = r.get("arquivos")
    if isinstance(arquivos, list):
        linhas += [f"- `{a['caminho']}` +{a['adicionadas']} −{a['removidas']}" for a in arquivos]
    testes = r.get("testes")
    linhas += ["", "## Verificações"]
    if isinstance(testes, list) and testes:
        linhas += [f"- {t['nome']}: {'ok' if t['ok'] else 'FALHOU'}" for t in testes]
    else:
        linhas.append("- nenhuma rodada")
    riscos = r.get("riscos")
    linhas += ["", "## Riscos"]
    linhas += [f"- {x}" for x in riscos] if isinstance(riscos, list) and riscos else ["- nenhum apontado"]
    linhas += ["", "## Como desfazer", str(r.get("desfazer", ""))]
    return "\n".join(linhas) + "\n"


# ------------------------------------------------------------------ resumo da manhã (MIS-07)
@dataclass(frozen=True, slots=True)
class ResumoMissoes:
    desde: datetime
    andaram: tuple[tuple[int, str, str], ...]  # (id, título, estado atual) das que mudaram de estado
    pausas: tuple[tuple[int, str, str], ...]  # (id, título, motivo) das pausas automáticas
    esperando_voce: tuple[tuple[int, str, str], ...]  # (id, título, estado): plano ou revisão
    entregues: int
    pedidos_na_fila: int


def resumir(
    missoes: Sequence[Missao], eventos: Sequence[dict[str, object]], pedidos_na_fila: int, desde: datetime
) -> ResumoMissoes:
    """O que aconteceu desde a última vez que o Daniel olhou. `eventos` = linha do tempo das missões
    desde `desde` (com `missao_id`, `tipo`, `para`, `texto`)."""
    por_id = {m.id: m for m in missoes}
    mudaram: dict[int, None] = {}
    pausas: list[tuple[int, str, str]] = []
    entregues = 0
    for e in eventos:
        mid = e.get("missao_id")
        if not isinstance(mid, int) or mid not in por_id:
            continue
        if e.get("para") and e.get("tipo") != "criada":
            mudaram[mid] = None
        if e.get("tipo") == "pausa_automatica":
            pausas.append((mid, por_id[mid].dados.titulo, str(e.get("texto") or "")))
        if e.get("para") == EstadoMissao.ENTREGUE.value:
            entregues += 1
    esperando = tuple(
        (m.id, m.dados.titulo, m.estado.value)
        for m in missoes
        if m.estado in (EstadoMissao.AGUARDANDO_PLANO, EstadoMissao.EM_REVISAO)
    )
    andaram = tuple((mid, por_id[mid].dados.titulo, por_id[mid].estado.value) for mid in mudaram)
    return ResumoMissoes(desde, andaram, tuple(pausas), esperando, entregues, pedidos_na_fila)


def linha_telegram(r: ResumoMissoes) -> str | None:
    """Só contagens (o Telegram é de fora, R3): nada de título, objetivo ou motivo."""
    if not (r.andaram or r.pausas or r.esperando_voce):
        return None
    partes = [f"{len(r.andaram)} andaram"]
    if r.entregues:
        partes.append(f"{r.entregues} entregue(s)")
    if r.pausas:
        partes.append(f"{len(r.pausas)} pausa(s) automática(s)")
    if r.esperando_voce:
        partes.append(f"{len(r.esperando_voce)} esperando você")
    return "• 🎯 Missões: " + " · ".join(partes)


# ------------------------------------------------------------------ dependências (MIS-08)
def criaria_ciclo(arestas: Iterable[tuple[int, int]], nova: tuple[int, int]) -> bool:
    """`(a, b)` = "a depende de b". A nova aresta fecha um ciclo se b já chega em a."""
    a, b = nova
    if a == b:
        return True
    grafo: dict[int, set[int]] = {}
    for x, y in arestas:
        grafo.setdefault(x, set()).add(y)
    vistos: set[int] = set()
    pilha = [b]
    while pilha:
        n = pilha.pop()
        if n == a:
            return True
        if n in vistos:
            continue
        vistos.add(n)
        pilha.extend(grafo.get(n, ()))
    return False


# ------------------------------------------------------------------ conflitos (MIS-13)
# Missões que ainda mexem no código. Entregue/cancelada já saíram; backlog e planejando ainda não
# tocaram em nada (planejar é modo plan).
ESTADOS_COM_MUDANCA = frozenset({EstadoMissao.EXECUTANDO, EstadoMissao.EM_REVISAO, EstadoMissao.PAUSADA})


@dataclass(frozen=True, slots=True)
class Conflito:
    arquivo: str
    missoes: tuple[int, ...]


def conflitos(arquivos_por_missao: Mapping[int, Iterable[str]]) -> list[Conflito]:
    """Arquivos tocados por 2+ missões. Só AVISA (quem decide a ordem do merge é o Daniel)."""
    quem: dict[str, set[int]] = {}
    for mid, arquivos in arquivos_por_missao.items():
        for arq in set(arquivos):
            quem.setdefault(arq, set()).add(mid)
    return [Conflito(arq, tuple(sorted(ids))) for arq, ids in sorted(quem.items()) if len(ids) > 1]


# ------------------------------------------------------------------ linha do tempo (Gantt)
GANTT_MAX = 50


@dataclass(frozen=True, slots=True)
class TrechoEstado:
    estado: EstadoMissao
    de: datetime
    ate: datetime
    aberto: bool  # a missão ainda está nesse estado agora


@dataclass(frozen=True, slots=True)
class LinhaGantt:
    missao_id: int
    titulo: str
    prazo: date | None
    trechos: tuple[TrechoEstado, ...]


def _estado(valor: object) -> EstadoMissao | None:
    try:
        return EstadoMissao(str(valor))
    except ValueError:
        return None


def linha_do_tempo(
    missoes: Iterable[Missao],
    eventos: Iterable[Mapping[str, object]],
    inicio: datetime,
    agora: datetime,
    limite: int = GANTT_MAX,
) -> list[LinhaGantt]:
    """Intervalos em cada estado, de `inicio` até `agora`, só a partir das transições gravadas
    (`de`/`para` de `missao_eventos`): nada é estimado. O estado no começo da janela é o `de` da
    primeira transição dentro dela (ou o estado atual, se não houve nenhuma). Missão que já tinha
    terminado antes da janela fica de fora; depois de entregue/cancelada a barra para."""
    por_missao: dict[int, list[tuple[datetime, EstadoMissao | None, EstadoMissao]]] = {}
    for e in eventos:
        em, para, mid = e.get("em"), _estado(e.get("para")), e.get("missao_id")
        if isinstance(em, datetime) and para is not None and isinstance(mid, int) and inicio <= em <= agora:
            por_missao.setdefault(mid, []).append((em, _estado(e.get("de")), para))
    linhas: list[LinhaGantt] = []
    recentes = sorted(missoes, key=lambda m: (m.atualizada_em, m.id), reverse=True)
    for m in recentes:
        trans = sorted(por_missao.get(m.id, []), key=lambda t: t[0])
        if not trans and (m.estado.final or m.criada_em > agora):
            continue  # terminou antes da janela (ou relógio torto): nada para desenhar
        comeco = max(m.criada_em, inicio)
        atual = (trans[0][1] or trans[0][2]) if trans else m.estado
        trechos: list[TrechoEstado] = []
        for em, _de, para in trans:
            if para is atual:
                continue  # evento que não mudou de estado (ex.: dependência): a barra segue inteira
            if em > comeco:
                trechos.append(TrechoEstado(atual, comeco, em, False))
            comeco, atual = max(em, comeco), para
        if not atual.final:
            trechos.append(TrechoEstado(atual, comeco, agora, True))
        if trechos:
            linhas.append(LinhaGantt(m.id, m.dados.titulo, m.dados.prazo, tuple(trechos)))
        if len(linhas) >= limite:
            break
    return sorted(linhas, key=lambda linha: (linha.trechos[0].de, linha.missao_id))


@dataclass(frozen=True, slots=True)
class Placar:
    """MIS-16: só contagens da linha do tempo real das missões (nada estimado)."""

    entregues: int
    canceladas: int
    revertidas: int
    ajustes: int  # "pedir ajuste" na revisão = retrabalho
    replanejamentos: int
    pausas_automaticas: int
    horas_ate_entregar: float | None  # mediana, criada → aceita, das entregues no período


def montar_placar(eventos: Iterable[Mapping[str, object]]) -> Placar:
    """`eventos` em ordem (como `eventos_desde`). Reverter também conta como cancelada (é o mesmo
    estado final); o placar mostra as duas para dar para separar."""
    conta: dict[str, int] = {}
    criada: dict[object, datetime] = {}
    duracoes: list[float] = []
    for e in eventos:
        tipo = str(e["tipo"])
        conta[tipo] = conta.get(tipo, 0) + 1
        em = e["em"]
        if not isinstance(em, datetime):
            continue
        if tipo == "criada":
            criada[e["missao_id"]] = em
        elif tipo == V.ACEITAR.value and e["missao_id"] in criada:
            duracoes.append((em - criada[e["missao_id"]]).total_seconds() / 3600)
    duracoes.sort()
    mediana = None
    if duracoes:
        meio = len(duracoes) // 2
        mediana = duracoes[meio] if len(duracoes) % 2 else (duracoes[meio - 1] + duracoes[meio]) / 2
    return Placar(
        entregues=conta.get(V.ACEITAR.value, 0),
        canceladas=conta.get(V.CANCELAR.value, 0) + conta.get(V.REVERTER.value, 0),
        revertidas=conta.get(V.REVERTER.value, 0),
        ajustes=conta.get(V.AJUSTAR.value, 0),
        replanejamentos=conta.get(V.REPLANEJAR.value, 0),
        pausas_automaticas=conta.get("pausa_automatica", 0),
        horas_ate_entregar=round(mediana, 1) if mediana is not None else None,
    )

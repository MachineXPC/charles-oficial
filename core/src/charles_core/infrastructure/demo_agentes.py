"""Agentes de demonstração (modo demo): os mesmos do mockup da bancada, com um pouco de movimento
para dar para ver a atualização ao vivo funcionando. Nada aqui roda fora do modo demo."""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import logging
import threading
from collections.abc import Callable

from ..application.agentes import AgentesService
from ..application.controle import ControleService
from ..application.notas import NotasService
from ..application.plano import PlanoService
from ..application.regras import RegrasService
from ..domain.agentes import EstadoPasso, Evento, Passo, TipoEvento, limpar_texto
from ..domain.notas import Escopo
from ..domain.regras import Casamento, Efeito

log = logging.getLogger(__name__)

PLANO_WEB = [
    "Ler ARCHITECTURE.md e charles.css",
    "Esqueleto de agentes.js",
    "Cartões dos agentes",
    "PIN no aprovar/negar",
    "Definir estados e cores",
    "Fila de decisões",
    "Atividade ao vivo (SSE)",
    "Testes e revisão",
]
ACOES_WEB = [
    "Write web/js/panels/agents.js",
    "Read web/css/charles.css",
    "Edit web/js/panels/agents.js",
    "Bash: node --check web/js/panels/agents.js",
    "Grep: decisionQueue",
]


def _chave(*partes: str) -> str:
    return hashlib.sha256("|".join(partes).encode()).hexdigest()[:32]


def _ev(agente: str, tipo: TipoEvento, **kw: object) -> Evento:
    branch = f"agent/{agente}"
    base: dict[str, object] = {
        "agente": agente,
        "sessao": f"demo-{agente}",
        "tipo": tipo,
        "worktree": f".claude/wt/{agente}",
        "branch": branch,
        "modo_permissao": "default",
    }
    base.update(kw)
    for campo in ("resumo", "detalhe"):
        if isinstance(base.get(campo), str):
            base[campo] = limpar_texto(str(base[campo]), 300 if campo == "resumo" else 2000)
    return Evento(**base)  # type: ignore[arg-type]


def _plano(feitos: int) -> tuple[Passo, ...]:
    return tuple(
        Passo(t, EstadoPasso.FEITO if i < feitos else EstadoPasso.FAZENDO if i == feitos else EstadoPasso.PENDENTE)
        for i, t in enumerate(PLANO_WEB)
    )


def _pedir_push(agentes: AgentesService) -> None:
    agentes.registrar(
        _ev(
            "refactor-api",
            TipoEvento.PERMISSAO,
            ferramenta="Bash",
            resumo="Bash: git push origin feat/agents-api",
            detalhe="git push origin feat/agents-api  # envia 3 commits para o GitHub",
            chave=_chave("refactor-api", "push"),
        )
    )


def _perguntar_proxy(agentes: AgentesService, ciclo: int) -> None:
    agentes.registrar(
        _ev(
            "homelab-docs",
            TipoEvento.PERGUNTA,
            ferramenta="AskUserQuestion",
            resumo="Proxy do storage: Caddy ou nginx?",
            opcoes=("Caddy", "nginx", "Depois"),
            chave=_chave("homelab-docs", "proxy", str(ciclo)),
        )
    )


def _pedir_rm(agentes: AgentesService, ciclo: int) -> None:
    agentes.registrar(
        _ev(
            "ads-estudo",
            TipoEvento.PERMISSAO,
            ferramenta="Bash",
            resumo="Bash: rm -r ~/atividades/antigas/",
            detalhe="rm -r ~/atividades/antigas/   # apaga 14 arquivos",
            chave=_chave("ads-estudo", "rm", str(ciclo)),
        )
    )


def seed_demo_agentes(agentes: AgentesService) -> None:
    if agentes.painel().agentes:
        return
    for nome in ("refactor-api", "homelab-docs", "ads-estudo", "web-hud", "tests-core", "backup-check"):
        agentes.registrar(_ev(nome, TipoEvento.INICIO))
        agentes.registrar(_ev(nome, TipoEvento.PEDIDO, resumo=f"tarefa de demonstração para {nome}"))
    _pedir_push(agentes)
    _perguntar_proxy(agentes, 0)
    _pedir_rm(agentes, 0)
    agentes.registrar(_ev("web-hud", TipoEvento.PLANO, plano=_plano(2)))
    agentes.registrar(_ev("web-hud", TipoEvento.ACAO, ferramenta="Write", resumo=ACOES_WEB[0]))
    agentes.registrar(_ev("tests-core", TipoEvento.ACAO, ferramenta="Bash", resumo="Bash: pytest core/tests -q"))
    agentes.registrar(_ev("backup-check", TipoEvento.ACAO, ferramenta="Bash", resumo="Bash: restic check"))
    agentes.registrar(_ev("backup-check", TipoEvento.PARADO))


def seed_demo_controle(controle: ControleService) -> None:
    """Um agente já pausado, para o PARAR aparecer na demo sem precisar clicar."""
    if not controle.estado().agentes:
        controle.parar("backup-check", "demo", "pausado na demonstração")


def seed_demo_plano(plano: PlanoService) -> None:
    """Um "plano do Daniel" já escrito, para a camada aparecer na demo ao lado do plano do agente."""
    if plano.ler("refactor-api").daniel is None:
        plano.editar(
            "refactor-api",
            [
                "Ler as rotas atuais e listar o que muda",
                "Escrever os testes antes de mexer",
                "Refatorar uma rota por vez",
            ],
            "demo",
        )


def seed_demo_notas(notas: NotasService) -> None:
    """Notas de cada tipo: global com contexto, de projeto, e uma sugestão de agente esperando."""
    if notas.listar(limite=1):
        return
    notas.criar(
        Escopo.GLOBAL,
        None,
        "Convenções do Charles",
        "Textos em português do Brasil. Nada de push, merge ou PR sem o Daniel.",
        ["convencoes"],
        "demo",
        contexto=True,
    )
    notas.criar(
        Escopo.PROJETO,
        "charles-v1",
        "Por que SQLite",
        "Um processo só, hardware pequeno: SQLite com WAL basta e não precisa de servidor.",
        ["decisao", "banco"],
        "demo",
    )
    notas.sugerir(
        "refactor-api",
        "Rotas sem testes",
        "As rotas de /tasks não têm teste de permissão. Sugiro cobrir antes de refatorar.",
        ["testes"],
    )


def seed_demo_regras(regras: RegrasService) -> None:
    """Uma regra de cada efeito, para a lista não aparecer vazia na demo."""
    if regras.listar():
        return
    regras.criar(
        Efeito.NEGAR,
        Casamento.REGEX,
        r"git\s+push\b.*\s(--force|-f)\b",
        "Nunca force push. Faça um commit novo que desfaz.",
        "demo",
        ferramenta="Bash",
    )
    regras.criar(
        Efeito.PERGUNTAR,
        Casamento.CONTEM,
        "docker",
        "Docker mexe na máquina toda: quero ver antes.",
        "demo",
    )


def encerrar_demo(agentes: AgentesService, nome: str) -> None:
    """O runtime falso "encerra" a sessão: na demo, o agente relata o fim como um de verdade faria."""
    atual = agentes.agente(nome)
    # Na MESMA sessão: uma sessão diferente contaria como sessão nova e anularia o "encerrar".
    agentes.registrar(_ev(nome, TipoEvento.FIM, sessao=atual.sessao if atual else f"demo-{nome}"))


_SESSOES_DEMO = itertools.count(1)
MISSAO_DEMO_ATRASO = 3.0  # segundos até o agente de missão da demo "planejar" ou "terminar"
PLANO_MISSAO_DEMO = ("Ler os arquivos do escopo", "Fazer a mudança pedida", "Conferir os critérios de aceite")


def iniciar_demo(agentes: AgentesService, nome: str, worktree: str, tarefa: str) -> None:
    """O runtime falso "inicia" um agente pela Oficina: na demo, ele aparece como um de verdade (o
    hook relataria o início e o pedido). Cada início é uma sessão nova, como no Claude Code."""
    sessao = f"oficina-{nome}-{next(_SESSOES_DEMO)}"
    agentes.registrar(_ev(nome, TipoEvento.INICIO, worktree=worktree, sessao=sessao))
    agentes.registrar(_ev(nome, TipoEvento.PEDIDO, worktree=worktree, sessao=sessao, resumo=tarefa))
    atraso = MISSAO_DEMO_ATRASO  # lido agora: os testes zeram para mandar os eventos à mão
    if nome.startswith("missao-") and atraso > 0:
        # Depois, fora da trava de quem iniciou (o maestro ainda está gravando a transição).
        planejando = "PLANEJAMENTO" in tarefa
        t = threading.Timer(atraso, _missao_demo, (agentes, nome, sessao, worktree, planejando))
        t.daemon = True
        t.start()


def _missao_demo(agentes: AgentesService, nome: str, sessao: str, worktree: str, planejando: bool) -> None:
    """Planejar = mandar o TodoWrite e parar; executar = duas ações, o plano feito e parar."""
    try:
        if planejando:
            plano = tuple(Passo(t, EstadoPasso.PENDENTE) for t in PLANO_MISSAO_DEMO)
            agentes.registrar(_ev(nome, TipoEvento.PLANO, sessao=sessao, worktree=worktree, plano=plano))
        else:
            agentes.registrar(_ev(nome, TipoEvento.ACAO, sessao=sessao, ferramenta="Read", resumo="Read README.md"))
            agentes.registrar(_ev(nome, TipoEvento.ACAO, sessao=sessao, ferramenta="Edit", resumo="Edit README.md"))
            plano = tuple(Passo(t, EstadoPasso.FEITO) for t in PLANO_MISSAO_DEMO)
            agentes.registrar(_ev(nome, TipoEvento.PLANO, sessao=sessao, worktree=worktree, plano=plano))
        agentes.registrar(_ev(nome, TipoEvento.PARADO, sessao=sessao, worktree=worktree))
    except Exception:
        log.exception("demo da missão falhou")


async def simular(
    agentes: AgentesService, pausado: Callable[[str], bool] = lambda _nome: False, intervalo: float = 6.0
) -> None:
    """Movimento leve: o web-hud avança no plano, os testes andam, o push é aprovado e pedido de novo.
    Agente pausado não se mexe (na vida real, o hook de pausa recusaria a próxima ferramenta)."""
    passo = 2
    tick = 0
    while True:
        await asyncio.sleep(intervalo)
        tick += 1
        try:
            acao = ACOES_WEB[tick % len(ACOES_WEB)]
            if not pausado("web-hud"):
                agentes.registrar(_ev("web-hud", TipoEvento.ACAO, ferramenta=acao.split(":")[0], resumo=acao))
            if tick % 2 == 0 and not pausado("tests-core"):
                feitos = 48 + (tick * 7) % 164
                agentes.registrar(
                    _ev(
                        "tests-core",
                        TipoEvento.ACAO,
                        ferramenta="Bash",
                        resumo=f"Bash: pytest core/tests -q  {feitos}/212",
                    )
                )
            if tick % 8 == 0 and not pausado("web-hud"):
                passo = passo + 1 if passo < len(PLANO_WEB) else 0
                agentes.registrar(_ev("web-hud", TipoEvento.PLANO, plano=_plano(passo)))
            if tick % 12 == 6 and not pausado("refactor-api"):  # você "aprovou no terminal": a ação rodou
                agentes.registrar(
                    _ev(
                        "refactor-api",
                        TipoEvento.ACAO_OK,
                        ferramenta="Bash",
                        resumo="Bash: git push origin feat/agents-api",
                        chave=_chave("refactor-api", "push"),
                    )
                )
            if tick % 12 == 9 and not pausado("refactor-api"):
                _pedir_push(agentes)
            # Agentes "terminando a vez": recebem as mensagens que você mandou pelo chat.
            if tick % 3 == 0:
                for nome in ("web-hud", "tests-core", "refactor-api", "homelab-docs", "ads-estudo", "backup-check"):
                    agentes.retirar_mensagens(nome)
            # Você respondeu pela bancada? A demo pergunta de novo depois de ~10 s (para dar para testar).
            pendentes = {d.agente for d in agentes.pendentes()}
            if "homelab-docs" not in pendentes and tick % 2 == 1 and not pausado("homelab-docs"):
                _perguntar_proxy(agentes, tick)
            if "ads-estudo" not in pendentes and tick % 2 == 1 and not pausado("ads-estudo"):
                _pedir_rm(agentes, tick)
        except Exception:  # pragma: no cover - a demo nunca derruba o Core
            log.exception("falha na simulação dos agentes")

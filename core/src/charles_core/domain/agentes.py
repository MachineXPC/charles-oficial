"""Agentes: as IAs (sessões do Claude Code) que trabalham, cada uma no seu worktree/branch.

Não confundir com as *sondas* (monitoramento dos nós). Aqui ficam só regras puras:
estados, o que é uma decisão, quanto risco um comando carrega e como esconder segredos
antes de guardar ou mostrar qualquer texto que veio de um agente."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from .errors import ValidationFailedError

NOME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
CHAVE_RE = re.compile(r"^[0-9a-f]{16,64}$")
RESUMO_MAX = 300
DETALHE_MAX = 2000
MENSAGEM_MAX = 2000
RESPOSTA_MAX = 500
PLANO_MAX = 30
OPCOES_MAX = 8
# Sem evento há mais que isto, um agente "trabalhando" aparece como "sem sinal" (a sessão pode ter
# caído sem avisar). Só muda a exibição: nada é gravado.
SEM_SINAL_APOS = timedelta(minutes=30)


class Estado(StrEnum):
    TRABALHANDO = "trabalhando"
    AGUARDANDO = "aguardando"  # tem decisão esperando você
    OCIOSO = "ocioso"  # terminou a vez e espera um novo pedido
    SEM_SINAL = "sem_sinal"  # só exibição (ver SEM_SINAL_APOS)
    ENCERRADO = "encerrado"


class TipoEvento(StrEnum):
    """O que um hook do Claude Code relatou (scripts/agentes/charles_hook.py faz a tradução)."""

    INICIO = "inicio"  # SessionStart
    PEDIDO = "pedido"  # UserPromptSubmit
    ACAO = "acao"  # PreToolUse
    ACAO_OK = "acao_ok"  # PostToolUse
    ACAO_FALHOU = "acao_falhou"  # PostToolUseFailure
    PLANO = "plano"  # PreToolUse da ferramenta TodoWrite (a lista de passos)
    PERMISSAO = "permissao"  # PermissionRequest: vai pedir sua permissão
    PERGUNTA = "pergunta"  # PreToolUse da ferramenta AskUserQuestion
    NEGADA = "negada"  # PermissionDenied
    PARADO = "parado"  # Stop: terminou a vez
    AVISO = "aviso"  # Notification (ex.: esperando sua resposta)
    FIM = "fim"  # SessionEnd


class TipoDecisao(StrEnum):
    PERMISSAO = "permissao"
    PERGUNTA = "pergunta"


class Risco(StrEnum):
    LEITURA = "leitura"  # somente leitura, reconhecida com CERTEZA; na dúvida nunca é leitura
    NORMAL = "normal"
    ALTO = "alto"
    IRREVERSIVEL = "irreversivel"

    @property
    def peso(self) -> int:
        return {Risco.LEITURA: 0, Risco.NORMAL: 1, Risco.ALTO: 2, Risco.IRREVERSIVEL: 3}[self]


class StatusDecisao(StrEnum):
    PENDENTE = "pendente"
    APROVADA = "aprovada"
    NEGADA = "negada"
    EXPIRADA = "expirada"  # o agente seguiu adiante (novo pedido, parou ou encerrou)


class Modo(StrEnum):
    """Quem dirige. Muda pelo painel (com PIN); o padrão vem do core.toml ([agentes] modo)."""

    AUTONOMO = "autonomo"
    COPILOTO = "copiloto"
    MANUAL = "manual"


class Acao(StrEnum):
    """O que o hook deve fazer com um pedido do agente."""

    ESPERAR = "esperar"  # vai para a fila "Esperando você" (painel ou terminal)
    APROVAR = "aprovar"  # aprovado sozinho (só modo autônomo e só leitura)
    NEGAR = "negar"  # reservado às regras que o Daniel ensina: nenhum modo nega sozinho


class Escolha(StrEnum):
    """O que você escolheu no painel."""

    APROVAR = "aprovar"
    NEGAR = "negar"
    RESPONDER = "responder"  # resposta a uma pergunta do agente


def politica(modo: Modo, tipo: TipoDecisao, risco: Risco) -> Acao:
    """A regra de cada modo. Quem decide risco é o Daniel, nunca a IA, em modo nenhum.

    Só uma coisa é aprovada sozinha: leitura reconhecida com certeza, no modo autônomo. Todo o resto
    (inclusive risco normal e perguntas) espera você. Nenhum modo nega sozinho: o manual mostra e espera."""
    if tipo is TipoDecisao.PERMISSAO and modo is Modo.AUTONOMO and risco is Risco.LEITURA:
        return Acao.APROVAR
    return Acao.ESPERAR


class EstadoPasso(StrEnum):
    PENDENTE = "pendente"
    FAZENDO = "fazendo"
    FEITO = "feito"


class OrigemPasso(StrEnum):
    AGENTE = "agente"  # veio do TodoWrite do agente: é a fonte do progresso real
    DANIEL = "daniel"  # camada "plano do Daniel" (V3): uma orientação, que vira mensagem ao agente


@dataclass(frozen=True, slots=True)
class Passo:
    texto: str
    estado: EstadoPasso
    origem: OrigemPasso = OrigemPasso.AGENTE


@dataclass(frozen=True, slots=True)
class PlanoDaniel:
    """O plano que o Daniel escreveu para um agente. Não substitui o do agente: o agente recebe como
    mensagem e continua relatando o próprio progresso pelo TodoWrite (o Charles não edita a memória
    do Claude Code; ver docs/AGENTES.md)."""

    agente: str
    passos: tuple[Passo, ...]
    por: str
    em: datetime


def mensagem_do_plano(passos: tuple[Passo, ...], limite: int = 2000) -> str:
    """Texto que o agente recebe quando o Daniel ajusta o plano. Sempre cabe numa mensagem do chat:
    passos que não couberem viram "(+N passos)" em vez de cortar no meio."""
    cabeca = "O Daniel ajustou o plano. Siga estes passos, nesta ordem (se algum não fizer sentido, pergunte antes):"
    rodape = "Atualize a sua lista de tarefas (TodoWrite) para refletir este plano."
    linhas: list[str] = []
    for i, p in enumerate(passos, 1):
        linha = f"{i}. {p.texto}"
        resto = len(passos) - i
        if len("\n".join([cabeca, *linhas, linha, f"(+{resto} passos)", rodape])) > limite:
            linhas.append(f"(+{len(passos) - i + 1} passos que não couberam: veja o painel)")
            break
        linhas.append(linha)
    return "\n".join([cabeca, *linhas, rodape])


@dataclass(frozen=True, slots=True)
class Agente:
    nome: str
    estado: Estado
    sessao: str
    worktree: str | None
    branch: str | None
    modo_permissao: str | None
    ultima_acao: str | None
    plano: tuple[Passo, ...]
    iniciado_em: datetime
    atualizado_em: datetime

    def estado_em(self, agora: datetime) -> Estado:
        if self.estado is Estado.TRABALHANDO and agora - self.atualizado_em >= SEM_SINAL_APOS:
            return Estado.SEM_SINAL
        return self.estado


@dataclass(frozen=True, slots=True)
class Decisao:
    id: int
    agente: str
    chave: str
    tipo: TipoDecisao
    ferramenta: str | None
    resumo: str
    detalhe: str | None
    risco: Risco
    opcoes: tuple[str, ...]
    status: StatusDecisao
    criada_em: datetime
    resolvida_em: datetime | None
    resolvida_por: str | None
    resposta: str | None = None  # a opção escolhida (pergunta) ou o motivo (negada)


@dataclass(frozen=True, slots=True)
class Mensagem:
    """Uma mensagem sua para um agente, pelo chat da bancada. Chega quando ele termina a vez."""

    id: int
    agente: str
    texto: str
    autor: str
    criada_em: datetime
    entregue_em: datetime | None


@dataclass(frozen=True, slots=True)
class Atividade:
    id: int
    agente: str
    em: datetime
    tipo: TipoEvento
    texto: str


@dataclass(frozen=True, slots=True)
class Evento:
    """Um relato já validado de um agente. Textos já passaram por limpar_texto()."""

    agente: str
    sessao: str
    tipo: TipoEvento
    ferramenta: str | None = None
    resumo: str | None = None
    detalhe: str | None = None
    worktree: str | None = None
    branch: str | None = None
    modo_permissao: str | None = None
    chave: str | None = None
    plano: tuple[Passo, ...] | None = None
    opcoes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Resumo:
    ativos: int
    esperando: int
    mais_antiga_em: datetime | None


# ------------------------------------------------------------------ validação
def validar_nome(nome: str) -> str:
    limpo = nome.strip().lower()
    if not NOME_RE.fullmatch(limpo):
        raise ValidationFailedError("Nome de agente inválido (use a-z, 0-9, '.', '_' e '-', até 40).")
    return limpo


def validar_chave(chave: str | None) -> str | None:
    if chave is None:
        return None
    if not CHAVE_RE.fullmatch(chave):
        raise ValidationFailedError("Chave de decisão inválida.")
    return chave


# ------------------------------------------------------------------ segredos
# Um comando pode carregar senha ou token (ex.: "export TOKEN=..."). O Core esconde isso ANTES de
# gravar ou mostrar: a tela pode estar num monitor que outra pessoa vê, e o texto vai para o banco.
_SEGREDOS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 ***"),
    (
        re.compile(
            r"(?i)\b([A-Z0-9_]*(?:token|senha|password|passwd|pwd|secret|segredo|api[_-]?key|apikey|"
            r"access[_-]?key|private[_-]?key|credential)[A-Z0-9_]*)(\s*[=:]\s*|\s+)(\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\1\2***",
    ),
    (re.compile(r"(?i)(--(?:password|token|secret|api-key)[= ])\S+"), r"\1***"),
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}"), "***"),  # chaves de API (Anthropic, OpenAI, Stripe...)
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"), "***"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "***"),  # Slack
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "***"),  # AWS
    (re.compile(r"\bcharles_[A-Za-z0-9_-]{20,}"), "***"),  # tokens do próprio Charles
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)"), "***"),
    (re.compile(r"(?i)(://[^/\s:@]+:)[^@\s/]+@"), r"\1***@"),  # usuário:senha@ em URLs
)
_CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")


def ocultar_segredos(texto: str) -> str:
    for padrao, troca in _SEGREDOS:
        texto = padrao.sub(troca, texto)
    return texto


def limpar_texto(texto: str | None, limite: int, *, uma_linha: bool = False) -> str | None:
    """Esconde segredos, tira caracteres de controle (e os que invertem o sentido do texto) e corta."""
    if texto is None:
        return None
    limpo = _CONTROLE.sub("", ocultar_segredos(texto))
    if uma_linha:
        limpo = " ".join(limpo.split())
    limpo = limpo.strip()
    if len(limpo) > limite:
        limpo = limpo[: limite - 1].rstrip() + "…"
    return limpo or None


def limpar_linha(texto: str, limite: int) -> str:
    """Como limpar_texto, para UMA linha de diff, log ou terminal: mantém o recuo do começo (no
    diff, o primeiro caractere é o sinal " ", "+" ou "-") e troca tabulação por espaços."""
    limpo = _CONTROLE.sub("", ocultar_segredos(texto)).replace("\t", "    ").replace("\n", " ").rstrip()
    if len(limpo) > limite:
        limpo = limpo[: limite - 1] + "…"
    return limpo


# ------------------------------------------------------------------ risco
# Ordem importa: a primeira regra que casar decide. Não é uma barreira de segurança (quem barra é
# o próprio Claude Code, que pede permissão) — serve para ordenar a fila e chamar sua atenção.
_IRREVERSIVEL = re.compile(
    r"(?ix)"
    r"\brm\s+(-[a-z]*[rf][a-z]*\s+)+"  # rm -r / -rf / -f
    r"|\bgit\s+push\b[^\n]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s--delete\b|\s:\S)"
    r"|\bgit\s+reset\s+--hard\b|\bgit\s+clean\s+-[a-z]*f|\bgit\s+branch\s+-D\b"
    r"|\bgit\s+checkout\s+--\s|\bgit\s+restore\b|\bgit\s+stash\s+(drop|clear)\b|\bgit\s+filter-(branch|repo)\b"
    r"|\bdrop\s+(table|database|schema)\b|\btruncate\s+table\b|\bdelete\s+from\s+\w+\s*(;|$)"
    r"|\bmkfs(\.\w+)?\b|\bdd\s+[^\n]*\bof=|\bshred\b|\bwipefs\b|\bfdisk\b|\bparted\b"
    r"|>\s*/dev/(sd|nvme|mmcblk)|\bchmod\s+-R\s+[0-7]*7[0-7]*\s+/|\bchown\s+-R\s+\S+\s+/(\s|$)"
    r"|\bdocker\s+(system|volume)\s+prune\b|\bdocker\s+volume\s+rm\b|\bkubectl\s+delete\b"
    r"|\brestic\s+(forget|prune)\b|\bterraform\s+destroy\b"
)
_ALTO = re.compile(
    r"(?ix)"
    r"\bsudo\b|\bsu\s|\bgit\s+push\b|\bgit\s+rebase\b|\bgit\s+merge\b|\bgh\s+(pr\s+merge|release)\b"
    r"|\b(apt|apt-get|dnf|pacman)\s+(install|remove|purge|upgrade)\b|\bpip3?\s+install\b|\bnpm\s+(publish|install\s+-g)\b"
    r"|\bcurl\b[^\n|]*\|\s*(ba|z)?sh\b|\bwget\b[^\n|]*\|\s*(ba|z)?sh\b"
    r"|\bsystemctl\s+(stop|restart|disable|mask)\b|\breboot\b|\bshutdown\b|\bpoweroff\b"
    r"|\bdocker\s+(rm|rmi|stop|kill)\b|\bssh\s|\bscp\s|\brsync\b[^\n]*--delete"
    r"|\bmv\s|\bchmod\s|\bchown\s|\bcrontab\s+-[er]\b|\bufw\b|\biptables\b"
)
_ARQUIVOS_SENSIVEIS = re.compile(
    r"(?i)(^|/)(\.env(\.|$)|\.git/|\.ssh/|credentials?|secrets?|id_(rsa|ed25519)|\.pem$|\.key$|/etc/)"
)


# Para decidir se algo é "leitura segura", exagera de propósito: qualquer menção a segredo sai da leitura.
_MENCIONA_SEGREDO = re.compile(
    r"(?i)\.env|\.git/|\.ssh|credential|secret|id_rsa|id_ed25519|\.pem|\.key|/etc/|passw|token"
)
_FERRAMENTAS_LEITURA = frozenset({"Read", "Glob", "Grep", "LS", "NotebookRead"})
# Só ASCII sem metacaracteres do shell: nada de redirecionamento, ;, &, $, crase, aspas, quebra de linha,
# espaço unicode nem curinga. A barra vertical é a única exceção e cada segmento é conferido à parte.
_CARACTERES_LEITURA = re.compile(r"[A-Za-z0-9_@%+=:,./ \-]+(\|[A-Za-z0-9_@%+=:,./ \-]+)*")
_COMANDOS_LEITURA = frozenset({"ls", "cat", "head", "tail", "pwd", "wc", "which", "echo", "df", "ps", "uname", "date"})
_GIT_LEITURA = frozenset({"status", "log", "diff", "show"})
# Opções que fariam um comando "de leitura" escrever, executar algo ou mudar o sistema.
_OPCAO_PERIGOSA = re.compile(r"^(--output|-o$|--ext-diff|--textconv|-s$|--set)")


def _segmento_e_leitura(segmento: str) -> bool:
    partes = segmento.split()
    if not partes:
        return False
    cmd, args = partes[0], partes[1:]
    if any(_OPCAO_PERIGOSA.match(a) for a in args):
        return False
    if cmd == "git":
        if not args:
            return False
        if args[0] == "branch":
            return args[1:] == ["--list"]
        return args[0] in _GIT_LEITURA
    return cmd in _COMANDOS_LEITURA


def _comando_e_leitura(comando: str) -> bool:
    if not _CARACTERES_LEITURA.fullmatch(comando.strip()):
        return False
    return all(_segmento_e_leitura(seg) for seg in comando.split("|"))


def classificar_risco(ferramenta: str | None, texto: str | None) -> Risco:
    """Determinístico (sem IA) e falha fechada: só é LEITURA o que é reconhecido com certeza;
    qualquer dúvida cai em NORMAL ou mais."""
    alvo = texto or ""
    if ferramenta in {"Edit", "Write", "MultiEdit", "NotebookEdit"}:
        return Risco.ALTO if _ARQUIVOS_SENSIVEIS.search(alvo) else Risco.NORMAL
    if ferramenta in _FERRAMENTAS_LEITURA:
        # Ler um segredo (.env, chave) também vai para o Daniel.
        return Risco.NORMAL if _MENCIONA_SEGREDO.search(alvo) or not alvo.strip() else Risco.LEITURA
    if _IRREVERSIVEL.search(alvo):
        return Risco.IRREVERSIVEL
    if _ALTO.search(alvo):
        return Risco.ALTO
    if ferramenta == "Bash" and not _MENCIONA_SEGREDO.search(alvo) and _comando_e_leitura(alvo):
        return Risco.LEITURA
    return Risco.NORMAL


def estado_do_passo(raw: str) -> EstadoPasso:
    # O TodoWrite do Claude Code usa pending / in_progress / completed.
    return {
        "completed": EstadoPasso.FEITO,
        "feito": EstadoPasso.FEITO,
        "in_progress": EstadoPasso.FAZENDO,
        "fazendo": EstadoPasso.FAZENDO,
    }.get(raw, EstadoPasso.PENDENTE)

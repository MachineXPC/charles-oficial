"""Inspetor e visualizador do banco da Oficina (V3, OFI-10, OFI-12): regras puras.

Inspetor: só campos de uma lista fechada. Processos mostram pid, nome curto, usuário e memória —
NUNCA a linha de comando (pode ter senha ou token, R4). Portas: só as que estão escutando.

Banco: lista de tabelas PERMITIDAS (falha fechada: tabela nova não aparece até alguém decidir) e,
por cima, um filtro de nome que nega qualquer coisa com cara de segredo mesmo se for permitida
por engano. Sem SQL livre: só "mostre a tabela X, página N"."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .agentes import ocultar_segredos
from .errors import PermissionDeniedError, ValidationFailedError

PROCESSOS_MAX = 30
LINHAS_MAX = 200
VALOR_MAX = 300

TABELAS_PERMITIDAS = frozenset(
    {
        "tasks",
        "audit_log",
        "notify_alerts",
        "agentes",
        "decisoes",
        "projects",
        "project_entries",
        "project_activity",
        "agentes_config",
        "agentes_mensagens",
        "agente_controle",
        "controle_geral",
        "preferencias",
        "plano_daniel",
        "caixa_preta",
        "notas",
        "regras_ensinadas",
        "passo_a_passo",
        "travas",
        "missoes",
        "missao_plano",
        "missao_eventos",
        "missao_relatorios",
        "missao_dependencias",
        "schema_migrations",
    }
)
# Defesa em profundidade: mesmo se alguém puser na lista acima, isto nega.
_COM_CARA_DE_SEGREDO = re.compile(r"token|sess|totp|secret|segredo|senha|password|credential|user|chave_api", re.I)


@dataclass(frozen=True, slots=True)
class Processo:
    pid: int
    nome: str
    usuario: str
    rss_mb: float


@dataclass(frozen=True, slots=True)
class Porta:
    protocolo: str
    endereco: str
    porta: int


def tabela_permitida(nome: str, existentes: set[str]) -> str:
    if nome not in existentes:
        raise ValidationFailedError("Tabela não encontrada.")
    if nome not in TABELAS_PERMITIDAS or _COM_CARA_DE_SEGREDO.search(nome):
        raise PermissionDeniedError("Esta tabela não aparece no painel (pode ter segredos).")
    return nome


def tabelas_visiveis(existentes: set[str]) -> list[str]:
    return sorted(t for t in existentes if t in TABELAS_PERMITIDAS and not _COM_CARA_DE_SEGREDO.search(t))


def ler_meminfo(texto: str) -> tuple[int, int]:
    """(total, disponível) em MB a partir de /proc/meminfo."""
    campos = {}
    for linha in texto.splitlines():
        nome, _, resto = linha.partition(":")
        partes = resto.split()
        if partes and partes[0].isdigit():
            campos[nome] = int(partes[0]) // 1024
    return campos.get("MemTotal", 0), campos.get("MemAvailable", 0)


def _hex_ip(h: str) -> str:
    if len(h) == 8:  # IPv4, little endian
        return ".".join(str(int(h[i : i + 2], 16)) for i in (6, 4, 2, 0))
    if h == "0" * 32:
        return "::"
    if h == "0" * 24 + "01000000":
        return "::1"
    return "ipv6"


def ler_portas(texto: str, protocolo: str) -> list[Porta]:
    """Linhas de /proc/net/tcp(6): estado 0A = LISTEN."""
    portas = []
    for linha in texto.splitlines()[1:]:
        partes = linha.split()
        if len(partes) > 3 and partes[3] == "0A" and ":" in partes[1]:
            ip, porta = partes[1].split(":")
            portas.append(Porta(protocolo, _hex_ip(ip), int(porta, 16)))
    return sorted(set(portas), key=lambda p: (p.porta, p.protocolo))


def ler_status_processo(texto: str) -> tuple[str, int, int] | None:
    """(Name, Uid real, VmRSS em kB) de /proc/<pid>/status. Sem VmRSS (thread do kernel): None."""
    campos = dict(linha.split(":", 1) for linha in texto.splitlines() if ":" in linha)
    rss = campos.get("VmRSS", "").split()
    uid = campos.get("Uid", "").split()
    if not rss or not uid:
        return None
    return campos.get("Name", "?").strip()[:40], int(uid[0]), int(rss[0])


def valor_da_celula(v: object) -> object:
    """Binário vira só o tamanho; texto passa por ocultar_segredos (R4) e é cortado."""
    if isinstance(v, bytes):
        return f"<{len(v)} bytes>"
    if isinstance(v, str):
        v = ocultar_segredos(v)
        return v if len(v) <= VALOR_MAX else v[: VALOR_MAX - 1] + "…"
    return v

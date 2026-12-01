"""Verificações acionadas pelo Daniel na Cabine (V3, CAB-05): testes, lint, tipos.

Rodar o código de um agente é uma ação de risco (o agente escreve o Makefile e os testes). Por
isso: só o Daniel aciona (nunca automático), só comandos FIXOS do core.toml (o painel escolhe pelo
nome, não manda comando), sempre com tempo limite, e a saída é tratada como texto de agente (R4)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .agentes import limpar_linha
from .errors import ValidationFailedError

NOME_RE = re.compile(r"^[a-z][a-z0-9-]{0,19}$")
VERIFICACOES_MAX = 8
ARGV_MAX = 20
ARG_MAX = 200
LINHAS_MAX = 400  # da saída, as últimas (é onde fica o resumo dos testes)
LINHA_MAX = 500


@dataclass(frozen=True, slots=True)
class Resultado:
    agente: str
    nome: str
    inicio: datetime
    segundos: float
    codigo: int | None  # None = estourou o tempo e foi interrompido
    linhas: tuple[str, ...]
    cortado: bool

    @property
    def ok(self) -> bool:
        return self.codigo == 0


def validar_verificacoes(cfg: dict[str, list[str]]) -> dict[str, list[str]]:
    if len(cfg) > VERIFICACOES_MAX:
        raise ValidationFailedError(f"No máximo {VERIFICACOES_MAX} verificações.")
    for nome, argv in cfg.items():
        if not NOME_RE.fullmatch(nome):
            raise ValidationFailedError(f"Nome de verificação inválido: {nome!r}.")
        validar_argv(argv, f"verificação {nome}")
    return cfg


def validar_argv(argv: list[str], onde: str) -> list[str]:
    if not argv or len(argv) > ARGV_MAX:
        raise ValidationFailedError(f"{onde}: de 1 a {ARGV_MAX} argumentos.")
    for a in argv:
        if not a or len(a) > ARG_MAX or "\0" in a or "\n" in a:
            raise ValidationFailedError(f"{onde}: argumento inválido.")
    return argv


def resumir_saida(bruta: bytes, cortada_na_leitura: bool) -> tuple[tuple[str, ...], bool]:
    """As últimas LINHAS_MAX linhas, sanitizadas. `cortado` avisa que tem mais do que aparece."""
    linhas = bruta.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
    if linhas and linhas[-1] == "":
        linhas.pop()
    cortado = cortada_na_leitura or len(linhas) > LINHAS_MAX
    return tuple(limpar_linha(x, LINHA_MAX) for x in linhas[-LINHAS_MAX:]), cortado

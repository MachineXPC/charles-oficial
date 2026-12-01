"""Macros da Oficina (OFI-14): uma sequência de AÇÕES DO PAINEL que o Daniel gravou e repete.

Uma macro guarda só ids de ação da paleta (os mesmos da Ctrl+K), nunca comando de shell nem texto
livre: rodar uma macro é o Daniel apertando os mesmos botões, na mesma ordem, e cada ação continua
pedindo o que já pedia (confirmação, PIN). Por isso ficam de fora:
- ações que pedem PIN (trocar para Missão): repetir num clique o que deveria custar um PIN é
  justamente o atalho que a matriz 6.7 quer evitar;
- pânico, bloquear e a própria paleta: não fazem sentido no meio de uma sequência;
- outra macro: sem recursão (uma macro que chama a si mesma nunca termina)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import ValidationFailedError

MACROS_MAX = 15
PASSOS_MAX = 10
NOME_MAX = 40
_ID_RE = re.compile(r"^[a-z0-9:._-]{1,60}$")
PROIBIDAS = frozenset({"panico", "bloquear", "paleta", "modo.missao"})


@dataclass(frozen=True, slots=True)
class Macro:
    nome: str
    passos: tuple[str, ...]


def passo_permitido(acao: str) -> bool:
    return bool(_ID_RE.fullmatch(acao)) and acao not in PROIBIDAS and not acao.startswith("macro.")


def validar_macro(nome: object, passos: object) -> Macro:
    if not isinstance(nome, str) or not nome.strip() or len(nome) > NOME_MAX or any(ord(c) < 32 for c in nome):
        raise ValidationFailedError(f"Nome da macro: uma linha de até {NOME_MAX} caracteres.")
    if not isinstance(passos, list) or not 1 <= len(passos) <= PASSOS_MAX:
        raise ValidationFailedError(f"Uma macro tem de 1 a {PASSOS_MAX} passos.")
    for p in passos:
        if not isinstance(p, str) or not passo_permitido(p):
            raise ValidationFailedError(f"Passo não permitido numa macro: {str(p)[:60]}.")
    return Macro(nome.strip(), tuple(passos))


def validar_macros(v: object) -> list[dict[str, object]]:
    if not isinstance(v, list) or len(v) > MACROS_MAX:
        raise ValidationFailedError(f"Macros: lista de até {MACROS_MAX}.")
    nomes: set[str] = set()
    saida: list[dict[str, object]] = []
    for item in v:
        if not isinstance(item, dict) or set(item) != {"nome", "passos"}:
            raise ValidationFailedError("Cada macro é {nome, passos}.")
        m = validar_macro(item["nome"], item["passos"])
        if m.nome in nomes:
            raise ValidationFailedError(f"Macro repetida: {m.nome}.")
        nomes.add(m.nome)
        saida.append({"nome": m.nome, "passos": list(m.passos)})
    return saida


def detalhe_auditoria(quem: str, m: Macro) -> str:
    return f"{quem}: {m.nome} ({' → '.join(m.passos)})"[:500]

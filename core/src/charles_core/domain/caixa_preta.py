"""Caixa-preta (V3, NUC-09): registro de tudo que os agentes e o Charles fizeram, encadeado por hash.

Cada registro guarda o hash do anterior; o próprio hash cobre (anterior + quando + agente + tipo +
texto). Mudar ou apagar uma linha do meio quebra a cadeia dali em diante, e `verificar` aponta onde.
Limite honesto: quem tem acesso ao arquivo do banco pode recalcular a cadeia inteira — isto detecta
adulteração por engano ou descuido, não um atacante com acesso total. Todo texto chega aqui JÁ
limpo (segredos escondidos), porque a caixa-preta é exportável."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

GENESE = "0" * 64  # "anterior" do primeiro registro de uma cadeia
TEXTO_MAX = 2000


@dataclass(frozen=True, slots=True)
class Registro:
    id: int
    em: datetime
    agente: str
    tipo: str
    texto: str
    hash_anterior: str
    hash: str


def calcular_hash(anterior: str, em: datetime, agente: str, tipo: str, texto: str) -> str:
    # JSON canônico (lista, sem espaços): nenhuma combinação de campos gera a mesma entrada que outra.
    # A hora vai sempre em UTC: o mesmo instante gravado e relido do banco dá o mesmo texto.
    quando = em.astimezone(UTC).isoformat()
    bruto = json.dumps([anterior, quando, agente, tipo, texto], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(bruto.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Verificacao:
    ok: bool
    conferidos: int
    quebra_em: int | None  # id do primeiro registro que não confere
    motivo: str | None


def verificar(registros: list[Registro]) -> Verificacao:
    """Confere a cadeia em ordem de id. O primeiro registro restante (os antigos saem pela retenção)
    é aceito como ponto de partida: confere-se o hash dele e o encadeamento daí para frente."""
    anterior: str | None = None
    for i, r in enumerate(registros):
        if anterior is not None and r.hash_anterior != anterior:
            return Verificacao(False, i, r.id, "o registro não aponta para o anterior (linha apagada ou trocada)")
        if calcular_hash(r.hash_anterior, r.em, r.agente, r.tipo, r.texto) != r.hash:
            return Verificacao(False, i, r.id, "o conteúdo do registro foi alterado")
        anterior = r.hash
    return Verificacao(True, len(registros), None, None)

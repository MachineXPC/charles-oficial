"""Missões recorrentes (V3, MIS-11): regras puras.

Uma recorrência aponta para uma missão-modelo do Daniel e um horário simples do agendador
(`diario HH:MM` ou `semanal <dia> HH:MM`, domain/agenda.py). Na hora marcada o Charles só CRIA uma
missão nova no backlog com os mesmos campos: ela ainda passa pelo planejar e pelo portão do plano
(PIN). Nada é planejado nem executado sozinho (R2).

Não acumula: se a última missão criada por esta recorrência ainda não terminou (entregue ou
cancelada), a vez é pulada — senão um fim de semana fora viraria uma pilha de missões iguais."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, tzinfo

from .agenda import Horario, deve_rodar
from .missoes import TITULO_MAX, DadosMissao, EstadoMissao

RECORRENCIAS_MAX = 20  # ativas ao mesmo tempo (cada uma pode criar uma missão por dia)


@dataclass(frozen=True, slots=True)
class Recorrencia:
    id: int
    modelo_id: int  # missão cujos campos são copiados
    horario: Horario
    ativa: bool
    ultima_em: datetime  # última vez que a vez passou (criou ou pulou); começa na criação
    ultima_missao: int | None
    autor: str
    criada_em: datetime


def vez_chegou(r: Recorrencia, agora: datetime, fuso: tzinfo) -> bool:
    """A ocorrência mais recente do horário ainda não foi tratada. Criar a recorrência às 15h não
    dispara a das 8h do mesmo dia (ultima_em começa na criação)."""
    return r.ativa and deve_rodar(r.horario, r.ultima_em, agora, fuso)


def pular(ultima: EstadoMissao | None) -> bool:
    """Pula a vez se a missão anterior desta recorrência ainda está em andamento."""
    return ultima is not None and not ultima.final


def dados_da_vez(modelo: DadosMissao, agora: datetime, fuso: tzinfo) -> DadosMissao:
    """Campos da missão nova: os do modelo, com a data no título e sem prazo (o prazo do modelo é
    uma data fixa que já passou ou vai passar; a vez nova não herda)."""
    sufixo = f" · {agora.astimezone(fuso):%d/%m}"
    titulo = modelo.titulo[: TITULO_MAX - len(sufixo)].rstrip() + sufixo
    return replace(modelo, titulo=titulo, prazo=None)

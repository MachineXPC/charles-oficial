"""Agendador mínimo (V3): só dois formatos, de propósito, sem biblioteca de cron.

    "diario HH:MM"          todo dia nesse horário
    "semanal <dia> HH:MM"   uma vez por semana (dia: seg ter qua qui sex sab dom)

O horário é no fuso do Daniel (o mesmo do resto do Charles). Se o Core estava desligado na hora,
a execução atrasada acontece UMA vez quando ele voltar (não acumula uma por dia perdido)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, tzinfo
from enum import StrEnum

from .errors import ValidationFailedError

DIAS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")  # índice = datetime.weekday()
_FORMATO = re.compile(r"^(diario|semanal)(?:\s+(seg|ter|qua|qui|sex|sab|dom))?\s+([01]\d|2[0-3]):([0-5]\d)$")


class Frequencia(StrEnum):
    DIARIO = "diario"
    SEMANAL = "semanal"


@dataclass(frozen=True, slots=True)
class Horario:
    frequencia: Frequencia
    hora: time
    dia_semana: int | None = None  # 0 = segunda; só no semanal

    def __str__(self) -> str:
        hhmm = f"{self.hora:%H:%M}"
        if self.frequencia is Frequencia.DIARIO:
            return f"diario {hhmm}"
        return f"semanal {DIAS[self.dia_semana or 0]} {hhmm}"


def ler_horario(texto: str) -> Horario:
    m = _FORMATO.fullmatch(" ".join(texto.strip().lower().split()))
    if not m:
        raise ValidationFailedError("Horário inválido. Use 'diario HH:MM' ou 'semanal <seg..dom> HH:MM'.")
    freq, dia, hh, mm = m.groups()
    if freq == "semanal" and dia is None:
        raise ValidationFailedError("No semanal, diga o dia (seg, ter, qua, qui, sex, sab, dom).")
    if freq == "diario" and dia is not None:
        raise ValidationFailedError("No diário não vai dia da semana.")
    return Horario(Frequencia(freq), time(int(hh), int(mm)), DIAS.index(dia) if dia else None)


def ultima_ocorrencia(h: Horario, agora: datetime, fuso: tzinfo) -> datetime:
    """A ocorrência mais recente que já passou (ou é agora), no fuso dado."""
    local = agora.astimezone(fuso)
    candidato = local.replace(hour=h.hora.hour, minute=h.hora.minute, second=0, microsecond=0)
    if h.frequencia is Frequencia.DIARIO:
        return candidato if candidato <= local else candidato - timedelta(days=1)
    recuo = (local.weekday() - (h.dia_semana or 0)) % 7
    candidato -= timedelta(days=recuo)
    return candidato if candidato <= local else candidato - timedelta(days=7)


def proxima_ocorrencia(h: Horario, agora: datetime, fuso: tzinfo) -> datetime:
    """A próxima ocorrência estritamente depois de `agora` (para a tela "Agenda"). A soma é na
    hora local (mesmo tzinfo), então 08:00 continua 08:00 mesmo se o fuso mudar de horário."""
    passo = timedelta(days=1 if h.frequencia is Frequencia.DIARIO else 7)
    return ultima_ocorrencia(h, agora, fuso) + passo


def deve_rodar(h: Horario, ultima_execucao: datetime | None, agora: datetime, fuso: tzinfo) -> bool:
    """Roda se a ocorrência mais recente ainda não foi executada. Nunca rodou: só a partir da
    próxima ocorrência (ligar o Core às 15h não dispara o resumo das 8h daquele dia)."""
    if ultima_execucao is None:
        return False
    return ultima_execucao < ultima_ocorrencia(h, agora, fuso)

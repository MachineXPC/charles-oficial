"""Avisos no celular: o que vira mensagem, quando, e com que texto. Puro: sem rede nem banco.

Princípios:
  - avisar MUDANÇAS (começou / resolveu), nunca repetir o mesmo alerta a cada 30 s;
  - no horário de silêncio, só o que é crítico toca o celular; o resto espera a manhã;
  - um alerta só é dado como resolvido depois de sumir por um tempo (evita "pisca-pisca"
    quando o Prometheus reinicia ou uma medição falha uma vez).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta

from .errors import ValidationFailedError
from .monitoring import Alert, AlertSeverity

TELEGRAM_LIMIT = 4096  # tamanho máximo de uma mensagem do Telegram
_HHMM = r"([01]\d|2[0-3]):([0-5]\d)"
_QUIET_RE = re.compile(rf"^{_HHMM}-{_HHMM}$")
_TIME_RE = re.compile(rf"^{_HHMM}$")

ICON = {AlertSeverity.CRITICAL: "🔴", AlertSeverity.WARNING: "🟠", AlertSeverity.INFO: "🔵"}
LABEL = {AlertSeverity.CRITICAL: "Crítico", AlertSeverity.WARNING: "Atenção", AlertSeverity.INFO: "Info"}
# Gravidade (maior = pior). Atenção: AlertSeverity.rank é ORDEM DE EXIBIÇÃO (crítico = 0), o contrário.
GRAVITY = {AlertSeverity.INFO: 0, AlertSeverity.WARNING: 1, AlertSeverity.CRITICAL: 2}


def parse_clock(raw: str) -> time:
    match = _TIME_RE.fullmatch(raw.strip())
    if not match:
        raise ValidationFailedError(f"Horário inválido: {raw!r} (use HH:MM, ex.: 08:00).")
    return time(int(match[1]), int(match[2]))


@dataclass(frozen=True, slots=True)
class QuietHours:
    start: time
    end: time

    @classmethod
    def parse(cls, raw: str | None) -> QuietHours | None:
        if not raw:
            return None
        match = _QUIET_RE.fullmatch(raw.strip())
        if not match:
            raise ValidationFailedError(f"Horário de silêncio inválido: {raw!r} (use HH:MM-HH:MM, ex.: 23:00-07:00).")
        return cls(time(int(match[1]), int(match[2])), time(int(match[3]), int(match[4])))

    def contains(self, moment: time) -> bool:
        if self.start == self.end:
            return False
        if self.start < self.end:
            return self.start <= moment < self.end
        return moment >= self.start or moment < self.end  # atravessa a meia-noite (23:00-07:00)


def alert_key(alert: Alert) -> str:
    return alert.key or f"{alert.name}|{alert.node or ''}"


@dataclass(frozen=True, slots=True)
class TrackedAlert:
    """Um alerta que o Charles está acompanhando (persistido: reiniciar o Core não repete avisos)."""

    key: str
    name: str
    severity: AlertSeverity
    summary: str
    node: str | None
    first_seen: datetime
    missing_since: datetime | None = None
    notified: bool = False


@dataclass(frozen=True, slots=True)
class AlertChanges:
    fired: list[TrackedAlert]
    resolved: list[TrackedAlert]
    state: dict[str, TrackedAlert]


def track_alerts(
    previous: dict[str, TrackedAlert],
    current: Sequence[Alert],
    now: datetime,
    *,
    quiet: bool,
    min_severity: AlertSeverity,
    resolve_grace: timedelta,
) -> AlertChanges:
    def should_notify(severity: AlertSeverity) -> bool:
        if GRAVITY[severity] < GRAVITY[min_severity]:
            return False
        return not quiet or severity is AlertSeverity.CRITICAL

    fired: list[TrackedAlert] = []
    resolved: list[TrackedAlert] = []
    state: dict[str, TrackedAlert] = {}
    seen: set[str] = set()
    for alert in current:
        key = alert_key(alert)
        if key in seen:
            continue
        seen.add(key)
        old = previous.get(key)
        if old is None:
            tracked = TrackedAlert(
                key, alert.name, alert.severity, alert.summary, alert.node, alert.active_since or now
            )
        else:
            tracked = replace(old, severity=alert.severity, summary=alert.summary, missing_since=None)
        # Novo, ou ainda não avisado (estava abaixo do mínimo ou no silêncio da madrugada): avisa agora.
        if not tracked.notified and should_notify(alert.severity):
            tracked = replace(tracked, notified=True)
            fired.append(tracked)
        state[key] = tracked

    for key, old in previous.items():
        if key in seen:
            continue
        missing = old.missing_since or now
        if now - missing >= resolve_grace:
            if old.notified:
                resolved.append(old)
        else:
            state[key] = replace(old, missing_since=missing)
    return AlertChanges(fired, resolved, state)


def human_duration(delta: timedelta) -> str:
    minutes = max(1, round(delta.total_seconds() / 60))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes:02d} min" if minutes else f"{hours} h"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h" if hours else f"{days} d"


def fired_line(alert: TrackedAlert) -> str:
    return f"{ICON[alert.severity]} {LABEL[alert.severity]}: {alert.summary}"


def resolved_line(alert: TrackedAlert, now: datetime) -> str:
    return f"✅ Resolvido: {alert.summary} (durou {human_duration(now - alert.first_seen)})"


def compose(lines: Sequence[str]) -> str:
    """Tudo o que aconteceu num ciclo vira UMA mensagem (o celular toca uma vez, não dez)."""
    text = "🤖 Charles\n" + "\n".join(lines)
    if len(text) > TELEGRAM_LIMIT:
        text = text[: TELEGRAM_LIMIT - 30].rsplit("\n", 1)[0] + "\n… (mais avisos no painel)"
    return text


# ---------------------------------------------------------------- segurança
FAILURE_EVENTS = frozenset({"login_failed", "totp_failed", "unlock_failed", "token_rejected"})
SECURITY_EVENTS = {
    "session_revoked": "🛑 Sessão encerrada por excesso de PIN incorreto",
    "password_changed": "🔐 Senha do painel trocada",
    "totp_disabled": "⚠️ Verificação em 2 etapas DESATIVADA",
    "totp_enabled": "🔐 Verificação em 2 etapas ativada",
    "pin_changed": "🔐 PIN de desbloqueio trocado",
    "user_created": "👤 Usuário do painel criado",
    "sessions_revoked": "🔐 Todas as sessões encerradas",
    "token_created": "🔑 Token de API criado",
    "token_revoked": "🔑 Token de API revogado",
    "service_restart": "🔧 Serviço reiniciado",
}


def security_line(event: str, detail: str, ip: str | None) -> str | None:
    if event == "login_ok":
        if not detail.endswith("(browser)"):
            return None  # o painel fixo (kiosk) loga sozinho ao ligar: não é novidade
        where = f" de {ip}" if ip else ""
        return f"🔑 Novo login no painel: {detail.removesuffix(' (browser)')}{where}"
    label = SECURITY_EVENTS.get(event)
    if label is None:
        return None
    return f"{label}: {detail}" if detail else label


def failures_line(count: int, ips: Sequence[str], minutes: int) -> str:
    shown = ", ".join(sorted(set(ips))[:5]) or "IP desconhecido"
    return f"⚠️ Segurança: {count} tentativas de acesso falharam nos últimos {minutes} min ({shown})"


# ---------------------------------------------------------------- resumo diário
@dataclass(frozen=True, slots=True)
class DailyFacts:
    day: datetime
    health_label: str
    health_reasons: tuple[str, ...]
    internet_availability: float | None
    internet_outages: int
    internet_down_minutes: int
    backup_text: str
    due_today: int
    overdue: int
    task_titles: tuple[str, ...] = ()  # só se [telegram] task_titles = true


def daily_summary(f: DailyFacts) -> str:
    """Resumo da manhã. Também serve de "sinal de vida": se não chegar, o backend caiu."""
    lines = [f"☀️ Bom dia! Resumo do Charles · {f.day:%d/%m}", f"• Status: {f.health_label}"]
    lines += [f"   – {r}" for r in f.health_reasons[:5]]
    if f.internet_availability is None:
        lines.append("• Internet (24 h): sem dados")
    elif f.internet_outages:
        lines.append(
            f"• Internet (24 h): {f.internet_availability:.1f}% no ar · {f.internet_outages} queda(s),"
            f" {f.internet_down_minutes} min fora"
        )
    else:
        lines.append("• Internet (24 h): sem quedas")
    lines.append(f"• Backup: {f.backup_text}")
    parts = []
    if f.overdue:
        parts.append(f"{f.overdue} atrasada(s)")
    if f.due_today:
        parts.append(f"{f.due_today} vence(m) hoje")
    lines.append("• Tarefas: " + (", ".join(parts) if parts else "nada vencendo hoje"))
    lines += [f"   – {t}" for t in f.task_titles[:5]]
    return "\n".join(lines)

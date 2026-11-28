"""Caso de uso: avisos no celular. Um ciclo a cada ~30 s:

1. alertas do Prometheus → o que começou e o que resolveu (com silêncio de madrugada);
2. eventos de segurança do log de auditoria (logins, falhas repetidas, tokens, 2FA…);
3. resumo da manhã (também é o "sinal de vida": se não chegar, o backend caiu);
4. envia a fila. Sem internet, os avisos ESPERAM na fila (no banco) e saem quando ela volta,
   com o horário em que aconteceram.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta, tzinfo

from ..domain.errors import UpstreamUnavailableError
from ..domain.foco import TipoAviso, silenciado
from ..domain.monitoring import AlertSeverity
from ..domain.notify import (
    FAILURE_EVENTS,
    DailyFacts,
    QuietHours,
    compose,
    daily_summary,
    failures_line,
    fired_line,
    resolved_line,
    security_line,
    track_alerts,
)
from ..domain.storage import BackupState
from ..domain.tasks import DueState
from .internet import InternetMonitor
from .monitoring import MonitoringService
from .ports import AuditLog, Clock, MetricsSource, NotificationStore, Notifier
from .storage import StorageService
from .tasks import TaskService

log = logging.getLogger(__name__)

PROMETHEUS_DOWN_AFTER = timedelta(minutes=3)
FAILURE_WINDOW = timedelta(minutes=15)
FAILURE_THRESHOLD = 3
SUMMARY_WINDOW = timedelta(hours=2)  # Core religado às 15 h não manda "bom dia" atrasado
LATE_AFTER = timedelta(minutes=2)

_HEALTH = {"ok": "Nominal", "warning": "Atenção", "critical": "Crítico", "unknown": "Sem dados"}
_BACKUP = {
    BackupState.OK: "em dia",
    BackupState.STALE: "ATRASADO (nenhum sucesso há mais de 36 h)",
    BackupState.FAILED: "o último FALHOU",
    BackupState.PARTIAL: "PARCIAL (faltou o banco do Core ou outro item obrigatório)",
    BackupState.UNKNOWN: "sem informação",
}


@dataclass(frozen=True, slots=True)
class NotifySettings:
    tz: tzinfo
    quiet_hours: QuietHours | None = None
    daily_summary_at: time | None = time(8, 0)
    min_severity: AlertSeverity = AlertSeverity.WARNING
    security_events: bool = True
    task_titles: bool = False
    interval_seconds: float = 30.0
    resolve_grace: timedelta = timedelta(minutes=2)


class DailySummary:
    """Junta os fatos do dia a partir dos outros casos de uso (só leitura)."""

    def __init__(
        self,
        monitoring: MonitoringService,
        internet: InternetMonitor,
        storage: StorageService,
        tasks: TaskService,
        clock: Clock,
        task_titles: bool,
    ) -> None:
        self._monitoring = monitoring
        self._internet = internet
        self._storage = storage
        self._tasks = tasks
        self._clock = clock
        self._titles = task_titles

    async def facts(self, day: datetime) -> DailyFacts:
        overview, net, storage = await asyncio.gather(
            self._monitoring.overview(), self._internet.report(24), self._storage.summary()
        )
        board = self._tasks.board()
        due_today = [t for t in board.tasks if board.due_state(t) is DueState.TODAY]
        overdue = [t for t in board.tasks if board.due_state(t) is DueState.OVERDUE]
        titles = tuple(t.title for t in (*overdue, *due_today)) if self._titles else ()
        return DailyFacts(
            day=day,
            health_label=_HEALTH.get(overview.health.level.value, overview.health.level.value),
            health_reasons=overview.health.reasons,
            internet_availability=net.uptime.availability_pct,
            internet_outages=net.uptime.outage_count,
            internet_down_minutes=net.uptime.down_minutes,
            backup_text=_BACKUP[storage.backup.state(self._clock.now())],
            due_today=len(due_today),
            overdue=len(overdue),
            task_titles=titles,
        )


class NotificationService:
    def __init__(
        self,
        notifier: Notifier,
        store: NotificationStore,
        metrics: MetricsSource | None,
        audit: AuditLog,
        clock: Clock,
        settings: NotifySettings,
        summary: Callable[[datetime], Awaitable[DailyFacts]] | None = None,
        foco: Callable[[], bool] | None = None,
    ) -> None:
        self._foco = foco or (lambda: False)
        self._notifier = notifier
        self._store = store
        self._metrics = metrics
        self._audit = audit
        self._clock = clock
        self.settings = settings
        self._summary = summary
        self._prom_down_since: datetime | None = None
        self._failures: deque[tuple[datetime, str]] = deque(maxlen=500)
        self.last_error: str | None = None
        self.last_sent_at: datetime | None = None

    # ------------------------------------------------------------ ciclo
    async def tick(self) -> None:
        now = self._clock.now()
        local = now.astimezone(self.settings.tz)
        lines = await self._alert_lines(now, local.time())
        lines += self._security_lines(now)
        if lines:
            self._store.enqueue(compose(lines), now)
        await self._maybe_daily_summary(now, local)
        await self.flush()

    async def run_forever(self) -> None:
        log.info("avisos no Telegram ativos", extra={"interval": self.settings.interval_seconds})
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("falha num ciclo de avisos")
            await asyncio.sleep(self.settings.interval_seconds)

    # ------------------------------------------------------------ alertas
    async def _alert_lines(self, now: datetime, local: time) -> list[str]:
        if self._metrics is None:  # sem nó de storage: não há Prometheus para vigiar
            return []
        try:
            alerts = await self._metrics.active_alerts()
        except UpstreamUnavailableError:
            # Sem Prometheus não dá para saber o que resolveu: NÃO mexe no estado (senão tudo
            # "resolveria" e depois "começaria" de novo). Depois de 3 min, avisa a falta dele.
            self._prom_down_since = self._prom_down_since or now
            if now - self._prom_down_since >= PROMETHEUS_DOWN_AFTER and self._store.get("prom_down") is None:
                self._store.put("prom_down", now.isoformat())
                return [
                    "🔴 Crítico: o Prometheus não responde há 3 min — a máquina de storage pode estar fora do ar"
                    " (sem ele, não vejo os outros alertas)."
                ]
            return []
        lines: list[str] = []
        self._prom_down_since = None
        if self._store.get("prom_down") is not None:
            self._store.put("prom_down", None)
            lines.append("✅ Resolvido: o Prometheus voltou a responder.")
        quiet = self.settings.quiet_hours is not None and self.settings.quiet_hours.contains(local)
        # MIS-18: no foco, alerta vale como no horário de silêncio — só o crítico passa.
        quiet = quiet or silenciado(TipoAviso.ALERTA, self._foco())
        previous = self._store.load_alerts()
        changes = track_alerts(
            previous,
            alerts,
            now,
            quiet=quiet,
            min_severity=self.settings.min_severity,
            resolve_grace=self.settings.resolve_grace,
        )
        if changes.state != previous:
            # Só grava quando algo mudou: sem isto seriam ~2.880 escritas por dia no cartão SD.
            self._store.save_alerts(changes.state)
        lines += [fired_line(a) for a in sorted(changes.fired, key=lambda a: a.severity.rank)]  # crítico primeiro
        lines += [resolved_line(a, now) for a in changes.resolved]
        return lines

    # ------------------------------------------------------------ segurança
    def _security_lines(self, now: datetime) -> list[str]:
        cursor_raw = self._store.get("audit_cursor")
        if cursor_raw is None:
            # Primeira vez: começa do fim (não manda o histórico inteiro de uma vez).
            self._store.put("audit_cursor", str(self._audit.last_id()))
            return []
        entries = self._audit.after(int(cursor_raw), 500)
        if not entries:
            return []
        self._store.put("audit_cursor", str(entries[-1].id))
        if not self.settings.security_events:
            return []
        lines: list[str] = []
        for e in entries:
            if e.event in FAILURE_EVENTS:
                self._failures.append((e.at, e.ip or "?"))
                continue
            line = security_line(e.event, e.detail, e.ip)
            if line:
                lines.append(line)
        while self._failures and now - self._failures[0][0] > FAILURE_WINDOW:
            self._failures.popleft()
        last_raw = self._store.get("failures_sent_at")
        last = datetime.fromisoformat(last_raw) if last_raw else None
        if len(self._failures) >= FAILURE_THRESHOLD and (last is None or now - last >= FAILURE_WINDOW):
            minutes = int(FAILURE_WINDOW.total_seconds() // 60)
            lines.append(failures_line(len(self._failures), [ip for _, ip in self._failures], minutes))
            self._store.put("failures_sent_at", now.isoformat())
            self._failures.clear()
        return lines

    # ------------------------------------------------------------ resumo diário
    async def _maybe_daily_summary(self, now: datetime, local: datetime) -> None:
        at = self.settings.daily_summary_at
        if at is None or self._summary is None:
            return
        today = local.date().isoformat()
        if self._store.get("summary_date") == today:
            return
        scheduled = local.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
        if local < scheduled:
            return
        self._store.put("summary_date", today)  # marca antes: um erro não vira spam a cada 30 s
        if local - scheduled > SUMMARY_WINDOW or silenciado(TipoAviso.RESUMO, self._foco()):
            return
        try:
            facts = await self._summary(local)
        except UpstreamUnavailableError as exc:
            log.warning("resumo diário sem dados", extra={"error": str(exc)})
            return
        self._store.enqueue(daily_summary(facts), now)

    # ------------------------------------------------------------ envio
    async def flush(self) -> int:
        """Envia a fila em ordem. Para no primeiro erro (sem internet: tenta no próximo ciclo)."""
        sent = 0
        for item in self._store.outbox(20):
            text = item.text
            if self._clock.now() - item.created_at > LATE_AFTER:
                when = item.created_at.astimezone(self.settings.tz)
                text += f"\n\n(aconteceu às {when:%H:%M} de {when:%d/%m}; enviado com atraso)"
            try:
                await self._notifier.send(text)
            except UpstreamUnavailableError as exc:
                if self.last_error != str(exc):
                    log.warning("aviso não enviado; fica na fila", extra={"error": str(exc)})
                self.last_error = str(exc)
                return sent
            self._store.remove(item.id)
            self.last_error = None
            self.last_sent_at = self._clock.now()
            sent += 1
        return sent

    async def send_test(self) -> None:
        await self._notifier.send("🤖 Charles V2: teste de aviso. Se você recebeu isto, os avisos estão funcionando.")

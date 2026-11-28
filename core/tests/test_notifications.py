"""Avisos no Telegram: regras de quando avisar, fila sem internet, segurança, resumo e o adaptador."""

from __future__ import annotations

import json
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from core_helpers import FakeClock, make_settings

from charles_core import bootstrap
from charles_core.application.notifications import NotificationService, NotifySettings
from charles_core.config import ConfigError, Settings
from charles_core.domain.errors import UpstreamUnavailableError, ValidationFailedError
from charles_core.domain.monitoring import Alert, AlertSeverity
from charles_core.domain.notify import DailyFacts, QuietHours, compose, daily_summary, human_duration, track_alerts
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.repositories import SqliteAuditLog, SqliteNotificationStore
from charles_core.infrastructure.telegram import TelegramNotifier

CRIT, WARN, INFO = AlertSeverity.CRITICAL, AlertSeverity.WARNING, AlertSeverity.INFO
T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
TOKEN = "123456789:AAH-segredo_de_teste_0123456789abcdef"


def alert(name: str, severity: AlertSeverity = WARN, summary: str | None = None, key: str = "") -> Alert:
    return Alert(name=name, severity=severity, summary=summary or f"{name} aconteceu", node="backend", key=key)


# ------------------------------------------------------------------ domínio
def test_quiet_hours() -> None:
    night = QuietHours.parse("23:00-07:00")
    assert night is not None
    assert night.contains(time(23, 30)) and night.contains(time(3, 0)) and not night.contains(time(7, 0))
    assert not night.contains(time(12, 0))
    lunch = QuietHours.parse("12:00-13:00")
    assert lunch is not None and lunch.contains(time(12, 30)) and not lunch.contains(time(13, 0))
    assert QuietHours.parse("") is None
    with pytest.raises(ValidationFailedError):
        QuietHours.parse("25:00-07:00")


def test_track_alerts_lifecycle() -> None:
    grace = timedelta(minutes=2)
    first = track_alerts({}, [alert("A")], T0, quiet=False, min_severity=WARN, resolve_grace=grace)
    assert [a.name for a in first.fired] == ["A"]
    again = track_alerts(
        first.state, [alert("A")], T0 + timedelta(seconds=30), quiet=False, min_severity=WARN, resolve_grace=grace
    )
    assert again.fired == [] and again.resolved == []  # não repete
    gone = track_alerts(again.state, [], T0 + timedelta(minutes=1), quiet=False, min_severity=WARN, resolve_grace=grace)
    assert gone.resolved == [] and "A|backend" in gone.state  # sumiu há pouco: ainda não "resolveu"
    back = track_alerts(
        gone.state, [alert("A")], T0 + timedelta(minutes=2), quiet=False, min_severity=WARN, resolve_grace=grace
    )
    assert back.fired == []  # voltou dentro da carência: não é "novo"
    later = T0 + timedelta(minutes=3)
    gone2 = track_alerts(back.state, [], later, quiet=False, min_severity=WARN, resolve_grace=grace)
    done = track_alerts(gone2.state, [], later + grace, quiet=False, min_severity=WARN, resolve_grace=grace)
    assert [a.name for a in done.resolved] == ["A"] and done.state == {}


def test_quiet_hours_hold_warnings_until_morning() -> None:
    kw: dict[str, Any] = {"min_severity": WARN, "resolve_grace": timedelta(minutes=2)}
    night = track_alerts({}, [alert("Temp", WARN), alert("Down", CRIT), alert("Upd", INFO)], T0, quiet=True, **kw)
    assert [a.name for a in night.fired] == ["Down"]  # de madrugada, só o crítico toca
    morning = track_alerts(
        night.state, [alert("Temp", WARN), alert("Upd", INFO)], T0 + timedelta(hours=1), quiet=False, **kw
    )
    assert [a.name for a in morning.fired] == ["Temp"]  # o aviso que esperou sai de manhã; info nunca
    # alerta que começou e acabou no silêncio não gera "resolvido" (ninguém soube que começou)
    quiet_only = track_alerts({}, [alert("X")], T0, quiet=True, **kw)
    end = track_alerts(quiet_only.state, [], T0 + timedelta(minutes=5), quiet=True, **kw)
    end = track_alerts(end.state, [], T0 + timedelta(minutes=8), quiet=True, **kw)
    assert end.resolved == []


def test_alerts_with_same_name_but_different_labels_are_distinct() -> None:
    a = alert("DNSFailing", summary="DNS do roteador não resolve", key="k1")
    b = alert("DNSFailing", summary="DNS Cloudflare não resolve", key="k2")
    changes = track_alerts({}, [a, b], T0, quiet=False, min_severity=WARN, resolve_grace=timedelta(minutes=2))
    assert len(changes.fired) == 2


def test_text_helpers() -> None:
    assert human_duration(timedelta(minutes=7)) == "7 min"
    assert human_duration(timedelta(hours=2, minutes=5)) == "2 h 05 min"
    assert human_duration(timedelta(days=1, hours=3)) == "1 d 3 h"
    long = compose([f"linha {i} " + "x" * 80 for i in range(100)])
    assert len(long) <= 4096 and long.endswith("(mais avisos no painel)")
    text = daily_summary(DailyFacts(T0, "Atenção", ("Pi Display: 76°C",), 99.4, 2, 8, "em dia", 1, 2, ("Prova de SO",)))
    assert "Status: Atenção" in text and "99.4% no ar · 2 queda(s), 8 min fora" in text
    assert "2 atrasada(s), 1 vence(m) hoje" in text and "Prova de SO" in text


# ------------------------------------------------------------------ serviço
class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.offline = False

    async def send(self, text: str) -> None:
        if self.offline:
            raise UpstreamUnavailableError("telegram", "sem conexão (ConnectError)")
        self.sent.append(text)


class FakeMetrics:
    def __init__(self) -> None:
        self.alerts: list[Alert] = []
        self.down = False

    async def active_alerts(self) -> list[Alert]:
        if self.down:
            raise UpstreamUnavailableError("prometheus", "sem conexão")
        return list(self.alerts)


def make_service(db: Database, clock: FakeClock, **kw: Any) -> tuple[NotificationService, FakeNotifier, FakeMetrics]:
    notifier, metrics = FakeNotifier(), FakeMetrics()
    summary = kw.pop("summary", None)
    foco = kw.pop("foco", None)
    defaults: dict[str, Any] = {"tz": UTC, "quiet_hours": None, "daily_summary_at": None}
    svc = NotificationService(
        notifier,
        SqliteNotificationStore(db),
        metrics,  # type: ignore[arg-type]
        SqliteAuditLog(db),
        clock,
        NotifySettings(**{**defaults, **kw}),
        summary=summary,
        foco=foco,
    )
    return svc, notifier, metrics


async def test_fire_and_resolve_and_survive_restart(db: Database) -> None:
    clock = FakeClock(T0)
    svc, tg, metrics = make_service(db, clock)
    metrics.alerts = [alert("InternetDown", CRIT, "Sem internet"), alert("Temp", WARN, "Pi quente")]
    await svc.tick()
    assert len(tg.sent) == 1  # dois alertas, UMA mensagem
    assert tg.sent[0].index("🔴 Crítico: Sem internet") < tg.sent[0].index("🟠 Atenção: Pi quente")

    # o Core reinicia: o estado está no banco, nada é repetido
    svc2, tg2, metrics2 = make_service(db, clock)
    metrics2.alerts = list(metrics.alerts)
    clock.advance(seconds=30)
    await svc2.tick()
    assert tg2.sent == []

    metrics2.alerts = [alert("Temp", WARN, "Pi quente")]
    clock.advance(minutes=1)
    await svc2.tick()
    clock.advance(minutes=2)
    await svc2.tick()
    assert tg2.sent == ["🤖 Charles\n✅ Resolvido: Sem internet (durou 4 min)"]


async def test_prometheus_down_does_not_resolve_everything(db: Database) -> None:
    clock = FakeClock(T0)
    svc, tg, metrics = make_service(db, clock)
    metrics.alerts = [alert("Temp")]
    await svc.tick()
    metrics.down = True
    for _ in range(10):  # 5 min sem Prometheus
        clock.advance(seconds=30)
        await svc.tick()
    texts = "\n".join(tg.sent)
    assert "Resolvido: Temp" not in texts
    assert texts.count("o Prometheus não responde há 3 min") == 1
    metrics.down = False
    clock.advance(seconds=30)
    await svc.tick()
    assert "o Prometheus voltou" in tg.sent[-1]


async def test_offline_queue_is_delivered_later_with_time(db: Database) -> None:
    clock = FakeClock(T0)
    svc, tg, metrics = make_service(db, clock)
    tg.offline = True
    metrics.alerts = [alert("InternetDown", CRIT, "Sem internet")]
    await svc.tick()
    assert tg.sent == [] and svc.last_error == "telegram: sem conexão (ConnectError)"
    metrics.alerts = []
    clock.advance(minutes=5)
    await svc.tick()  # sumiu (ainda na carência de 2 min)
    clock.advance(minutes=3)
    await svc.tick()  # resolveu enquanto offline: vai para a fila também
    tg.offline = False
    clock.advance(minutes=1)
    await svc.tick()
    assert len(tg.sent) == 2
    assert "Sem internet" in tg.sent[0] and "(aconteceu às 12:00 de 25/11; enviado com atraso)" in tg.sent[0]
    assert "Resolvido: Sem internet (durou 8 min)" in tg.sent[1]


async def test_security_events(db: Database) -> None:
    clock = FakeClock(T0)
    audit = SqliteAuditLog(db)
    audit.record("login_ok", T0, "192.168.1.20", "daniel (browser)")  # antigo: não deve ser enviado
    svc, tg, _ = make_service(db, clock)
    await svc.tick()
    assert tg.sent == []
    audit.record("login_ok", T0, "192.168.1.30", "daniel (kiosk)")
    audit.record("login_ok", T0, "192.168.1.21", "daniel (browser)")
    audit.record("token_created", T0, None, "claude-mcp: status:read")
    for _ in range(3):
        audit.record("login_failed", T0, "192.168.1.66", "senha incorreta para daniel")
    await svc.tick()
    msg = tg.sent[-1]
    assert "Novo login no painel: daniel de 192.168.1.21" in msg and "kiosk" not in msg
    assert "Token de API criado: claude-mcp" in msg
    assert "3 tentativas de acesso falharam nos últimos 15 min (192.168.1.66)" in msg
    assert "senha incorreta" not in msg  # detalhes das falhas não saem de casa
    for _ in range(3):
        audit.record("login_failed", T0, "192.168.1.66", "senha incorreta para daniel")
    clock.advance(minutes=1)
    await svc.tick()
    assert len(tg.sent) == 1  # no máximo um aviso de falhas a cada 15 min


async def test_daily_summary_once_and_not_late(db: Database) -> None:
    calls: list[datetime] = []

    async def facts(day: datetime) -> DailyFacts:
        calls.append(day)
        return DailyFacts(day, "Nominal", (), 100.0, 0, 0, "em dia", 0, 0)

    clock = FakeClock(datetime(2026, 11, 25, 7, 59, tzinfo=UTC))
    svc, tg, _ = make_service(db, clock, daily_summary_at=time(8, 0), summary=facts)
    await svc.tick()
    assert tg.sent == []
    clock.advance(minutes=2)
    await svc.tick()
    clock.advance(minutes=1)
    await svc.tick()
    assert len(tg.sent) == 1 and tg.sent[0].startswith("☀️ Bom dia! Resumo do Charles · 25/11")
    assert "Internet (24 h): sem quedas" in tg.sent[0]

    late = FakeClock(datetime(2026, 11, 26, 15, 0, tzinfo=UTC))  # Core religado à tarde
    svc_late, tg_late, _ = make_service(db, late, daily_summary_at=time(8, 0), summary=facts)
    await svc_late.tick()
    assert tg_late.sent == [] and len(calls) == 1


# ------------------------------------------------------------------ adaptador
async def test_telegram_adapter_payload_and_errors() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content)
        if body.get("text") == "token errado":
            return httpx.Response(401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})
        return httpx.Response(200, json={"ok": True, "result": {}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tg = TelegramNotifier(http, TOKEN, 42)
        await tg.send("<b>Pi</b> *quente*")
        payload = json.loads(seen[0].content)
        assert payload == {"chat_id": 42, "text": "<b>Pi</b> *quente*", "disable_web_page_preview": True}
        assert "parse_mode" not in payload  # texto puro: nada é interpretado como HTML/Markdown
        assert seen[0].url.path == f"/bot{TOKEN}/sendMessage"
        with pytest.raises(UpstreamUnavailableError) as info:
            await tg.send("token errado")
        assert "401" in str(info.value) and "token errado?" in str(info.value)
        assert TOKEN not in str(info.value)


async def test_telegram_connection_error_never_carries_the_token() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"falhou ao conectar em {request.url}", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as http:
        with pytest.raises(UpstreamUnavailableError) as info:
            await TelegramNotifier(http, TOKEN, 42).send("oi")
    assert TOKEN not in str(info.value) and info.value.__cause__ is None and info.value.__suppress_context__


async def test_telegram_rejects_weird_tokens_and_lists_chats() -> None:
    with pytest.raises(ConfigError):
        TelegramNotifier(httpx.AsyncClient(), "123:abc/../../outra-coisa", 42)
    updates = {
        "ok": True,
        "result": [
            {"update_id": 1, "message": {"chat": {"id": 987, "first_name": "Daniel"}, "text": "/start"}},
            {"update_id": 2, "edited_message": {}},
        ],
    }
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=updates))) as http:
        chats = await TelegramNotifier(http, TOKEN, None).recent_chats()
    assert [(c.chat_id, c.name, c.text) for c in chats] == [(987, "Daniel", "/start")]


# ------------------------------------------------------------------ configuração
def test_config_and_bootstrap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = make_settings(tmp_path).model_dump(mode="json")
    with pytest.raises(ValueError, match="silêncio"):
        Settings.model_validate({**base, "telegram": {"chat_id": 1, "quiet_hours": "23h às 7h"}})
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "telegram-bot-token").write_text(TOKEN + "\n")
    settings = Settings.model_validate(
        {**base, "secrets_dir": str(secrets), "telegram": {"chat_id": 42, "daily_summary": ""}}
    )
    container = bootstrap.build_container(settings)
    assert container.notifications is not None
    assert container.notifications.settings.daily_summary_at is None
    assert container.notifications.settings.quiet_hours == QuietHours(time(23, 0), time(7, 0))
    off = Settings.model_validate({**base, "telegram": {"chat_id": 42, "enabled": False}})
    assert bootstrap.build_container(off).notifications is None


def test_background_loop_runs_inside_the_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import time as _time

    from fastapi.testclient import TestClient

    from charles_core.api.app import create_app

    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "telegram-bot-token").write_text(TOKEN)
    base = make_settings(tmp_path).model_dump(mode="json")
    # resumo desligado: entre 08 h e 10 h o teste tentaria falar com o Telegram de verdade
    telegram = {"chat_id": 42, "daily_summary": ""}
    settings = Settings.model_validate({**base, "secrets_dir": str(secrets), "telegram": telegram})
    container = bootstrap.build_container(settings)
    assert container.notifications is not None
    ticks: list[int] = []
    original = container.notifications.tick

    async def counting_tick() -> None:
        ticks.append(1)
        await original()

    monkeypatch.setattr(container.notifications, "tick", counting_tick)
    with TestClient(create_app(container)):
        deadline = _time.monotonic() + 3
        while not ticks and _time.monotonic() < deadline:
            _time.sleep(0.05)
    assert ticks, "o ciclo de avisos não rodou"
    # o primeiro ciclo marcou o ponto de partida da auditoria (não manda o histórico antigo)
    assert SqliteNotificationStore(container.db).get("audit_cursor") is not None


async def test_unchanged_alerts_do_not_write_to_disk(db: Database) -> None:
    """Num Pi com cartão SD, regravar o mesmo estado a cada 30 s desgasta o cartão à toa."""
    clock = FakeClock(T0)
    svc, _, metrics = make_service(db, clock)
    writes: list[int] = []
    original = svc._store.save_alerts

    def spy(alerts: Any) -> None:
        writes.append(len(alerts))
        original(alerts)

    svc._store.save_alerts = spy  # type: ignore[method-assign]
    metrics.alerts = [alert("Temp")]
    await svc.tick()
    for _ in range(5):
        clock.advance(seconds=30)
        await svc.tick()
    assert writes == [1]  # só a primeira (o alerta apareceu)
    metrics.alerts = []
    clock.advance(seconds=30)
    await svc.tick()  # começou a carência: o estado muda
    assert writes == [1, 1]

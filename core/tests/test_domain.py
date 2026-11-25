from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from charles_core.domain.auth import Scope, parse_scopes, validate_pin, validate_username
from charles_core.domain.errors import ValidationFailedError, WipLimitExceededError
from charles_core.domain.monitoring import (
    Alert,
    AlertSeverity,
    AssistantStatus,
    Health,
    HealthLevel,
    NodeInfo,
    NodeMetrics,
    Thresholds,
    alerts_health,
    evaluate_node,
    worst,
)
from charles_core.domain.network import (
    Ban,
    Connection,
    Direction,
    GeoLocation,
    IpScope,
    aggregate_destinations,
    build_threats,
    ip_scope,
    normalize_ip,
)
from charles_core.domain.storage import BackupState, BackupStatus
from charles_core.domain.tasks import Column, clean_notes, clean_title, ensure_wip_capacity

PI = NodeInfo("display", "Pi Display", "display")
T = Thresholds()


class TestNodeHealth:
    def test_healthy_node(self) -> None:
        h = evaluate_node(PI, NodeMetrics(online=True, cpu_percent=20, temperature_celsius=50), T)
        assert h.level is HealthLevel.OK and h.reasons == ()

    def test_offline_is_critical(self) -> None:
        assert evaluate_node(PI, NodeMetrics(online=False), T).level is HealthLevel.CRITICAL

    def test_missing_data_is_unknown_not_ok(self) -> None:
        assert evaluate_node(PI, NodeMetrics(), T).level is HealthLevel.UNKNOWN

    @pytest.mark.parametrize(
        ("temp", "level"),
        [(69.9, HealthLevel.OK), (70, HealthLevel.WARNING), (80, HealthLevel.CRITICAL)],
    )
    def test_temperature_thresholds(self, temp: float, level: HealthLevel) -> None:
        assert evaluate_node(PI, NodeMetrics(online=True, temperature_celsius=temp), T).level is level

    def test_under_voltage_now_is_critical_with_reason(self) -> None:
        h = evaluate_node(PI, NodeMetrics(online=True, under_voltage_now=True), T)
        assert h.level is HealthLevel.CRITICAL
        assert "subtensão" in h.reasons[0]

    def test_worst_orders_reasons_by_severity_and_dedupes(self) -> None:
        combined = worst(
            [
                Health(HealthLevel.WARNING, ("a",)),
                Health(HealthLevel.CRITICAL, ("b",)),
                Health(HealthLevel.WARNING, ("a",)),
                Health.ok(),
            ]
        )
        assert combined.level is HealthLevel.CRITICAL
        assert combined.reasons == ("b", "a")

    def test_info_alerts_do_not_change_health(self) -> None:
        alerts = [Alert("X", AlertSeverity.INFO, "info"), Alert("Y", AlertSeverity.WARNING, "aviso")]
        assert alerts_health(alerts) == Health(HealthLevel.WARNING, ("aviso",))

    def test_alerts_of_offline_nodes_are_not_repeated(self) -> None:
        alerts = [
            Alert("NodeDown", AlertSeverity.CRITICAL, "display está fora do ar", node="display"),
            Alert("DiskFull", AlertSeverity.CRITICAL, "storage: disco cheio", node="storage"),
        ]
        assert alerts_health(alerts, frozenset({"display"})).reasons == ("storage: disco cheio",)

    def test_alert_display_order_is_by_severity_not_alphabet(self) -> None:
        severities = [AlertSeverity.INFO, AlertSeverity.CRITICAL, AlertSeverity.WARNING]
        assert sorted(severities, key=lambda s: s.rank) == [
            AlertSeverity.CRITICAL,
            AlertSeverity.WARNING,
            AlertSeverity.INFO,
        ]

    def test_assistant_down_is_warning(self) -> None:
        assert AssistantStatus(running=False).health().level is HealthLevel.WARNING


class TestTasks:
    def test_title_is_cleaned(self) -> None:
        assert clean_title("  comprar\t\n microSD \x07 ") == "comprar microSD"

    @pytest.mark.parametrize("bad", ["", "   ", "x" * 201])
    def test_invalid_titles(self, bad: str) -> None:
        with pytest.raises(ValidationFailedError):
            clean_title(bad)

    def test_notes_limit(self) -> None:
        with pytest.raises(ValidationFailedError):
            clean_notes("x" * 2001)

    def test_wip_limit_only_applies_to_doing(self) -> None:
        ensure_wip_capacity(Column.NEXT, 99, 3)
        ensure_wip_capacity(Column.DOING, 2, 3)
        with pytest.raises(WipLimitExceededError):
            ensure_wip_capacity(Column.DOING, 3, 3)
        ensure_wip_capacity(Column.DOING, 50, 0)  # 0 = sem limite


class TestNetwork:
    @pytest.mark.parametrize(
        ("ip", "scope"),
        [
            ("8.8.8.8", IpScope.PUBLIC),
            ("192.168.1.10", IpScope.LAN),
            ("10.0.0.5", IpScope.LAN),
            ("fe80::1", IpScope.LAN),
            ("127.0.0.1", IpScope.LOOPBACK),
            ("::ffff:1.1.1.1", IpScope.PUBLIC),
            ("lixo", IpScope.OTHER),
        ],
    )
    def test_ip_scope(self, ip: str, scope: IpScope) -> None:
        assert ip_scope(ip) is scope

    def test_normalize_ip(self) -> None:
        assert normalize_ip("::ffff:1.2.3.4") == "1.2.3.4"
        assert normalize_ip("1.2.3.4; rm -rf /") is None

    def test_aggregate_groups_and_ranks(self) -> None:
        conns = [
            Connection("a", "8.8.8.8", 443, 50000, Direction.OUTBOUND),
            Connection("b", "8.8.8.8", 443, 50001, Direction.OUTBOUND),
            Connection("a", "1.1.1.1", 53, 50002, Direction.OUTBOUND),
            Connection("a", "127.0.0.1", 9000, 50003, Direction.OUTBOUND),
            Connection("a", "192.168.1.20", 50004, 443, Direction.INBOUND),
        ]
        geo = GeoLocation(1.0, 2.0, "US")
        dests = aggregate_destinations(conns, lambda ip: geo)
        assert [d.ip for d in dests] == ["8.8.8.8", "1.1.1.1", "192.168.1.20"]
        assert dests[0].nodes == ("a", "b") and dests[0].connections == 2
        assert dests[2].location is None and dests[2].inbound and dests[2].ports == (443,)

    def test_threats_keep_latest_ban_per_ip_and_node(self) -> None:
        now = datetime(2026, 1, 1, tzinfo=UTC)
        bans = [
            Ban("backend", "5.5.5.5", "sshd", now - timedelta(hours=2)),
            Ban("backend", "5.5.5.5", "sshd", now),
            Ban("display", "192.168.1.9", "sshd", now - timedelta(hours=1)),
        ]
        threats = build_threats(bans, lambda ip: None)
        assert [(t.ip, t.banned_at) for t in threats] == [("5.5.5.5", now), ("192.168.1.9", now - timedelta(hours=1))]


class TestAuthRules:
    def test_username_rules(self) -> None:
        assert validate_username(" Daniel ") == "daniel"
        with pytest.raises(ValidationFailedError):
            validate_username("a; DROP TABLE users")

    @pytest.mark.parametrize("pin", ["123456", "111111", "987654", "12345", "abcdef"])
    def test_weak_or_invalid_pins(self, pin: str) -> None:
        with pytest.raises(ValidationFailedError):
            validate_pin(pin)

    def test_good_pin(self) -> None:
        validate_pin("402719")

    def test_terminal_scope_cannot_go_to_tokens(self) -> None:
        assert parse_scopes(["tasks:read", " status:read "]) == {Scope.TASKS_READ, Scope.STATUS_READ}
        with pytest.raises(ValidationFailedError):
            parse_scopes(["terminal"])
        with pytest.raises(ValidationFailedError):
            parse_scopes(["admin:all"])


def test_backup_state() -> None:
    now = datetime(2026, 1, 2, tzinfo=UTC)
    assert BackupStatus(now - timedelta(hours=5), True).state(now) is BackupState.OK
    assert BackupStatus(now - timedelta(hours=40), True).state(now) is BackupState.STALE
    assert BackupStatus(now, False).state(now) is BackupState.FAILED
    assert BackupStatus(None, None).state(now) is BackupState.UNKNOWN

"""Testes das funções de instalação (scripts/lib.sh) e dos templates de deploy."""

from __future__ import annotations

import json
import subprocess
import tomllib
from pathlib import Path

import pytest

from charles_core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "deploy" / "cluster.env.example"
PRINCIPAL = ROOT / "deploy" / "cluster.principal.env.example"


def bash(script: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", f"set -Eeuo pipefail; source {ROOT}/scripts/lib.sh; {script}"],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin", **(env or {})},
        check=False,
    )


def test_cluster_env_example_is_valid() -> None:
    result = bash(f"load_cluster_env {EXAMPLE}; echo $CHARLES_DOMAIN $CHARLES_BACKEND_IP")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "charles.home.arpa 192.168.1.10"


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("CHARLES_DOMAIN=$(touch /tmp/charles-pwned)", "CHARLES_DOMAIN inválido"),
        ("CHARLES_BACKEND_IP=10.0.0.1", "não está dentro"),
        ("CHARLES_ROUTER_IP=8.8.8.8", "não está dentro"),  # roteador tem de estar na LAN
        ("CHARLES_ROUTER_IP=192.168.1.10", "IPs repetidos"),  # não pode ser o IP de um nó
        ("CHARLES_GIT_DOMAIN=git.charles.home.arpa", "o Gitea saiu do projeto"),  # cluster.env antigo
        ("CHARLES_MEM_PROMETHEUS=1g", "CHARLES_MEM_PROMETHEUS inválido"),
        ("CHARLES_PROM_RETENTION_TIME=15 dias", "CHARLES_PROM_RETENTION_TIME inválido"),
        ("CHARLES_PROM_RETENTION_SIZE=2G", "CHARLES_PROM_RETENTION_SIZE inválido"),
        ("CHARLES_PROM_DATA=../../etc", "CHARLES_PROM_DATA inválido"),
        ("CHARLES_ADMIN_USER=root; rm -rf /", "CHARLES_ADMIN_USER inválido"),
        ("LD_PRELOAD=/tmp/x.so", "chave desconhecida"),
        ("CHARLES_EDITOR_UPSTREAM=http://x; touch /tmp/charles-pwned", "CHARLES_EDITOR_UPSTREAM inválido"),
        ("CHARLES_EDITOR_UPSTREAM=192.168.1.20", "CHARLES_EDITOR_UPSTREAM inválido"),
        ("CHARLES_TOPOLOGY=ninguem", "CHARLES_TOPOLOGY inválido"),
        ("isto não é uma linha válida", "linha inválida"),
    ],
)
def test_cluster_env_rejects_bad_values(tmp_path: Path, line: str, message: str) -> None:
    cluster = tmp_path / "cluster.env"
    cluster.write_text(EXAMPLE.read_text() + "\n" + line + "\n")
    result = bash(f"load_cluster_env {cluster}")
    assert result.returncode != 0
    assert message in result.stderr
    assert not Path("/tmp/charles-pwned").exists()  # nada foi executado


def _render(template: Path, out: Path, extra: dict[str, str] | None = None, cluster: Path = EXAMPLE) -> None:
    env_exports = " ".join(f"{k}={v!r}" for k, v in (extra or {}).items())
    result = bash(f"load_cluster_env {cluster}; {env_exports} render {template} {out} 0644 $(id -un):$(id -gn)")
    assert result.returncode == 0, result.stderr
    assert "{{" not in out.read_text()


def test_storage_keys_are_optional_with_safe_defaults(tmp_path: Path) -> None:
    # Um cluster.env sem as chaves do storage (como os antigos) continua válido e usa os padrões de 1 GB.
    lines = [ln for ln in EXAMPLE.read_text().splitlines() if not ln.startswith(("CHARLES_PROM_", "CHARLES_MEM_"))]
    cluster = tmp_path / "cluster.env"
    cluster.write_text("\n".join(lines) + "\n")
    out = bash(
        f"load_cluster_env {cluster}; echo $CHARLES_PROM_DATA $CHARLES_PROM_RETENTION_TIME "
        "$CHARLES_PROM_RETENTION_SIZE $CHARLES_MEM_PROMETHEUS $(gomemlimit $CHARLES_MEM_PROMETHEUS)"
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["/srv/data/prometheus", "15d", "2GB", "320m", "256MiB"]


def test_core_toml_template_renders_to_valid_settings(tmp_path: Path) -> None:
    out = tmp_path / "core.toml"
    _render(ROOT / "deploy/backend/core.toml.tmpl", out)
    settings = Settings.model_validate(tomllib.loads(out.read_text()))
    assert settings.server.allowed_origins == ["https://charles.home.arpa", "https://192.168.1.10"]
    assert settings.prometheus is not None and settings.prometheus.url.endswith("/prometheus")
    assert [n.name for n in settings.nodes] == ["backend", "display", "storage"]
    assert settings.home.latitude == -23.55


def test_other_templates_render(tmp_path: Path) -> None:
    _render(ROOT / "deploy/display/chromium-policy.json.tmpl", tmp_path / "policy.json")
    policy = json.loads((tmp_path / "policy.json").read_text())
    assert policy["URLBlocklist"] == ["*"] and "https://charles.home.arpa" in policy["URLAllowlist"]
    _render(ROOT / "deploy/storage/prometheus.yml.tmpl", tmp_path / "prometheus.yml")
    assert "192.168.1.11:9100" in (tmp_path / "prometheus.yml").read_text()
    _render(
        ROOT / "deploy/common/sonda.env.tmpl",
        tmp_path / "sonda.env",
        {"NODE": "display", "SONDA_BIND": "192.168.1.11", "SONDA_PEERS": "192.168.1.10", "ASSISTANT_USER": ""},
    )
    assert "CHARLES_SONDA_NODE=display" in (tmp_path / "sonda.env").read_text()
    _render(ROOT / "deploy/common/sshd-charles.conf.tmpl", tmp_path / "sshd.conf", {"ALLOW_USERS": "daniel"})
    assert "PasswordAuthentication no" in (tmp_path / "sshd.conf").read_text()


def test_render_fails_on_missing_variable(tmp_path: Path) -> None:
    template = tmp_path / "t.tmpl"
    template.write_text("x={{NAO_EXISTE}}\n")
    result = bash(f"render {template} {tmp_path / 'out'} 0644 $(id -un):$(id -gn)")
    assert result.returncode != 0 and "NAO_EXISTE" in result.stderr


def test_render_config_never_overwrites_user_edits(tmp_path: Path) -> None:
    template = tmp_path / "t.tmpl"
    template.write_text("valor=1\n")
    dest = tmp_path / "conf"
    dest.write_text("valor=editado-pelo-usuario\n")
    result = bash(f"render_config {template} {dest} 0644 $(id -un):$(id -gn)")
    assert result.returncode == 0
    assert dest.read_text() == "valor=editado-pelo-usuario\n"
    assert (tmp_path / "conf.new").read_text() == "valor=1\n"


def test_managed_block_is_idempotent(tmp_path: Path) -> None:
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 localhost\n")
    for _ in range(3):
        assert bash(f"managed_block {hosts} '192.168.1.10 charles.home.arpa'").returncode == 0
    assert bash(f"managed_block {hosts} '192.168.1.99 charles.home.arpa'").returncode == 0
    text = hosts.read_text()
    assert text.count(">>> charles-v1") == 1 and "192.168.1.99" in text and "192.168.1.10" not in text
    assert text.startswith("127.0.0.1 localhost")


def test_ip_in_cidr() -> None:
    assert bash("ip_in_cidr 192.168.1.50 192.168.1.0/24").returncode == 0
    assert bash("ip_in_cidr 10.8.0.2 192.168.1.0/24").returncode != 0


def _gpu_mem(cfg: Path) -> subprocess.CompletedProcess[str]:
    roles = ROOT / "scripts" / "roles"
    return bash(
        f"source {roles}/common.sh; source {roles}/backend.sh; is_raspberry_pi() {{ return 0; }}; "
        f'RPI_CONFIG_TXT={cfg} backend_gpu_mem; printf "%s\\n" "${{CHARLES_REBOOT_REASONS[@]}}"'
    )


def test_backend_gpu_mem_is_idempotent_and_asks_for_reboot(tmp_path: Path) -> None:
    cfg = tmp_path / "config.txt"
    cfg.write_text("[pi4]\narm_boost=1\n\n[all]\ndtoverlay=vc4-kms-v3d\n")
    first = _gpu_mem(cfg)
    assert first.returncode == 0, first.stderr
    assert "gpu_mem=16" in first.stdout  # pede reinício
    text = cfg.read_text()
    assert text.count("gpu_mem=16") == 1 and "[all]\ngpu_mem=16" in text  # vale para todos os modelos
    second = _gpu_mem(cfg)
    assert second.returncode == 0 and "gpu_mem=16 em" not in second.stdout  # nada mudou: sem reinício
    assert cfg.read_text() == text


def test_backend_gpu_mem_respects_a_manual_setting(tmp_path: Path) -> None:
    cfg = tmp_path / "config.txt"
    cfg.write_text("gpu_mem=64\n")
    result = _gpu_mem(cfg)
    assert result.returncode == 0 and "já define gpu_mem" in result.stderr + result.stdout
    assert cfg.read_text() == "gpu_mem=64\n"


@pytest.mark.parametrize(
    ("data", "backup", "same"),
    [
        ("/dev/sda1", "/dev/sda2", True),  # duas partições do MESMO disco: o backup morre junto
        ("/dev/sda1", "/dev/sdb1", False),
        ("/dev/sda", "/dev/sdb1", False),  # disco inteiro sem partição
    ],
)
def test_storage_detects_partitions_of_the_same_disk(data: str, backup: str, same: bool) -> None:
    roles = ROOT / "scripts" / "roles"
    fake = (
        f"findmnt() {{ [[ $3 == /srv/data ]] && echo {data} || echo {backup}; }}; "
        'lsblk() { case $3 in /dev/sd?[0-9]) echo "${3:5:3}";; *) echo "";; esac; }; '
    )
    out = bash(f"source {roles}/storage.sh; {fake} d=$(disk_of /srv/data); b=$(disk_of /srv/backup); echo $d $b")
    assert out.returncode == 0, out.stderr
    d, b = out.stdout.split()
    assert (d == b) is same, out.stdout


# --------------------------------------------------------------------------- máquina principal (T110 II)
def test_principal_example_is_valid_and_storage_lives_on_the_main_machine() -> None:
    result = bash(
        f"load_cluster_env {PRINCIPAL}; echo $CHARLES_TOPOLOGY $CHARLES_BACKEND_IP $CHARLES_STORAGE_IP "
        "$CHARLES_STORAGE_DOMAIN $CHARLES_EDITOR_UPSTREAM"
    )
    assert result.returncode == 0, result.stderr
    # O storage não aparece no arquivo: vale o IP e o nome da máquina principal.
    assert result.stdout.split() == [
        "principal",
        "192.168.1.10",
        "192.168.1.10",
        "charles.home.arpa",
        "127.0.0.1:8443",
    ]


def test_three_node_example_keeps_working_and_still_requires_the_storage_ip(tmp_path: Path) -> None:
    ok = bash(f"load_cluster_env {EXAMPLE}; echo $CHARLES_TOPOLOGY $CHARLES_STORAGE_IP")
    assert ok.returncode == 0 and ok.stdout.split() == ["tres-nos", "192.168.1.12"]
    cluster = tmp_path / "cluster.env"
    cluster.write_text("".join(ln + "\n" for ln in EXAMPLE.read_text().splitlines() if "CHARLES_STORAGE_IP" not in ln))
    result = bash(f"load_cluster_env {cluster}")
    assert result.returncode != 0 and "faltou CHARLES_STORAGE_IP" in result.stderr


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("CHARLES_STORAGE_IP=192.168.1.12", "tem de ser igual a CHARLES_BACKEND_IP"),  # storage não é outro aparelho
        ("CHARLES_ROUTER_IP=192.168.1.10", "IPs repetidos"),  # roteador não pode ser a máquina principal
        ("CHARLES_DISPLAY_IP=192.168.1.10", "IPs repetidos"),  # o Display é outro aparelho
        ("CHARLES_BACKEND_IP=10.0.0.1", "não está dentro"),
    ],
)
def test_principal_topology_rejects_bad_ips(tmp_path: Path, line: str, message: str) -> None:
    cluster = tmp_path / "cluster.env"
    cluster.write_text(PRINCIPAL.read_text() + "\n" + line + "\n")
    result = bash(f"load_cluster_env {cluster}")
    assert result.returncode != 0
    assert message in result.stderr


def test_principal_may_repeat_the_storage_ip_when_it_equals_the_backend(tmp_path: Path) -> None:
    cluster = tmp_path / "cluster.env"
    cluster.write_text(PRINCIPAL.read_text() + "\nCHARLES_STORAGE_IP=192.168.1.10\n")
    assert bash(f"load_cluster_env {cluster}").returncode == 0


@pytest.mark.parametrize(
    ("role", "topology", "allowed"),
    [
        ("principal", "principal", True),
        ("sentinela", "principal", True),
        ("sentinela", "tres-nos", False),
        ("display", "principal", True),
        ("display", "tres-nos", True),
        ("backend", "tres-nos", True),
        ("storage", "tres-nos", True),
        ("principal", "tres-nos", False),
        ("backend", "principal", False),
        ("storage", "principal", False),
    ],
)
def test_role_must_match_the_topology(role: str, topology: str, allowed: bool) -> None:
    result = bash(f"CHARLES_TOPOLOGY={topology}; check_role_topology {role}")
    assert (result.returncode == 0) is allowed, result.stderr
    if not allowed:
        assert "CHARLES_TOPOLOGY" in result.stderr


def test_principal_core_toml_renders_to_valid_settings(tmp_path: Path) -> None:
    out = tmp_path / "core.toml"
    _render(ROOT / "deploy/principal/core.toml.tmpl", out, cluster=PRINCIPAL)
    settings = Settings.model_validate(tomllib.loads(out.read_text()))
    assert [n.name for n in settings.nodes] == ["principal", "display", "sentinela"]  # a sentinela vem no exemplo
    assert settings.nodes[2].sonda_url == "http://192.168.1.12:9101" and settings.nodes[2].role == "sentinela"
    assert settings.assistant_node == "principal"
    assert settings.nodes[0].sonda_url == "http://127.0.0.1:9101"  # a sonda da própria máquina
    # O Prometheus é local: HTTP em 127.0.0.1, sem senha e sem certificado.
    prom = settings.prometheus
    assert prom is not None and prom.url == "http://127.0.0.1:9090/prometheus"
    assert prom.username is None and prom.password_secret is None and prom.ca_file is None
    assert {v.node for v in settings.volumes} == {"principal", "sentinela"}
    assert [v.mountpoint for v in settings.volumes if v.node == "principal"] == ["/", "/srv/data", "/srv/backup"]


def _principal_without_sentinela(tmp_path: Path) -> Path:
    cluster = tmp_path / "sem-sentinela.env"
    cluster.write_text("".join(ln + "\n" for ln in PRINCIPAL.read_text().splitlines() if "SENTINELA" not in ln))
    return cluster


def test_principal_without_the_sentinela_has_just_the_machine_and_the_display(tmp_path: Path) -> None:
    cluster = _principal_without_sentinela(tmp_path)
    out = tmp_path / "core.toml"
    _render(ROOT / "deploy/principal/core.toml.tmpl", out, cluster=cluster)
    settings = Settings.model_validate(tomllib.loads(out.read_text()))
    assert [n.name for n in settings.nodes] == ["principal", "display"]
    assert {v.node for v in settings.volumes} == {"principal"}
    prom = tmp_path / "prom.yml"
    _render(ROOT / "deploy/storage/prometheus.yml.tmpl", prom, cluster=cluster)
    assert "sentinela" not in prom.read_text()


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("CHARLES_SENTINELA_IP=192.168.1.10", "IPs repetidos"),  # não pode ser a máquina principal
        ("CHARLES_SENTINELA_IP=192.168.1.11", "IPs repetidos"),  # nem o Display
        ("CHARLES_SENTINELA_IP=10.9.9.9", "não está dentro"),
        ("CHARLES_SENTINELA_CHAT_ID=abc", "CHARLES_SENTINELA_CHAT_ID inválido"),
        ("CHARLES_SENTINELA_CHAT_ID=1; touch /tmp/charles-pwned", "CHARLES_SENTINELA_CHAT_ID inválido"),
    ],
)
def test_sentinela_rejects_bad_values(tmp_path: Path, line: str, message: str) -> None:
    cluster = tmp_path / "cluster.env"
    cluster.write_text(PRINCIPAL.read_text() + "\n" + line + "\n")
    result = bash(f"load_cluster_env {cluster}")
    assert result.returncode != 0 and message in result.stderr
    assert not Path("/tmp/charles-pwned").exists()


def test_sentinela_only_makes_sense_with_the_principal_topology(tmp_path: Path) -> None:
    cluster = tmp_path / "cluster.env"
    cluster.write_text(EXAMPLE.read_text() + "\nCHARLES_SENTINELA_IP=192.168.1.13\n")
    result = bash(f"load_cluster_env {cluster}")
    assert result.returncode != 0 and "só vale na topologia 'principal'" in result.stderr


def test_principal_and_backend_core_toml_agree_on_everything_else(tmp_path: Path) -> None:
    """Os dois modelos do core.toml não podem se afastar nas partes que não são de topologia."""
    three = tmp_path / "three.toml"
    one = tmp_path / "one.toml"
    _render(ROOT / "deploy/backend/core.toml.tmpl", three)
    _render(ROOT / "deploy/principal/core.toml.tmpl", one, cluster=PRINCIPAL)
    a = Settings.model_validate(tomllib.loads(three.read_text()))
    b = Settings.model_validate(tomllib.loads(one.read_text()))
    for section in ("server", "database", "auth", "home", "geoip", "tasks", "thresholds", "agentes", "actions"):
        assert getattr(a, section) == getattr(b, section), section
    assert a.secrets_dir == b.secrets_dir and a.drive_configured == b.drive_configured


def test_prometheus_nodes_follow_the_topology(tmp_path: Path) -> None:
    three = tmp_path / "three.yml"
    one = tmp_path / "one.yml"
    _render(ROOT / "deploy/storage/prometheus.yml.tmpl", three)
    _render(ROOT / "deploy/storage/prometheus.yml.tmpl", one, cluster=PRINCIPAL)
    text3, text1 = three.read_text(), one.read_text()
    assert all(f"node: {n}" in text3 for n in ("backend", "display", "storage"))
    assert '"192.168.1.10:9100"' in text3 and '"127.0.0.1:9100"' in text3
    # Máquina principal: ela mesma (127.0.0.1) e o Display; nada de backend/storage separados.
    assert "node: principal" in text1 and "node: display" in text1
    assert "node: backend" not in text1 and "node: storage" not in text1
    assert '"192.168.1.11:9100"' in text1 and "192.168.1.10:9100" not in text1
    # A sentinela (Pi) também é vigiada pelo Prometheus da máquina principal.
    assert '"192.168.1.12:9100"' in text1 and "node: sentinela" in text1


def test_principal_compose_services_leave_out_the_storage_caddy() -> None:
    roles = ROOT / "scripts" / "roles"
    three = bash(f"source {roles}/storage.sh; storage_services")
    one = bash(f"CHARLES_TOPOLOGY=principal; source {roles}/storage.sh; storage_services")
    assert three.stdout.split() == ["caddy", "prometheus", "blackbox"]
    assert one.stdout.split() == ["prometheus", "blackbox"]  # a porta 443 é do Caddy do painel


def test_principal_role_script_loads_and_defines_its_steps() -> None:
    roles = ROOT / "scripts" / "roles"
    result = bash(
        f"source {roles}/common.sh; source {roles}/principal.sh; "
        "declare -F principal_setup principal_summary agentes_setup agentes_install_editor storage_stack backend_users"
    )
    assert result.returncode == 0, result.stderr
    defined = {line.split()[-1] for line in result.stdout.splitlines()}
    assert defined == {
        "principal_setup",
        "principal_summary",
        "agentes_setup",
        "agentes_install_editor",
        "storage_stack",
        "backend_users",
    }


def test_sentinela_templates_render(tmp_path: Path) -> None:
    out = tmp_path / "sentinela.env"
    _render(ROOT / "deploy/sentinela/sentinela.env.tmpl", out, {"CHARLES_SENTINELA_CHAT_ID": "42"}, cluster=PRINCIPAL)
    text = out.read_text()
    assert "CHARLES_SENTINELA_URL=https://charles.home.arpa/healthz" in text
    assert "CHARLES_SENTINELA_ROUTER_IP=192.168.1.1\n" in text and "CHARLES_SENTINELA_CHAT_ID=42" in text
    assert "{{" not in text

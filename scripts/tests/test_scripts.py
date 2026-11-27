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


def _render(template: Path, out: Path, extra: dict[str, str] | None = None) -> None:
    env_exports = " ".join(f"{k}={v!r}" for k, v in (extra or {}).items())
    result = bash(f"load_cluster_env {EXAMPLE}; {env_exports} render {template} {out} 0644 $(id -un):$(id -gn)")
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

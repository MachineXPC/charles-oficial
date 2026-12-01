"""deploy/storage/charles-backup.sh de verdade: restic real, sqlite3 real, banco criado pelo Core.

Só o rsync é substituído (não há backend SSH no teste): um rsync falso copia de uma pasta que faz
o papel do backend, ou devolve o código de erro pedido. Nenhum resultado é "forçado": o script
decide sozinho entre COMPLETO, PARCIAL e FALHOU, e o teste confere métricas, snapshots e a
restauração."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from charles_core.infrastructure.db import Database

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "storage" / "charles-backup.sh"

pytestmark = pytest.mark.skipif(
    not all(shutil.which(t) for t in ("restic", "sqlite3")), reason="restic e sqlite3 são necessários"
)

FAKE_RSYNC = """#!/usr/bin/env bash
# rsync falso: o último argumento é o destino; copia do "backend" de mentira preservando datas.
[[ ${FAKE_RSYNC_EXIT:-0} -eq 0 ]] || exit "$FAKE_RSYNC_EXIT"
dest=${@: -1}
cp -p "$FAKE_BACKEND"/. "$dest" -r
"""


@dataclass
class Env:
    root: Path
    backend: Path
    staging: Path
    metrics: Path
    repo: Path
    password: Path
    env: dict[str, str]

    def run(self, **overrides: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, env={**self.env, **overrides}, check=False
        )

    def metric(self, name: str) -> float:
        for line in (self.metrics / "charles_backup.prom").read_text().splitlines():
            if line.startswith(name + " ") or line.startswith(name + "{"):
                return float(line.rsplit(" ", 1)[1])
        raise KeyError(name)

    def restic(self, *args: str) -> str:
        out = subprocess.run(["restic", *args], capture_output=True, text=True, env=self.env, check=True)
        return out.stdout

    def snapshots(self) -> list[dict[str, object]]:
        return json.loads(self.restic("snapshots", "--json"))

    def snapshot_files(self, snap_id: str) -> list[str]:
        out = self.restic("ls", "--json", snap_id)
        return [json.loads(line)["path"] for line in out.splitlines() if '"path"' in line]

    def make_core_backup(self, age_hours: float = 1, corrupt: bool = False) -> Path:
        """Banco real do Core (com migrações), copiado como faz o charles-db-backup no backend."""
        db = Database(self.root / "core.db")
        db.initialize()
        target = self.backend / f"charles-{int(time.time() - age_hours * 3600)}.db"
        db.backup_to(target)
        if corrupt:
            data = bytearray(target.read_bytes())
            data[100:4096] = b"\xff" * (4096 - 100)
            target.write_bytes(bytes(data))
        stamp = time.time() - age_hours * 3600
        os.utime(target, (stamp, stamp))
        return target


@pytest.fixture
def env(tmp_path: Path) -> Env:
    root = tmp_path
    for d in ("backend", "staging", "metrics", "compose", "etc", "bin"):
        (root / d).mkdir()
    (root / "compose" / "compose.yaml").write_text("services: {}\n")
    (root / "etc" / "core.toml").write_text("# config\n")
    (root / "key").write_text("chave de teste\n")
    password = root / "restic-password"
    password.write_text("senha-do-teste\n")
    rsync = root / "bin" / "rsync"
    rsync.write_text(FAKE_RSYNC)
    rsync.chmod(0o755)
    backup_env = root / "backup.env"
    backup_env.write_text(f"BACKEND_HOST=192.168.1.10\nCOMPOSE_DIR={root / 'compose'}\n")
    e = {
        "PATH": f"{root / 'bin'}:/usr/bin:/bin:/usr/local/bin",
        "HOME": str(root),
        "RESTIC_REPOSITORY": str(root / "repo"),
        "RESTIC_PASSWORD_FILE": str(password),
        "RESTIC_CACHE_DIR": str(root / "cache"),
        "CHARLES_BACKUP_ENV": str(backup_env),
        "STAGING": str(root / "staging"),
        "CHARLES_ETC_DIR": str(root / "etc"),
        "CHARLES_DRIVE_DIR": str(root / "drive-nao-existe"),
        "CHARLES_METRICS_DIR": str(root / "metrics"),
        "CHARLES_BACKUP_SSH_KEY": str(root / "key"),
        "FAKE_BACKEND": str(root / "backend"),
    }
    subprocess.run(["restic", "init", "--quiet"], env=e, check=True, capture_output=True)
    return Env(root, root / "backend", root / "staging", root / "metrics", root / "repo", password, e)


def core_files(env: Env, snap_id: str) -> list[str]:
    return [p for p in env.snapshot_files(snap_id) if "/charles-core/" in p and p.endswith(".db")]


def test_complete_backup_and_restore(env: Env) -> None:
    env.make_core_backup()
    result = env.run()
    assert result.returncode == 0, result.stderr
    assert "BACKUP COMPLETO" in result.stdout
    assert env.metric("charles_backup_last_run_success") == 1
    assert env.metric("charles_backup_last_run_partial") == 0
    assert env.metric("charles_backup_component_ok") == 1
    assert env.metric("charles_backup_last_success_timestamp_seconds") > 0
    (snap,) = env.snapshots()
    assert set(snap["tags"]) == {"charles", "complete"}  # type: ignore[arg-type]

    # Restauração de verdade: o banco volta íntegro e o Core consegue abri-lo.
    target = env.root / "restore"
    env.restic("restore", "latest", "--target", str(target))
    (restored,) = list(target.rglob("charles-*.db"))
    check = subprocess.run(
        ["sqlite3", str(restored), "PRAGMA integrity_check;"], capture_output=True, text=True, check=True
    )
    assert check.stdout.strip() == "ok"
    db = Database(restored)
    db.initialize()  # migrações já aplicadas: não muda nada
    with sqlite3.connect(restored) as conn:
        assert conn.execute("SELECT count(*) FROM users").fetchone() == (0,)


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ({"FAKE_RSYNC_EXIT": "255"}, "rsync com o backend"),  # backend desligado / sem rede
        ({"CHARLES_BACKUP_SSH_KEY": "/nao/existe"}, "chave SSH"),
    ],
)
def test_backend_problems_give_partial_and_keep_stale_copy_out(env: Env, setup: dict[str, str], message: str) -> None:
    env.make_core_backup()
    assert env.run().returncode == 0  # um backup completo antes
    complete_ts = env.metric("charles_backup_last_success_timestamp_seconds")
    time.sleep(1.1)

    result = env.run(**setup)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "BACKUP PARCIAL" in result.stderr and message in result.stderr
    assert env.metric("charles_backup_last_run_success") == 0
    assert env.metric("charles_backup_last_run_partial") == 1
    assert env.metric("charles_backup_component_ok") == 0
    # O último backup COMPLETO continua registrado (não foi "atualizado" pelo parcial).
    assert env.metric("charles_backup_last_success_timestamp_seconds") == complete_ts
    snaps = sorted(env.snapshots(), key=lambda s: str(s["time"]))
    assert [set(s["tags"]) for s in snaps] == [{"charles", "complete"}, {"charles", "partial"}]  # type: ignore[arg-type]
    # A cópia ANTIGA que ficou no staging não entrou no snapshot parcial como se fosse atual...
    assert core_files(env, str(snaps[1]["id"])) == []
    # ...e o snapshot completo anterior continua lá, com o banco.
    assert core_files(env, str(snaps[0]["id"]))


def test_backend_host_not_configured(env: Env) -> None:
    (env.root / "backup.env").write_text(f"BACKEND_HOST=\nCOMPOSE_DIR={env.root / 'compose'}\n")
    result = env.run()
    assert result.returncode == 2 and "BACKEND_HOST não configurado" in result.stderr
    assert env.metric("charles_backup_last_success_timestamp_seconds") == 0


@pytest.mark.parametrize(
    ("make", "message"),
    [
        ("none", "não tem nenhuma cópia"),
        ("old", "a cópia mais nova tem 30 h"),
        ("corrupt", "não passou na verificação de integridade"),
    ],
)
def test_missing_old_or_corrupt_database_is_partial(env: Env, make: str, message: str) -> None:
    if make == "old":
        env.make_core_backup(age_hours=30)
    elif make == "corrupt":
        env.make_core_backup(corrupt=True)
    result = env.run()
    assert result.returncode == 2, result.stdout + result.stderr
    assert message in result.stderr
    assert env.metric("charles_backup_last_run_partial") == 1


def test_restic_failure_is_failure_and_keeps_history(env: Env) -> None:
    env.make_core_backup()
    assert env.run().returncode == 0
    complete_ts = env.metric("charles_backup_last_success_timestamp_seconds")
    wrong = env.root / "senha-errada"
    wrong.write_text("errada\n")
    result = env.run(RESTIC_PASSWORD_FILE=str(wrong))
    assert result.returncode == 1 and "BACKUP FALHOU" in result.stderr
    assert env.metric("charles_backup_last_run_success") == 0
    assert env.metric("charles_backup_last_run_partial") == 0
    assert env.metric("charles_backup_last_success_timestamp_seconds") == complete_ts
    assert len(env.snapshots()) == 1  # nada foi apagado


def test_retention_is_skipped_on_partial_and_recovery_after_failure(env: Env) -> None:
    env.make_core_backup()
    for _ in range(2):
        assert env.run().returncode == 0
    before = [s for s in env.snapshots() if "complete" in s["tags"]]  # type: ignore[operator]
    assert env.run(FAKE_RSYNC_EXIT="255").returncode == 2
    after = [s for s in env.snapshots() if "complete" in s["tags"]]  # type: ignore[operator]
    assert {s["id"] for s in after} == {s["id"] for s in before}  # parcial não apaga completos

    # Falha total e depois uma execução boa: volta a COMPLETO e o carimbo avança.
    old_ts = env.metric("charles_backup_last_success_timestamp_seconds")
    time.sleep(1.1)
    assert env.run(RESTIC_REPOSITORY=str(env.root / "repo-que-nao-existe")).returncode == 1
    result = env.run()
    assert result.returncode == 0, result.stderr
    assert env.metric("charles_backup_last_run_success") == 1
    assert env.metric("charles_backup_last_success_timestamp_seconds") > old_ts


# --------------------------------------------------------------------------- máquina principal
# Na máquina principal o Core roda no mesmo computador do backup: o banco vem de uma pasta local
# (LOCAL_DB_DIR), sem rsync e sem SSH. O restante da política (completo/parcial/falhou) é o mesmo.


@pytest.fixture
def local_env(env: Env) -> Env:
    """O mesmo ambiente, mas com LOCAL_DB_DIR e SEM rsync nem chave SSH (nada disso existe lá)."""
    (env.root / "backup.env").write_text(f"LOCAL_DB_DIR={env.backend}\nCOMPOSE_DIR={env.root / 'compose'}\n")
    (env.root / "bin" / "rsync").unlink()
    (env.root / "key").unlink()
    return env


def test_local_database_backup_is_complete_without_rsync_or_ssh(local_env: Env) -> None:
    local_env.make_core_backup()
    result = local_env.run()
    assert result.returncode == 0, result.stderr
    assert "BACKUP COMPLETO" in result.stdout
    assert local_env.metric("charles_backup_component_ok") == 1
    (snap,) = local_env.snapshots()
    assert core_files(local_env, str(snap["id"]))  # o banco entrou no snapshot


def test_local_database_missing_folder_is_partial(local_env: Env) -> None:
    shutil.rmtree(local_env.backend)
    result = local_env.run()
    assert result.returncode == 2 and "não existe" in result.stderr
    assert local_env.metric("charles_backup_component_ok") == 0


@pytest.mark.parametrize(
    ("make", "message"),
    [
        ("none", "não tem nenhuma cópia"),
        ("old", "a cópia mais nova tem 30 h"),
        ("corrupt", "não passou na verificação de integridade"),
    ],
)
def test_local_database_problems_are_partial(local_env: Env, make: str, message: str) -> None:
    if make == "old":
        local_env.make_core_backup(age_hours=30)
    elif make == "corrupt":
        local_env.make_core_backup(corrupt=True)
    result = local_env.run()
    assert result.returncode == 2, result.stdout + result.stderr
    assert message in result.stderr
    assert local_env.metric("charles_backup_last_run_partial") == 1

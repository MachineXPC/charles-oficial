"""V3, etapa 4e: inspetor (OFI-10) e banco somente leitura (OFI-12)."""

from __future__ import annotations

import secrets
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.domain import inspetor as dom
from charles_core.domain.errors import PermissionDeniedError, ValidationFailedError
from charles_core.infrastructure.inspetor import BancoSomenteLeitura, InspetorProc
from charles_core.infrastructure.repositories import SqliteAuditLog

H = {"Origin": ORIGIN}
SEGREDOS = {"users", "sessions", "api_tokens", "totp_challenges"}
TCP = """  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0100007F:21F4 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 1 1
   1: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 2 1
   2: 0100007F:21F4 0100007F:9C40 01 00000000:00000000 00:00000000 00000000  1000        0 3 1
"""


def test_tabelas_lista_fechada_e_filtro_de_segredo(monkeypatch: pytest.MonkeyPatch) -> None:
    existentes = SEGREDOS | {"tasks", "notas", "busca", "tabela_nova"}
    assert dom.tabelas_visiveis(existentes) == ["notas", "tasks"]  # busca e tabela_nova: não permitidas
    assert dom.tabela_permitida("tasks", existentes) == "tasks"
    for t in (*SEGREDOS, "busca", "tabela_nova"):
        with pytest.raises(PermissionDeniedError):
            dom.tabela_permitida(t, existentes)
    with pytest.raises(ValidationFailedError):
        dom.tabela_permitida("nao_existe", existentes)
    # Mesmo se alguém puser uma tabela de segredo na lista por engano, o filtro de nome nega.
    monkeypatch.setattr(dom, "TABELAS_PERMITIDAS", dom.TABELAS_PERMITIDAS | {"api_tokens", "user_keys"})
    for t in ("api_tokens", "user_keys"):
        with pytest.raises(PermissionDeniedError):
            dom.tabela_permitida(t, {t})


def test_parsers_do_proc() -> None:
    portas = dom.ler_portas(TCP, "tcp")
    todas = "0.0.0.0"  # noqa: S104 - só comparando o texto lido do /proc, nada escuta aqui
    assert [(p.endereco, p.porta) for p in portas] == [(todas, 22), ("127.0.0.1", 8692)]  # só LISTEN
    assert dom.ler_meminfo("MemTotal:  8000000 kB\nMemAvailable: 4096000 kB\n") == (7812, 4000)
    assert dom.ler_status_processo("Name:\tpython\nUid:\t1000\t1000\t1000\t1000\nVmRSS:\t 51200 kB\n") == (
        "python",
        1000,
        51200,
    )
    assert dom.ler_status_processo("Name:\tkthreadd\nUid:\t0\t0\t0\t0\n") is None
    assert dom.valor_da_celula(b"\x00\x01") == "<2 bytes>"
    assert "ghp_" not in str(dom.valor_da_celula("token ghp_" + "a" * 36))


def test_inspetor_le_proc_falso_sem_linha_de_comando(tmp_path: Path) -> None:
    proc = tmp_path / "proc"
    (proc / "net").mkdir(parents=True)
    (proc / "meminfo").write_text("MemTotal: 2048000 kB\nMemAvailable: 1024000 kB\n")
    (proc / "loadavg").write_text("0.50 0.40 0.30 1/200 999\n")
    (proc / "net" / "tcp").write_text(TCP)
    for pid, rss in (("10", 10240), ("11", 204800)):
        (proc / pid).mkdir()
        (proc / pid / "status").write_text(f"Name:\tproc{pid}\nUid:\t0\t0\t0\t0\nVmRSS:\t{rss} kB\n")
        (proc / pid / "cmdline").write_text("mysql\0--password=hunter2\0")
    i = InspetorProc(["/"], proc)
    assert i.memoria() == (2000, 1000) and i.carga() == (0.5, 0.4, 0.3)
    ps = i.processos()
    assert [p.nome for p in ps] == ["proc11", "proc10"] and ps[0].rss_mb == 200.0
    assert "hunter2" not in repr(ps)  # a linha de comando nunca é lida
    assert {p.porta for p in i.portas()} == {22, 8692}
    assert i.discos()[0][0] == "/"
    assert InspetorProc([], tmp_path / "nao-existe").processos() == []


def test_banco_abre_so_para_leitura(tmp_path: Path) -> None:
    caminho = tmp_path / "c.db"
    with sqlite3.connect(caminho) as conn:
        conn.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, titulo TEXT)")
        conn.execute("INSERT INTO tasks (titulo) VALUES ('a'), ('b')")
    b = BancoSomenteLeitura(caminho)
    assert b.linhas("tasks", 0) == (["id", "titulo"], [[2, "b"], [1, "a"]], 2)
    with pytest.raises(sqlite3.OperationalError), b._conectar() as conn:
        conn.execute("DELETE FROM tasks")


def test_api_banco_e_inspetor_so_no_painel(client: Any) -> None:
    login(client)
    SqliteAuditLog(client.container.db).record("teste", datetime.now(UTC), None, "vazou ghp_" + "b" * 36)
    tabelas = client.get("/api/v1/oficina/banco").json()["tabelas"]
    assert "tasks" in tabelas and not SEGREDOS & set(tabelas)
    for t in SEGREDOS:
        assert client.get(f"/api/v1/oficina/banco/{t}").status_code == 403
    aud = client.get("/api/v1/oficina/banco/audit_log").json()
    assert aud["total"] >= 1 and "ghp_" not in str(aud["linhas"])
    assert client.get("/api/v1/oficina/banco/Tasks;DROP").status_code == 422
    i = client.get("/api/v1/oficina/inspetor").json()
    assert i["memoria"]["total_mb"] > 0 and isinstance(i["processos"], list)

    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read", "status:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    for rota in ("/api/v1/oficina/inspetor", "/api/v1/oficina/banco", "/api/v1/oficina/banco/tasks"):
        assert client.get(rota, headers=auth).status_code == 403
    assert client.post("/api/v1/auth/lock", headers=H).status_code == 200
    assert client.get("/api/v1/oficina/banco").status_code == 423

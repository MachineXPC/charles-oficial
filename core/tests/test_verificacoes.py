"""V3, etapa 3c: verificações acionadas pelo Daniel na Cabine (CAB-05)."""

from __future__ import annotations

import secrets
import time
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login, make_settings

from charles_core import bootstrap
from charles_core.domain.agentes import Evento, TipoEvento
from charles_core.domain.errors import ConflictError, NotFoundError, ValidationFailedError
from charles_core.domain.verificacoes import LINHAS_MAX, resumir_saida, validar_verificacoes
from charles_core.infrastructure.executor import ExecutorComPrefixo

H = {"Origin": ORIGIN}


def test_validacao_e_resumo_da_saida() -> None:
    assert validar_verificacoes({"testes": ["make", "test"]})
    for ruim in ({"Testes": ["x"]}, {"t": []}, {"t": ["a\0b"]}, {f"v{i}": ["x"] for i in range(9)}):
        with pytest.raises(ValidationFailedError):
            validar_verificacoes(ruim)
    bruta = "".join(f"linha {i}\n" for i in range(LINHAS_MAX + 10)).encode() + b"\ttoken ghp_" + b"a" * 36 + b"\r\n"
    linhas, cortado = resumir_saida(bruta, False)
    assert cortado and len(linhas) == LINHAS_MAX and linhas[0] == "linha 11"
    assert linhas[-1].startswith("    token ") and "ghp_" not in linhas[-1]
    assert resumir_saida(b"ok\n", False) == (("ok",), False)
    with pytest.raises(ValueError, match="inválido"):
        make_settings(Path("/tmp/x"), agentes={"verificacoes": {"Ruim": ["x"]}})


def test_executor_real_codigo_e_tempo_limite(tmp_path: Path) -> None:
    assert not ExecutorComPrefixo([]).disponivel
    ex = ExecutorComPrefixo(["env"])  # "env" só repassa: faz o papel do sudo -u agentes no teste
    r = ex.rodar(str(tmp_path), ["sh", "-c", "pwd; echo erro >&2; exit 3"], 10)
    assert r.codigo == 3 and str(tmp_path).encode() in r.saida and b"erro" in r.saida
    inicio = time.monotonic()
    r = ex.rodar(str(tmp_path), ["sh", "-c", "sleep 30 & sleep 30"], 0.5)
    assert r.codigo is None and time.monotonic() - inicio < 6  # o grupo inteiro foi encerrado


def test_servico_com_prefixo_raizes_e_um_por_vez(tmp_path: Path) -> None:
    raiz = tmp_path / "wts"
    (raiz / "api").mkdir(parents=True)
    ag = {
        "raizes_git": [str(raiz)],
        "executor_prefixo": ["env"],
        "verificacoes": {"ok": ["sh", "-c", "echo passou"], "ruim": ["sh", "-c", "exit 2"]},
    }
    c = bootstrap.build_container(make_settings(tmp_path / "a", demo={"enabled": False}, agentes=ag))
    c.agentes.registrar(Evento(agente="api", sessao="s", tipo=TipoEvento.INICIO, worktree=str(raiz / "api")))
    r = c.verificacoes.rodar("api", "ok", "daniel")
    assert r.ok and r.linhas == ("passou",)
    assert not c.verificacoes.rodar("api", "ruim", "daniel").ok
    assert [x.nome for x in c.verificacoes.ultimos("api")] == ["ok", "ruim"]
    with pytest.raises(NotFoundError):
        c.verificacoes.rodar("api", "rm", "daniel")
    c.verificacoes._rodando = "ok em outro"  # type: ignore[attr-defined]
    with pytest.raises(ConflictError):
        c.verificacoes.rodar("api", "ok", "daniel")

    sem = {**ag, "executor_prefixo": []}
    s = bootstrap.build_container(make_settings(tmp_path / "b", demo={"enabled": False}, agentes=sem))
    s.agentes.registrar(Evento(agente="api", sessao="s", tipo=TipoEvento.INICIO, worktree=str(raiz / "api")))
    with pytest.raises(ValidationFailedError, match="executor_prefixo"):
        s.verificacoes.rodar("api", "ok", "daniel")


def test_api_demo(client: Any) -> None:
    login(client)
    v = client.get("/api/v1/agentes/refactor-api/verificacoes").json()
    assert v["disponivel"] and v["nomes"] == ["lint", "testes", "tipos"] and v["ultimos"] == []
    r = client.post("/api/v1/agentes/refactor-api/verificacoes/lint", headers=H).json()
    assert r["ok"] is False and any("F841" in linha for linha in r["linhas"])
    assert client.post("/api/v1/agentes/refactor-api/verificacoes/testes", headers=H).json()["ok"] is True
    assert len(client.get("/api/v1/agentes/refactor-api/verificacoes").json()["ultimos"]) == 2
    assert client.post("/api/v1/agentes/refactor-api/verificacoes/nada", headers=H).status_code == 404
    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/agentes/refactor-api/verificacoes/testes", headers=auth).status_code == 403

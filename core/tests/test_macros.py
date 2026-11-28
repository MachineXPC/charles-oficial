"""V3, OFI-14: macros = sequência de ações do painel, gravadas na auditoria a cada execução."""

from __future__ import annotations

import secrets
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.macros import PASSOS_MAX, passo_permitido, validar_macro, validar_macros

H = {"Origin": ORIGIN}


def test_passos_permitidos_e_proibidos() -> None:
    for ok in ("tema", "visao.3", "agente.web.pausar", "parar.pausar", "modo.oficina", "edicao.1tela"):
        assert passo_permitido(ok), ok
    # PIN, pânico, bloquear, a paleta e outra macro (recursão) ficam de fora; id fora do formato também.
    for ruim in ("modo.missao", "panico", "bloquear", "paleta", "macro.0", "macro.x", "Tema", "rm -rf /", "", "a" * 61):
        assert not passo_permitido(ruim), ruim


def test_validar_macro() -> None:
    m = validar_macro("  Revisão rápida ", ["visao.1", "tema"])
    assert m.nome == "Revisão rápida" and m.passos == ("visao.1", "tema")
    for nome, passos in (
        ("", ["tema"]),
        ("x" * 41, ["tema"]),
        ("a\nb", ["tema"]),
        ("ok", []),
        ("ok", ["tema"] * (PASSOS_MAX + 1)),
        ("ok", ["panico"]),
        ("ok", "tema"),
        ("ok", [1]),
    ):
        with pytest.raises(ValidationFailedError):
            validar_macro(nome, passos)
    with pytest.raises(ValidationFailedError):
        validar_macros([{"nome": "a", "passos": ["tema"]}, {"nome": "a ", "passos": ["tema"]}])
    with pytest.raises(ValidationFailedError):
        validar_macros([{"nome": "a", "passos": ["tema"], "comando": "ls"}])


def test_preferencia_macros(client: Any) -> None:
    login(client)
    assert client.get("/api/v1/preferencias").json()["macros"] == []
    bom = [{"nome": " Manhã ", "passos": ["visao.2", "agente.web"]}]
    r = client.put("/api/v1/preferencias/macros", json={"valor": bom}, headers=H)
    assert r.status_code == 200 and r.json()["macros"] == [{"nome": "Manhã", "passos": ["visao.2", "agente.web"]}]
    ruim = [{"nome": "x", "passos": ["modo.missao"]}]
    assert client.put("/api/v1/preferencias/macros", json={"valor": ruim}, headers=H).status_code == 422


def test_execucao_vai_para_a_auditoria_so_pelo_painel(client: Any) -> None:
    corpo = {"nome": "Manhã", "passos": ["visao.2", "tema"]}
    assert client.post("/api/v1/auditoria/macro", json=corpo, headers=H).status_code == 401
    login(client)
    r = client.post("/api/v1/auditoria/macro", json=corpo, headers=H)
    assert r.status_code == 200 and r.json()["passos"] == ["visao.2", "tema"]
    linhas = client.get("/api/v1/auditoria", params={"evento": "macro_"}).json()["linhas"]
    assert linhas[0]["evento"] == "macro_executada" and "Manhã (visao.2 → tema)" in linhas[0]["detalhe"]

    assert client.post("/api/v1/auditoria/macro", json={**corpo, "passos": ["panico"]}, headers=H).status_code == 422
    assert client.post("/api/v1/auditoria/macro", json={**corpo, "extra": 1}, headers=H).status_code == 422

    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}", **H}
    assert client.post("/api/v1/auditoria/macro", json=corpo, headers=auth).status_code == 403

    assert client.post("/api/v1/auth/lock", headers=H).status_code == 200
    assert client.post("/api/v1/auditoria/macro", json=corpo, headers=H).status_code == 423

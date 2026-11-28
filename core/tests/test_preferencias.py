"""V3: preferências do painel no servidor (NUC-30, NUC-33)."""

from __future__ import annotations

from typing import Any

from core_helpers import ORIGIN, login

H = {"Origin": ORIGIN}


def test_padroes_e_gravacao_sobrevivem_e_valem_para_todas_as_janelas(client: Any) -> None:
    login(client)
    p = client.get("/api/v1/preferencias").json()
    assert p["ui"] == "v2" and p["edicao"] == "auto" and p["tema"] == "escuro"
    r = client.put("/api/v1/preferencias/edicao", json={"valor": "3telas"}, headers=H)
    assert r.status_code == 200 and r.json()["edicao"] == "3telas"
    assert client.get("/api/v1/preferencias").json()["edicao"] == "3telas"
    r = client.put("/api/v1/preferencias/atalhos", json={"valor": {"parar": "Ctrl+Shift+."}}, headers=H)
    assert r.status_code == 200 and r.json()["atalhos"] == {"parar": "Ctrl+Shift+."}
    assert client.delete("/api/v1/preferencias/edicao", headers=H).json()["edicao"] == "auto"


def test_lista_fechada_e_validacao(client: Any) -> None:
    login(client)
    assert client.put("/api/v1/preferencias/qualquer", json={"valor": 1}, headers=H).status_code == 422
    assert client.put("/api/v1/preferencias/tema", json={"valor": "neon"}, headers=H).status_code == 422
    assert client.put("/api/v1/preferencias/fonte", json={"valor": 99}, headers=H).status_code == 422
    assert client.put("/api/v1/preferencias/fonte", json={"valor": True}, headers=H).status_code == 422
    ruim = {"valor": {"parar": "rm -rf /"}}
    assert client.put("/api/v1/preferencias/atalhos", json=ruim, headers=H).status_code == 422


def test_bloqueada_le_mas_nao_grava_e_token_so_ve_padroes(client: Any) -> None:
    login(client)
    client.put("/api/v1/preferencias/tema", json={"valor": "claro"}, headers=H)
    client.post("/api/v1/auth/lock", headers=H)
    assert client.get("/api/v1/preferencias").json()["tema"] == "claro"  # o tema vale até no modo vitrine
    assert client.put("/api/v1/preferencias/tema", json={"valor": "escuro"}, headers=H).status_code == 423
    token, _ = client.container.auth.create_token("leitor", ["status:read"], None)
    th = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/preferencias", headers=th).json()["tema"] == "escuro"
    assert client.put("/api/v1/preferencias/tema", json={"valor": "claro"}, headers=th).status_code == 403

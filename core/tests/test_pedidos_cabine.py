"""V3, etapa 3h: pedidos prontos da Cabine (CAB-07, 10, 13, 15, 18)."""

from __future__ import annotations

import secrets
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.pedidos_cabine import MODELOS, Pedido, montar_pedido

H = {"Origin": ORIGIN}


def test_modelos_fixos() -> None:
    assert montar_pedido(Pedido.POR_QUE, None, None) == MODELOS[Pedido.POR_QUE]
    t = montar_pedido(Pedido.ALTERNATIVAS, "pense em cache", "Sobre a.py:3\nTrecho")
    assert t.startswith(MODELOS[Pedido.ALTERNATIVAS]) and "Observação do Daniel: pense em cache" in t
    assert t.endswith("Sobre a.py:3\nTrecho")
    assert "NÃO faça o commit nem o push" in montar_pedido(Pedido.COMMIT, None, None)  # R10
    assert montar_pedido(Pedido.LATERAL, "qual porta?", None).endswith("\n\nqual porta?")
    with pytest.raises(ValidationFailedError):
        montar_pedido(Pedido.LATERAL, "  ", None)
    with pytest.raises(ValidationFailedError):
        montar_pedido(Pedido.AULA, "x" * 1501, None)


def test_api_pedidos_viram_mensagem(client: Any) -> None:
    login(client)
    trecho = client.get("/api/v1/agentes/refactor-api/diff").json()["arquivos"][0]["trechos"][0]["id"]
    r = client.post("/api/v1/agentes/refactor-api/cabine/por-que", json={"trecho": trecho}, headers=H)
    assert r.status_code == 204
    r = client.post("/api/v1/agentes/web-hud/cabine/lateral", json={"texto": "qual porta o ttyd usa?"}, headers=H)
    assert r.status_code == 204
    msgs = client.get("/api/v1/agentes/mensagens").json()["mensagens"]
    assert any(
        m["agente"] == "refactor-api"
        and m["texto"].startswith("Por que você fez")
        and "core/api/agentes.py:10" in m["texto"]
        for m in msgs
    )
    assert any(m["agente"] == "web-hud" and "qual porta o ttyd usa?" in m["texto"] for m in msgs)
    assert client.post("/api/v1/agentes/web-hud/cabine/lateral", json={}, headers=H).status_code == 422
    assert client.post("/api/v1/agentes/web-hud/cabine/mandar-push", json={}, headers=H).status_code == 422
    assert client.post("/api/v1/agentes/nao-existe/cabine/aula", json={}, headers=H).status_code == 404
    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/agentes/web-hud/cabine/aula", json={}, headers=auth).status_code == 403

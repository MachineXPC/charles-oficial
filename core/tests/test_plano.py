"""V3, etapa 2: plano de passos — o do agente (TodoWrite) e a camada "plano do Daniel" (OFI-06)."""

from __future__ import annotations

import secrets
from typing import Any

from core_helpers import ORIGIN, login

from charles_core.domain.agentes import MENSAGEM_MAX, PLANO_MAX, EstadoPasso, OrigemPasso, Passo, mensagem_do_plano

H = {"Origin": ORIGIN}


def _p(texto: str) -> Passo:
    return Passo(texto, EstadoPasso.PENDENTE, OrigemPasso.DANIEL)


# ------------------------------------------------------------------ domínio puro
def test_passo_do_agente_continua_sendo_o_padrao() -> None:
    """Compatibilidade: quem criava Passo(texto, estado) segue criando passo do agente."""
    assert Passo("x", EstadoPasso.FEITO).origem is OrigemPasso.AGENTE


def test_mensagem_do_plano_numera_e_sempre_cabe() -> None:
    msg = mensagem_do_plano((_p("ler"), _p("testar")))
    assert "1. ler" in msg and "2. testar" in msg and "TodoWrite" in msg
    grande = tuple(_p("x" * 200) for _ in range(PLANO_MAX))
    cheia = mensagem_do_plano(grande)
    assert len(cheia) <= MENSAGEM_MAX
    assert "passos que não couberam" in cheia


# ------------------------------------------------------------------ API
def _hook(client: Any) -> dict[str, str]:
    token, _ = client.container.auth.create_token(f"hook-{secrets.token_hex(3)}", ["agentes:report"], None)
    return {"Authorization": f"Bearer {token}"}


def test_ler_plano_do_agente_e_do_daniel(client: Any) -> None:
    login(client)
    r = client.get("/api/v1/agentes/web-hud/plano")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["agente"] and all(p["origem"] == "agente" for p in corpo["agente"])
    # A demo já traz um plano do Daniel para o refactor-api.
    demo = client.get("/api/v1/agentes/refactor-api/plano").json()["daniel"]
    assert demo and demo["passos"][0]["origem"] == "daniel"
    assert client.get("/api/v1/agentes/ninguem/plano").status_code == 404


def test_editar_plano_vira_mensagem_auditada_e_some_segredo(client: Any) -> None:
    login(client)
    passos = ["Rodar os testes", "  ", "Usar a chave sk-ant-abcdefghijklmnopqrstuvwxyz0123 no deploy"]
    r = client.put("/api/v1/agentes/web-hud/plano", json={"passos": passos}, headers=H)
    assert r.status_code == 200, r.text
    daniel = r.json()["daniel"]
    assert daniel["passos"][0]["texto"] == "Rodar os testes"
    assert len(daniel["passos"]) == 2  # o passo em branco sai
    assert "sk-ant-abcdefghijklmnopqrstuvwxyz0123" not in r.text  # R4: segredos escondidos
    # O agente recebe o plano como mensagem (pelo caminho normal do chat).
    msgs = client.post("/api/v1/agentes/mensagens/retirar", json={"agente": "web-hud"}, headers=_hook(client)).json()
    assert any(
        "O Daniel ajustou o plano" in m["texto"] and "1. Rodar os testes" in m["texto"] for m in msgs["mensagens"]
    )
    eventos = [e.event for e in client.container.auth._audit.recent(20)]
    assert "agentes_plano" in eventos
    # O plano do agente (TodoWrite) não foi tocado.
    assert all(p["origem"] == "agente" for p in r.json()["agente"])
    assert client.delete("/api/v1/agentes/web-hud/plano", headers=H).json()["daniel"] is None


def test_plano_valida_tamanho(client: Any) -> None:
    login(client)
    assert client.put("/api/v1/agentes/web-hud/plano", json={"passos": []}, headers=H).status_code == 422
    assert client.put("/api/v1/agentes/web-hud/plano", json={"passos": ["  "]}, headers=H).status_code == 422
    demais = {"passos": [f"p{i}" for i in range(PLANO_MAX + 1)]}
    assert client.put("/api/v1/agentes/web-hud/plano", json=demais, headers=H).status_code == 422


def test_plano_so_pelo_painel_desbloqueado(client: Any) -> None:
    """R3: token (hook ou MCP) não edita plano; painel bloqueado também não."""
    corpo = {"passos": ["x"]}
    assert client.put("/api/v1/agentes/web-hud/plano", json=corpo, headers=_hook(client)).status_code == 403
    leitura, _ = client.container.auth.create_token("mcp-plano", ["agentes:read"], None)
    lh = {"Authorization": f"Bearer {leitura}"}
    assert client.get("/api/v1/agentes/web-hud/plano", headers=lh).status_code == 200
    assert client.put("/api/v1/agentes/web-hud/plano", json=corpo, headers=lh).status_code == 403
    login(client)
    assert client.post("/api/v1/auth/lock", headers=H).status_code == 200
    assert client.put("/api/v1/agentes/web-hud/plano", json=corpo, headers=H).status_code == 423

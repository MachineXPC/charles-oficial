"""V3, etapa 1: PARAR (pausa cooperativa), retomar, encerrar e pânico (NUC-01, NUC-02)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.domain.auth import PAINEL_SCOPES, TOKEN_GRANTABLE_SCOPES, Scope
from charles_core.domain.controle import (
    Comando,
    ControleAgente,
    EstadoGeral,
    mensagem_para_o_agente,
    retomar_exige_pin,
    veredito,
)
from charles_core.domain.errors import ValidationFailedError

H = {"Origin": ORIGIN}
SENHA = "senha-muito-segura"
AGORA = datetime(2026, 11, 27, 12, tzinfo=UTC)


# ------------------------------------------------------------------ domínio puro
def _c(comando: Comando, motivo: str | None = None) -> ControleAgente:
    return ControleAgente("api", comando, motivo, "daniel", AGORA)


def test_veredito_sem_nada_segue() -> None:
    v = veredito(EstadoGeral(), None)
    assert not v.pausado and not v.encerrar and v.motivo is None


def test_veredito_combina_geral_e_proprio() -> None:
    assert veredito(EstadoGeral(pausa_geral=True), None).pausado
    assert veredito(EstadoGeral(), _c(Comando.PAUSAR, "olhar o diff")).motivo == "olhar o diff"
    panico = veredito(EstadoGeral(pausa_geral=True, panico=True), _c(Comando.PAUSAR))
    assert panico.pausado and "pânico" in (panico.motivo or "")
    # Encerrar vence até o pânico (o agente precisa terminar, não só esperar).
    enc = veredito(EstadoGeral(panico=True), _c(Comando.ENCERRAR))
    assert enc.pausado and enc.encerrar
    assert "termine a sua vez" in mensagem_para_o_agente(enc)
    assert "Não tente de novo" in mensagem_para_o_agente(panico)


def test_retomar_so_pede_pin_depois_do_panico() -> None:
    assert not retomar_exige_pin(EstadoGeral(pausa_geral=True))
    assert retomar_exige_pin(EstadoGeral(pausa_geral=True, panico=True))


def test_nenhum_token_recebe_escopo_de_painel(client: Any) -> None:
    """R3: decidir e controlar é só do Daniel no painel."""
    assert Scope.AGENTES_CONTROLE in PAINEL_SCOPES
    assert not (PAINEL_SCOPES & TOKEN_GRANTABLE_SCOPES)
    for escopo in ("agentes:controle", "agentes:decide", "terminal"):
        with pytest.raises(ValidationFailedError):
            client.container.auth.create_token(f"t-{secrets.token_hex(2)}", [escopo], None)


# ------------------------------------------------------------------ ajudantes
def _hook(client: Any) -> dict[str, str]:
    token, _ = client.container.auth.create_token(f"hook-{secrets.token_hex(3)}", ["agentes:report"], None)
    return {"Authorization": f"Bearer {token}"}


def _iniciar(client: Any, h: dict[str, str], nome: str, sessao: str = "s-1") -> None:
    r = client.post("/api/v1/agentes/eventos", json={"agente": nome, "sessao": sessao, "tipo": "inicio"}, headers=h)
    assert r.status_code == 204, r.text


def _consulta(client: Any, h: dict[str, str], nome: str) -> dict[str, Any]:
    r = client.get(f"/api/v1/agentes/controle?agente={nome}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ API
def test_parar_um_agente_o_hook_ve_e_retomar_libera(client: Any) -> None:
    h = _hook(client)
    _iniciar(client, h, "api")
    _iniciar(client, h, "docs")
    assert _consulta(client, h, "api") == {"pausado": False, "encerrar": False, "mensagem": None}
    login(client)

    r = client.post("/api/v1/agentes/api/parar", json={"motivo": "quero ver o diff"}, headers=H)
    assert r.status_code == 200 and r.json()["agentes"] == ["api"]
    c = _consulta(client, h, "api")
    assert c["pausado"] and "quero ver o diff" in c["mensagem"]
    assert not _consulta(client, h, "docs")["pausado"]  # só aquele agente

    estado = client.get("/api/v1/agentes/controle/estado").json()
    assert estado["agentes"]["api"]["comando"] == "pausar" and not estado["panico"]

    assert client.post("/api/v1/agentes/api/retomar", headers=H).status_code == 200
    assert not _consulta(client, h, "api")["pausado"]
    eventos = [e.event for e in client.container.auth._audit.recent(30)]
    assert "agente_parar" in eventos and "agente_retomar" in eventos


def test_parar_agente_inexistente_da_404(client: Any) -> None:
    login(client)
    assert client.post("/api/v1/agentes/ninguem/parar", json={}, headers=H).status_code == 404


def test_pausado_nao_recebe_mensagens_ate_retomar(client: Any) -> None:
    h = _hook(client)
    _iniciar(client, h, "api")
    login(client)
    client.post("/api/v1/agentes/mensagens", json={"agente": "api", "texto": "continue"}, headers=H)
    client.post("/api/v1/agentes/api/parar", json={}, headers=H)
    r = client.post("/api/v1/agentes/mensagens/retirar", json={"agente": "api"}, headers=h)
    assert r.json()["mensagens"] == []
    client.post("/api/v1/agentes/api/retomar", headers=H)
    r = client.post("/api/v1/agentes/mensagens/retirar", json={"agente": "api"}, headers=h)
    assert [m["texto"] for m in r.json()["mensagens"]] == ["continue"]


def test_parar_tudo_pega_inclusive_agente_que_aparece_depois(client: Any) -> None:
    h = _hook(client)
    _iniciar(client, h, "api")
    login(client)
    r = client.post("/api/v1/agentes/parar-tudo", headers=H)
    assert r.status_code == 200 and "api" in r.json()["agentes"]
    _iniciar(client, h, "novo")
    assert _consulta(client, h, "novo")["pausado"]
    # Retomar UM durante a pausa geral: só ele volta.
    client.post("/api/v1/agentes/novo/retomar", headers=H)
    assert not _consulta(client, h, "novo")["pausado"]
    assert _consulta(client, h, "api")["pausado"]
    assert client.post("/api/v1/agentes/retomar-tudo", json={}, headers=H).status_code == 200
    assert not _consulta(client, h, "api")["pausado"]


def test_encerrar_pede_confirmacao_e_sessao_nova_libera(client: Any) -> None:
    h = _hook(client)
    _iniciar(client, h, "api")
    login(client)
    assert client.post("/api/v1/agentes/api/encerrar", json={"confirmar": False}, headers=H).status_code == 422
    r = client.post("/api/v1/agentes/api/encerrar", json={"confirmar": True}, headers=H)
    assert r.status_code == 200
    c = _consulta(client, h, "api")
    assert c["pausado"] and c["encerrar"]
    assert client.post("/api/v1/agentes/api/retomar", headers=H).status_code == 422
    _iniciar(client, h, "api", sessao="s-2")  # o Daniel abriu uma sessão nova
    assert not _consulta(client, h, "api")["pausado"]


def test_panico_pausa_todos_trava_janelas_e_retomar_exige_pin(client: Any) -> None:
    h = _hook(client)
    _iniciar(client, h, "api")
    _iniciar(client, h, "docs")
    login(client)
    r = client.post("/api/v1/agentes/panico", headers=H)
    assert r.status_code == 200 and {"api", "docs"} <= set(r.json()["agentes"])
    assert _consulta(client, h, "api")["pausado"] and _consulta(client, h, "docs")["pausado"]
    # A janela caiu no modo vitrine: nada de controle até desbloquear.
    assert client.get("/api/v1/auth/me").json()["locked"] is True
    assert client.post("/api/v1/agentes/retomar-tudo", json={}, headers=H).status_code == 423
    assert client.post("/api/v1/auth/unlock", json={"secret": SENHA}, headers=H).status_code == 200
    # Desbloqueado, ainda assim retomar pede o PIN, e retomar um só não sai do pânico.
    assert client.post("/api/v1/agentes/retomar-tudo", json={}, headers=H).status_code == 422
    assert client.post("/api/v1/agentes/api/retomar", headers=H).status_code == 422
    assert client.post("/api/v1/agentes/retomar-tudo", json={"segredo": "errada"}, headers=H).status_code == 401
    ok = client.post("/api/v1/agentes/retomar-tudo", json={"segredo": SENHA}, headers=H)
    assert ok.status_code == 200
    assert not _consulta(client, h, "api")["pausado"]
    eventos = [e.event for e in client.container.auth._audit.recent(40)]
    assert "agentes_panico" in eventos and "agentes_sair_panico" in eventos and "sessions_locked_all" in eventos


def test_token_nao_controla_e_hook_nao_ve_estado_do_painel(client: Any) -> None:
    h = _hook(client)
    _iniciar(client, h, "api")
    for caminho in ("/api/v1/agentes/api/parar", "/api/v1/agentes/parar-tudo", "/api/v1/agentes/panico"):
        assert client.post(caminho, json={}, headers=h).status_code == 403
    leitura, _ = client.container.auth.create_token("mcp", ["agentes:read"], None)
    lh = {"Authorization": f"Bearer {leitura}"}
    assert client.post("/api/v1/agentes/api/retomar", headers=lh).status_code == 403
    assert client.get("/api/v1/agentes/controle?agente=api", headers=lh).status_code == 403  # só o hook


def test_modo_matriz_de_pin(client: Any) -> None:
    """6.7: ir para o autônomo pede PIN; ir para co-piloto/manual (mais controle) não."""
    login(client)
    assert client.put("/api/v1/agentes/modo", json={"modo": "autonomo"}, headers=H).status_code == 422
    assert client.put("/api/v1/agentes/modo", json={"modo": "autonomo", "segredo": SENHA}, headers=H).status_code == 200
    r = client.put("/api/v1/agentes/modo", json={"modo": "manual"}, headers=H)
    assert r.status_code == 200 and r.json() == {"modo": "manual"}

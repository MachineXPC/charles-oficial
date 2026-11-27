"""Etapa 2: decidir pela bancada (com PIN), trocar o modo e falar com os agentes."""

from __future__ import annotations

import secrets
import threading
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.domain.agentes import Acao, Escolha, Modo, Risco, TipoDecisao, politica
from charles_core.domain.errors import ConflictError, ValidationFailedError

CHAVE = "ab" * 16
H = {"Origin": ORIGIN}


@pytest.mark.parametrize(
    ("modo", "tipo", "risco", "acao"),
    [
        (Modo.AUTONOMO, TipoDecisao.PERMISSAO, Risco.NORMAL, Acao.APROVAR),
        (Modo.AUTONOMO, TipoDecisao.PERMISSAO, Risco.ALTO, Acao.ESPERAR),
        (Modo.AUTONOMO, TipoDecisao.PERMISSAO, Risco.IRREVERSIVEL, Acao.ESPERAR),  # nunca sozinho
        (Modo.COPILOTO, TipoDecisao.PERMISSAO, Risco.NORMAL, Acao.ESPERAR),
        (Modo.MANUAL, TipoDecisao.PERMISSAO, Risco.NORMAL, Acao.NEGAR),
        (Modo.MANUAL, TipoDecisao.PERMISSAO, Risco.IRREVERSIVEL, Acao.NEGAR),
        (Modo.AUTONOMO, TipoDecisao.PERGUNTA, Risco.NORMAL, Acao.ESPERAR),
        (Modo.MANUAL, TipoDecisao.PERGUNTA, Risco.NORMAL, Acao.ESPERAR),
    ],
)
def test_politica_dos_modos(modo: Modo, tipo: TipoDecisao, risco: Risco, acao: Acao) -> None:
    assert politica(modo, tipo, risco) is acao


# ------------------------------------------------------------------ ajudantes de API
def _hook(client: Any) -> dict[str, str]:
    token, _ = client.container.auth.create_token(f"hook-{secrets.token_hex(3)}", ["agentes:report"], None)
    return {"Authorization": f"Bearer {token}"}


def _pedir(client: Any, h: dict[str, str], comando: str, chave: str = CHAVE, tipo: str = "permissao", **kw: Any) -> Any:
    corpo = {
        "agente": "web-hud",
        "sessao": "s-1",
        "tipo": tipo,
        "ferramenta": "AskUserQuestion" if tipo == "pergunta" else "Bash",
        "resumo": comando,
        "detalhe": comando,
        "chave": chave,
        **kw,
    }
    return client.post("/api/v1/agentes/eventos", json=corpo, headers=h)


def _id(client: Any, chave: str = CHAVE) -> int:
    pend = client.get("/api/v1/agentes/decisoes").json()["pendentes"]
    return next(d["id"] for d in pend if d["agente"] == "web-hud")


def _resposta(client: Any, h: dict[str, str], chave: str = CHAVE) -> dict[str, Any]:
    r = client.get(f"/api/v1/agentes/decisoes/resposta?agente=web-hud&chave={chave}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ decidir pelo painel
def test_aprovar_pela_bancada_com_pin_e_o_hook_fica_sabendo(client: Any) -> None:
    h = _hook(client)
    assert _pedir(client, h, "Bash: git push origin x").json()["acao"] == "esperar"
    login(client)
    did = _id(client)
    assert _resposta(client, h)["status"] == "pendente"

    sem_pin = client.post(
        f"/api/v1/agentes/decisoes/{did}/decidir", json={"escolha": "aprovar", "segredo": "errada"}, headers=H
    )
    assert sem_pin.status_code == 401 and "Restam" in sem_pin.json()["message"]

    ok = client.post(
        f"/api/v1/agentes/decisoes/{did}/decidir",
        json={"escolha": "aprovar", "segredo": "senha-muito-segura"},  # sem PIN cadastrado, vale a senha
        headers=H,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "aprovada" and ok.json()["resolvida_por"] == "painel (daniel)"
    assert _resposta(client, h) == {"status": "aprovada", "resolvida_por": "painel (daniel)", "resposta": None}

    # Primeiro clique vence: decidir de novo (outro monitor) dá conflito.
    de_novo = client.post(
        f"/api/v1/agentes/decisoes/{did}/decidir", json={"escolha": "negar", "segredo": "senha-muito-segura"}, headers=H
    )
    assert de_novo.status_code == 409 and "já foi resolvida" in de_novo.json()["message"]
    eventos = [e.event for e in client.container.auth._audit.recent(20)]
    assert "agente_decisao" in eventos and "confirm_failed" in eventos


def test_responder_pergunta_pela_bancada(client: Any) -> None:
    h = _hook(client)
    _pedir(client, h, "Proxy: Caddy ou nginx?", chave="cd" * 16, tipo="pergunta", opcoes=["Caddy", "nginx"])
    login(client)
    did = _id(client, "cd" * 16)
    segredo = {"segredo": "senha-muito-segura"}
    assert (
        client.post(
            f"/api/v1/agentes/decisoes/{did}/decidir", json={"escolha": "aprovar", **segredo}, headers=H
        ).status_code
        == 422
    )
    r = client.post(
        f"/api/v1/agentes/decisoes/{did}/decidir",
        json={"escolha": "responder", "resposta": "Caddy", **segredo},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert _resposta(client, h, "cd" * 16)["resposta"] == "Caddy"


def test_ninguem_alem_da_sessao_desbloqueada_decide(client: Any) -> None:
    h = _hook(client)
    _pedir(client, h, "Bash: make")
    with pytest.raises(ValidationFailedError):  # nenhum token pode receber agentes:decide
        client.container.auth.create_token("aprovador", ["agentes:decide"], None)
    login(client)
    did = _id(client)
    body = {"escolha": "aprovar", "segredo": "senha-muito-segura"}
    # O próprio hook (token) não aprova.
    assert client.post(f"/api/v1/agentes/decisoes/{did}/decidir", json=body, headers=h).status_code == 403
    # Bloqueado (modo vitrine): não decide.
    client.post("/api/v1/auth/lock", headers=H)
    assert client.post(f"/api/v1/agentes/decisoes/{did}/decidir", json=body, headers=H).status_code == 423
    # Sem Origin (outro site): recusado pela proteção CSRF.
    client.post("/api/v1/auth/unlock", json={"secret": "senha-muito-segura"}, headers=H)
    assert client.post(f"/api/v1/agentes/decisoes/{did}/decidir", json=body).status_code == 403


def test_decidir_ao_mesmo_tempo_so_um_vence(client: Any) -> None:
    h = _hook(client)
    _pedir(client, h, "Bash: make")
    login(client)
    did = _id(client)
    svc = client.container.agentes
    largada = threading.Barrier(6)
    resultados: list[str] = []

    def tentar(i: int) -> None:
        largada.wait()
        try:
            svc.decidir(did, Escolha.APROVAR if i % 2 else Escolha.NEGAR, None, f"tela{i}")
            resultados.append("ok")
        except ConflictError:
            resultados.append("conflito")

    threads = [threading.Thread(target=tentar, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(resultados) == ["conflito"] * 5 + ["ok"]


# ------------------------------------------------------------------ modo
def test_trocar_o_modo_muda_o_que_o_hook_faz(client: Any) -> None:
    h = _hook(client)
    login(client)
    assert client.put("/api/v1/agentes/modo", json={"modo": "autonomo", "segredo": "x"}, headers=H).status_code == 401
    r = client.put("/api/v1/agentes/modo", json={"modo": "autonomo", "segredo": "senha-muito-segura"}, headers=H)
    assert r.status_code == 200 and r.json() == {"modo": "autonomo"}
    assert client.get("/api/v1/agentes").json()["modo"] == "autonomo"

    assert _pedir(client, h, "Bash: pytest -q", chave="01" * 16).json()["acao"] == "aprovar"
    assert _resposta(client, h, "01" * 16)["resolvida_por"] == "modo autônomo"
    assert _pedir(client, h, "Bash: rm -rf build", chave="02" * 16).json()["acao"] == "esperar"  # irreversível

    client.put("/api/v1/agentes/modo", json={"modo": "manual", "segredo": "senha-muito-segura"}, headers=H)
    assert _pedir(client, h, "Bash: ls", chave="03" * 16).json()["acao"] == "negar"
    assert "Modo manual" in _resposta(client, h, "03" * 16)["resposta"]
    assert "agentes_modo" in [e.event for e in client.container.auth._audit.recent(20)]


# ------------------------------------------------------------------ chat
def test_mensagem_chega_uma_vez_quando_o_agente_termina_a_vez(client: Any) -> None:
    h = _hook(client)
    _pedir(client, h, "Bash: make")
    login(client)
    r = client.post(
        "/api/v1/agentes/mensagens",
        json={"agente": "web-hud", "texto": "use TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123 não"},
        headers=H,
    )
    assert r.status_code == 201 and "ghp_" not in r.json()["texto"]
    assert (
        client.post("/api/v1/agentes/mensagens", json={"agente": "nao-existe", "texto": "oi"}, headers=H).status_code
        == 404
    )
    # A sessão do painel não retira mensagens (isso é do hook).
    assert client.post("/api/v1/agentes/mensagens/retirar", json={"agente": "web-hud"}, headers=H).status_code == 403
    primeira = client.post("/api/v1/agentes/mensagens/retirar", json={"agente": "web-hud"}, headers=h).json()[
        "mensagens"
    ]
    assert [m["autor"] for m in primeira] == ["daniel"]
    assert (
        client.post("/api/v1/agentes/mensagens/retirar", json={"agente": "web-hud"}, headers=h).json()["mensagens"]
        == []
    )
    lista = client.get("/api/v1/agentes/mensagens").json()["mensagens"]
    assert lista[0]["entregue_em"] is not None

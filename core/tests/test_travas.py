"""V3, etapa 4b: travar arquivos por agente (OFI-05)."""

from __future__ import annotations

import re
import secrets
from typing import Any

from core_helpers import ORIGIN, login

from charles_core import bootstrap
from charles_core.domain.agentes import Acao, Evento, TipoDecisao, TipoEvento
from charles_core.domain.travas import padrao_regra

H = {"Origin": ORIGIN}


def _casa(caminho: str, texto: str) -> bool:
    return re.search(padrao_regra(caminho), texto, re.IGNORECASE) is not None


def test_padrao_casa_as_formas_do_pedido() -> None:
    c = "core/auth.py"
    for sim in (
        "core/auth.py\n- velho\n+ novo",  # detalhe do Edit
        "core/auth.py",  # detalhe do Write vazio
        "Edit core/auth.py",  # resumo
        "Write ./core/auth.py",
        '{"file_path": "/home/agentes/wt/api/core/auth.py", "edits": []}',  # MultiEdit
    ):
        assert _casa(c, sim), sim
    for nao in (
        "core/auth.pyc\n- x",
        "core/authx.py\n- x",
        "docs/core/auth.py.md\n- x",
        "Edit core/auth.py.bak",
        '{"file_path": "/w/core/auth.py.bak"}',
    ):
        assert not _casa(c, nao), nao
    assert _casa("segredos", "segredos/chave.txt\nconteúdo")  # pasta: o que estiver dentro
    assert _casa("a.b(c)", "a.b(c)\n")  # caracteres especiais escapados
    assert not _casa("a.b(c)", "aXb(c)\n")


def _edit(agente: str, caminho: str, chave: str) -> Evento:
    return Evento(
        agente=agente,
        sessao=f"demo-{agente}",
        tipo=TipoEvento.PERMISSAO,
        ferramenta="Edit",
        resumo=f"Edit {caminho}",
        detalhe=f"{caminho}\n- a\n+ b",
        chave=chave,
    )


def test_travar_nega_avisa_e_marca_no_diff(client: Any) -> None:
    login(client)
    c = client.container
    r = client.post("/api/v1/agentes/refactor-api/travas", json={"caminho": "core/api/agentes.py"}, headers=H)
    assert r.status_code == 201
    assert (
        client.post(
            "/api/v1/agentes/refactor-api/travas", json={"caminho": "core/api/agentes.py"}, headers=H
        ).status_code
        == 409
    )
    assert client.post("/api/v1/agentes/refactor-api/travas", json={"caminho": "../fora"}, headers=H).status_code == 422

    acao, motivo = c.agentes.registrar_com_motivo(_edit("refactor-api", "core/api/agentes.py", "1" * 32))
    assert acao is Acao.NEGAR and "travado pelo Daniel" in (motivo or "")
    # Outro agente não é afetado pela trava deste.
    acao2, _ = c.agentes.registrar_com_motivo(_edit("web-hud", "core/api/agentes.py", "2" * 32))
    assert acao2 is not Acao.NEGAR

    msgs = client.get("/api/v1/agentes/mensagens").json()["mensagens"]
    assert any(m["agente"] == "refactor-api" and "travou core/api/agentes.py" in m["texto"] for m in msgs)
    d = client.get("/api/v1/agentes/refactor-api/diff").json()
    assert d["travados_tocados"] == ["core/api/agentes.py"]  # o diff da demo mexe nele: camada 3
    travas = client.get("/api/v1/agentes/refactor-api/travas").json()["travas"]
    assert [t["caminho"] for t in travas] == ["core/api/agentes.py"]

    assert (
        client.post(
            "/api/v1/agentes/refactor-api/travas/remover", json={"caminho": "core/api/agentes.py"}, headers=H
        ).status_code
        == 204
    )
    assert client.get("/api/v1/agentes/refactor-api/diff").json()["travados_tocados"] == []
    acao3, _ = c.agentes.registrar_com_motivo(_edit("refactor-api", "core/api/agentes.py", "3" * 32))
    assert acao3 is not Acao.NEGAR
    assert all(r.id != travas[0]["regra"] for r in c.regras.listar())  # a regra saiu junto
    assert (
        client.post("/api/v1/agentes/refactor-api/travas/remover", json={"caminho": "x.py"}, headers=H).status_code
        == 404
    )

    token, _ = c.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/agentes/refactor-api/travas", json={"caminho": "a.py"}, headers=auth).status_code == 403


def test_oficina_inicia_com_travas(client: Any) -> None:
    login(client)
    corpo = {
        "nome": "com-trava",
        "repositorio": bootstrap.DEMO_REPOSITORIO,
        "tarefa": "refatorar",
        "travados": ["core/auth.py"],
    }
    assert client.post("/api/v1/oficina/agentes", json=corpo, headers=H).status_code == 201
    assert [t.caminho for t in client.container.travas.listar("com-trava")] == ["core/auth.py"]
    pend = [d for d in client.container.agentes.pendentes() if d.agente == "com-trava"]
    assert all(d.tipo is not TipoDecisao.PERMISSAO for d in pend)

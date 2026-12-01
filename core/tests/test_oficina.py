"""V3, etapa 4a: Oficina — iniciar, assumir, devolver, digitar (OFI-03/04, NUC-08, NUC-15, NUC-27)."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login, make_settings

from charles_core import bootstrap
from charles_core.domain.errors import ConflictError, ValidationFailedError
from charles_core.domain.runtime import PROIBIDO, comando_claude, montar_prompt, tocou_travado, validar_pedido
from charles_core.infrastructure.runtime_tmux import RuntimeTmux

H = {"Origin": ORIGIN}


def test_pedido_prompt_e_comando() -> None:
    p = validar_pedido("doc-fix", "/r", "  arrume o README ", ["docs/", "."], ["core/auth.py"], "m-1", False, ("m-1",))
    assert p.escopo == ("docs", ".") and p.travados == ("core/auth.py",) and p.branch == "agent/doc-fix"
    prompt = montar_prompt(p)
    assert "peça permissão para qualquer ação de risco" in prompt and "não tente contornar a fila" in prompt
    assert "SOMENTE em: docs, ." in prompt and "core/auth.py" in prompt and prompt.endswith("arrume o README")
    for ensaio in (False, True):
        cmd = comando_claude(validar_pedido("x", "/r", "t", ensaio=ensaio))
        assert PROIBIDO not in cmd and not any("dangerously" in a for a in cmd)  # R13
        assert cmd[1:3] == ["--permission-mode", "plan" if ensaio else "default"]
    assert "--model" in comando_claude(p)
    for ruim in (
        {"nome": "../x"},
        {"tarefa": "   "},
        {"escopo": ["../fora"]},
        {"travados": ["/etc"]},
        {"modelo": "nao-permitido"},
    ):
        args: dict[str, Any] = {"nome": "ok", "repo": "/r", "tarefa": "t", **ruim}
        with pytest.raises(ValidationFailedError):
            validar_pedido(**args)
    assert tocou_travado(
        ["core/auth.py", "core/authx.py", "docs/a.md", "segredos/k"], ("core/auth.py", "segredos")
    ) == [
        "core/auth.py",
        "segredos/k",
    ]


def test_runtime_tmux_monta_os_comandos_com_o_prefixo() -> None:
    feitos: list[list[str]] = []
    respostas = iter([(0, ""), (0, "")])

    def executar(argv: list[str]) -> tuple[int, str]:
        feitos.append(argv)
        return next(respostas, (0, "charles-a\noutra\ncharles-b\n"))

    rt = RuntimeTmux(["sudo", "-n", "-u", "agentes", "--"], executar=executar)
    assert rt.disponivel and not RuntimeTmux([]).disponivel
    rt.iniciar(validar_pedido("a", "/repo", "tarefa"), "/wt/a")
    git, tmux = feitos[0], feitos[1]
    assert git[:5] == ["sudo", "-n", "-u", "agentes", "--"] and git[5:] == [
        "git", "-C", "/repo", "worktree", "add", "-b", "agent/a", "/wt/a", "HEAD",
    ]  # fmt: skip
    assert tmux[5:12] == ["tmux", "new-session", "-d", "-s", "charles-a", "-c", "/wt/a"] and PROIBIDO not in tmux
    assert rt.sessoes() == ["a", "b"]
    feitos.clear()
    rt.enviar_texto("a", "C-c rm -rf /")
    assert feitos[0][5:] == ["tmux", "send-keys", "-t", "charles-a", "-l", "C-c rm -rf /"]  # literal, não vira tecla
    # git falhou: não abre tmux.
    falhas: list[list[str]] = []
    rt2 = RuntimeTmux(["env"], executar=lambda argv: (falhas.append(argv), (128, "fatal: já existe"))[1])
    with pytest.raises(ConflictError, match="já existe"):
        rt2.iniciar(validar_pedido("a", "/repo", "t"), "/wt/a")
    assert len(falhas) == 1


def test_api_demo_iniciar_assumir_devolver(client: Any) -> None:
    login(client)
    o = client.get("/api/v1/oficina").json()
    assert o["disponivel"] and o["repositorios"] == [bootstrap.DEMO_REPOSITORIO]
    corpo = {"nome": "doc-fix", "repositorio": bootstrap.DEMO_REPOSITORIO, "tarefa": "arrume o README", "ensaio": True}
    r = client.post("/api/v1/oficina/agentes", json=corpo, headers=H)
    assert r.status_code == 201 and r.json()["branch"] == "agent/doc-fix" and r.json()["ensaio"] is True
    nomes = {a["nome"]: a for a in client.get("/api/v1/agentes").json()["agentes"]}
    assert nomes["doc-fix"]["worktree"].endswith(".claude/wt/doc-fix")
    assert client.post("/api/v1/oficina/agentes", json=corpo, headers=H).status_code == 409
    fora = {**corpo, "nome": "outro", "repositorio": "/etc"}
    assert client.post("/api/v1/oficina/agentes", json=fora, headers=H).status_code == 422

    c = client.container
    assert client.post("/api/v1/oficina/agentes/doc-fix/assumir", headers=H).json() == {
        "comando": "tmux attach -t charles-doc-fix"
    }
    assert c.controle.pausado("doc-fix")
    assert client.post("/api/v1/oficina/agentes/doc-fix/devolver", headers=H).status_code == 204
    assert not c.controle.pausado("doc-fix")
    assert client.post("/api/v1/oficina/agentes/doc-fix/enviar", json={"texto": "continue"}, headers=H).json() == {
        "entregue": True
    }

    c.agentes.ligar_limite(1, c.controle.pausar_por_limite)
    lotado = {**corpo, "nome": "mais-um"}
    assert client.post("/api/v1/oficina/agentes", json=lotado, headers=H).status_code == 409

    token, _ = c.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/oficina", headers=auth).status_code == 200
    assert client.post("/api/v1/oficina/agentes", json=lotado, headers=auth).status_code == 403
    assert client.post("/api/v1/oficina/agentes/doc-fix/assumir", headers=auth).status_code == 403


def test_sem_prefixo_nao_inicia(tmp_path: Path) -> None:
    c = bootstrap.build_container(make_settings(tmp_path, demo={"enabled": False}))
    assert not c.oficina.disponivel
    with pytest.raises(ValidationFailedError, match="executor_prefixo"):
        c.oficina.iniciar("a", "/r", "t", "daniel")
    with pytest.raises(ValueError, match="DENTRO"):
        make_settings(tmp_path / "x", agentes={"raizes_git": ["/srv/wt"], "worktrees": "/tmp/fora"})

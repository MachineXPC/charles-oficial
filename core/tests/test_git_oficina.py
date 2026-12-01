"""V3, etapa 4d: Git da Oficina — stage por trecho, commit só pelo Daniel, log, blame (OFI-08)."""

from __future__ import annotations

import secrets
import subprocess
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login, make_settings

from charles_core import bootstrap
from charles_core.domain.agentes import Evento, TipoEvento
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.git import ler_diff, ler_log, ler_status, ler_worktrees, validar_commit
from charles_core.infrastructure.git_cli import GitCli

H = {"Origin": ORIGIN}
ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "PATH": "/usr/bin:/bin:/usr/local/bin",
}
BASE = "".join(f"l{i}\n" for i in range(1, 31))


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=ENV, check=True).stdout.decode()


def _repo(raiz: Path, nome: str = "api") -> Path:
    r = raiz / nome
    r.mkdir(parents=True)
    _git(r, "init", "-q", "-b", "main")
    (r / "a.py").write_text(BASE, encoding="utf-8")
    _git(r, "add", ".")
    _git(r, "commit", "-q", "-m", "base")
    linhas = BASE.splitlines(keepends=True)
    linhas[1], linhas[25] = "l2 novo\n", "l26 novo\n"
    (r / "a.py").write_text("".join(linhas), encoding="utf-8")
    return r


def test_parsers_e_validacao() -> None:
    st = ler_status("M  a.py\0 M b.py\0R  novo.py\0velho.py\0?? c.txt\0")
    assert [(s.indice, s.worktree, s.caminho) for s in st] == [
        ("M", " ", "a.py"),
        (" ", "M", "b.py"),
        ("R", " ", "novo.py"),
        ("?", "?", "c.txt"),
    ]
    wts = ler_worktrees("worktree /r\nHEAD abc\nbranch refs/heads/main\n\nworktree /w/x\nHEAD def\ndetached\n")
    assert [(w.caminho, w.branch) for w in wts] == [("/r", "main"), ("/w/x", None)]
    assert ler_log("abc\x001700000000\x00Daniel\x00msg\nlixo\n")[0].autor == "Daniel"
    assert validar_commit("  Etapa X\n\ncorpo ", "Daniel", "d@x") == "Etapa X\n\ncorpo"
    for msg, autor, email in (
        ("", "D", "d@x"),
        ("x" * 201, "D", "d@x"),
        ("ok", "D\nx", "d@x"),
        ("ok", "D", "sem-arroba"),
    ):
        with pytest.raises(ValidationFailedError):
            validar_commit(msg, autor, email)


def test_stage_por_trecho_e_commit_sem_hooks(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    marca = tmp_path / "hook-rodou"
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\ntouch {marca}\n", encoding="utf-8")
    hook.chmod(0o755)
    g = GitCli()
    soltos = ler_diff(g.diff_stage(str(repo), preparado=False))
    assert len(soltos.arquivos[0].trechos) == 2
    from charles_core.domain.git import patch_de_um_trecho

    a = soltos.arquivos[0]
    g.aplicar(str(repo), patch_de_um_trecho(a, a.trechos[0]), reverso=False, indice=True)
    prep = ler_diff(g.diff_stage(str(repo), preparado=True))
    assert len(prep.arquivos[0].trechos) == 1 and "l2 novo" in "".join(prep.arquivos[0].trechos[0].linhas)
    assert len(ler_diff(g.diff_stage(str(repo), preparado=False)).arquivos[0].trechos) == 1
    assert [(s.indice, s.worktree) for s in ler_status(g.status(str(repo)))] == [("M", "M")]
    sha = g.commit(str(repo), "Só o primeiro trecho", "Daniel", "daniel@localhost")
    assert len(sha) == 40 and not marca.exists()  # hook do repositório não roda (ADR-29)
    log = ler_log(g.log(str(repo), 5))
    assert (log[0].autor, log[0].assunto) == ("Daniel", "Só o primeiro trecho")
    assert "l26 novo" in (repo / "a.py").read_text(encoding="utf-8")  # o resto continua na worktree
    assert g.branches(str(repo)) == ("main", ["main"])
    assert len(g.blame(str(repo), "a.py").splitlines()) == 30
    assert ler_worktrees(g.worktrees(str(repo)))[0].branch == "main"


def test_servico_pausa_durante_e_respeita_raizes(tmp_path: Path) -> None:
    raiz = tmp_path / "wts"
    repo = _repo(raiz)
    c = bootstrap.build_container(
        make_settings(tmp_path / "c", demo={"enabled": False}, agentes={"raizes_git": [str(raiz)]})
    )
    c.agentes.registrar(Evento(agente="api", sessao="s", tipo=TipoEvento.INICIO, worktree=str(repo)))
    e = c.git_oficina.estado("api")
    alvo = e.nao_preparado.arquivos[0].trechos[1].id
    c.git_oficina.preparar("api", alvo, "daniel")
    assert not c.controle.pausado("api")
    assert len(c.git_oficina.estado("api").preparado.arquivos[0].trechos) == 1
    c.git_oficina.preparar(
        "api", c.git_oficina.estado("api").preparado.arquivos[0].trechos[0].id, "daniel", desfazer=True
    )
    assert c.git_oficina.estado("api").preparado.arquivos == ()
    with pytest.raises(ValidationFailedError):
        c.git_oficina.blame("api", "../fora")


def test_api_demo(client: Any) -> None:
    login(client)
    g = client.get("/api/v1/agentes/refactor-api/git").json()
    assert g["branch"] == "agent/refactor-api" and g["preparado"]["arquivos"] == []
    alvo = g["nao_preparado"]["arquivos"][0]["trechos"][0]["id"]
    assert client.post(f"/api/v1/agentes/refactor-api/git/trechos/{alvo}/preparar", headers=H).status_code == 204
    g2 = client.get("/api/v1/agentes/refactor-api/git").json()
    assert len(g2["preparado"]["arquivos"][0]["trechos"]) == 1
    r = client.post("/api/v1/agentes/refactor-api/git/commit", json={"mensagem": "Limite na listagem"}, headers=H)
    assert r.status_code == 201 and len(r.json()["sha"]) == 40
    log = client.get("/api/v1/agentes/refactor-api/git/log").json()["commits"]
    assert log[0]["assunto"] == "Limite na listagem" and log[0]["autor"] == "Daniel"
    assert client.post("/api/v1/agentes/refactor-api/git/commit", json={"mensagem": "x"}, headers=H).status_code == 409
    assert len(client.get("/api/v1/agentes/refactor-api/git/blame", params={"caminho": "a.py"}).json()["linhas"]) == 5
    assert len(client.get("/api/v1/agentes/refactor-api/git/worktrees").json()["worktrees"]) == 2
    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert (
        client.post("/api/v1/agentes/refactor-api/git/commit", json={"mensagem": "x"}, headers=auth).status_code == 403
    )

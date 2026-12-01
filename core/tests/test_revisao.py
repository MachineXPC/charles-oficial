"""V3, etapa 3b: revisão da Cabine — diff por trecho, rejeitar com pausa e checkpoint, comentar."""

from __future__ import annotations

import secrets
import subprocess
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login, make_settings

from charles_core import bootstrap
from charles_core.bootstrap import Container
from charles_core.domain.agentes import Evento, TipoEvento
from charles_core.domain.auditoria import filtro_auditoria
from charles_core.domain.errors import ConflictError, PermissionDeniedError, ValidationFailedError
from charles_core.domain.git import ler_diff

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


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=ENV, check=True)


def _repo(raiz: Path, nome: str) -> Path:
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


def _container(tmp_path: Path, raiz: Path) -> Container:
    return bootstrap.build_container(
        make_settings(tmp_path, demo={"enabled": False}, agentes={"raizes_git": [str(raiz)]})
    )


def _agente(c: Container, nome: str, worktree: Path | str) -> None:
    c.agentes.registrar(Evento(agente=nome, sessao=f"s-{nome}", tipo=TipoEvento.INICIO, worktree=str(worktree)))


# ------------------------------------------------------------------ serviço com git real
def test_rejeitar_pausa_durante_grava_checkpoint_e_libera(tmp_path: Path) -> None:
    raiz = tmp_path / "wts"
    repo = _repo(raiz, "api")
    c = _container(tmp_path, raiz)
    _agente(c, "api", repo)
    d, _ = c.revisao.diff("api")
    primeiro = d.arquivos[0].trechos[0]

    pausado_durante: list[bool] = []
    aplicar_real = c.revisao._git.aplicar  # type: ignore[attr-defined]

    def espiao(repo_: str, patch: str, *, reverso: bool) -> None:
        pausado_durante.append(c.controle.pausado("api"))
        aplicar_real(repo_, patch, reverso=reverso)

    c.revisao._git.aplicar = espiao  # type: ignore[attr-defined]
    cp = c.revisao.rejeitar("api", primeiro.id, "daniel")
    assert pausado_durante == [True] and not c.controle.pausado("api")
    assert cp.ref == "refs/charles/checkpoints/api/1"
    assert "l2\n" in (repo / "a.py").read_text(encoding="utf-8")
    # O id velho não existe mais: conflito, nada muda.
    with pytest.raises(ConflictError):
        c.revisao.rejeitar("api", primeiro.id, "daniel")
    # Restaurar o checkpoint 1 traz o trecho de volta e grava o checkpoint 2 antes.
    antes = c.revisao.restaurar("api", 1, "daniel")
    assert antes.ref.endswith("/api/2")
    assert "l2 novo" in (repo / "a.py").read_text(encoding="utf-8")
    assert sorted(x.ref.rsplit("/", 1)[-1] for x in c.revisao.checkpoints("api")) == ["1", "2"]
    eventos = {e.event for e in c.auditoria.consultar(filtro_auditoria(evento="revisao"))}
    assert {"revisao_rejeitar", "revisao_restaurar"} <= eventos


def test_pausa_do_daniel_no_meio_nao_e_desfeita(tmp_path: Path) -> None:
    raiz = tmp_path / "wts"
    repo = _repo(raiz, "api")
    c = _container(tmp_path, raiz)
    _agente(c, "api", repo)
    trecho = c.revisao.diff("api")[0].arquivos[0].trechos[0]
    aplicar_real = c.revisao._git.aplicar  # type: ignore[attr-defined]

    def daniel_aperta_parar(repo_: str, patch: str, *, reverso: bool) -> None:
        c.controle.parar("api", "daniel", "parei no meio")
        aplicar_real(repo_, patch, reverso=reverso)

    c.revisao._git.aplicar = daniel_aperta_parar  # type: ignore[attr-defined]
    c.revisao.rejeitar("api", trecho.id, "daniel")
    assert c.controle.pausado("api")  # a pausa do Daniel venceu a liberação automática

    # Já pausado antes: continua pausado depois.
    c.revisao._git.aplicar = aplicar_real  # type: ignore[attr-defined]
    outro = c.revisao.diff("api")[0].arquivos[0].trechos[0]
    c.revisao.rejeitar("api", outro.id, "daniel")
    assert c.controle.pausado("api")


def test_so_mexe_dentro_das_raizes(tmp_path: Path) -> None:
    raiz = tmp_path / "wts"
    fora = _repo(tmp_path / "fora", "x")
    dentro = _repo(raiz, "ok")
    (raiz / "atalho").symlink_to(fora)  # link dentro da raiz apontando para fora
    c = _container(tmp_path, raiz)
    _agente(c, "fora", fora)
    _agente(c, "atalho", raiz / "atalho")
    _agente(c, "sobe", f"{raiz}/../fora/x")
    _agente(c, "ok", dentro)
    for nome in ("fora", "atalho", "sobe"):
        with pytest.raises(PermissionDeniedError):
            c.revisao.diff(nome)
    assert c.revisao.diff("ok")[0].arquivos
    sem = bootstrap.build_container(make_settings(tmp_path / "sem", demo={"enabled": False}))
    _agente(sem, "ok", dentro)
    with pytest.raises(ValidationFailedError, match="raizes_git"):
        sem.revisao.diff("ok")
    with pytest.raises(ValueError, match="absolutos"):
        make_settings(tmp_path / "rel", agentes={"raizes_git": ["relativo"]})
    with pytest.raises(ValueError, match="absolutos"):
        make_settings(tmp_path / "raiz", agentes={"raizes_git": ["/"]})


# ------------------------------------------------------------------ API (demo)
def test_api_diff_rejeitar_comentar_e_restaurar(client: Any) -> None:
    login(client)
    d = client.get("/api/v1/agentes/refactor-api/diff").json()
    trechos = [t for a in d["arquivos"] for t in a["trechos"]]
    assert len(trechos) == 3 and not d["cortado"]
    texto = "\n".join(linha for t in trechos for linha in t["linhas"])
    assert "ghp_demo" not in texto  # segredo escondido no diff (R4)
    assert any(linha.startswith("    ") or linha.startswith("+    ") for linha in trechos[0]["linhas"])  # recuo mantido
    novo = next(a for a in d["arquivos"] if a["novo"])
    assert novo["caminho"] == "core/api/novo_teste.py"

    alvo = trechos[0]["id"]
    assert client.post(f"/api/v1/agentes/refactor-api/trechos/{alvo}/aceitar", headers=H).status_code == 204
    assert client.get("/api/v1/agentes/refactor-api/diff").json()["arquivos"][0]["trechos"][0]["aceito"] is True

    r = client.post(
        f"/api/v1/agentes/refactor-api/trechos/{alvo}/comentar", json={"texto": "use 100 de padrão"}, headers=H
    )
    assert r.status_code == 204
    msgs = client.get("/api/v1/agentes/mensagens").json()
    assert any("core/api/agentes.py:10" in m["texto"] and "use 100" in m["texto"] for m in msgs["mensagens"])

    r = client.post(f"/api/v1/agentes/refactor-api/trechos/{alvo}/rejeitar", headers=H)
    assert r.status_code == 200 and r.json()["checkpoint"]["numero"] == 1
    depois = client.get("/api/v1/agentes/refactor-api/diff").json()
    assert sum(len(a["trechos"]) for a in depois["arquivos"]) == 2
    assert client.post(f"/api/v1/agentes/refactor-api/trechos/{alvo}/rejeitar", headers=H).status_code == 409

    assert client.post("/api/v1/agentes/refactor-api/checkpoints/1/restaurar", headers=H).status_code == 200
    de_volta = client.get("/api/v1/agentes/refactor-api/diff").json()
    assert sum(len(a["trechos"]) for a in de_volta["arquivos"]) == 3
    cps = client.get("/api/v1/agentes/refactor-api/checkpoints").json()["checkpoints"]
    assert [c["numero"] for c in cps] == [2, 1]
    assert client.post("/api/v1/agentes/refactor-api/checkpoints/9/restaurar", headers=H).status_code == 404
    assert client.post("/api/v1/agentes/refactor-api/trechos/xyz/rejeitar", headers=H).status_code == 422

    # Token nenhum altera a worktree (agentes:decide é só do painel); leitura pode.
    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/agentes/refactor-api/diff", headers=auth).status_code == 200
    for rota in (f"trechos/{alvo}/rejeitar", "checkpoints", "checkpoints/1/restaurar"):
        assert client.post(f"/api/v1/agentes/refactor-api/{rota}", headers=auth, json={}).status_code == 403


def test_demo_git_os_ids_batem_com_o_dominio() -> None:
    from charles_core.infrastructure.demo_git import GitDemo

    g = GitDemo()
    d = ler_diff(g.diff("/x/.claude/wt/web-hud"))
    assert [a.caminho for a in d.arquivos] == ["web/js/paineis/agentes.js"]
    assert ler_diff(g.diff("/x/.claude/wt/sem-diff")).arquivos == ()

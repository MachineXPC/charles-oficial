"""V3, etapa 3a: regras de diff e o GitPort real em repositórios temporários (CAB-01, CAB-06)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from charles_core.domain.errors import ConflictError, PermissionDeniedError, ValidationFailedError
from charles_core.domain.git import (
    config_perigosa,
    ler_diff,
    patch_de_um_trecho,
    ref_checkpoint,
    validar_caminho_relativo,
)
from charles_core.infrastructure.git_cli import GitCli

ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "PATH": "/usr/bin:/bin:/usr/local/bin",
}


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=ENV, check=True)
    return r.stdout.decode()


ORIGINAL = "".join(f"linha {i}\n" for i in range(1, 31))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "wt"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    (r / "app.py").write_text(ORIGINAL, encoding="utf-8")
    (r / "leia.md").write_text("oi\n", encoding="utf-8")
    _git(r, "add", ".")
    _git(r, "commit", "-q", "-m", "base")
    return r


def _mexe(repo: Path) -> None:
    """Dois trechos em app.py (longe um do outro), um arquivo novo e um apagado."""
    linhas = ORIGINAL.splitlines(keepends=True)
    linhas[1] = "linha 2 MUDOU\n"
    linhas[25] = "linha 26 MUDOU\n"
    (repo / "app.py").write_text("".join(linhas), encoding="utf-8")
    (repo / "novo.py").write_text("print('novo')\n", encoding="utf-8")
    (repo / "leia.md").unlink()


# ------------------------------------------------------------------ domínio
def test_ler_diff_separa_arquivos_e_trechos(repo: Path) -> None:
    _mexe(repo)
    d = ler_diff(GitCli().diff(str(repo)))
    por_nome = {a.caminho: a for a in d.arquivos}
    assert set(por_nome) == {"app.py", "leia.md", "novo.py"}
    assert len(por_nome["app.py"].trechos) == 2
    assert por_nome["novo.py"].novo and por_nome["leia.md"].apagado
    t = por_nome["app.py"].trechos[0]
    assert t.adicionadas == 1 and t.removidas == 1 and t.inicio_antigo == 1
    assert d.trecho(t.id) == (por_nome["app.py"], t)
    assert d.trecho("nao-existe") is None
    # O id depende do conteúdo: o mesmo diff dá o mesmo id; outro conteúdo, outro id.
    assert ler_diff(GitCli().diff(str(repo))).trecho(t.id) is not None


def test_caminhos_refs_e_config() -> None:
    assert validar_caminho_relativo("src/app.py") == "src/app.py"
    for ruim in ("", "/etc/passwd", "../fora", "a/../../b", "-rf", ".git/config", "a\\b", "a\nb"):
        with pytest.raises(ValidationFailedError):
            validar_caminho_relativo(ruim)
    assert ref_checkpoint("api", 3) == "refs/charles/checkpoints/api/3"
    for agente, n in (("../x", 1), ("api", 0), ("API", 1)):
        with pytest.raises(ValidationFailedError):
            ref_checkpoint(agente, n)
    linhas = [
        "core.bare=false",
        "remote.origin.url=git@x:y",
        "core.fsmonitor=/tmp/x.sh",
        "Filter.LFS.Smudge=x",
        "diff.pdf.textconv=x",
        "include.path=/tmp/c",
        "includeIf.gitdir:/x.path=/tmp/c",
        "alias.st=!rm -rf ~",
    ]
    assert config_perigosa(linhas) == [
        "alias.st",
        "core.fsmonitor",
        "diff.pdf.textconv",
        "filter.lfs.smudge",
        "include.path",
        "includeif.gitdir:/x.path",
    ]
    assert config_perigosa(["core.bare=false", "user.name=x"]) == []


# ------------------------------------------------------------------ git real
def test_rejeitar_um_trecho_so_desfaz_aquele(repo: Path) -> None:
    git = GitCli()
    _mexe(repo)
    d = ler_diff(git.diff(str(repo)))
    app = next(a for a in d.arquivos if a.caminho == "app.py")
    git.aplicar(str(repo), patch_de_um_trecho(app, app.trechos[0]), reverso=True)
    texto = (repo / "app.py").read_text(encoding="utf-8")
    assert "linha 2\n" in texto and "linha 26 MUDOU" in texto  # só o primeiro voltou
    # Aplicar de novo o mesmo reverso falha inteiro (o --check vem antes) e não mexe em nada.
    with pytest.raises(ConflictError):
        git.aplicar(str(repo), patch_de_um_trecho(app, app.trechos[0]), reverso=True)
    assert (repo / "app.py").read_text(encoding="utf-8") == texto
    # Rejeitar o arquivo novo inteiro o apaga (o agente o criou; o checkpoint guarda antes).
    novo = next(a for a in d.arquivos if a.caminho == "novo.py")
    git.aplicar(str(repo), patch_de_um_trecho(novo, novo.trechos[0]), reverso=True)
    assert not (repo / "novo.py").exists()


def test_checkpoint_nao_mexe_na_worktree_e_restaura(repo: Path) -> None:
    git = GitCli()
    _mexe(repo)
    antes = (repo / "app.py").read_text(encoding="utf-8")
    status_antes = _git(repo, "status", "--porcelain")
    sha = git.checkpoint(str(repo), ref_checkpoint("api", 1), "antes de rejeitar")
    assert _git(repo, "status", "--porcelain") == status_antes  # worktree e índice intactos
    assert _git(repo, "stash", "list") == ""  # não vira stash do usuário
    (repo / "app.py").write_text("estragado\n", encoding="utf-8")
    git.restaurar(str(repo), ref_checkpoint("api", 1))
    assert (repo / "app.py").read_text(encoding="utf-8") == antes
    cps = git.checkpoints(str(repo), "refs/charles/checkpoints/api")
    assert [(c.ref, c.sha) for c in cps] == [("refs/charles/checkpoints/api/1", sha)]
    # Worktree limpa: o checkpoint é o HEAD.
    _git(repo, "checkout", "-q", "--", ".")
    _git(repo, "clean", "-qfd")
    (repo / "leia.md").write_text("oi\n", encoding="utf-8")
    head = _git(repo, "rev-parse", "HEAD").strip()
    assert git.checkpoint(str(repo), ref_checkpoint("api", 2), "limpo") == head
    with pytest.raises(ConflictError):
        git.restaurar(str(repo), ref_checkpoint("api", 9))


def test_recusa_repositorio_com_config_que_executa(repo: Path, tmp_path: Path) -> None:
    marca = tmp_path / "executou"
    script = tmp_path / "fs.sh"
    script.write_text(f"#!/bin/sh\ntouch {marca}\n", encoding="utf-8")
    script.chmod(0o755)
    _git(repo, "config", "core.fsmonitor", str(script))
    _mexe(repo)
    git = GitCli()
    with pytest.raises(PermissionDeniedError, match=r"core\.fsmonitor"):
        git.diff(str(repo))
    with pytest.raises(PermissionDeniedError):
        git.checkpoint(str(repo), ref_checkpoint("api", 1), "x")
    assert not marca.exists()
    # Por include também.
    _git(repo, "config", "--unset", "core.fsmonitor")
    extra = tmp_path / "extra.cfg"
    extra.write_text(f'[filter "x"]\n\tclean = {script}\n', encoding="utf-8")
    _git(repo, "config", "include.path", str(extra))
    with pytest.raises(PermissionDeniedError, match=r"include\.path"):
        git.diff(str(repo))
    assert not marca.exists()

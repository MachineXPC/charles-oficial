"""V3: busca em arquivos (parte do NUC-11) — literal, só nas raízes, sem segredos, só no painel."""

from __future__ import annotations

import json
import secrets
import shutil
from pathlib import Path
from typing import Any

import pytest
from core_helpers import login

from charles_core.application.busca import BuscaService
from charles_core.domain.busca import Trecho, arquivo_proibido, destacar_literal, termo_arquivo
from charles_core.domain.errors import ValidationFailedError
from charles_core.infrastructure.busca import SqliteBuscaRepository
from charles_core.infrastructure.busca_arquivos import (
    BuscaArquivosDemo,
    BuscaArquivosPython,
    BuscaArquivosRg,
    ler_json_rg,
)


# ------------------------------------------------------------------ domínio puro
@pytest.mark.parametrize(
    "caminho",
    [
        ".env",
        "core/.env",
        ".git/config",
        "a/.ssh/id_ed25519",
        "id_rsa",
        "deploy/tls/server.key",
        "certs/ca.pem",
        "config/secrets.toml",
        "segredos/segredo-telegram",
        "my_credentials.json",
        "node_modules/x/index.js",
        "a/__pycache__/b.pyc",
        "../fora.txt",
        "a/../../fora",
        "/etc/passwd",
        "",
    ],
)
def test_caminho_proibido(caminho: str) -> None:
    assert arquivo_proibido(caminho)


@pytest.mark.parametrize("caminho", ["README.md", "core/src/charles_core/application/tokens.py", "docs/V3.md", "a.b/c"])
def test_caminho_permitido(caminho: str) -> None:
    assert not arquivo_proibido(caminho)


def test_termo_literal_de_uma_linha() -> None:
    assert termo_arquivo("  def   politica\n") == "def politica"
    for curto in ("", " ", "a", "\n\n"):
        with pytest.raises(ValidationFailedError):
            termo_arquivo(curto)


def test_destaque_sem_diferenciar_maiusculas() -> None:
    assert destacar_literal("Parar o PARAR", "parar") == (
        Trecho("Parar", True),
        Trecho(" o ", False),
        Trecho("PARAR", True),
    )
    assert destacar_literal("nada", "x") == (Trecho("nada", False),)
    assert destacar_literal("Straße", "ss") == (Trecho("Straße", False),)  # casefold muda o tamanho


# ------------------------------------------------------------------ adaptadores
def _repo(tmp_path: Path) -> Path:
    raiz = tmp_path / "repo"
    (raiz / "src").mkdir(parents=True)
    (raiz / "src" / "a.py").write_text("x = 1\ndef politica():\n    return 'Politica'\n")
    (raiz / "README.md").write_text("Sem nada aqui.\n")
    (raiz / ".env").write_text("POLITICA=segredo\n")
    (raiz / ".git").mkdir()
    (raiz / ".git" / "config").write_text("politica\n")
    (raiz / "bin.dat").write_bytes(b"\x00\x01politica")
    (raiz / "grande.txt").write_text("politica\n" + "x" * 1_000_001)
    fora = tmp_path / "fora.txt"
    fora.write_text("politica de fora\n")
    (raiz / "link.txt").symlink_to(fora)
    return raiz


def test_python_acha_so_o_permitido(tmp_path: Path) -> None:
    achados = BuscaArquivosPython().buscar(_repo(tmp_path), "politica", 50)
    assert achados == [("src/a.py", 2, "def politica():"), ("src/a.py", 3, "    return 'Politica'")]


def test_python_respeita_limite(tmp_path: Path) -> None:
    assert len(BuscaArquivosPython().buscar(_repo(tmp_path), "politica", 1)) == 1


def test_leitor_do_json_do_rg() -> None:
    def match(path: Any, n: Any, texto: Any) -> str:
        return json.dumps({"type": "match", "data": {"path": path, "lines": texto, "line_number": n}})

    linhas = [
        json.dumps({"type": "begin", "data": {"path": {"text": "./a.py"}}}),
        match({"text": "./a.py"}, 2, {"text": "def politica():\n"}),
        match({"bytes": "AAE="}, 3, {"text": "x"}),  # caminho não UTF-8: pula
        match({"text": "b.py"}, None, {"text": "x"}),
        "não é json",
        json.dumps([1, 2]),
        json.dumps({"type": "summary"}),
    ]
    assert list(ler_json_rg(linhas)) == [("a.py", 2, "def politica():")]


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep não instalado")
def test_rg_real_acha_so_o_permitido(tmp_path: Path) -> None:
    rg = shutil.which("rg")
    assert rg is not None
    achados = BuscaArquivosRg(rg).buscar(_repo(tmp_path), "politica", 50)
    assert sorted(achados) == [("src/a.py", 2, "def politica():"), ("src/a.py", 3, "    return 'Politica'")]


def test_rg_ausente_nao_quebra(tmp_path: Path) -> None:
    assert BuscaArquivosRg(str(tmp_path / "nao-existe")).buscar(tmp_path, "x", 5) == []


# ------------------------------------------------------------------ serviço
class _Repo:
    def buscar(self, *_: Any) -> list[Any]:
        return []


def test_servico_filtra_proibido_e_sanitiza(tmp_path: Path) -> None:
    class Falsa:
        def buscar(self, raiz: Path, termo: str, limite: int) -> list[tuple[str, int, str]]:
            return [
                (".env", 1, "token = abc"),
                ("a.py", 7, "\tsenha = 'ghp_" + "a" * 36 + "'  # politica"),
            ]

    servico = BuscaService(_Repo(), Falsa(), (tmp_path,))  # type: ignore[arg-type]
    [achado] = servico.buscar_arquivos("politica")
    texto = "".join(t.texto for t in achado.trechos)
    assert achado.caminho == "a.py" and achado.linha == 7 and achado.raiz == str(tmp_path)
    assert "ghp_" not in texto and "politica" in texto
    assert any(t.destaque for t in achado.trechos)


def test_servico_sem_raizes_explica(tmp_path: Path) -> None:
    with pytest.raises(ValidationFailedError, match="raizes_git"):
        BuscaService(_Repo()).buscar_arquivos("politica")  # type: ignore[arg-type]
    assert BuscaService(_Repo()).raizes_arquivos() == []  # type: ignore[arg-type]


def test_demo_nunca_mostra_oculto() -> None:
    servico = BuscaService(_Repo(), BuscaArquivosDemo(), (Path("/demo/charles-v1"),))  # type: ignore[arg-type]
    assert servico.buscar_arquivos("charles")
    assert not servico.buscar_arquivos("nunca-aparece")


# ------------------------------------------------------------------ API
def test_api_so_painel(client: Any, tmp_path: Path) -> None:
    raiz = _repo(tmp_path)
    client.container.busca = BuscaService(SqliteBuscaRepository(client.container.db), BuscaArquivosPython(), (raiz,))
    assert client.get("/api/v1/busca/arquivos", params={"q": "politica"}).status_code == 401

    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read", "status:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/busca/arquivos", params={"q": "politica"}, headers=auth).status_code == 403

    login(client)
    corpo = client.get("/api/v1/busca/arquivos", params={"q": "politica"}).json()
    assert corpo["raizes"] == [str(raiz)]
    assert [(r["caminho"], r["linha"]) for r in corpo["resultados"]] == [("src/a.py", 2), ("src/a.py", 3)]
    assert client.get("/api/v1/busca/arquivos", params={"q": "a"}).status_code in (400, 422)
    assert client.get("/api/v1/busca/arquivos", params={"q": "x", "limite": 201}).status_code == 422

"""V3, Cabine, CAB-12: grafo de código — Python por ast, JS por import relativo, só caminhos."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from core_helpers import login

from charles_core.domain.grafo_codigo import ler_este, montar_grafo
from charles_core.infrastructure.leitor_codigo import LeitorCodigoDemo, LeitorCodigoDisco


def _ligacoes(arquivos: dict[str, str]) -> set[tuple[str, str]]:
    return set(montar_grafo(arquivos).arestas)


# ------------------------------------------------------------------ domínio puro
def test_python_absoluto_relativo_e_submodulo() -> None:
    arquivos = {
        "src/app/__init__.py": "",
        "src/app/main.py": "import app.util\nfrom app import rotas\nfrom .modelos import Missao\nimport os, json\n",
        "src/app/util.py": "def f():\n    from . import modelos  # import dentro de função também conta\n",
        "src/app/rotas.py": "from ..fora import x\n",  # sobe além da raiz: ignorado
        "src/app/modelos.py": "from app.util import f\n",
        "src/app/pacote/__init__.py": "",
        "src/app/pacote/a.py": "from .. import util\nfrom . import b\nfrom app.pacote import b as bb\n",
        "src/app/pacote/b.py": "",
    }
    assert _ligacoes(arquivos) == {
        ("src/app/main.py", "src/app/util.py"),
        ("src/app/main.py", "src/app/rotas.py"),
        ("src/app/main.py", "src/app/modelos.py"),
        ("src/app/util.py", "src/app/modelos.py"),
        ("src/app/modelos.py", "src/app/util.py"),
        ("src/app/pacote/a.py", "src/app/util.py"),
        ("src/app/pacote/a.py", "src/app/pacote/b.py"),
    }


def test_nome_ambiguo_nao_chuta_e_sintaxe_errada_so_conta() -> None:
    arquivos = {
        "a/util.py": "",
        "b/util.py": "",
        "c/main.py": "import util\nimport a.util\n",
        "c/quebrado.py": "def (:\n",
        "c/nulo.py": "x = '\x00'\n",
    }
    g = montar_grafo(arquivos)
    assert set(g.arestas) == {("c/main.py", "a/util.py")}  # "util" tem dois donos: fica de fora
    assert g.com_erro >= 1


def test_js_so_relativos_com_extensao_e_index() -> None:
    arquivos = {
        "web/main.js": (
            'import { a } from "./a.js";\nimport "./estilo";\nexport { b } from "./b";\n'
            'const c = await import("./c/");\nconst d = require("../web/d.cjs");\n'
            'import fora from "../../fora.js";\nimport lib from "lodash";\nimport q from "./a.js?v=2";\n'
        ),
        "web/a.js": "",
        "web/estilo.mjs": "",
        "web/b.ts": "",
        "web/c/index.js": "",
        "web/d.cjs": 'import x from "./main.js";\n',
    }
    assert _ligacoes(arquivos) == {
        ("web/main.js", "web/a.js"),
        ("web/main.js", "web/estilo.mjs"),
        ("web/main.js", "web/b.ts"),
        ("web/main.js", "web/c/index.js"),
        ("web/main.js", "web/d.cjs"),
        ("web/d.cjs", "web/main.js"),
    }


def test_graus_e_teto_de_nos() -> None:
    arquivos = {f"m{i}.py": "import centro\n" for i in range(10)}
    arquivos["centro.py"] = ""
    arquivos["solto.py"] = "import os\n"
    g = montar_grafo(arquivos)
    por = {n.caminho: n for n in g.nos}
    assert "solto.py" not in por  # sem ligação não é nó
    assert (por["centro.py"].entra, por["centro.py"].sai) == (10, 0)
    assert not g.cortado
    c = montar_grafo(arquivos, nos_max=3)
    assert c.cortado and len(c.nos) == 3 and "centro.py" in {n.caminho for n in c.nos}
    assert all(de in {n.caminho for n in c.nos} and para in {n.caminho for n in c.nos} for de, para in c.arestas)


def test_ler_este() -> None:
    assert ler_este("core/app.py") and ler_este("web/js/main.mjs")
    for c in (".env", "core/.secreto/x.py", "node_modules/x/index.js", "core/__pycache__/a.py", "README.md", "a.pyc"):
        assert not ler_este(c), c


# ------------------------------------------------------------------ leitor em disco
def test_leitor_disco_nao_segue_link_nem_le_oculto(tmp_path: Path) -> None:
    raiz = tmp_path / "repo"
    (raiz / "src").mkdir(parents=True)
    (raiz / "src" / "a.py").write_text("import b\n")
    (raiz / "src" / "b.py").write_text("")
    (raiz / ".git").mkdir()
    (raiz / ".git" / "hook.py").write_text("x")
    (raiz / "node_modules").mkdir()
    (raiz / "node_modules" / "x.js").write_text("x")
    (raiz / "grande.py").write_text("#" * 400_000)
    (raiz / "bin.py").write_bytes(b"\x00\x01")
    fora = tmp_path / "fora.py"
    fora.write_text("SEGREDO = 1\n")
    (raiz / "src" / "link.py").symlink_to(fora)
    (raiz / "pasta-link").symlink_to(tmp_path, target_is_directory=True)
    lidos, parou = LeitorCodigoDisco().ler(raiz)
    assert sorted(lidos) == ["src/a.py", "src/b.py"]
    assert not parou


# ------------------------------------------------------------------ API
def test_api_so_painel_e_so_caminhos(client: Any) -> None:
    url = "/api/v1/agentes/refactor-api/grafo-codigo"
    assert client.get(url).status_code == 401
    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read", "status:read"], None)
    assert client.get(url, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    login(client)
    r = client.get(url)
    assert r.status_code == 200, r.text
    corpo = r.json()
    caminhos = {n["caminho"] for n in corpo["nos"]}
    assert {"core/rotas.py", "core/dominio/risco.py", "web/js/api.js"} <= caminhos
    assert ["web/js/barra.js", "web/js/paleta.js"] in corpo["arestas"]
    assert corpo["com_erro"] == 1 and corpo["arquivos_lidos"] == len(LeitorCodigoDemo().ler(Path("/"))[0])
    assert "fetch" not in r.text  # conteúdo dos arquivos nunca sai
    assert client.get("/api/v1/agentes/nao-existe/grafo-codigo").status_code == 404

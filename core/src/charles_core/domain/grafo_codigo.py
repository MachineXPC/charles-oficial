"""Grafo de código (V3, Cabine, CAB-12): quem importa quem, por análise estática leve.

- Python: `ast` (nunca executa nada; arquivo com erro de sintaxe é só contado e pulado).
- JavaScript: expressão regular sobre `import … from "x"`, `import "x"`, `export … from "x"`,
  `import("x")` e `require("x")`, e só especificadores **relativos** (`./`, `../`): pacote de fora
  não é nó. É um leitor simples de propósito (sem dependência nova, R8): comentário com `import`
  dentro pode virar ligação a mais, e import montado em tempo de execução não aparece.

O grafo só traz caminhos e ligações, nunca o conteúdo dos arquivos. Até NOS_MAX nós: passando
disso, ficam os mais ligados (e `cortado` avisa)."""

from __future__ import annotations

import ast
import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass

NOS_MAX = 500
ARQUIVOS_MAX = 3000
TAMANHO_MAX = 300_000
EXT_PY = (".py",)
EXT_JS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")
PASTAS_IGNORADAS = frozenset(
    {"node_modules", "__pycache__", "venv", "dist", "build", "site-packages", "vendor", "coverage"}
)

_JS = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)(["'])(\.{1,2}/[^"'\n]{0,300})\1""")


def ler_este(caminho: str) -> bool:
    """Arquivo que o leitor deve abrir: extensão de código, nada oculto, fora das pastas geradas."""
    partes = caminho.split("/")
    if any(p.startswith(".") or p in PASTAS_IGNORADAS for p in partes):
        return False
    return caminho.endswith(EXT_PY + EXT_JS)


@dataclass(frozen=True, slots=True)
class No:
    caminho: str
    entra: int  # quantos arquivos importam este
    sai: int  # quantos este importa


@dataclass(frozen=True, slots=True)
class GrafoCodigo:
    nos: tuple[No, ...]
    arestas: tuple[tuple[str, str], ...]  # (quem importa, quem é importado)
    cortado: bool
    com_erro: int  # arquivos Python com erro de sintaxe (pulados)


# ------------------------------------------------------------------ Python
def _pacote(caminho: str) -> list[str]:
    return caminho.split("/")[:-1]


def _indice_python(caminhos: list[str]) -> dict[str, list[str]]:
    """Nome pontuado → arquivos. Todo sufixo do caminho vale (não sabemos onde fica a raiz do
    código: `core/src/x/y.py` responde por `y`, `x.y` e `src.x.y`). Nome com dono duplo fica
    ambíguo e é ignorado na resolução, em vez de chutar."""
    idx: dict[str, list[str]] = {}
    for c in caminhos:
        partes = c[: -len(".py")].split("/")
        if partes[-1] == "__init__":
            partes = partes[:-1]
        for i in range(len(partes)):
            idx.setdefault(".".join(partes[i:]), []).append(c)
    return idx


def _absoluto(nome: str, idx: Mapping[str, list[str]]) -> str | None:
    donos = idx.get(nome)
    return donos[0] if donos and len(donos) == 1 else None


def _relativo(caminho: str, nivel: int, modulo: str | None, existentes: set[str]) -> str | None:
    base = _pacote(caminho)
    if nivel - 1 > len(base):
        return None
    base = base[: len(base) - (nivel - 1)]
    alvo = [*base, *(modulo.split(".") if modulo else [])]
    for c in ("/".join(alvo) + ".py", "/".join([*alvo, "__init__.py"])):
        if c in existentes:
            return c
    return None


def imports_python(caminho: str, texto: str, idx: Mapping[str, list[str]], existentes: set[str]) -> list[str] | None:
    """Arquivos do próprio repositório que `caminho` importa. None = erro de sintaxe."""
    try:
        arvore = ast.parse(texto, filename=caminho)
    except (SyntaxError, ValueError):
        return None
    achados: list[str] = []
    for n in ast.walk(arvore):
        if isinstance(n, ast.Import):
            achados += [a for a in (_absoluto(x.name, idx) for x in n.names) if a]
        elif isinstance(n, ast.ImportFrom):
            for x in n.names:
                # `from pacote import submodulo` aponta para o submódulo se ele existir
                sub = f"{n.module}.{x.name}" if n.module else x.name
                if n.level:
                    a = _relativo(caminho, n.level, sub, existentes) or _relativo(
                        caminho, n.level, n.module, existentes
                    )
                else:
                    a = _absoluto(sub, idx) or (_absoluto(n.module, idx) if n.module else None)
                if a:
                    achados.append(a)
    return [a for a in dict.fromkeys(achados) if a != caminho]


# ------------------------------------------------------------------ JavaScript
def imports_js(caminho: str, texto: str, existentes: set[str]) -> list[str]:
    pasta = posixpath.dirname(caminho)
    achados: list[str] = []
    for m in _JS.finditer(texto):
        alvo = posixpath.normpath(posixpath.join(pasta, m.group(2).split("?")[0]))
        if alvo.startswith("../") or alvo == "..":
            continue  # sobe para fora do repositório
        for c in (alvo, *(alvo + e for e in EXT_JS), *(f"{alvo}/index{e}" for e in EXT_JS)):
            if c in existentes:
                achados.append(c)
                break
    return [a for a in dict.fromkeys(achados) if a != caminho]


# ------------------------------------------------------------------ montar
def montar_grafo(arquivos: Mapping[str, str], nos_max: int = NOS_MAX) -> GrafoCodigo:
    """`arquivos`: caminho relativo (com `/`) → texto. Nós = arquivos com pelo menos uma ligação."""
    existentes = set(arquivos)
    idx = _indice_python([c for c in arquivos if c.endswith(EXT_PY)])
    arestas: list[tuple[str, str]] = []
    com_erro = 0
    for c in sorted(arquivos):
        if c.endswith(EXT_PY):
            alvos = imports_python(c, arquivos[c], idx, existentes)
            if alvos is None:
                com_erro += 1
                continue
        elif c.endswith(EXT_JS):
            alvos = imports_js(c, arquivos[c], existentes)
        else:
            continue
        arestas += [(c, a) for a in alvos]
    entra: dict[str, int] = {}
    sai: dict[str, int] = {}
    for de, para in arestas:
        sai[de] = sai.get(de, 0) + 1
        entra[para] = entra.get(para, 0) + 1
    todos = sorted(set(entra) | set(sai), key=lambda c: (-(entra.get(c, 0) + sai.get(c, 0)), c))
    ficam = set(todos[:nos_max])
    return GrafoCodigo(
        nos=tuple(No(c, entra.get(c, 0), sai.get(c, 0)) for c in sorted(ficam)),
        arestas=tuple((de, para) for de, para in arestas if de in ficam and para in ficam),
        cortado=len(todos) > nos_max,
        com_erro=com_erro,
    )

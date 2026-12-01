"""Busca literal em arquivos (V3, NUC-11): adaptadores da BuscaArquivosPort.

- `BuscaArquivosRg`: ripgrep, quando instalado (rápido; respeita .gitignore e pula ocultos). Os
  argumentos são fixos: o termo vai depois de `--` e com `--fixed-strings`, então nunca vira opção
  nem regex. NÃO VALIDADO com o rg real (o ambiente de desenvolvimento não tinha); o leitor da saída
  `--json` é testado com amostras.
- `BuscaArquivosPython`: sem dependência, para quando não há rg. Mesmos limites: sem links
  simbólicos, sem ocultos, sem binários, arquivo até 1 MB, prazo total de alguns segundos.
- `BuscaArquivosDemo`: achados fixos para o `make demo`.

Todos devolvem a linha CRUA; o BuscaService filtra caminho proibido e sanitiza (R4)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Iterable
from pathlib import Path

ARQUIVO_MAX = 1_000_000
POR_ARQUIVO = 5
PRAZO_S = 5.0
ARQUIVOS_MAX = 20_000


class BuscaArquivosRg:
    def __init__(self, rg: str) -> None:
        self._rg = rg

    def buscar(self, raiz: Path, termo: str, limite: int) -> list[tuple[str, int, str]]:
        argv = [
            self._rg,
            "--json",
            "--no-config",
            "--fixed-strings",
            "--ignore-case",
            "--no-follow",
            "--max-count",
            str(POR_ARQUIVO),
            "--max-filesize",
            "1M",
            "--max-columns",
            "400",
            "--",
            termo,
            ".",
        ]
        try:
            proc = subprocess.Popen(  # noqa: S603 - argv fixo
                argv, cwd=raiz, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace"
            )
        except OSError:
            return []
        inicio = time.monotonic()
        achados: list[tuple[str, int, str]] = []
        try:
            assert proc.stdout is not None  # noqa: S101 - PIPE acima
            for achado in ler_json_rg(proc.stdout):
                achados.append(achado)
                if len(achados) >= limite or time.monotonic() - inicio > PRAZO_S:
                    break
        finally:
            proc.kill()
            proc.wait(timeout=2)
        return achados


def ler_json_rg(linhas: Iterable[str]) -> Iterable[tuple[str, int, str]]:
    """Lê a saída `rg --json` (um objeto por linha) e devolve só os "match". Linha estranha é pulada."""
    for linha in linhas:
        try:
            obj = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "match":
            continue
        dados = obj.get("data") or {}
        caminho = (dados.get("path") or {}).get("text")
        texto = (dados.get("lines") or {}).get("text")
        numero = dados.get("line_number")
        if not isinstance(caminho, str) or not isinstance(texto, str) or not isinstance(numero, int):
            continue  # caminho ou linha não UTF-8 vêm em "bytes": pula
        yield caminho.removeprefix("./"), numero, texto.rstrip("\n")


class BuscaArquivosPython:
    def buscar(self, raiz: Path, termo: str, limite: int) -> list[tuple[str, int, str]]:
        alvo = termo.casefold()
        inicio = time.monotonic()
        achados: list[tuple[str, int, str]] = []
        vistos = 0
        for pasta, subpastas, arquivos in os.walk(raiz, followlinks=False):
            subpastas[:] = sorted(s for s in subpastas if not s.startswith("."))
            for nome in sorted(arquivos):
                if nome.startswith("."):
                    continue
                vistos += 1
                if vistos > ARQUIVOS_MAX or time.monotonic() - inicio > PRAZO_S:
                    return achados
                caminho = Path(pasta) / nome
                for numero, texto in _no_arquivo(caminho, alvo):
                    achados.append((caminho.relative_to(raiz).as_posix(), numero, texto))
                    if len(achados) >= limite:
                        return achados
        return achados


def _no_arquivo(caminho: Path, alvo: str) -> list[tuple[int, str]]:
    try:
        if caminho.is_symlink() or not caminho.is_file() or caminho.stat().st_size > ARQUIVO_MAX:
            return []
        dados = caminho.read_bytes()
    except OSError:
        return []
    if b"\x00" in dados[:1024]:
        return []  # binário
    achados: list[tuple[int, str]] = []
    for numero, texto in enumerate(dados.decode("utf-8", errors="replace").splitlines(), start=1):
        if alvo in texto.casefold():
            achados.append((numero, texto[:400]))
            if len(achados) >= POR_ARQUIVO:
                break
    return achados


_DEMO = (
    ("core/src/charles_core/domain/agentes.py", 120, "def politica(modo: str, tipo: TipoDecisao, risco: Risco):"),
    ("core/src/charles_core/application/controle.py", 42, "    def parar(self, nome: str, escopo: Escopo) -> None:"),
    ("docs/V3.md", 10, "O Charles 3.0 tem três sistemas: Missão, Cabine e Oficina."),
    ("web/js/shell/barra.js", 1, "// Barra global: PARAR, chat do Charles, fila e selo do sistema (R1)."),
    ("README.md", 3, "Painel do homelab com agentes, fila de decisões e PARAR em toda janela."),
    ("core/.env", 1, "CHARLES_TOKEN=nunca-aparece"),  # prova na demo que oculto não aparece
)


class BuscaArquivosDemo:
    def buscar(self, raiz: Path, termo: str, limite: int) -> list[tuple[str, int, str]]:
        alvo = termo.casefold()
        return [a for a in _DEMO if alvo in a[2].casefold()][:limite]

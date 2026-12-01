"""Inspetor (OFI-10) e banco somente leitura (OFI-12) da máquina do Core.

Inspetor: lê /proc e o uso de disco (raiz do /proc configurável para os testes). Só Linux; fora
dele, devolve listas vazias. Banco: abre o MESMO arquivo do Core com `mode=ro` e `query_only`
(não dá para escrever nem por engano) e só faz SELECT de uma tabela já conferida pelo domínio."""

from __future__ import annotations

import pwd
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from ..domain.inspetor import (
    LINHAS_MAX,
    PROCESSOS_MAX,
    Porta,
    Processo,
    ler_meminfo,
    ler_portas,
    ler_status_processo,
    valor_da_celula,
)


def _usuario(uid: int) -> str:
    try:
        return pwd.getpwuid(uid).pw_name[:32]
    except KeyError:
        return str(uid)


class InspetorProc:
    def __init__(self, discos: list[str], proc: Path = Path("/proc")) -> None:
        self._discos = discos
        self._proc = proc

    def _ler(self, *partes: str) -> str:
        try:
            return self._proc.joinpath(*partes).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def memoria(self) -> tuple[int, int]:
        return ler_meminfo(self._ler("meminfo"))

    def carga(self) -> tuple[float, float, float]:
        partes = self._ler("loadavg").split()
        try:
            return float(partes[0]), float(partes[1]), float(partes[2])
        except (IndexError, ValueError):
            return 0.0, 0.0, 0.0

    def portas(self) -> list[Porta]:
        return sorted(
            {*ler_portas(self._ler("net", "tcp"), "tcp"), *ler_portas(self._ler("net", "tcp6"), "tcp6")},
            key=lambda p: (p.porta, p.protocolo),
        )

    def processos(self) -> list[Processo]:
        achados = []
        try:
            pids = [p for p in self._proc.iterdir() if p.name.isdigit()]
        except OSError:
            return []
        for p in pids:
            st = ler_status_processo(self._ler(p.name, "status"))
            if st is not None:
                nome, uid, rss = st
                achados.append(Processo(int(p.name), nome, _usuario(uid), round(rss / 1024, 1)))
        return sorted(achados, key=lambda x: -x.rss_mb)[:PROCESSOS_MAX]

    def discos(self) -> list[tuple[str, int, int]]:
        saida = []
        for d in self._discos:
            try:
                u = shutil.disk_usage(d)
            except OSError:
                continue
            saida.append((d, u.total // 2**20, u.used // 2**20))
        return saida


class BancoSomenteLeitura:
    def __init__(self, caminho: Path) -> None:
        self._uri = f"file:{caminho}?mode=ro"

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._uri, uri=True, timeout=2)
        conn.execute("PRAGMA query_only = ON")
        return conn

    def tabelas(self) -> set[str]:
        with self._conectar() as conn:
            return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}

    def linhas(self, tabela: str, pagina: int) -> tuple[list[str], list[list[Any]], int]:
        """`tabela` já passou por tabela_permitida (existe e é permitida): entra no SQL entre aspas."""
        with self._conectar() as conn:
            total = conn.execute(f'SELECT count(*) FROM "{tabela}"').fetchone()[0]  # noqa: S608 - nome conferido
            cur = conn.execute(
                f'SELECT * FROM "{tabela}" ORDER BY rowid DESC LIMIT ? OFFSET ?',  # noqa: S608 - nome conferido
                (LINHAS_MAX, max(0, pagina) * LINHAS_MAX),
            )
            colunas = [c[0] for c in cur.description]
            return colunas, [[valor_da_celula(v) for v in r] for r in cur.fetchall()], int(total)

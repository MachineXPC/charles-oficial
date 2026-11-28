from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path


def to_db(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).isoformat()


def from_db(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def like_literal(texto: str) -> str:
    """Escapa os curingas do LIKE (use com ESCAPE '\\'): o texto digitado é procurado literalmente."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def from_db_required(raw: str) -> datetime:
    dt = from_db(raw)
    if dt is None:  # pragma: no cover - coluna NOT NULL
        raise ValueError("data obrigatória ausente")
    return dt


def comandos_sql(script: str) -> list[str]:
    """Divide um script em comandos. Junta pedaços até o SQLite dizer que o comando está completo:
    assim um gatilho (CREATE TRIGGER ... BEGIN ...; ...; END) não é cortado no primeiro ';'.
    Não usamos executescript() porque ele faz COMMIT sozinho e quebraria a transação da migração."""
    comandos: list[str] = []
    atual = ""
    for pedaco in script.split(";"):
        atual += pedaco + ";"
        if sqlite3.complete_statement(atual):
            if _tem_codigo(atual):
                comandos.append(atual.strip())
            atual = ""
    if _tem_codigo(atual.removesuffix(";")):
        comandos.append(atual.removesuffix(";").strip())
    return comandos


def _tem_codigo(trecho: str) -> bool:
    """Ignora pedaços só com espaço e comentários de linha (-- ...)."""
    linhas = (linha.split("--", 1)[0].strip() for linha in trecho.splitlines())
    return any(linha and linha != ";" for linha in linhas)


class Database:
    """SQLite com WAL. Uma conexão por operação: simples e seguro entre threads."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.path.exists():
            # Cria o arquivo já com permissão 600: só o dono do serviço lê o banco.
            fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
        self._migrate()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA synchronous=NORMAL")
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    def _migrate(self) -> None:
        folder = resources.files("charles_core.infrastructure") / "migrations"
        scripts = sorted(
            (entry.name, entry.read_text(encoding="utf-8")) for entry in folder.iterdir() if entry.name.endswith(".sql")
        )
        with self.transaction() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            applied = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
            for name, sql in scripts:
                if name in applied:
                    continue
                for statement in comandos_sql(sql):
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (name, to_db(datetime.now(UTC))),
                )

    def backup_to(self, destination: Path, mode: int = 0o600) -> None:
        """Cópia consistente mesmo com o serviço rodando (API de backup do SQLite)."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(destination, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, mode)
        os.close(fd)
        destination.chmod(mode)  # o umask poderia ter removido bits pedidos
        with self.connect() as src:
            dst = sqlite3.connect(destination)
            try:
                src.backup(dst)
            finally:
                dst.close()

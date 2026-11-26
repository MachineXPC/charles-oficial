"""charles-admin: administração local. Ações sensíveis (usuário, 2FA, PIN, tokens) só
existem aqui — não há rota HTTP para elas, então não podem ser abusadas pela rede."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .bootstrap import build_auth, build_container
from .config import ConfigError, SecretStore, Settings, load_settings
from .domain.errors import DomainError, UpstreamUnavailableError
from .infrastructure.db import Database
from .infrastructure.repositories import SqliteAuditLog
from .infrastructure.telegram import ChatSeen, TelegramNotifier

DEFAULT_CONFIG = Path(os.environ.get("CHARLES_CONFIG", "/etc/charles/core.toml"))


def _ask_secret(label: str, from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass(f"{label}: ")
    second = getpass.getpass(f"Repita {label.lower()}: ")
    if first != second:
        raise DomainError("Os valores digitados não conferem.")
    return first


def _fmt(dt: datetime | None) -> str:
    return dt.astimezone().strftime("%d/%m/%Y %H:%M") if dt else "-"


def cmd_init_db(settings: Settings, _: argparse.Namespace) -> int:
    Database(settings.database.path).initialize()
    print(f"Banco pronto em {settings.database.path}")
    return 0


def cmd_user_create(settings: Settings, args: argparse.Namespace) -> int:
    auth = build_auth(settings, _db(settings))
    user = auth.create_user(args.username, _ask_secret("Senha (mín. 12 caracteres)", args.password_stdin))
    print(f"Usuário '{user.username}' criado.")
    return 0


def cmd_user_password(settings: Settings, args: argparse.Namespace) -> int:
    auth = build_auth(settings, _db(settings))
    revoked = auth.set_password(args.username, _ask_secret("Nova senha", args.password_stdin))
    print(f"Senha alterada. {revoked} sessão(ões) encerrada(s).")
    return 0


def cmd_totp_enable(settings: Settings, args: argparse.Namespace) -> int:
    auth = build_auth(settings, _db(settings))
    enrollment = auth.begin_totp(args.username)
    print("\nCadastre no app autenticador (Aegis, 2FAS, Google Authenticator...).")
    if shutil.which("qrencode"):
        subprocess.run(["qrencode", "-t", "ANSIUTF8"], input=enrollment.uri.encode(), check=False)  # noqa: S607
    else:
        print("(Dica: instale 'qrencode' para ver o QR code aqui no terminal.)")
    print(f"\nChave manual: {enrollment.secret}\n")
    code = input("Digite o código de 6 dígitos que o app mostra agora: ").strip()
    auth.confirm_totp(args.username, enrollment.secret, code)
    print("2FA ativado. Sessões abertas foram encerradas; entre de novo.")
    return 0


def cmd_totp_disable(settings: Settings, args: argparse.Namespace) -> int:
    build_auth(settings, _db(settings)).disable_totp(args.username)
    print("2FA desativado.")
    return 0


def cmd_pin_set(settings: Settings, args: argparse.Namespace) -> int:
    auth = build_auth(settings, _db(settings))
    auth.set_pin(args.username, _ask_secret("PIN (6 a 10 dígitos)", args.password_stdin))
    print("PIN definido. Ele desbloqueia a tela do painel.")
    return 0


def cmd_token_create(settings: Settings, args: argparse.Namespace) -> int:
    auth = build_auth(settings, _db(settings))
    token, record = auth.create_token(args.name, args.scopes.split(","), args.days)
    if args.raw:
        print(token)
        return 0
    print(f"Token '{record.name}' criado com escopos: {', '.join(sorted(record.scopes))}")
    print(f"Expira em: {_fmt(record.expires_at) if record.expires_at else 'nunca'}")
    print("\nGuarde agora — ele NÃO será mostrado de novo:\n")
    print(f"  {token}\n")
    return 0


def cmd_token_list(settings: Settings, _: argparse.Namespace) -> int:
    auth = build_auth(settings, _db(settings))
    now = datetime.now(UTC)
    for t in auth.list_tokens():
        state = "ativo" if t.is_active(now) else "revogado/expirado"
        print(f"{t.name:<28} {state:<18} usado: {_fmt(t.last_used_at):<17} escopos: {','.join(sorted(t.scopes))}")
    return 0


def cmd_token_has(settings: Settings, args: argparse.Namespace) -> int:
    """Código de saída 0 se o token existe, está ativo e tem TODOS os escopos pedidos (para scripts)."""
    wanted = {s.strip() for s in args.scopes.split(",") if s.strip()}
    now = datetime.now(UTC)
    for t in build_auth(settings, _db(settings)).list_tokens():
        if t.name == args.name and t.is_active(now):
            missing = sorted(wanted - {s.value for s in t.scopes})
            if missing:
                print(f"Token '{args.name}' sem os escopos: {', '.join(missing)}")
                return 1
            return 0
    print(f"Token '{args.name}' não existe ou não está ativo.")
    return 1


def cmd_token_revoke(settings: Settings, args: argparse.Namespace) -> int:
    build_auth(settings, _db(settings)).revoke_token(args.name)
    print(f"Token '{args.name}' revogado.")
    return 0


def cmd_session_list(settings: Settings, _: argparse.Namespace) -> int:
    auth = build_auth(settings, _db(settings))
    for s in auth.active_sessions():
        lock = "BLOQUEADA" if s.locked else "aberta"
        print(f"{s.kind.value:<8} {lock:<10} {s.ip:<16} visto: {_fmt(s.last_seen_at):<17} expira: {_fmt(s.expires_at)}")
    return 0


def cmd_session_revoke(settings: Settings, args: argparse.Namespace) -> int:
    count = build_auth(settings, _db(settings)).revoke_sessions(args.username)
    print(f"{count} sessão(ões) encerrada(s).")
    return 0


def cmd_audit(settings: Settings, args: argparse.Namespace) -> int:
    for entry in reversed(SqliteAuditLog(_db(settings)).recent(args.limit)):
        print(f"{_fmt(entry.at)}  {entry.event:<22} {entry.ip or '-':<16} {entry.detail}")
    return 0


def cmd_backup_db(settings: Settings, args: argparse.Namespace) -> int:
    target_dir: Path = args.directory
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = target_dir / f"charles-{stamp}.db"
    _db(settings).backup_to(target, 0o640 if args.group_readable else 0o600)
    backups = sorted(target_dir.glob("charles-*.db"))
    for old in backups[: max(0, len(backups) - args.keep)]:
        old.unlink()
    print(f"Backup salvo em {target}")
    return 0


def cmd_check(settings: Settings, _: argparse.Namespace) -> int:
    """Diagnóstico de ponta a ponta: config, segredos, banco e cada fonte de dados."""
    try:
        container = build_container(settings)
    except ConfigError as exc:
        print(f"[FALHA] {exc}")
        return 1
    print("[ OK ] configuração e segredos carregados")
    print(f"[ OK ] banco em {settings.database.path} ({len(container.auth.list_tokens())} token(s) de API)")

    async def probe() -> int:
        failures = 0
        overview = await container.monitoring.overview()
        no_storage = settings.prometheus is None and not settings.demo.enabled
        for source in overview.sources:
            if no_storage and source.name in ("prometheus", "alertas"):
                print(f"[ -- ] {source.name}: não configurado (sem nó de storage) — métricas e alertas indisponíveis")
                continue
            failures += not source.ok
            print(f"[{' OK ' if source.ok else 'FALHA'}] {source.name} {source.detail}")
        for node in overview.nodes:
            state = {True: "online", False: "FORA DO AR", None: "sem dados"}[node.metrics.online]
            print(f"       nó {node.info.name:<10} {state}")
        net = await container.network.picture()
        for failed in net.failed_nodes:
            failures += 1
            print(f"[FALHA] agente do nó {failed} inacessível")
        storage = await container.storage.summary()
        for failed in storage.failed_sources:
            if no_storage and failed == "prometheus":
                continue
            failures += 1
            print(f"[FALHA] {failed} (armazenamento)")
        if container.notifications is not None:
            print(f"[ OK ] avisos no Telegram ativos (chat {settings.telegram.chat_id if settings.telegram else '?'})")
            print("       teste com: charles-admin telegram-test")
        await container.aclose()
        return failures

    failures = asyncio.run(probe())
    print("\nTudo certo." if failures == 0 else f"\n{failures} problema(s) encontrado(s).")
    return 0 if failures == 0 else 1


def cmd_telegram_chat_id(settings: Settings, _: argparse.Namespace) -> int:
    """Mostra quem mandou mensagem ao bot: é assim que se descobre o chat_id."""
    name = settings.telegram.token_secret if settings.telegram else "telegram-bot-token"
    token = SecretStore(settings.secrets_dir).read(name)

    async def run() -> list[ChatSeen]:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            return await TelegramNotifier(client, token, None).recent_chats()

    chats = asyncio.run(run())
    if not chats:
        print("Nenhuma mensagem recente. No celular, abra o seu bot no Telegram, mande /start e rode de novo.")
        return 1
    print("Conversas recentes com o bot (use o número em [telegram] chat_id):")
    for chat in chats:
        print(f"  chat_id = {chat.chat_id}   ({chat.name}; última mensagem: {chat.text!r})")
    return 0


def cmd_telegram_test(settings: Settings, _: argparse.Namespace) -> int:
    if settings.telegram is None:
        print("Configure [telegram] no core.toml primeiro (veja docs/DEPLOY.md).")
        return 1
    container = build_container(settings)
    if container.notifications is None:
        print("[telegram] está com enabled = false.")
        return 1
    notifications = container.notifications

    async def run() -> None:
        try:
            await notifications.send_test()
        finally:
            await container.aclose()

    asyncio.run(run())
    print("Mensagem de teste enviada. Confira o celular.")
    return 0


def _db(settings: Settings) -> Database:
    db = Database(settings.database.path)
    db.initialize()
    return db


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="charles-admin", description="Administração do Charles V1")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(
        name: str, handler: Callable[[Settings, argparse.Namespace], int], help_text: str
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(handler=handler)
        return p

    add("init-db", cmd_init_db, "cria/atualiza o banco de dados")
    for name, handler, text in [
        ("user-create", cmd_user_create, "cria o usuário do painel"),
        ("user-password", cmd_user_password, "troca a senha (encerra sessões)"),
        ("totp-enable", cmd_totp_enable, "ativa 2FA (código do celular)"),
        ("totp-disable", cmd_totp_disable, "desativa 2FA"),
        ("pin-set", cmd_pin_set, "define o PIN de desbloqueio da tela"),
        ("session-revoke", cmd_session_revoke, "encerra todas as sessões do usuário"),
    ]:
        p = add(name, handler, text)
        p.add_argument("username")
        p.add_argument("--password-stdin", action="store_true", help="lê o segredo da entrada padrão (automação)")

    p = add("token-create", cmd_token_create, "cria token de API (ex.: para o MCP do Claude)")
    p.add_argument("name")
    p.add_argument("--scopes", required=True, help="ex.: status:read,network:read,tasks:read,tasks:write")
    p.add_argument("--days", type=int, default=None, help="validade em dias (padrão: sem expiração)")
    p.add_argument("--raw", action="store_true", help="imprime só o token (para scripts)")
    add("token-list", cmd_token_list, "lista tokens")
    p = add("token-has", cmd_token_has, "confere se um token ativo tem os escopos (saída 0 = sim)")
    p.add_argument("name")
    p.add_argument("--scopes", required=True)
    p = add("token-revoke", cmd_token_revoke, "revoga um token")
    p.add_argument("name")
    add("session-list", cmd_session_list, "lista sessões ativas")
    p = add("audit", cmd_audit, "mostra o log de auditoria")
    p.add_argument("--limit", type=int, default=50)
    p = add("backup-db", cmd_backup_db, "cópia consistente do banco")
    p.add_argument("directory", type=Path)
    p.add_argument("--keep", type=int, default=7)
    p.add_argument(
        "--group-readable", action="store_true", help="permite leitura pelo grupo (usuário que puxa o backup)"
    )
    add("check", cmd_check, "diagnóstico completo da instalação")
    add("telegram-chat-id", cmd_telegram_chat_id, "descobre o chat_id (mande /start para o bot antes)")
    add("telegram-test", cmd_telegram_test, "envia uma mensagem de teste pelo Telegram")
    return parser


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(args.config)
        handler: Callable[[Settings, argparse.Namespace], int] = args.handler
        return handler(settings, args)
    except (ConfigError, DomainError, UpstreamUnavailableError) as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Hook do Claude Code que conta ao Charles o que cada agente está fazendo.

Roda na máquina dos agentes (NÃO nos Pis), chamado pelo próprio Claude Code a cada evento
(início, pedido, ação, pedido de permissão, fim...). Ele só RELATA: nunca aprova, nunca bloqueia
e nunca escreve nada na saída (o que um hook imprime pode virar contexto do Claude).

Configuração (no arquivo ~/.config/charles/hook.env, uma por linha, ou no ambiente):
  CHARLES_URL         endereço do Core, ex.: https://charles.home.arpa   (obrigatório)
  CHARLES_TOKEN_FILE  arquivo com o token de escopo agentes:report (padrão: ~/.config/charles/agentes.token)
  CHARLES_CA_FILE     certificado raiz do Caddy (tls internal), se o Core usar HTTPS próprio
  CHARLES_AGENTE      nome do agente (padrão: nome da pasta do worktree)

Teste a configuração com:  python3 charles_hook.py --teste
Guia completo: docs/AGENTES.md. Só biblioteca padrão do Python 3.9+.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TIMEOUT = 3.0
RESUMO = 300
DETALHE = 1500
_NOME_INVALIDO = re.compile(r"[^a-z0-9._-]+")
_EDICAO = {"Edit", "Write", "MultiEdit", "NotebookEdit", "Read"}


# ------------------------------------------------------------------ tradução (pura, testável)
def chave(sessao: str, ferramenta: str, entrada: Any) -> str:
    """Identifica UMA ação: o pedido de permissão e o resultado dela geram a mesma chave."""
    bruto = json.dumps([sessao, ferramenta, entrada], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(bruto.encode()).hexdigest()[:32]


def _rel(caminho: str, cwd: str) -> str:
    try:
        return os.path.relpath(caminho, cwd) if cwd and Path(caminho).is_absolute() else caminho
    except ValueError:  # pragma: no cover - outra unidade no Windows
        return caminho


def _corta(texto: Any, limite: int) -> str:
    s = str(texto or "")
    return s if len(s) <= limite else s[: limite - 1] + "…"


def descrever(ferramenta: str, entrada: Any, cwd: str) -> str:
    e = entrada if isinstance(entrada, dict) else {}
    if ferramenta == "Bash":
        return f"Bash: {' '.join(str(e.get('command', '')).split())}"
    if ferramenta in _EDICAO:
        return f"{ferramenta} {_rel(str(e.get('file_path') or e.get('notebook_path') or ''), cwd)}"
    if ferramenta in ("Grep", "Glob"):
        return f"{ferramenta}: {e.get('pattern', '')}"
    if ferramenta == "WebFetch":
        return f"WebFetch: {e.get('url', '')}"
    if ferramenta == "WebSearch":
        return f"WebSearch: {e.get('query', '')}"
    if ferramenta in ("Task", "Agent"):
        return f"Subagente: {e.get('description', '')}"
    return ferramenta


def detalhar(ferramenta: str, entrada: Any, cwd: str) -> str:
    e = entrada if isinstance(entrada, dict) else {}
    if ferramenta == "Bash":
        desc = f"  # {e['description']}" if e.get("description") else ""
        return f"{e.get('command', '')}{desc}"
    if ferramenta == "Edit":
        antes, depois = _corta(e.get("old_string"), 600), _corta(e.get("new_string"), 600)
        return f"{_rel(str(e.get('file_path', '')), cwd)}\n- {antes}\n+ {depois}"
    if ferramenta == "Write":
        return f"{_rel(str(e.get('file_path', '')), cwd)}\n{_corta(e.get('content'), 1200)}"
    return _corta(json.dumps(e, ensure_ascii=False, default=str), DETALHE)


def _antes_da_ferramenta(base: dict[str, Any], sessao: str, ferramenta: str, entrada: Any, cwd: str) -> dict[str, Any]:
    """PreToolUse: TodoWrite é o plano do agente; AskUserQuestion é uma pergunta para você."""
    if ferramenta == "TodoWrite" and isinstance(entrada, dict):
        todos = entrada.get("todos") or []
        plano = [
            {"texto": _corta(t.get("content", ""), 200), "estado": str(t.get("status", "pending"))[:20]}
            for t in todos[:30]
            if isinstance(t, dict) and t.get("content")
        ]
        return {**base, "tipo": "plano", "plano": plano}
    if ferramenta == "AskUserQuestion" and isinstance(entrada, dict):
        perguntas = [q for q in entrada.get("questions") or [] if isinstance(q, dict)]
        if perguntas:
            q = perguntas[0]
            opcoes = [str(o.get("label", "")) for o in q.get("options") or [] if isinstance(o, dict)]
            return {
                **base,
                "tipo": "pergunta",
                "resumo": _corta(q.get("question", ""), RESUMO),
                "opcoes": [_corta(o, 80) for o in opcoes if o][:8],
                "chave": chave(sessao, ferramenta, entrada),
            }
    return {**base, "tipo": "acao", "resumo": _corta(descrever(ferramenta, entrada, cwd), RESUMO)}


def traduzir(dados: dict[str, Any], agente: str, git: dict[str, str] | None = None) -> dict[str, Any] | None:
    """Converte o JSON que o Claude Code manda (stdin) no evento do Charles. None = ignorar."""
    evento = dados.get("hook_event_name")
    sessao = re.sub(r"[^A-Za-z0-9_-]", "", str(dados.get("session_id", "")))[:64] or "sem-sessao"
    cwd = str(dados.get("cwd", ""))
    ferramenta = str(dados.get("tool_name") or "")
    entrada = dados.get("tool_input")
    base: dict[str, Any] = {"agente": agente, "sessao": sessao}
    modo = dados.get("permission_mode")
    if isinstance(modo, str) and modo.isalpha():
        base["modo_permissao"] = modo
    if ferramenta:
        base["ferramenta"] = re.sub(r"[^A-Za-z0-9_.:-]", "", ferramenta)[:64] or None

    if evento == "SessionStart":
        return {**base, "tipo": "inicio", **(git or {})}
    if evento == "UserPromptSubmit":
        return {**base, "tipo": "pedido", "resumo": _corta(" ".join(str(dados.get("prompt", "")).split()), RESUMO)}
    if evento == "PreToolUse":
        return _antes_da_ferramenta(base, sessao, ferramenta, entrada, cwd)
    if evento in ("PermissionRequest", "PostToolUse", "PostToolUseFailure", "PermissionDenied"):
        tipo = {
            "PermissionRequest": "permissao",
            "PostToolUse": "acao_ok",
            "PostToolUseFailure": "acao_falhou",
            "PermissionDenied": "negada",
        }[evento]
        saida = {
            **base,
            "tipo": tipo,
            "resumo": _corta(descrever(ferramenta, entrada, cwd), RESUMO),
            "chave": chave(sessao, ferramenta, entrada),
        }
        if tipo == "permissao":
            saida["detalhe"] = _corta(detalhar(ferramenta, entrada, cwd), DETALHE)
        return saida
    if evento == "Notification":
        if dados.get("notification_type") == "permission_prompt":
            return None  # o PermissionRequest já virou decisão na fila
        return {**base, "tipo": "aviso", "resumo": _corta(dados.get("message", ""), RESUMO)}
    if evento == "Stop":
        return {**base, "tipo": "parado"}
    if evento == "SessionEnd":
        return {**base, "tipo": "fim"}
    return None


# ------------------------------------------------------------------ ambiente
def nome_do_agente(cwd: str, raiz: str | None) -> str:
    bruto = os.environ.get("CHARLES_AGENTE") or Path(raiz or cwd or "agente").name
    nome = _NOME_INVALIDO.sub("-", bruto.strip().lower()).strip("-._")[:40]
    return nome or "agente"


def info_git(cwd: str) -> dict[str, str]:
    def git(*args: str) -> str:
        try:
            out = subprocess.run(  # noqa: S603 - comando fixo, sem shell
                ["git", "-C", cwd, *args],  # noqa: S607 - o git do PATH do usuário, como o Claude Code usa
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        return out.stdout.strip() if out.returncode == 0 else ""

    info = {"worktree": git("rev-parse", "--show-toplevel"), "branch": git("rev-parse", "--abbrev-ref", "HEAD")}
    return {k: v for k, v in info.items() if v}


def _contexto_ssl(url: str) -> ssl.SSLContext | None:
    if not url.startswith("https://"):
        return None
    ca = os.environ.get("CHARLES_CA_FILE")
    return ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()


def validar_url(url: str) -> str:
    url = url.rstrip("/")
    local = re.match(r"^http://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", url)
    if not (url.startswith("https://") or local):
        raise ValueError("CHARLES_URL precisa ser https:// (http só para 127.0.0.1/localhost)")
    return url


def ler_token() -> str:
    arquivo = Path(os.environ.get("CHARLES_TOKEN_FILE") or Path.home() / ".config/charles/agentes.token")
    return arquivo.read_text(encoding="utf-8").strip()


def enviar(evento: dict[str, Any]) -> int:
    url = validar_url(os.environ.get("CHARLES_URL", ""))
    req = urllib.request.Request(  # noqa: S310 - esquema conferido em validar_url
        f"{url}/api/v1/agentes/eventos",
        data=json.dumps(evento, ensure_ascii=False).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {ler_token()}"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_contexto_ssl(url)) as resp:  # noqa: S310
        return int(resp.status)


def carregar_config(arquivo: Path | None = None) -> None:
    """Lê CHARLES_*=valor de ~/.config/charles/hook.env (se existir) sem sobrescrever o ambiente."""
    caminho = arquivo or Path(os.environ.get("CHARLES_HOOK_ENV") or Path.home() / ".config/charles/hook.env")
    try:
        linhas = caminho.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for linha in linhas:
        chave_env, sep, valor = linha.strip().partition("=")
        if sep and chave_env.startswith("CHARLES_") and chave_env.replace("_", "").isalnum():
            os.environ.setdefault(chave_env, valor.strip().strip("\"'"))


def principal(argv: list[str]) -> int:
    carregar_config()
    if "--teste" in argv:
        # Único modo que escreve na tela: para você conferir a configuração. Usa um agente à parte
        # ("teste-do-hook") para não mexer nas decisões de um agente de verdade.
        cwd = str(Path.cwd())
        nome = nome_do_agente(cwd, info_git(cwd).get("worktree"))
        evento = {"agente": "teste-do-hook", "sessao": "teste", "tipo": "aviso", "resumo": f"teste do hook ({nome})"}
        try:
            print(f"Os eventos desta pasta vão aparecer como o agente '{nome}'.")
            print(f"Enviando um teste... HTTP {enviar(evento)} (204 = funcionou)")
        except urllib.error.HTTPError as exc:
            dica = {401: "token inválido", 403: "o token precisa do escopo agentes:report"}.get(exc.code, "")
            print(f"O Core recusou: HTTP {exc.code} {dica}")
            return 1
        except (OSError, ValueError) as exc:
            print(f"Falhou: {exc}")
            return 1
        return 0
    try:
        dados = json.loads(sys.stdin.read() or "{}")
        if not isinstance(dados, dict):
            return 0
        cwd = str(dados.get("cwd") or Path.cwd())
        git = info_git(cwd)
        relato = traduzir(dados, nome_do_agente(cwd, git.get("worktree")), git)
        if relato is not None:
            enviar(relato)
    except Exception:  # noqa: S110 - o hook NUNCA pode atrapalhar o agente
        pass
    return 0  # sempre 0: código 2 bloquearia a ação do agente


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))

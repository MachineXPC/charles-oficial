#!/usr/bin/env python3
"""Hook do Claude Code que conta ao Charles o que cada agente está fazendo.

Roda na máquina dos agentes (NÃO nos Pis), chamado pelo próprio Claude Code a cada evento
(início, pedido, ação, pedido de permissão, fim...). Ele relata tudo ao Core e, em três momentos,
espera você na bancada do Charles:
  - pedido de permissão (PermissionRequest): aprovado/negado por você no painel, ou pelo modo
    (autônomo aprova o que é de risco normal; manual nega); sem resposta, cai no terminal;
  - pergunta (AskUserQuestion): a resposta que você escolher no painel vai para o agente;
  - fim da vez (Stop): mensagens que você mandou pelo chat fazem o agente continuar.
Fora disso, não escreve nada na saída (o que um hook imprime pode virar contexto do Claude).

Configuração (no arquivo ~/.config/charles/hook.env, uma por linha, ou no ambiente):
  CHARLES_URL         endereço do Core, ex.: https://charles.home.arpa   (obrigatório)
  CHARLES_TOKEN_FILE  arquivo com o token de escopo agentes:report (padrão: ~/.config/charles/agentes.token)
  CHARLES_CA_FILE     certificado raiz do Caddy (tls internal), se o Core usar HTTPS próprio
  CHARLES_AGENTE      nome do agente (padrão: nome da pasta do worktree)
  CHARLES_ESPERA      segundos esperando sua decisão na bancada (padrão 1800; 0 = só no terminal)
  CHARLES_ESPERA_CHAT segundos esperando uma mensagem sua quando o agente termina (padrão 0)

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
import time
import urllib.error
import urllib.parse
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


def _pedir(caminho: str, corpo: dict[str, Any] | None = None, timeout: float = TIMEOUT) -> tuple[int, Any]:
    """Uma chamada ao Core com o token do hook. Devolve (status HTTP, JSON da resposta ou None)."""
    url = validar_url(os.environ.get("CHARLES_URL", ""))
    req = urllib.request.Request(  # noqa: S310 - esquema conferido em validar_url
        f"{url}{caminho}",
        data=None if corpo is None else json.dumps(corpo, ensure_ascii=False).encode(),
        method="GET" if corpo is None else "POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {ler_token()}"},
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_contexto_ssl(url)) as resp:  # noqa: S310
        bruto = resp.read()
        return int(resp.status), (json.loads(bruto) if bruto else None)


def enviar(evento: dict[str, Any]) -> int:
    return _pedir("/api/v1/agentes/eventos", evento)[0]


# ------------------------------------------------------------------ etapa 2: esperar você
def _segundos(var: str, padrao: int) -> int:
    try:
        return max(0, int(os.environ.get(var, padrao)))
    except ValueError:
        return padrao


def esperar_decisao(agente: str, chave: str, limite: float, intervalo: float = 2.0) -> dict[str, Any] | None:
    """Consulta o Core até você decidir na bancada (ou o tempo acabar). None = sem decisão."""
    fim = time.monotonic() + limite
    caminho = f"/api/v1/agentes/decisoes/resposta?{urllib.parse.urlencode({'agente': agente, 'chave': chave})}"
    while time.monotonic() < fim:
        try:
            _, info = _pedir(caminho)
        except (OSError, ValueError):
            info = None  # Core fora do ar um instante: tenta de novo
        if isinstance(info, dict) and info.get("status") in ("aprovada", "negada", "expirada"):
            return info
        time.sleep(intervalo)
    return None


def saida_permissao(acao: str, info: dict[str, Any] | None) -> dict[str, Any] | None:
    """JSON que o Claude Code entende no PermissionRequest (None = deixa o terminal perguntar)."""
    if acao == "aprovar" or (info and info.get("status") == "aprovada"):
        return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    if acao == "negar" or (info and info.get("status") == "negada"):
        motivo = (info or {}).get("resposta") or "O Daniel negou pela bancada do Charles."
        return {
            "hookSpecificOutput": {
                "hookEventName": "PermissionRequest",
                "decision": {"behavior": "deny", "message": motivo},
            }
        }
    return None


def saida_pergunta(info: dict[str, Any] | None) -> dict[str, Any] | None:
    """AskUserQuestion respondida pela bancada: a ferramenta é recusada com a resposta como motivo,
    que é o que o Claude lê. (O Claude Code não tem um jeito de preencher a resposta por hook.)"""
    if not info or info.get("status") not in ("aprovada", "negada"):
        return None
    if info["status"] == "aprovada":
        motivo = f"O Daniel respondeu pela bancada do Charles: {info.get('resposta')}. Siga com essa resposta."
    else:
        motivo = "O Daniel dispensou a pergunta pela bancada do Charles. Decida você, com cuidado."
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": motivo,
        }
    }


def saida_mensagens(mensagens: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Stop com mensagens suas pendentes: o agente não para e continua a partir delas."""
    if not mensagens:
        return None
    linhas = "\n".join(f"- {m.get('texto', '')}" for m in mensagens)
    return {"decision": "block", "reason": f"Mensagem do Daniel pela bancada do Charles:\n{linhas}"}


def retirar_mensagens(agente: str, espera: float, intervalo: float = 3.0) -> list[dict[str, Any]]:
    fim = time.monotonic() + espera
    while True:
        try:
            _, corpo = _pedir("/api/v1/agentes/mensagens/retirar", {"agente": agente})
            msgs = corpo.get("mensagens", []) if isinstance(corpo, dict) else []
        except (OSError, ValueError):
            msgs = []
        if msgs or time.monotonic() >= fim:
            return msgs
        time.sleep(intervalo)


# ------------------------------------------------------------------ V3: PARAR (pausa cooperativa)
TIMEOUT_PAUSA = 1.5


def consultar_controle(agente: str, timeout: float = TIMEOUT_PAUSA) -> dict[str, Any] | None:
    """Pergunta ao Core se este agente está pausado. Core fora do ar ou lento = None (não trava)."""
    caminho = f"/api/v1/agentes/controle?{urllib.parse.urlencode({'agente': agente})}"
    try:
        _, info = _pedir(caminho, timeout=timeout)
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) else None


def saida_pausa(info: dict[str, Any] | None) -> dict[str, Any] | None:
    """PreToolUse com o agente pausado: a ferramenta é recusada e o Claude lê o motivo."""
    if not info or not info.get("pausado"):
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": str(info.get("mensagem") or "O Daniel pausou este agente pelo Charles."),
        }
    }


def esperar_retomada(agente: str, limite: float, intervalo: float = 3.0) -> bool:
    """No Stop de um agente pausado: espera o Daniel retomar (True) ou o tempo acabar (False)."""
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        time.sleep(intervalo)
        info = consultar_controle(agente)
        if info is not None and info.get("encerrar"):
            return False
        if info is not None and not info.get("pausado"):
            return True
    return False


def pausa(dados: dict[str, Any]) -> dict[str, Any] | None:
    """Modo --pausa: só a consulta rápida, sem relatar nada (o hook async do PreToolUse relata)."""
    cwd = str(dados.get("cwd") or Path.cwd())
    agente = nome_do_agente(cwd, info_git(cwd).get("worktree"))
    return saida_pausa(consultar_controle(agente))


def reagir(dados: dict[str, Any], relato: dict[str, Any]) -> dict[str, Any] | None:
    """Envia o relato e, nos eventos em que o Claude Code espera uma resposta, decide o que dizer."""
    _, corpo = _pedir("/api/v1/agentes/eventos", relato)
    tipo = relato["tipo"]
    agente = relato["agente"]
    espera = _segundos("CHARLES_ESPERA", 1800)
    if tipo == "permissao":
        acao = corpo.get("acao", "esperar") if isinstance(corpo, dict) else "esperar"
        info = esperar_decisao(agente, relato["chave"], espera) if acao == "esperar" and espera else None
        if acao == "negar" and isinstance(corpo, dict) and isinstance(corpo.get("motivo"), str):
            info = {"resposta": corpo["motivo"][:500]}  # regra do Daniel: o agente lê o motivo
        return saida_permissao(acao, info)
    if tipo == "pergunta" and espera:
        return saida_pergunta(esperar_decisao(agente, relato["chave"], espera))
    if tipo == "parado":
        controle = consultar_controle(agente)
        if controle is not None and controle.get("pausado"):
            # Pausado: fica parado. Se o Daniel retomar dentro do tempo, o agente continua sozinho.
            if controle.get("encerrar") or not esperar_retomada(agente, _segundos("CHARLES_ESPERA_PAUSA", 100)):
                return None
            return {"decision": "block", "reason": "O Daniel retomou pelo Charles. Continue de onde parou."}
        msgs = retirar_mensagens(agente, _segundos("CHARLES_ESPERA_CHAT", 0))
        if msgs:
            _pedir("/api/v1/agentes/eventos", {**relato, "tipo": "pedido", "resumo": "mensagem da bancada"})
        return saida_mensagens(msgs)
    return None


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
        if "--pausa" in argv:
            saida_p = pausa(dados)
            if saida_p is not None:
                sys.stdout.write(json.dumps(saida_p, ensure_ascii=False))
            return 0
        cwd = str(dados.get("cwd") or Path.cwd())
        git = info_git(cwd)
        relato = traduzir(dados, nome_do_agente(cwd, git.get("worktree")), git)
        if relato is not None:
            saida = reagir(dados, relato)
            if saida is not None:
                # A ÚNICA coisa que o hook imprime: a decisão no formato do Claude Code.
                sys.stdout.write(json.dumps(saida, ensure_ascii=False))
    except Exception:  # noqa: S110 - o hook NUNCA pode atrapalhar o agente
        pass
    return 0  # sempre 0: código 2 bloquearia a ação do agente


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))

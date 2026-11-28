"""Hook dos agentes (scripts/agentes/charles_hook.py): tradução dos eventos do Claude Code, contrato
com a API do Core e o comportamento de nunca atrapalhar o agente."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

import pytest

from charles_core.api.agentes import _evento
from charles_core.api.schemas import EventoAgenteRequest
from charles_core.application.agentes import AgentesService
from charles_core.application.barramento import Barramento
from charles_core.domain.agentes import Estado, StatusDecisao
from charles_core.infrastructure.agentes import SqliteAgentesRepository
from charles_core.infrastructure.db import Database

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "scripts" / "agentes" / "charles_hook.py"


@pytest.fixture(scope="module")
def hook() -> ModuleType:
    spec = importlib.util.spec_from_file_location("charles_hook", HOOK)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def payload(evento: str, **kw: Any) -> dict[str, Any]:
    base = {
        "session_id": "sess-1",
        "transcript_path": "/tmp/t.jsonl",
        "cwd": "/srv/agentes/web-hud",
        "permission_mode": "default",
        "hook_event_name": evento,
    }
    base.update(kw)
    return base


BASH = {"command": "git push origin feat/x", "description": "envia a branch"}


def test_permissao_e_resultado_tem_a_mesma_chave(hook: ModuleType) -> None:
    pedido = hook.traduzir(payload("PermissionRequest", tool_name="Bash", tool_input=BASH), "web-hud")
    feito = hook.traduzir(payload("PostToolUse", tool_name="Bash", tool_input=BASH, tool_response={}), "web-hud")
    assert pedido["tipo"] == "permissao" and feito["tipo"] == "acao_ok"
    assert pedido["chave"] == feito["chave"]
    assert pedido["resumo"] == "Bash: git push origin feat/x"
    assert pedido["detalhe"] == "git push origin feat/x  # envia a branch"
    outra = hook.traduzir(payload("PermissionRequest", tool_name="Bash", tool_input={"command": "ls"}), "web-hud")
    assert outra["chave"] != pedido["chave"]


def test_todowrite_vira_plano_e_askuserquestion_vira_pergunta(hook: ModuleType) -> None:
    todos = {
        "todos": [
            {"content": "Ler docs", "status": "completed", "activeForm": "Lendo"},
            {"content": "Escrever", "status": "in_progress", "activeForm": "Escrevendo"},
        ]
    }
    plano = hook.traduzir(payload("PreToolUse", tool_name="TodoWrite", tool_input=todos), "web-hud")
    assert plano["tipo"] == "plano" and [p["estado"] for p in plano["plano"]] == ["completed", "in_progress"]
    pergunta = {
        "questions": [
            {"question": "Caddy ou nginx?", "options": [{"label": "Caddy"}, {"label": "nginx"}], "header": "Proxy"}
        ]
    }
    ev = hook.traduzir(payload("PreToolUse", tool_name="AskUserQuestion", tool_input=pergunta), "docs")
    assert ev["tipo"] == "pergunta" and ev["opcoes"] == ["Caddy", "nginx"] and ev["resumo"] == "Caddy ou nginx?"


def test_caminhos_ficam_relativos_ao_worktree(hook: ModuleType) -> None:
    ev = hook.traduzir(
        payload("PreToolUse", tool_name="Edit", tool_input={"file_path": "/srv/agentes/web-hud/web/js/app.js"}), "x"
    )
    assert ev["resumo"] == "Edit web/js/app.js"


def test_eventos_ignorados(hook: ModuleType) -> None:
    assert hook.traduzir(payload("Notification", notification_type="permission_prompt", message="x"), "a") is None
    assert hook.traduzir(payload("PreCompact"), "a") is None
    assert hook.traduzir(payload("Inventado"), "a") is None


def test_nome_do_agente(hook: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CHARLES_AGENTE", raising=False)
    assert hook.nome_do_agente("/x/y", "/srv/wt/Web HUD!") == "web-hud"
    monkeypatch.setenv("CHARLES_AGENTE", "refactor-api")
    assert hook.nome_do_agente("/x", None) == "refactor-api"


def test_url_sem_https_so_local(hook: ModuleType) -> None:
    assert hook.validar_url("https://charles.home.arpa/") == "https://charles.home.arpa"
    assert hook.validar_url("http://127.0.0.1:8700") == "http://127.0.0.1:8700"
    with pytest.raises(ValueError):
        hook.validar_url("http://charles.home.arpa")


def test_config_do_arquivo_nao_sobrescreve_o_ambiente(
    hook: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arq = tmp_path / "hook.env"
    arq.write_text('# comentário\nCHARLES_URL="https://charles.home.arpa"\nCHARLES_AGENTE=do-arquivo\nPATH=/mal\n')
    monkeypatch.delenv("CHARLES_URL", raising=False)
    monkeypatch.setenv("CHARLES_AGENTE", "do-ambiente")
    hook.carregar_config(arq)
    import os

    assert os.environ["CHARLES_URL"] == "https://charles.home.arpa"
    assert os.environ["CHARLES_AGENTE"] == "do-ambiente"
    assert os.environ["PATH"] != "/mal"  # só chaves CHARLES_*


def test_contrato_com_o_core(hook: ModuleType, tmp_path: Path) -> None:
    """Tudo o que o hook manda passa na validação da API e produz o efeito esperado no serviço."""
    db = Database(tmp_path / "c.db")
    db.initialize()
    svc = AgentesService(SqliteAgentesRepository(db), _Relogio(), Barramento())
    git = {"worktree": "/srv/agentes/web-hud", "branch": "agent/web-hud"}
    sequencia = [
        payload("SessionStart", source="startup"),
        payload("UserPromptSubmit", prompt="faça o painel com TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123"),
        payload("PreToolUse", tool_name="TodoWrite", tool_input={"todos": [{"content": "a", "status": "in_progress"}]}),
        payload("PreToolUse", tool_name="Bash", tool_input=BASH),
        payload("PermissionRequest", tool_name="Bash", tool_input=BASH),
    ]
    for dados in sequencia:
        ev = hook.traduzir(dados, "web-hud", git if dados["hook_event_name"] == "SessionStart" else None)
        svc.registrar(_evento(EventoAgenteRequest.model_validate(ev)))
    painel = svc.painel()
    assert painel.agentes[0].estado is Estado.AGUARDANDO and painel.agentes[0].agente.branch == "agent/web-hud"
    assert "ghp_" not in (painel.agentes[0].agente.ultima_acao or "")
    ev = hook.traduzir(payload("PostToolUse", tool_name="Bash", tool_input=BASH), "web-hud")
    svc.registrar(_evento(EventoAgenteRequest.model_validate(ev)))
    assert svc.resolvidas()[0].status is StatusDecisao.APROVADA


class _Relogio:
    def now(self) -> Any:
        from datetime import UTC, datetime

        return datetime(2026, 11, 27, 12, tzinfo=UTC)


# ------------------------------------------------------------------ ponta a ponta (script de verdade)
class _Coletor(BaseHTTPRequestHandler):
    recebidos: ClassVar[list[tuple[str, dict[str, Any]]]] = []

    def do_POST(self) -> None:
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Coletor.recebidos.append((self.headers["Authorization"], corpo))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture
def servidor() -> Iterator[str]:
    _Coletor.recebidos = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Coletor)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _rodar(stdin: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(HOOK)], input=stdin, capture_output=True, text=True, env=env, timeout=20, check=False
    )


def test_script_envia_e_nao_imprime_nada(servidor: str, tmp_path: Path) -> None:
    token = tmp_path / "agentes.token"
    token.write_text("charles_tok_teste\n")
    env = {
        "CHARLES_URL": servidor,
        "CHARLES_TOKEN_FILE": str(token),
        "CHARLES_AGENTE": "web-hud",
        "PATH": "/usr/bin:/bin",
        "CHARLES_HOOK_ENV": "/nao/existe",
    }
    r = _rodar(json.dumps(payload("UserPromptSubmit", prompt="oi", cwd=str(tmp_path))), env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    [(auth, corpo)] = _Coletor.recebidos
    assert auth == "Bearer charles_tok_teste"
    assert corpo["tipo"] == "pedido" and corpo["agente"] == "web-hud" and corpo["resumo"] == "oi"


@pytest.mark.parametrize("stdin", ["isto não é json", "[]", json.dumps(payload("Stop"))])
def test_script_nunca_atrapalha_o_agente(stdin: str, tmp_path: Path) -> None:
    # Core fora do ar, entrada estranha, sem token: sai com 0 e calado (2 bloquearia o agente).
    env = {
        "CHARLES_URL": "http://127.0.0.1:9",
        "CHARLES_TOKEN_FILE": str(tmp_path / "nao-existe"),
        "PATH": "/usr/bin:/bin",
        "CHARLES_HOOK_ENV": "/nao/existe",
    }
    r = _rodar(stdin, env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""


# ------------------------------------------------------------------ etapa 2: esperar a bancada
def test_saidas_no_formato_do_claude_code(hook: ModuleType) -> None:
    allow = hook.saida_permissao("esperar", {"status": "aprovada"})
    assert allow == {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    assert hook.saida_permissao("aprovar", None) == allow  # modo autônomo
    deny = hook.saida_permissao("negar", {"status": "negada", "resposta": "Modo manual"})
    assert deny["hookSpecificOutput"]["decision"] == {"behavior": "deny", "message": "Modo manual"}
    assert hook.saida_permissao("esperar", None) is None  # sem decisão: o terminal pergunta
    assert hook.saida_permissao("esperar", {"status": "expirada"}) is None
    resp = hook.saida_pergunta({"status": "aprovada", "resposta": "Caddy"})
    assert resp["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "Caddy" in resp["hookSpecificOutput"]["permissionDecisionReason"]
    assert hook.saida_mensagens([]) is None
    bloco = hook.saida_mensagens([{"texto": "rode os testes"}])
    assert bloco["decision"] == "block" and "rode os testes" in bloco["reason"]


def test_regra_do_daniel_nega_com_o_motivo(hook: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """V3: o Core responde "negar" + motivo quando uma regra ensinada casa; o agente lê o motivo."""
    corpo = {"acao": "negar", "modo": "copiloto", "motivo": "Regra do Daniel #1: nunca force push"}
    monkeypatch.setattr(hook, "_pedir", lambda _caminho, _dados: (200, corpo))
    relato = {"tipo": "permissao", "agente": "api", "chave": "a" * 32}
    saida = hook.reagir({}, relato)
    assert saida["hookSpecificOutput"]["decision"] == {
        "behavior": "deny",
        "message": "Regra do Daniel #1: nunca force push",
    }


class _CoreFalso(BaseHTTPRequestHandler):
    """Faz o papel do Core: o pedido fica pendente e é aprovado na 2ª consulta (você clicou)."""

    consultas = 0
    mensagens: ClassVar[list[dict[str, Any]]] = []

    def _json(self, corpo: Any, status: int = 200) -> None:
        bruto = json.dumps(corpo).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)

    def do_POST(self) -> None:
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.endswith("/mensagens/retirar"):
            msgs, _CoreFalso.mensagens = _CoreFalso.mensagens, []
            self._json({"mensagens": msgs})
        elif corpo.get("tipo") in ("permissao", "pergunta"):
            self._json({"acao": "esperar", "modo": "copiloto"})
        else:
            self.send_response(204)
            self.end_headers()

    def do_GET(self) -> None:
        _CoreFalso.consultas += 1
        if _CoreFalso.consultas < 2:
            self._json({"status": "pendente"})
        else:
            self._json({"status": "aprovada", "resolvida_por": "painel (daniel)", "resposta": "Caddy"})

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture
def core_falso(tmp_path: Path) -> Iterator[dict[str, str]]:
    _CoreFalso.consultas = 0
    _CoreFalso.mensagens = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _CoreFalso)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    token = tmp_path / "t"
    token.write_text("charles_tok_teste")
    yield {
        "CHARLES_URL": f"http://127.0.0.1:{srv.server_address[1]}",
        "CHARLES_TOKEN_FILE": str(token),
        "CHARLES_AGENTE": "web-hud",
        "CHARLES_HOOK_ENV": "/nao/existe",
        "CHARLES_ESPERA": "20",
        "PATH": "/usr/bin:/bin",
    }
    srv.shutdown()


def test_script_espera_a_bancada_e_devolve_a_decisao(core_falso: dict[str, str]) -> None:
    r = _rodar(json.dumps(payload("PermissionRequest", tool_name="Bash", tool_input=BASH)), core_falso)
    assert r.returncode == 0 and r.stderr == ""
    assert json.loads(r.stdout) == {
        "hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}
    }
    pergunta = {"questions": [{"question": "Caddy ou nginx?", "options": [{"label": "Caddy"}, {"label": "nginx"}]}]}
    _CoreFalso.consultas = 0
    r = _rodar(json.dumps(payload("PreToolUse", tool_name="AskUserQuestion", tool_input=pergunta)), core_falso)
    assert "Caddy" in json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"]


def test_sem_espera_o_terminal_continua_perguntando(core_falso: dict[str, str]) -> None:
    r = _rodar(
        json.dumps(payload("PermissionRequest", tool_name="Bash", tool_input=BASH)),
        {**core_falso, "CHARLES_ESPERA": "0"},
    )
    assert r.returncode == 0 and r.stdout == ""


def test_mensagem_do_chat_faz_o_agente_continuar(core_falso: dict[str, str]) -> None:
    _CoreFalso.mensagens = [{"texto": "agora rode os testes"}]
    r = _rodar(json.dumps(payload("Stop", stop_hook_active=False)), core_falso)
    saida = json.loads(r.stdout)
    assert saida["decision"] == "block" and "agora rode os testes" in saida["reason"]
    r = _rodar(json.dumps(payload("Stop", stop_hook_active=True)), core_falso)  # já entregue: para
    assert r.stdout == ""


# ------------------------------------------------------------------ V3: PARAR (pausa cooperativa)
def test_saida_pausa_no_formato_do_pretooluse(hook: ModuleType) -> None:
    assert hook.saida_pausa(None) is None
    assert hook.saida_pausa({"pausado": False}) is None
    nega = hook.saida_pausa({"pausado": True, "mensagem": "O Daniel pausou."})
    assert nega == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "O Daniel pausou.",
        }
    }


class _CorePausa(BaseHTTPRequestHandler):
    """Core que responde só a consulta de pausa; depois de `retomar_apos` consultas, libera."""

    consultas = 0
    retomar_apos = 10**6
    caminhos: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        _CorePausa.caminhos.append(self.path)
        _CorePausa.consultas += 1
        pausado = _CorePausa.consultas < _CorePausa.retomar_apos
        bruto = json.dumps({"pausado": pausado, "encerrar": False, "mensagem": "pausado pelo Daniel"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture
def core_pausa(tmp_path: Path) -> Iterator[dict[str, str]]:
    _CorePausa.consultas = 0
    _CorePausa.retomar_apos = 10**6
    _CorePausa.caminhos = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _CorePausa)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    token = tmp_path / "t"
    token.write_text("charles_tok_teste")
    yield {
        "CHARLES_URL": f"http://127.0.0.1:{srv.server_address[1]}",
        "CHARLES_TOKEN_FILE": str(token),
        "CHARLES_AGENTE": "web-hud",
        "CHARLES_HOOK_ENV": "/nao/existe",
        "PATH": "/usr/bin:/bin",
    }
    srv.shutdown()


def _rodar_pausa(stdin: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(HOOK), "--pausa"],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
        check=False,
    )


def test_pausa_recusa_a_proxima_ferramenta(core_pausa: dict[str, str]) -> None:
    r = _rodar_pausa(json.dumps(payload("PreToolUse", tool_name="Bash", tool_input=BASH)), core_pausa)
    assert r.returncode == 0 and r.stderr == ""
    saida = json.loads(r.stdout)["hookSpecificOutput"]
    assert saida["permissionDecision"] == "deny" and saida["permissionDecisionReason"] == "pausado pelo Daniel"
    assert _CorePausa.caminhos == ["/api/v1/agentes/controle?agente=web-hud"]  # só consulta, não relata


def test_pausa_com_core_fora_do_ar_nao_trava_o_agente(tmp_path: Path) -> None:
    env = {
        "CHARLES_URL": "http://127.0.0.1:9",
        "CHARLES_TOKEN_FILE": str(tmp_path / "t"),
        "CHARLES_AGENTE": "web-hud",
        "CHARLES_HOOK_ENV": "/nao/existe",
        "PATH": "/usr/bin:/bin",
    }
    (tmp_path / "t").write_text("x")
    r = _rodar_pausa(json.dumps(payload("PreToolUse", tool_name="Bash", tool_input=BASH)), env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""


def test_stop_pausado_espera_e_continua_quando_retomar(core_pausa: dict[str, str]) -> None:
    _CorePausa.retomar_apos = 2  # 1ª consulta: pausado; 2ª: o Daniel retomou
    r = subprocess.run(
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps(payload("Stop", stop_hook_active=False)),
        capture_output=True,
        text=True,
        env={**core_pausa, "CHARLES_ESPERA_PAUSA": "15"},
        timeout=30,
        check=False,
    )
    saida = json.loads(r.stdout)
    assert saida["decision"] == "block" and "retomou" in saida["reason"]


def test_stop_pausado_sem_retomar_deixa_parar(core_pausa: dict[str, str]) -> None:
    r = subprocess.run(
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps(payload("Stop", stop_hook_active=False)),
        capture_output=True,
        text=True,
        env={**core_pausa, "CHARLES_ESPERA_PAUSA": "0"},
        timeout=30,
        check=False,
    )
    assert r.returncode == 0 and r.stdout == ""

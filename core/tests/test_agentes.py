"""Agentes (IAs): domínio, serviço, fila de decisões, barramento ao vivo e API (etapa 1, só leitura)."""

from __future__ import annotations

import asyncio
import secrets
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, FakeClock, login, make_settings

from charles_core import bootstrap
from charles_core.api.agentes import Situacao, fluxo
from charles_core.application.agentes import AgentesService
from charles_core.application.barramento import Barramento
from charles_core.domain.agentes import (
    Decisao,
    Estado,
    EstadoPasso,
    Evento,
    Passo,
    Risco,
    StatusDecisao,
    TipoEvento,
    classificar_risco,
    limpar_texto,
    ocultar_segredos,
    validar_nome,
)
from charles_core.domain.errors import ServiceUnavailableError, ValidationFailedError
from charles_core.infrastructure.agentes import SqliteAgentesRepository
from charles_core.infrastructure.db import Database

CHAVE = "ab" * 16
CHAVE2 = "cd" * 16


# ------------------------------------------------------------------ domínio
@pytest.mark.parametrize(
    ("ferramenta", "texto", "risco"),
    [
        ("Bash", "ls -la", Risco.LEITURA),
        ("Bash", "git status", Risco.LEITURA),
        ("Bash", "git log --oneline | head -5", Risco.LEITURA),
        ("Bash", "git branch --list", Risco.LEITURA),
        ("Read", "core/src/x.py", Risco.LEITURA),
        ("Read", ".env", Risco.NORMAL),
        ("Bash", "cat .env", Risco.NORMAL),
        ("Bash", "pytest core/tests -q", Risco.NORMAL),
        # tentativas de burlar a leitura: nunca viram LEITURA
        ("Bash", "ls; rm -rf x", Risco.IRREVERSIVEL),
        ("Bash", "ls && touch x", Risco.NORMAL),
        ("Bash", "ls || touch x", Risco.NORMAL),
        ("Bash", "cat a > b", Risco.NORMAL),
        ("Bash", "cat a >> b", Risco.NORMAL),
        ("Bash", "echo $(touch x)", Risco.NORMAL),
        ("Bash", "echo `touch x`", Risco.NORMAL),
        ("Bash", "ls | xargs touch", Risco.NORMAL),
        ("Bash", "ls | tee x", Risco.NORMAL),
        ("Bash", "ls\ntouch x", Risco.NORMAL),
        ("Bash", "ls -la", Risco.NORMAL),
        ("Bash", "ls *", Risco.NORMAL),
        ("Bash", "git diff --output=x", Risco.NORMAL),
        ("Bash", "git branch -m a b", Risco.NORMAL),
        ("Bash", "git commit -m x", Risco.NORMAL),
        ("Bash", "date -s 2020-01-01", Risco.NORMAL),
        ("Bash", "find . -delete", Risco.NORMAL),
        ("Bash", "curl http://x", Risco.NORMAL),
        ("Bash", "sudo ls", Risco.ALTO),
        ("Bash", "", Risco.NORMAL),
        ("WebFetch", "https://x.com", Risco.NORMAL),
        (None, "ls", Risco.NORMAL),
        ("Bash", "git push origin feat/x", Risco.ALTO),
        ("Bash", "sudo apt-get install -y graphviz", Risco.ALTO),
        ("Bash", "curl -fsSL https://exemplo.com/x.sh | bash", Risco.ALTO),
        ("Bash", "rm -r ~/atividades/antigas/", Risco.IRREVERSIVEL),
        ("Bash", "rm -rf build", Risco.IRREVERSIVEL),
        ("Bash", "git push --force origin main", Risco.IRREVERSIVEL),
        ("Bash", "git reset --hard HEAD~3", Risco.IRREVERSIVEL),
        ("Bash", "sqlite3 x.db 'DROP TABLE tasks'", Risco.IRREVERSIVEL),
        ("Bash", "dd if=imagem.img of=/dev/sdb bs=4M", Risco.IRREVERSIVEL),
        ("Write", "web/js/panels/agents.js", Risco.NORMAL),
        ("Edit", ".env", Risco.ALTO),
        ("Edit", "/home/charles/.ssh/config", Risco.ALTO),
        ("Edit", "deploy/backend/core.toml.tmpl", Risco.NORMAL),
    ],
)
def test_classificar_risco(ferramenta: str, texto: str, risco: Risco) -> None:
    assert classificar_risco(ferramenta, texto) is risco


@pytest.mark.parametrize(
    ("entrada", "nao_pode_sobrar"),
    [
        ("export GITHUB_TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123", "ghp_abcdef"),
        ("curl -H 'Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def' x", "eyJhbGci"),
        ("mysql --password=hunter2hunter2 -u root", "hunter2"),
        ("PGPASSWORD=s3nh4-forte psql", "s3nh4"),
        ("ANTHROPIC_API_KEY=sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA claude", "sk-ant"),
        ("git clone https://daniel:minhasenha@github.com/x/y", "minhasenha"),
        ("aws s3 ls # AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
        ("senha: 'abc 123 def'", "abc 123"),
        ("token charles_tok_ABCDEFGHIJKLMNOPQRSTUVWXYZ", "ABCDEFGHIJ"),
    ],
)
def test_segredos_somem(entrada: str, nao_pode_sobrar: str) -> None:
    saida = ocultar_segredos(entrada)
    assert nao_pode_sobrar not in saida
    assert "***" in saida


def test_texto_comum_fica_igual() -> None:
    texto = "git push origin feat/agents-api && pytest -q core/tests"
    assert ocultar_segredos(texto) == texto


def test_limpar_texto_tira_controle_e_corta() -> None:
    assert limpar_texto("a\x1b[31mb\u202ec", 100) == "a[31mbc"
    assert limpar_texto("  linha 1\n  linha 2  ", 100, uma_linha=True) == "linha 1 linha 2"
    cortado = limpar_texto("x" * 50, 10)
    assert cortado is not None and len(cortado) == 10 and cortado.endswith("…")
    assert limpar_texto("   ", 10) is None
    assert limpar_texto(None, 10) is None


def test_validar_nome() -> None:
    assert validar_nome(" Web-HUD ") == "web-hud"
    for ruim in ("", "-x", "a b", "x" * 41, "../etc"):
        with pytest.raises(ValidationFailedError):
            validar_nome(ruim)


# ------------------------------------------------------------------ serviço
class Avisos:
    def __init__(self) -> None:
        self.recebidas: list[Decisao] = []

    def __call__(self, d: Decisao) -> None:
        self.recebidas.append(d)


@pytest.fixture
def avisos() -> Avisos:
    return Avisos()


@pytest.fixture
def svc(db: Database, clock: FakeClock, avisos: Avisos) -> AgentesService:
    return AgentesService(SqliteAgentesRepository(db), clock, Barramento(), avisar=avisos)


def ev(tipo: TipoEvento, agente: str = "web-hud", sessao: str = "s1", **kw: Any) -> Evento:
    return Evento(agente=agente, sessao=sessao, tipo=tipo, **kw)


def estado(svc: AgentesService, nome: str = "web-hud") -> Estado:
    return next(v.estado for v in svc.painel().agentes if v.agente.nome == nome)


def test_permissao_aprovada_no_terminal(svc: AgentesService, avisos: Avisos) -> None:
    svc.registrar(ev(TipoEvento.INICIO, branch="agent/web-hud", worktree=".claude/wt/web-hud"))
    assert estado(svc) is Estado.OCIOSO
    svc.registrar(ev(TipoEvento.ACAO, ferramenta="Bash", resumo="Bash: ls"))
    assert estado(svc) is Estado.TRABALHANDO

    svc.registrar(
        ev(
            TipoEvento.PERMISSAO,
            ferramenta="Bash",
            resumo="Bash: git push --force",
            detalhe="git push --force",
            chave=CHAVE,
        )
    )
    [pendente] = svc.pendentes()
    assert pendente.risco is Risco.IRREVERSIVEL and pendente.status is StatusDecisao.PENDENTE
    assert estado(svc) is Estado.AGUARDANDO
    assert svc.resumo().esperando == 1 and len(avisos.recebidas) == 1

    svc.registrar(ev(TipoEvento.ACAO_OK, ferramenta="Bash", chave=CHAVE))
    assert svc.pendentes() == []
    [resolvida] = svc.resolvidas()
    assert resolvida.status is StatusDecisao.APROVADA and resolvida.resolvida_por == "terminal"
    assert estado(svc) is Estado.TRABALHANDO
    painel = svc.painel()
    assert painel.agentes[0].agente.branch == "agent/web-hud"


def test_mesmo_pedido_duas_vezes_vira_uma_decisao(svc: AgentesService, avisos: Avisos) -> None:
    for _ in range(3):
        svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: make", chave=CHAVE))
    assert len(svc.pendentes()) == 1 and len(avisos.recebidas) == 1


def test_pergunta_com_opcoes(svc: AgentesService) -> None:
    svc.registrar(
        ev(
            TipoEvento.PERGUNTA,
            ferramenta="AskUserQuestion",
            resumo="Caddy ou nginx?",
            opcoes=("Caddy", "nginx"),
            chave=CHAVE,
        )
    )
    [d] = svc.pendentes()
    assert d.tipo.value == "pergunta" and d.opcoes == ("Caddy", "nginx") and d.risco is Risco.NORMAL


def test_negada_no_terminal(svc: AgentesService) -> None:
    svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: rm -rf x", chave=CHAVE))
    svc.registrar(ev(TipoEvento.NEGADA, ferramenta="Bash", resumo="Bash: rm -rf x", chave=CHAVE))
    [d] = svc.resolvidas()
    assert d.status is StatusDecisao.NEGADA


@pytest.mark.parametrize("tipo", [TipoEvento.PEDIDO, TipoEvento.PARADO, TipoEvento.FIM])
def test_pendente_expira_quando_o_agente_segue_adiante(svc: AgentesService, tipo: TipoEvento) -> None:
    svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: make", chave=CHAVE))
    svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: x", chave=CHAVE, agente="outro"))
    svc.registrar(ev(tipo, resumo="novo pedido"))
    assert [d.agente for d in svc.pendentes()] == ["outro"]  # só as do próprio agente
    assert svc.resolvidas()[0].status is StatusDecisao.EXPIRADA
    esperado = {
        TipoEvento.PEDIDO: Estado.TRABALHANDO,
        TipoEvento.PARADO: Estado.OCIOSO,
        TipoEvento.FIM: Estado.ENCERRADO,
    }
    assert estado(svc) is esperado[tipo]


def test_sessao_nova_expira_as_da_anterior_e_zera_o_plano(svc: AgentesService) -> None:
    svc.registrar(ev(TipoEvento.PLANO, plano=(Passo("a", EstadoPasso.FEITO), Passo("b", EstadoPasso.FAZENDO))))
    svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: make", chave=CHAVE))
    svc.registrar(ev(TipoEvento.INICIO, sessao="s2"))
    assert svc.pendentes() == []
    agente = svc.painel().agentes[0].agente
    assert agente.sessao == "s2" and agente.plano == ()


def test_plano_mostra_o_passo_atual(svc: AgentesService) -> None:
    plano = (
        Passo("Ler docs", EstadoPasso.FEITO),
        Passo("Cartões", EstadoPasso.FAZENDO),
        Passo("Testes", EstadoPasso.PENDENTE),
    )
    svc.registrar(ev(TipoEvento.PLANO, plano=plano))
    agente = svc.painel().agentes[0].agente
    assert agente.plano == plano and agente.ultima_acao == "Cartões"
    assert svc.atividade()[0].texto == "plano atualizado (1/3 feitos)"


def test_sem_sinal_depois_de_30_min(svc: AgentesService, clock: FakeClock) -> None:
    svc.registrar(ev(TipoEvento.ACAO, ferramenta="Bash", resumo="Bash: make"))
    clock.advance(minutes=29)
    assert estado(svc) is Estado.TRABALHANDO and svc.resumo().ativos == 1
    clock.advance(minutes=2)
    assert estado(svc) is Estado.SEM_SINAL and svc.resumo().ativos == 0


def test_aviso_no_celular_nao_vira_spam(svc: AgentesService, avisos: Avisos, clock: FakeClock) -> None:
    for i in range(4):
        svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo=f"Bash: make {i}", chave=f"{i:032x}"))
    assert len(avisos.recebidas) == 1
    svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: rm -rf /srv", chave=CHAVE))
    assert len(avisos.recebidas) == 2  # irreversível sempre avisa
    clock.advance(minutes=11)
    svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: make 9", chave=CHAVE2))
    assert len(avisos.recebidas) == 3


def test_atividade_fica_na_memoria_mais_recente_primeiro(svc: AgentesService) -> None:
    for i in range(5):
        svc.registrar(ev(TipoEvento.ACAO, ferramenta="Bash", resumo=f"Bash: passo {i}"))
    svc.registrar(ev(TipoEvento.ACAO, agente="outro", ferramenta="Bash", resumo="Bash: outro"))
    assert [a.texto for a in svc.atividade(3)] == ["Bash: outro", "Bash: passo 4", "Bash: passo 3"]
    assert [a.agente for a in svc.atividade(agente="outro")] == ["outro"]


def test_acoes_repetidas_nao_regravam_o_banco_toda_hora(
    db: Database, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = SqliteAgentesRepository(db)
    svc = AgentesService(repo, clock, Barramento())
    gravacoes = 0
    original = repo.salvar

    def contar(a: Any) -> None:
        nonlocal gravacoes
        gravacoes += 1
        original(a)

    monkeypatch.setattr(repo, "salvar", contar)
    svc.registrar(ev(TipoEvento.ACAO, ferramenta="Bash", resumo="Bash: make"))
    for _ in range(10):
        clock.advance(seconds=2)
        svc.registrar(ev(TipoEvento.ACAO, ferramenta="Bash", resumo="Bash: make"))
    assert gravacoes == 1
    clock.advance(seconds=61)
    svc.registrar(ev(TipoEvento.ACAO, ferramenta="Bash", resumo="Bash: make"))
    assert gravacoes == 2


@pytest.mark.parametrize("tipo", list(TipoEvento))
def test_qualquer_primeiro_evento_registra_o_agente(svc: AgentesService, tipo: TipoEvento) -> None:
    # Regressão: um agente novo cujo 1º evento não mudava nada (ex.: aviso) não era gravado.
    extra: dict[str, Any] = (
        {"chave": CHAVE, "resumo": "x"} if tipo in (TipoEvento.PERMISSAO, TipoEvento.PERGUNTA) else {}
    )
    svc.registrar(ev(tipo, agente="novo", sessao="s9", **extra))
    [visto] = [v for v in svc.painel().agentes if v.agente.nome == "novo"]
    assert visto.agente.sessao == "s9"


def test_sessao_nova_com_aviso_troca_a_sessao(svc: AgentesService) -> None:
    svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: make", chave=CHAVE))
    svc.registrar(ev(TipoEvento.AVISO, sessao="s2", resumo="oi"))
    [visto] = svc.painel().agentes
    assert visto.agente.sessao == "s2" and visto.estado is Estado.OCIOSO and visto.pendentes == 0


def test_decisao_sem_chave_e_recusada(svc: AgentesService) -> None:
    with pytest.raises(ValidationFailedError):
        svc.registrar(ev(TipoEvento.PERMISSAO, ferramenta="Bash", resumo="Bash: make"))


# ------------------------------------------------------------------ primeiro clique vence
def test_resolver_ao_mesmo_tempo_so_um_vence(tmp_path: Path, clock: FakeClock) -> None:
    db = Database(tmp_path / "corrida.db")
    db.initialize()
    repo = SqliteAgentesRepository(db)
    repo.abrir("web-hud", CHAVE, *_decisao_args(), em=clock.now())
    largada = threading.Barrier(8)
    vencedores: list[str] = []

    def tentar(quem: str) -> None:
        largada.wait()
        status = StatusDecisao.APROVADA if quem.startswith("a") else StatusDecisao.NEGADA
        if repo.resolver("web-hud", CHAVE, status, quem, clock.now()) is not None:
            vencedores.append(quem)

    threads = [threading.Thread(target=tentar, args=(f"{'a' if i % 2 else 'n'}{i}",)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(vencedores) == 1
    [d] = repo.resolvidas(5)
    assert d.resolvida_por == vencedores[0]


def _decisao_args() -> tuple[Any, ...]:
    from charles_core.domain.agentes import TipoDecisao

    return (TipoDecisao.PERMISSAO, "Bash", "Bash: make", None, Risco.NORMAL, ())


# ------------------------------------------------------------------ barramento e fluxo SSE
async def test_barramento_publica_de_outra_thread_e_junta_repeticoes() -> None:
    bus = Barramento(max_assinantes=1)
    async with bus.assinar() as a:
        await asyncio.to_thread(bus.publicar, "agentes", "atividade")
        await asyncio.to_thread(bus.publicar, "agentes")
        assert await a.proximos(1.0) == {"agentes", "atividade"}
        assert await a.proximos(0.01) == set()  # nada novo: hora do ping
        with pytest.raises(ServiceUnavailableError):
            async with bus.assinar():
                pass
    assert bus.assinantes == 0


async def _coletar(gen: AsyncIterator[str], n: int) -> list[str]:
    out: list[str] = []
    async for parte in gen:
        out.append(parte)
        if len(out) == n:
            break
    return out


async def test_fluxo_sse_avisa_topicos_ping_e_bloqueio() -> None:
    bus = Barramento()
    situacoes = [Situacao.OK, Situacao.OK, Situacao.OK, Situacao.BLOQUEADA, Situacao.FIM]

    async def situacao() -> Situacao:
        return situacoes.pop(0)

    async def conectado() -> bool:
        return False

    async with bus.assinar() as a:
        bus.publicar("decisoes")
        partes = [p async for p in fluxo(a, situacao, conectado, ping=0.01)]
    assert partes[0].startswith("retry:")
    assert partes[1] == "event: pronto\ndata: ok\n\n"
    assert partes[2] == "event: decisoes\ndata: {}\n\n"
    assert partes[3] == ": ping\n\n"
    assert partes[4] == "event: sessao\ndata: bloqueada\n\n"
    assert partes[5] == "event: sessao\ndata: fim\n\n"
    assert len(partes) == 6  # a sessão acabou: o fluxo termina


async def test_fluxo_para_quando_a_janela_fecha() -> None:
    bus = Barramento()

    async def ok() -> Situacao:
        return Situacao.OK

    async def fechou() -> bool:
        return True

    async with bus.assinar() as a:
        partes = [p async for p in fluxo(a, ok, fechou, ping=0.01)]
    assert len(partes) == 2


# ------------------------------------------------------------------ API
def _token(client: Any, scopes: list[str]) -> dict[str, str]:
    token, _ = client.container.auth.create_token(f"t-{secrets.token_hex(4)}", scopes, None)
    return {"Authorization": f"Bearer {token}"}


def _evento(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"agente": "web-hud", "sessao": "abc-123", "tipo": "acao", "ferramenta": "Bash"}
    base.update(kw)
    return base


def test_api_somente_leitura_para_o_painel(client: Any) -> None:
    assert client.get("/api/v1/agentes").status_code == 401
    login(client)
    data = client.get("/api/v1/agentes").json()
    assert data["modo"] == "copiloto"
    # Demo: os agentes do mockup, com 3 decisões esperando.
    assert {a["nome"] for a in data["agentes"]} >= {"refactor-api", "homelab-docs", "web-hud"}
    assert data["resumo"]["esperando"] == 3
    pend = client.get("/api/v1/agentes/decisoes").json()["pendentes"]
    assert {d["risco"] for d in pend} == {"alto", "normal", "irreversivel"}
    assert client.get("/api/v1/agentes/atividade?limite=5").json()["itens"]
    # A sessão do painel NÃO pode relatar eventos (isso é só do hook).
    resp = client.post("/api/v1/agentes/eventos", json=_evento(), headers={"Origin": ORIGIN})
    assert resp.status_code == 403


def test_api_vitrine_ve_so_a_contagem(client: Any) -> None:
    login(client)
    assert client.post("/api/v1/auth/lock", headers={"Origin": ORIGIN}).status_code == 200
    assert client.get("/api/v1/agentes").status_code == 423
    assert client.get("/api/v1/agentes/decisoes").status_code == 423
    resumo = client.get("/api/v1/agentes/resumo").json()
    assert resumo["esperando"] == 3
    # V3 (R1): o selo do sistema aparece até bloqueado; só o modo, nada do que os agentes fazem.
    assert resumo["modo"] == "copiloto"
    assert set(resumo) == {"ativos", "esperando", "mais_antiga_em", "modo"}


def test_hook_relata_e_segredo_nao_aparece(client: Any) -> None:
    h = _token(client, ["agentes:report"])
    resp = client.post(
        "/api/v1/agentes/eventos",
        json=_evento(
            tipo="permissao",
            resumo="Bash: TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123 ./deploy.sh",
            detalhe="TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123 ./deploy.sh",
            chave=CHAVE,
        ),
        headers=h,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"acao": "esperar", "modo": "copiloto"}
    assert client.get("/api/v1/agentes", headers=h).status_code == 403  # o hook não lê nada
    leitor = _token(client, ["agentes:read"])
    pend = client.get("/api/v1/agentes/decisoes", headers=leitor).json()["pendentes"]
    nova = next(d for d in pend if d["agente"] == "web-hud")
    assert "ghp_" not in nova["resumo"] and "ghp_" not in (nova["detalhe"] or "")
    assert "***" in nova["resumo"]


@pytest.mark.parametrize(
    "ruim",
    [
        {"agente": "../x"},
        {"chave": "XYZ"},
        {"tipo": "aprovar"},  # não existe: o painel ainda não aprova nada
        {"ferramenta": "a b"},
        {"extra": 1},
        {"plano": [{"texto": "a", "estado": "ok"}] * 101},
    ],
)
def test_hook_entrada_invalida(client: Any, ruim: dict[str, Any]) -> None:
    h = _token(client, ["agentes:report"])
    assert client.post("/api/v1/agentes/eventos", json=_evento(**ruim), headers=h).status_code == 422


def test_hook_sem_escopo(client: Any) -> None:
    h = _token(client, ["status:read"])
    assert client.post("/api/v1/agentes/eventos", json=_evento(), headers=h).status_code == 403


def test_hook_plano_vira_passos(client: Any) -> None:
    h = _token(client, ["agentes:report", "agentes:read"])
    plano = [
        {"texto": "Ler docs", "estado": "completed"},
        {"texto": "Escrever", "estado": "in_progress"},
        {"texto": "Testar", "estado": "pending"},
    ]
    assert (
        client.post(
            "/api/v1/agentes/eventos", json=_evento(agente="novo", tipo="plano", plano=plano), headers=h
        ).status_code
        == 204
    )
    novo = next(a for a in client.get("/api/v1/agentes", headers=h).json()["agentes"] if a["nome"] == "novo")
    assert [p["estado"] for p in novo["plano"]] == ["feito", "fazendo", "pendente"]


def test_eventos_sse_exige_login_e_tem_teto(client: Any) -> None:
    assert client.get("/api/v1/eventos").status_code == 401
    login(client)
    bus = client.container.barramento
    bus.max_assinantes = 0
    resp = client.get("/api/v1/eventos")
    assert resp.status_code == 503


def test_sessao_do_painel_nunca_relata_eventos() -> None:
    from charles_core.domain.auth import SESSION_SCOPES, Scope

    assert Scope.AGENTES_REPORT not in SESSION_SCOPES
    assert Scope.AGENTES_READ in SESSION_SCOPES


def test_modo_vem_do_core_toml(tmp_path: Path) -> None:
    container = bootstrap.build_container(make_settings(tmp_path, agentes={"modo": "manual"}))
    assert container.agentes.painel().modo.value == "manual"


def test_aviso_de_decisao_vai_para_a_fila_do_telegram(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, telegram={"chat_id": 1, "enabled": True})
    avisar = bootstrap.build_decision_notice(settings, _db(tmp_path))
    assert avisar is not None
    from charles_core.domain.agentes import TipoDecisao
    from charles_core.infrastructure.repositories import SqliteNotificationStore

    d = Decisao(1, "web-hud", CHAVE, TipoDecisao.PERMISSAO, "Bash", "Bash: rm -rf /srv/segredo", None,
                Risco.IRREVERSIVEL, (), StatusDecisao.PENDENTE, FakeClock().now(), None, None)  # fmt: skip
    avisar(d)
    [item] = SqliteNotificationStore(_db(tmp_path)).outbox(5)
    assert "web-hud" in item.text and "irreversível" in item.text
    assert "/srv/segredo" not in item.text  # o comando nunca vai para o Telegram
    assert bootstrap.build_decision_notice(make_settings(tmp_path), _db(tmp_path)) is None  # sem Telegram
    off = make_settings(tmp_path, telegram={"chat_id": 1}, agentes={"aviso_telegram": False})
    assert bootstrap.build_decision_notice(off, _db(tmp_path)) is None


def _db(tmp_path: Path) -> Database:
    db = Database(tmp_path / "aviso.db")
    db.initialize()
    return db

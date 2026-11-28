"""V3, etapa 5b: o maestro das missões (MIS-01…07) pela API da demo."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, FakeClock, login, make_settings

from charles_core import bootstrap
from charles_core.application.missoes import id_do_agente
from charles_core.domain.agentes import EstadoPasso, Evento, Passo, TipoEvento
from charles_core.domain.auth import PAINEL_SCOPES, Scope
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.missoes import validar_horario
from charles_core.domain.relatorios import texto_resumo
from charles_core.infrastructure import demo_agentes
from charles_core.infrastructure.runtime_tmux import RuntimeTmux

H = {"Origin": ORIGIN}
SENHA = "senha-muito-segura"


@pytest.fixture(autouse=True)
def _sem_timer_da_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Os eventos do agente de missão são mandados à mão (determinístico)."""
    monkeypatch.setattr(demo_agentes, "MISSAO_DEMO_ATRASO", 0)


def _ev(nome: str, tipo: TipoEvento, client: Any, **kw: Any) -> None:
    sessao = client.container.agentes.agente(nome).sessao
    client.container.agentes.registrar(Evento(agente=nome, sessao=sessao, tipo=tipo, **kw))


def _criar(client: Any, **extra: Any) -> dict[str, Any]:
    corpo = {
        "titulo": "Revisar o README",
        "objetivo": "Deixar o README claro",
        "criterios": ["links funcionando"],
        "repositorio": bootstrap.DEMO_REPOSITORIO,
        **extra,
    }
    r = client.post("/api/v1/missoes", json=corpo, headers=H)
    assert r.status_code == 201, r.text
    return dict(r.json())


def _plano(client: Any, nome: str, estado: EstadoPasso = EstadoPasso.PENDENTE) -> None:
    _ev(nome, TipoEvento.PLANO, client, plano=(Passo("ler", estado), Passo("corrigir", estado)))


def test_caminho_completo_ate_aceitar(client: Any) -> None:
    login(client)
    c = client.container
    m = _criar(client)
    mid, nome = m["id"], f"missao-{m['id']}"
    assert m["estado"] == "backlog" and id_do_agente(nome) == mid

    r = client.post(f"/api/v1/missoes/{mid}/planejar", headers=H).json()
    assert r["estado"] == "planejando" and r["agente"] == nome and r["branch"] == f"agent/{nome}"
    rt = c.oficina._runtime  # RuntimeFalso da demo
    assert rt.iniciados[-1][0][1:3] == ["--permission-mode", "plan"]  # planejar = modo plan
    assert "PLANEJAMENTO" in rt.iniciados[-1][0][-1]

    # Aprovar antes do plano: não dá (a transição exige aguardando_plano).
    assert client.post(f"/api/v1/missoes/{mid}/aprovar-plano", json={"segredo": SENHA}, headers=H).status_code == 422
    _plano(client, nome)
    _ev(nome, TipoEvento.PARADO, client)
    d = client.get(f"/api/v1/missoes/{mid}").json()
    assert d["missao"]["estado"] == "aguardando_plano" and d["plano"] == ["ler", "corrigir"]
    assert not d["plano_aprovado"]

    # PIN obrigatório (MIS-02).
    assert client.post(f"/api/v1/missoes/{mid}/aprovar-plano", json={"segredo": "errada"}, headers=H).status_code == 401
    assert client.get(f"/api/v1/missoes/{mid}").json()["missao"]["estado"] == "aguardando_plano"
    r = client.post(f"/api/v1/missoes/{mid}/aprovar-plano", json={"segredo": SENHA}, headers=H)
    assert r.status_code == 200 and r.json()["estado"] == "executando"
    cmd, _ = rt.continuados[-1]
    assert cmd[1:3] == ["--permission-mode", "default"] and "1. ler\n2. corrigir" in cmd[-1]
    assert nome in rt.encerrados  # a sessão do plano foi fechada antes
    assert not c.controle.pausado(nome)  # a sessão nova não herdou o "encerrar"

    _plano(client, nome, EstadoPasso.FEITO)
    _ev(nome, TipoEvento.PARADO, client)
    assert client.get(f"/api/v1/missoes/{mid}").json()["missao"]["estado"] == "em_revisao"
    rel = client.get(f"/api/v1/missoes/{mid}/relatorio").json()["relatorio"]
    assert rel["plano"] == ["ler", "corrigir"] and "Nenhuma verificação" in " ".join(rel["riscos"])
    assert "não faz merge" in rel["desfazer"]
    md = client.get(f"/api/v1/missoes/{mid}/relatorio.md")
    assert md.status_code == 200 and md.text.startswith(f"# Missão #{mid}: Revisar o README")

    r = client.post(f"/api/v1/missoes/{mid}/aceitar", headers=H)
    assert r.json()["estado"] == "entregue"
    tipos = [e["tipo"] for e in client.get(f"/api/v1/missoes/{mid}").json()["eventos"]]
    assert tipos == ["aceitar", "terminou", "aprovar_plano", "plano_pronto", "planejar", "criada"]
    # Busca universal acha a missão (NUC-11).
    achados = client.get("/api/v1/busca", params={"q": "README claro"}).json()
    assert any(x["fonte"] == "missao" for x in achados["resultados"])


def test_pausa_automatica_por_loop_e_coleira(client: Any) -> None:
    login(client)
    c = client.container
    m = _criar(client, coleira={"pastas": ["docs"], "ferramentas": ["Read", "Edit", "Bash"]})
    mid, nome = m["id"], f"missao-{m['id']}"
    client.post(f"/api/v1/missoes/{mid}/planejar", headers=H)
    for _ in range(5):
        _ev(nome, TipoEvento.ACAO, client, ferramenta="Bash", resumo="Bash: make test")
    s = client.get(f"/api/v1/missoes/{mid}").json()["missao"]
    assert s["estado"] == "pausada" and "mesma ação" in s["motivo_pausa"] and s["antes_da_pausa"] == "planejando"
    assert c.controle.pausado(nome)  # R2: o Charles só PAUSA
    r = client.post(f"/api/v1/missoes/{mid}/retomar", headers=H)
    assert r.json()["estado"] == "planejando" and not c.controle.pausado(nome)

    _ev(nome, TipoEvento.ACAO, client, ferramenta="Edit", resumo="Edit core/auth.py")
    s = client.get(f"/api/v1/missoes/{mid}").json()["missao"]
    assert s["estado"] == "pausada" and "fora das pastas" in s["motivo_pausa"]
    client.post(f"/api/v1/missoes/{mid}/retomar", headers=H)
    _ev(nome, TipoEvento.ACAO, client, ferramenta="WebFetch", resumo="WebFetch x")
    assert "ferramenta WebFetch" in client.get(f"/api/v1/missoes/{mid}").json()["missao"]["motivo_pausa"]


def test_horario_da_coleira_e_na_hora_local(client: Any) -> None:
    """Bug corrigido: o horário da coleira era comparado em UTC. 11:30 UTC = 08:30 em São Paulo."""
    login(client)
    c = client.container
    relogio = FakeClock(datetime(2026, 11, 28, 11, 30, tzinfo=UTC))
    c.agentes._clock = relogio  # o observador das missões recebe o "agora" do serviço dos agentes
    m = _criar(client, coleira={"horario": "08:00-09:00"})
    mid, nome = m["id"], f"missao-{m['id']}"
    client.post(f"/api/v1/missoes/{mid}/planejar", headers=H)
    _ev(nome, TipoEvento.ACAO, client, ferramenta="Read", resumo="Read README.md")
    assert client.get(f"/api/v1/missoes/{mid}").json()["missao"]["estado"] == "planejando"  # 08:30 local
    relogio.advance(hours=1)  # 09:30 local
    _ev(nome, TipoEvento.ACAO, client, ferramenta="Read", resumo="Read docs/a.md")
    s = client.get(f"/api/v1/missoes/{mid}").json()["missao"]
    assert s["estado"] == "pausada" and "horário" in s["motivo_pausa"]


def test_janela_de_execucao_so_deixa_comecar_dentro_e_sem_efeito_fora(client: Any) -> None:
    """MIS-17: fora da janela (hora local) nada começa — nem planejar, nem aprovar o plano — e nada
    muda (a sessão do plano continua, o plano não é salvo). Quem já roda não é parado."""
    login(client)
    c = client.container
    relogio = FakeClock(datetime(2026, 11, 28, 11, 30, tzinfo=UTC))  # 08:30 em São Paulo
    c.oficina._clock = relogio
    c.oficina._janela = validar_horario("08:00-18:00")
    m = _criar(client)
    mid, nome = m["id"], f"missao-{m['id']}"
    assert client.post(f"/api/v1/missoes/{mid}/planejar", headers=H).status_code == 200
    _plano(client, nome)
    _ev(nome, TipoEvento.PARADO, client)

    relogio.t = datetime(2026, 11, 28, 21, 0, tzinfo=UTC)  # 18:00 local: fora (em UTC estaria "dentro")
    rt = c.oficina._runtime
    encerrados_antes = list(rt.encerrados)
    r = client.post(f"/api/v1/missoes/{mid}/aprovar-plano", json={"segredo": SENHA}, headers=H)
    assert r.status_code == 409 and "janela de execução (08:00-18:00" in r.json()["message"]
    d = client.get(f"/api/v1/missoes/{mid}").json()
    assert d["missao"]["estado"] == "aguardando_plano" and not d["plano_aprovado"]
    assert rt.encerrados == encerrados_antes  # a sessão do plano não foi derrubada
    corpo = {"nome": "fora-hora", "repositorio": bootstrap.DEMO_REPOSITORIO, "tarefa": "x", "ensaio": True}
    assert client.post("/api/v1/oficina/agentes", json=corpo, headers=H).status_code == 409
    assert "fora-hora" not in c.oficina.sessoes()
    assert client.get("/api/v1/missoes").json()["janela_execucao"] == "08:00-18:00"

    relogio.t = datetime(2026, 11, 28, 20, 59, tzinfo=UTC)  # 17:59 local: dentro
    r = client.post(f"/api/v1/missoes/{mid}/aprovar-plano", json={"segredo": SENHA}, headers=H)
    assert r.status_code == 200 and r.json()["estado"] == "executando"


def test_janela_de_execucao_na_config(tmp_path: Path) -> None:
    assert make_settings(tmp_path, agentes={"janela_execucao": "22:00-06:00"}).agentes.janela_execucao == "22:00-06:00"
    assert make_settings(tmp_path / "b", agentes={"janela_execucao": ""}).agentes.janela_execucao is None
    with pytest.raises(ValueError, match="HH:MM-HH:MM"):
        make_settings(tmp_path / "c", agentes={"janela_execucao": "8h-18h"})


def test_reverter_pede_pin_e_confirmacao_e_so_toca_a_branch_da_missao(client: Any) -> None:
    login(client)
    rt = client.container.oficina._runtime
    m = _criar(client)
    mid = m["id"]
    url = f"/api/v1/missoes/{mid}/reverter"
    ok = {"segredo": SENHA, "confirmar": True}
    assert client.post(url, json=ok, headers=H).status_code == 422  # backlog: ainda sem branch
    client.post(f"/api/v1/missoes/{mid}/planejar", headers=H)
    assert client.post(url, json={"segredo": SENHA}, headers=H).status_code == 422  # sem confirmar
    assert client.post(url, json={"segredo": "x", "confirmar": True}, headers=H).status_code == 401
    r = client.post(url, json=ok, headers=H)
    assert r.status_code == 200 and r.json()["estado"] == "cancelada"
    repo, branch, _, guardado = rt.descartados[-1]
    assert repo == bootstrap.DEMO_REPOSITORIO and branch == f"agent/missao-{mid}"
    assert guardado == f"refs/charles/missoes/{mid}"


def test_cancelar_pede_confirmacao_e_dependencia_sem_ciclo(client: Any) -> None:
    login(client)
    a, b = _criar(client)["id"], _criar(client, titulo="Outra")["id"]
    assert client.post(f"/api/v1/missoes/{a}/cancelar", json={}, headers=H).status_code == 422
    assert client.post(f"/api/v1/missoes/{b}/dependencias", json={"depende_de": a}, headers=H).status_code == 204
    assert client.post(f"/api/v1/missoes/{a}/dependencias", json={"depende_de": b}, headers=H).status_code == 422
    # b depende de a, que não foi entregue: não planeja.
    assert client.post(f"/api/v1/missoes/{b}/planejar", headers=H).status_code == 409
    assert client.delete(f"/api/v1/missoes/{b}/dependencias/{a}", headers=H).status_code == 204
    assert (
        client.post(f"/api/v1/missoes/{a}/cancelar", json={"confirmar": True}, headers=H).json()["estado"]
        == "cancelada"
    )
    lista = client.get("/api/v1/missoes", params={"estado": "cancelada"}).json()["missoes"]
    assert [x["id"] for x in lista] == [a]


def test_tokens_nao_escrevem_missoes(client: Any) -> None:
    """R3: missoes:write é só do painel; um token de leitura (MCP) vê, mas não mexe."""
    assert Scope.MISSOES_WRITE in PAINEL_SCOPES and Scope.MISSOES_READ not in PAINEL_SCOPES
    c = client.container
    with pytest.raises(ValidationFailedError):
        c.auth.create_token(f"t-{secrets.token_hex(2)}", ["missoes:write"], None)
    login(client)
    mid = _criar(client)["id"]
    token, _ = c.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["missoes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/missoes", headers=auth).status_code == 200
    assert client.get(f"/api/v1/missoes/{mid}", headers=auth).status_code == 200
    for rota in ("planejar", "aceitar", "retomar"):
        assert client.post(f"/api/v1/missoes/{mid}/{rota}", headers=auth).status_code == 403
    assert client.post("/api/v1/missoes", json={"titulo": "x", "objetivo": "y"}, headers=auth).status_code == 403


def test_campos_e_repositorio_validados(client: Any) -> None:
    login(client)
    r = client.post("/api/v1/missoes", json={"titulo": "x", "objetivo": "y", "repositorio": "/etc"}, headers=H)
    assert r.status_code == 422
    r = client.post("/api/v1/missoes", json={"titulo": "x", "objetivo": "y", "coleira": {"horario": "8h"}}, headers=H)
    assert r.status_code == 422
    sem_repo = client.post("/api/v1/missoes", json={"titulo": "x", "objetivo": "y"}, headers=H).json()
    assert client.post(f"/api/v1/missoes/{sem_repo['id']}/planejar", headers=H).status_code == 422


def test_resumo_da_manha_e_linha_do_telegram(client: Any) -> None:
    """MIS-07: o que andou desde a última visita; no Telegram, só contagens."""
    login(client)
    m = _criar(client)
    mid, nome = m["id"], f"missao-{m['id']}"
    client.post(f"/api/v1/missoes/{mid}/planejar", headers=H)
    for _ in range(5):
        _ev(nome, TipoEvento.ACAO, client, ferramenta="Bash", resumo="Bash: make test")
    client.post(f"/api/v1/missoes/{mid}/retomar", headers=H)
    _plano(client, nome)
    _ev(nome, TipoEvento.PARADO, client)
    r = client.get("/api/v1/missoes/resumo").json()
    assert [x["id"] for x in r["esperando_voce"]] == [mid] and r["esperando_voce"][0]["estado"] == "aguardando_plano"
    assert [x["id"] for x in r["pausas"]] == [mid] and "mesma ação" in r["pausas"][0]["motivo"]
    assert [x["id"] for x in r["andaram"]] == [mid]
    # Depois de "visto", nada andou.
    futuro = "2999-01-01T00:00:00+00:00"
    vazio = client.get("/api/v1/missoes/resumo", params={"desde": futuro}).json()
    assert vazio["andaram"] == [] and vazio["pausas"] == [] and vazio["esperando_voce"] != []
    # A preferência da última visita (vale em todas as janelas).
    ok = client.put("/api/v1/preferencias/missoes_visto_em", json={"valor": futuro}, headers=H)
    assert ok.status_code == 200 and ok.json()["missoes_visto_em"] == futuro
    assert client.put("/api/v1/preferencias/missoes_visto_em", json={"valor": "ontem"}, headers=H).status_code == 422

    texto = texto_resumo(client.container.relatorios.fatos(1))
    linha = next(x for x in texto.splitlines() if x.startswith("• 🎯 Missões"))
    assert "1 pausa(s) automática(s)" in linha and "1 esperando você" in linha
    assert "Revisar o README" not in texto and "make test" not in texto  # R3: só contagens


def test_conflitos_entre_missoes_puro() -> None:
    from charles_core.domain.missoes import Conflito, conflitos

    assert conflitos({}) == []
    assert conflitos({1: ["a.py", "b.py"], 2: ["c.py"]}) == []
    assert conflitos({3: ["b.py", "a.py", "a.py"], 1: ["a.py"], 2: ["b.py", "a.py"]}) == [
        Conflito("a.py", (1, 2, 3)),
        Conflito("b.py", (2, 3)),
    ]


def test_conflitos_entre_missoes_ativas(client: Any) -> None:
    """MIS-13: duas missões executando na demo mudam o README; backlog não conta."""
    login(client)
    ids = []
    for titulo in ("Missão A", "Missão B"):
        mid = _criar(client, titulo=titulo)["id"]
        client.post(f"/api/v1/missoes/{mid}/planejar", headers=H)
        _plano(client, f"missao-{mid}")
        _ev(f"missao-{mid}", TipoEvento.PARADO, client)
        r = client.post(f"/api/v1/missoes/{mid}/aprovar-plano", json={"segredo": SENHA}, headers=H)
        assert r.json()["estado"] == "executando"
        ids.append(mid)
    _criar(client, titulo="Parada no backlog")
    corpo = client.get("/api/v1/missoes/conflitos").json()
    assert corpo == {"conflitos": [{"arquivo": "README.md", "missoes": ids}], "sem_leitura": []}

    token, _ = client.container.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["missoes:read"], None)
    lido = client.get("/api/v1/missoes/conflitos", headers={"Authorization": f"Bearer {token}"})
    assert lido.status_code == 200  # só leitura: o token do MCP pode


def test_runtime_tmux_continuar_e_descartar() -> None:
    feitos: list[list[str]] = []

    def executar(argv: list[str]) -> tuple[int, str]:
        feitos.append(argv)
        return (0, "abc123\n") if "stash" in argv else (0, "")

    rt = RuntimeTmux(["env"], executar=executar)
    from charles_core.domain.runtime import validar_pedido

    rt.continuar(validar_pedido("missao-1", "/repo", "t"), "/wt/missao-1")
    assert feitos[0][1:] == ["git", "-C", "/wt/missao-1", "rev-parse", "--is-inside-work-tree"]
    assert feitos[1][1:3] == ["tmux", "new-session"]
    feitos.clear()
    assert rt.descartar("/repo", "agent/missao-1", "/wt/missao-1", "refs/charles/missoes/1")
    assert [f[1:] for f in feitos] == [
        ["git", "-C", "/wt/missao-1", "stash", "create", "missão revertida"],
        ["git", "-C", "/repo", "update-ref", "refs/charles/missoes/1/wip", "abc123"],
        ["git", "-C", "/repo", "update-ref", "refs/charles/missoes/1/branch", "refs/heads/agent/missao-1"],
        ["git", "-C", "/repo", "worktree", "remove", "--force", "/wt/missao-1"],
        ["git", "-C", "/repo", "branch", "-D", "agent/missao-1"],
    ]
    from charles_core.domain.errors import ConflictError

    with pytest.raises(ConflictError):
        rt.descartar("/repo", "main", "/wt/x", "refs/charles/missoes/1")
    # Sem conseguir guardar, não apaga nada.
    rt2 = RuntimeTmux(["env"], executar=lambda argv: (1, "") if "update-ref" in argv else (0, ""))
    assert not rt2.descartar("/repo", "agent/missao-1", "/wt", "refs/charles/missoes/1")

"""V3, etapa 3d: passo a passo da Cabine (CAB-03)."""

from __future__ import annotations

import secrets
from typing import Any

from core_helpers import ORIGIN, login

from charles_core.application.passos import PassoAPassoService
from charles_core.domain.agentes import EstadoPasso, Evento, Passo, TipoEvento
from charles_core.domain.passos import passo_concluido
from charles_core.infrastructure.passos import SqlitePassoAPasso
from charles_core.infrastructure.repositories import SqliteAuditLog
from charles_core.infrastructure.security import SystemClock

H = {"Origin": ORIGIN}
F, A, P = EstadoPasso.FEITO, EstadoPasso.FAZENDO, EstadoPasso.PENDENTE


def _plano(*estados: EstadoPasso, textos: tuple[str, ...] = ("a", "b", "c")) -> tuple[Passo, ...]:
    return tuple(Passo(t, e) for t, e in zip(textos, estados, strict=True))


def test_passo_concluido() -> None:
    assert passo_concluido(_plano(A, P, P), _plano(F, A, P)) == "a"
    assert passo_concluido(_plano(F, A, P), _plano(F, A, P)) is None  # nada novo
    assert passo_concluido((), _plano(F, A, P)) == "a"  # o primeiro plano já veio com um feito
    assert passo_concluido(_plano(F, F, A), _plano(F, F, F)) is None  # acabou tudo: não para
    # Reordenado: compara pelo texto, não pela posição.
    assert passo_concluido(_plano(F, A, P), _plano(A, F, P, textos=("b", "a", "c"))) is None
    # Textos repetidos: conta.
    rep = ("x", "x", "y")
    assert passo_concluido(_plano(F, A, P, textos=rep), _plano(F, F, A, textos=rep)) == "x"


def _plano_ev(nome: str, plano: tuple[Passo, ...]) -> Evento:
    return Evento(agente=nome, sessao=f"demo-{nome}", tipo=TipoEvento.PLANO, plano=plano)


def test_api_liga_pausa_libera_e_sobrevive_a_reinicio(client: Any) -> None:
    login(client)
    c = client.container
    nome = "tests-core"
    c.controle.retomar(nome, "daniel")
    c.agentes.registrar(_plano_ev(nome, _plano(A, P, P)))
    assert client.get(f"/api/v1/agentes/{nome}/passo-a-passo").json() == {"ativo": False}
    assert client.put(f"/api/v1/agentes/{nome}/passo-a-passo", headers=H).status_code == 204

    c.agentes.registrar(_plano_ev(nome, _plano(F, A, P)))
    v = c.controle.veredito(nome)
    assert v.pausado and "passo a passo" in (v.motivo or "") and "“a”" in (v.motivo or "")

    assert client.post(f"/api/v1/agentes/{nome}/passo-a-passo/liberar", headers=H).status_code == 204
    assert not c.controle.pausado(nome)
    c.agentes.registrar(_plano_ev(nome, _plano(F, A, P)))  # o mesmo plano de novo: nada novo
    assert not c.controle.pausado(nome)
    c.agentes.registrar(_plano_ev(nome, _plano(F, F, A)))
    assert c.controle.pausado(nome)

    # Reinício: outro serviço lendo o mesmo banco continua com o modo ligado.
    outro = PassoAPassoService(
        SqlitePassoAPasso(c.db), c.agentes, c.controle, SystemClock(), c.barramento, SqliteAuditLog(c.db)
    )
    assert outro.ativo(nome)
    c.agentes.ligar_passos(c.passos.ativo, c.controle.pausar_pelo_charles)  # devolve o serviço do container

    assert client.post(f"/api/v1/agentes/{nome}/passo-a-passo/liberar-todos", headers=H).status_code == 204
    assert not c.controle.pausado(nome) and not c.passos.ativo(nome)
    c.agentes.registrar(_plano_ev(nome, _plano(F, F, A, textos=("a", "b", "d"))))
    assert not c.controle.pausado(nome)

    token, _ = c.auth.create_token(f"mcp-{secrets.token_hex(3)}", ["agentes:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get(f"/api/v1/agentes/{nome}/passo-a-passo", headers=auth).status_code == 200
    for rota in ("", "/liberar", "/liberar-todos"):
        metodo = client.put if rota == "" else client.post
        assert metodo(f"/api/v1/agentes/{nome}/passo-a-passo{rota}", headers=auth).status_code == 403
    assert client.put("/api/v1/agentes/nao-existe/passo-a-passo", headers=H).status_code == 404

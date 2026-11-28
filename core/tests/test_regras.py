"""V3, etapa 2e: regras que o Daniel ensina (CAB-08) e precedentes (CAB-09)."""

from __future__ import annotations

import itertools
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from core_helpers import ORIGIN, login

from charles_core.application.agentes import AgentesService
from charles_core.application.barramento import Barramento
from charles_core.application.regras import RegrasService
from charles_core.domain.agentes import (
    Acao,
    Decisao,
    Evento,
    Modo,
    Risco,
    StatusDecisao,
    TipoDecisao,
    TipoEvento,
    politica,
)
from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.regras import (
    Casamento,
    Efeito,
    Regra,
    assinatura,
    casa,
    combinar,
    precedentes,
    primeira_regra,
    validar_padrao,
)
from charles_core.infrastructure.agentes import SqliteAgentesRepository
from charles_core.infrastructure.db import Database
from charles_core.infrastructure.regras import SqliteRegrasRepository
from charles_core.infrastructure.repositories import SqliteAuditLog

H = {"Origin": ORIGIN}
T0 = datetime(2026, 11, 1, 12, tzinfo=UTC)


def _regra(rid: int = 1, **kw: Any) -> Regra:
    base: dict[str, Any] = {
        "id": rid,
        "efeito": Efeito.PERGUNTAR,
        "casamento": Casamento.CONTEM,
        "padrao": "docker",
        "ferramenta": None,
        "agente": None,
        "motivo": "quero ver",
        "ativa": True,
        "criada_por": "daniel",
        "criada_em": T0,
    }
    base.update(kw)
    return Regra(**base)


# ------------------------------------------------------------------ domínio puro (R2)
def test_propriedade_regra_nunca_aprova() -> None:
    """Para todo modo × tipo × risco × (sem regra | perguntar | negar): regra nunca cria um APROVAR."""
    for modo, tipo, risco, efeito in itertools.product(Modo, TipoDecisao, Risco, (None, *Efeito)):
        do_modo = politica(modo, tipo, risco)
        regra = None if efeito is None else _regra(efeito=efeito)
        final = combinar(do_modo, regra)
        if regra is not None:
            assert final is not Acao.APROVAR
            assert final is (Acao.NEGAR if efeito is Efeito.NEGAR else Acao.ESPERAR)
        else:
            assert final is do_modo
        if final is Acao.APROVAR:
            assert risco is Risco.LEITURA and modo is Modo.AUTONOMO


def test_nao_existe_efeito_aprovar() -> None:
    assert {e.value for e in Efeito} == {"perguntar", "negar"}


def test_casamentos_ferramenta_agente_e_ativa() -> None:
    assert casa(_regra(), "api", "Bash", "Bash: DOCKER ps")
    assert casa(_regra(casamento=Casamento.COMECA, padrao="git push"), "api", "Bash", "git push origin")
    assert not casa(_regra(casamento=Casamento.COMECA, padrao="push"), "api", "Bash", "git push")
    assert casa(_regra(casamento=Casamento.REGEX, padrao=r"rm\s+-rf"), "api", "Bash", "sudo rm  -rf /tmp")
    assert not casa(_regra(ferramenta="Bash"), "api", "Write", "docker-compose.yml")
    assert casa(_regra(ferramenta="bash"), "api", "Bash", "docker ps")
    assert not casa(_regra(agente="web"), "api", None, "docker")
    assert not casa(_regra(ativa=False), "api", None, "docker")


def test_negar_vence_perguntar_e_empate_pela_mais_antiga() -> None:
    regras = [_regra(1), _regra(2, efeito=Efeito.NEGAR), _regra(3, efeito=Efeito.NEGAR)]
    escolhida = primeira_regra(regras, "api", "Bash", "docker rm x")
    assert escolhida is not None and escolhida.id == 2
    assert primeira_regra(regras, "api", "Bash", "ls") is None


def test_padrao_invalido() -> None:
    with pytest.raises(ValidationFailedError):
        validar_padrao(Casamento.REGEX, "(")
    with pytest.raises(ValidationFailedError):
        validar_padrao(Casamento.CONTEM, "   ")
    assert validar_padrao(Casamento.CONTEM, " x ") == "x"


def _dec(did: int, resumo: str, status: StatusDecisao, por: str | None, horas: int = 0) -> Decisao:
    return Decisao(
        did,
        "api",
        "c" * 32,
        TipoDecisao.PERMISSAO,
        "Bash",
        resumo,
        None,
        Risco.ALTO,
        (),
        status,
        T0,
        T0 + timedelta(hours=horas) if status is not StatusDecisao.PENDENTE else None,
        por,
    )


def test_assinatura_e_precedentes_so_do_daniel() -> None:
    assert assinatura("Bash", "Bash: git push origin main") == "bash|git push"
    assert assinatura("Bash", "git  push --force") == "bash|git push"
    atual = _dec(10, "Bash: git push origin x", StatusDecisao.PENDENTE, None)
    historico = [
        _dec(1, "git push origin main", StatusDecisao.NEGADA, "daniel", 1),
        _dec(2, "git push --tags", StatusDecisao.APROVADA, "terminal", 2),
        _dec(3, "git push origin y", StatusDecisao.NEGADA, "regra #1", 3),  # regra: não é precedente
        _dec(4, "git status", StatusDecisao.APROVADA, "daniel", 4),  # outra assinatura
        _dec(5, "git push", StatusDecisao.APROVADA, "modo autônomo (leitura)", 5),
    ]
    assert [p.decisao_id for p in precedentes(atual, historico)] == [2, 1]  # mais recente primeiro


# ------------------------------------------------------------------ serviço ligado ao AgentesService
class _Relogio:
    def now(self) -> datetime:
        return T0


def _montar(tmp_path: Path, modo: Modo = Modo.AUTONOMO) -> tuple[AgentesService, RegrasService]:
    db = Database(tmp_path / "charles.db")
    db.initialize()
    bar = Barramento()
    agentes = AgentesService(SqliteAgentesRepository(db), _Relogio(), bar, modo)
    regras = RegrasService(SqliteRegrasRepository(db), _Relogio(), bar, SqliteAuditLog(db))
    agentes.ligar_regras(regras.avaliar)
    return agentes, regras


def _pedido(agente: str, comando: str, ferramenta: str = "Bash") -> Evento:
    return Evento(
        agente=agente,
        sessao="s1",
        tipo=TipoEvento.PERMISSAO,
        ferramenta=ferramenta,
        resumo=f"{ferramenta}: {comando}",
        detalhe=comando,
        chave=secrets.token_hex(16),
    )


def test_regra_negar_resolve_com_motivo_e_perguntar_segura_leitura(tmp_path: Path) -> None:
    agentes, regras = _montar(tmp_path)
    assert agentes.registrar(_pedido("api", "ls")) is Acao.APROVAR  # sem regra: leitura no autônomo
    regras.criar(Efeito.PERGUNTAR, Casamento.COMECA, "ls", "quero ver tudo", "daniel")
    assert agentes.registrar(_pedido("api", "ls -la")) is Acao.ESPERAR  # a regra deixa mais restrito
    r = regras.criar(Efeito.NEGAR, Casamento.REGEX, r"push\s+--force", "nunca force push", "daniel", "Bash")
    acao, motivo = agentes.registrar_com_motivo(_pedido("api", "git push --force"))
    assert acao is Acao.NEGAR and motivo == f"Regra do Daniel #{r.id}: nunca force push"
    negada = agentes.resolvidas(5)[0]
    assert negada.status is StatusDecisao.NEGADA and negada.resolvida_por == f"regra #{r.id}"
    regras.ativar(r.id, False, "daniel")
    assert agentes.registrar(_pedido("api", "git push --force")) is Acao.ESPERAR
    regras.apagar(r.id, "daniel")
    assert [x.efeito for x in regras.listar()] == [Efeito.PERGUNTAR]


def test_regra_nao_vale_para_pergunta_do_agente(tmp_path: Path) -> None:
    agentes, regras = _montar(tmp_path)
    regras.criar(Efeito.NEGAR, Casamento.CONTEM, "banco", "não", "daniel")
    ev = Evento(
        agente="api",
        sessao="s1",
        tipo=TipoEvento.PERGUNTA,
        resumo="Qual banco usar?",
        chave=secrets.token_hex(16),
        opcoes=("sqlite", "postgres"),
    )
    assert agentes.registrar(ev) is Acao.ESPERAR


# ------------------------------------------------------------------ API
def test_api_regras_so_pelo_painel_e_sem_aprovar(client: Any) -> None:
    login(client)
    corpo = {"efeito": "negar", "casamento": "contem", "padrao": "zz-proibido", "motivo": "não pode"}
    r = client.post("/api/v1/regras", json=corpo, headers=H)
    assert r.status_code == 201 and r.json()["efeito"] == "negar"
    rid = r.json()["id"]
    assert client.post("/api/v1/regras", json={**corpo, "efeito": "aprovar"}, headers=H).status_code == 422
    assert client.post(
        "/api/v1/regras", json={**corpo, "casamento": "regex", "padrao": "("}, headers=H
    ).status_code in (
        400,
        422,
    )
    hook_token, _ = client.container.auth.create_token(f"hook-{secrets.token_hex(3)}", ["agentes:report"], None)
    hook = {"Authorization": f"Bearer {hook_token}"}
    assert client.post("/api/v1/regras", json=corpo, headers=hook).status_code == 403
    assert client.delete(f"/api/v1/regras/{rid}", headers=hook).status_code == 403

    evento = {
        "agente": "regra-t",
        "sessao": "s-1",
        "tipo": "permissao",
        "ferramenta": "Bash",
        "resumo": "Bash: zz-proibido agora",
        "chave": secrets.token_hex(16),
    }
    resp = client.post("/api/v1/agentes/eventos", json=evento, headers=hook).json()
    assert resp["acao"] == "negar" and resp["motivo"].endswith("não pode")
    assert client.put(f"/api/v1/regras/{rid}/ativa", json={"ativa": False}, headers=H).json()["ativa"] is False
    evento["chave"] = secrets.token_hex(16)
    resp = client.post("/api/v1/agentes/eventos", json=evento, headers=hook).json()
    assert resp["acao"] == "esperar" and "motivo" not in resp
    pend = client.get("/api/v1/agentes/decisoes").json()["pendentes"]
    did = next(d["id"] for d in pend if d["agente"] == "regra-t")
    assert client.get(f"/api/v1/agentes/decisoes/{did}/precedentes").json() == {"precedentes": []}
    assert client.get("/api/v1/agentes/decisoes/999999/precedentes").status_code == 404
    assert client.delete(f"/api/v1/regras/{rid}", headers=H).status_code == 204

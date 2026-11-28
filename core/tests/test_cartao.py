"""V3, etapa 3e: cartão de pedido da Cabine (CAB-04)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core_helpers import login

from charles_core.domain.agentes import Decisao, EstadoPasso, Passo, Risco, StatusDecisao, TipoDecisao
from charles_core.domain.cartao import SE_NEGAR, arquivos_do_comando, montar_cartao


def _d(ferramenta: str | None, resumo: str, detalhe: str | None = None, **kw: Any) -> Decisao:
    base: dict[str, Any] = {
        "id": 1,
        "agente": "api",
        "chave": "c" * 32,
        "tipo": TipoDecisao.PERMISSAO,
        "ferramenta": ferramenta,
        "resumo": resumo,
        "detalhe": detalhe,
        "risco": Risco.NORMAL,
        "opcoes": (),
        "status": StatusDecisao.PENDENTE,
        "criada_em": datetime(2026, 11, 28, tzinfo=UTC),
        "resolvida_em": None,
        "resolvida_por": None,
    }
    base.update(kw)
    return Decisao(**base)


def test_arquivos_do_comando_sao_estimativa() -> None:
    assert arquivos_do_comando("rm -r ~/atividades/antigas/ # apaga") == ("~/atividades/antigas/",)
    assert arquivos_do_comando("cp a.txt src/b.py && curl https://x.y/z") == ("a.txt", "src/b.py")
    assert arquivos_do_comando("echo 'aspas sem fim") == ()  # shlex falha: cai no split simples
    assert len(arquivos_do_comando(" ".join(f"f{i}.py" for i in range(30)))) == 10


def test_cartao_por_ferramenta() -> None:
    plano = (Passo("Ler", EstadoPasso.FEITO), Passo("Apagar antigos", EstadoPasso.FAZENDO))
    c = montar_cartao(_d("Bash", "Bash: rm -r velho/", "rm -r velho/  # limpa", risco=Risco.IRREVERSIVEL), plano)
    assert c.intencao == "Apagar antigos" and c.comando == "rm -r velho/  # limpa"
    assert c.arquivos == ("velho/",) and c.arquivos_estimados
    assert "sem volta" in c.por_que_risco and c.se_negar == SE_NEGAR["Bash"]
    e = montar_cartao(_d("Edit", "Edit core/app.py", "core/app.py\n- a\n+ b"), ())
    assert e.arquivos == ("core/app.py",) and not e.arquivos_estimados and e.intencao is None
    assert e.se_negar == SE_NEGAR["edicao"] and e.comando == "core/app.py"
    p = montar_cartao(_d("AskUserQuestion", "Caddy ou nginx?", tipo=TipoDecisao.PERGUNTA), ())
    assert p.se_negar == SE_NEGAR["pergunta"] and p.arquivos == ()
    assert montar_cartao(_d("Agent", "Subagente: x"), ()).se_negar == SE_NEGAR["Task"]
    assert montar_cartao(_d("mcp__x__y", "mcp__x__y"), ()).se_negar == SE_NEGAR["outra"]


def test_api_cartao_na_demo(client: Any) -> None:
    login(client)
    pendentes = client.get("/api/v1/agentes/decisoes").json()["pendentes"]
    rm = next(d for d in pendentes if d["agente"] == "ads-estudo")
    c = client.get(f"/api/v1/agentes/decisoes/{rm['id']}/cartao").json()
    assert c["ferramenta"] == "Bash" and c["arquivos"] == ["~/atividades/antigas/"] and c["arquivos_estimados"]
    assert c["risco"] == rm["risco"] and c["se_negar"].startswith("O comando não roda")
    assert isinstance(c["precedentes"], list)
    assert client.get("/api/v1/agentes/decisoes/999999/cartao").status_code == 404

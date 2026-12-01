"""V3: preferências do painel no servidor (NUC-30, NUC-33)."""

from __future__ import annotations

from typing import Any

from core_helpers import ORIGIN, login

H = {"Origin": ORIGIN}


def test_padroes_e_gravacao_sobrevivem_e_valem_para_todas_as_janelas(client: Any) -> None:
    login(client)
    p = client.get("/api/v1/preferencias").json()
    assert p["ui"] == "v2" and p["edicao"] == "auto" and p["tema"] == "escuro"
    r = client.put("/api/v1/preferencias/edicao", json={"valor": "3telas"}, headers=H)
    assert r.status_code == 200 and r.json()["edicao"] == "3telas"
    assert client.get("/api/v1/preferencias").json()["edicao"] == "3telas"
    r = client.put("/api/v1/preferencias/atalhos", json={"valor": {"parar": "Ctrl+Shift+."}}, headers=H)
    assert r.status_code == 200 and r.json()["atalhos"] == {"parar": "Ctrl+Shift+."}
    assert client.delete("/api/v1/preferencias/edicao", headers=H).json()["edicao"] == "auto"


def test_lista_fechada_e_validacao(client: Any) -> None:
    login(client)
    assert client.put("/api/v1/preferencias/qualquer", json={"valor": 1}, headers=H).status_code == 422
    assert client.put("/api/v1/preferencias/tema", json={"valor": "neon"}, headers=H).status_code == 422
    assert client.put("/api/v1/preferencias/fonte", json={"valor": 99}, headers=H).status_code == 422
    assert client.put("/api/v1/preferencias/fonte", json={"valor": True}, headers=H).status_code == 422
    ruim = {"valor": {"parar": "rm -rf /"}}
    assert client.put("/api/v1/preferencias/atalhos", json=ruim, headers=H).status_code == 422


def test_checklists_de_revisao_padrao_e_editaveis(client: Any) -> None:
    """CAB-17: três modelos de partida; o Daniel troca, cria e apaga; limites validados."""
    login(client)
    padrao = client.get("/api/v1/preferencias").json()["checklists"]
    assert set(padrao) == {"seguranca", "desempenho", "acessibilidade"}
    assert all(padrao[n] for n in padrao)

    novas = {**padrao, "api": ["  Rota nova tem teste de escopo  "]}
    r = client.put("/api/v1/preferencias/checklists", json={"valor": novas}, headers=H)
    assert r.status_code == 200 and r.json()["checklists"]["api"] == ["Rota nova tem teste de escopo"]

    ruins: list[Any] = [
        {"Revisão": ["x"]},  # nome fora do padrão
        {"a": "não é lista"},
        {"a": ["x" * 161]},
        {"a": ["linha\nquebrada"]},
        {"a": ["   "]},
        {"a": [f"i{i}" for i in range(26)]},
        {f"l{i}": ["x"] for i in range(7)},
        ["não é objeto"],
    ]
    for valor in ruins:
        assert client.put("/api/v1/preferencias/checklists", json={"valor": valor}, headers=H).status_code == 422
    assert client.delete("/api/v1/preferencias/checklists", headers=H).json()["checklists"] == padrao


def test_snippets_do_daniel_sem_segredo(client: Any) -> None:
    """OFI-13: lista de {titulo, texto}; segredo é recusado (o banco e a tela não são cofre)."""
    login(client)
    assert client.get("/api/v1/preferencias").json()["snippets"] == []
    bom = [{"titulo": " Logs do core ", "texto": "journalctl -u charles-core -n 200\n\n"}]
    r = client.put("/api/v1/preferencias/snippets", json={"valor": bom}, headers=H)
    assert r.status_code == 200
    assert r.json()["snippets"] == [{"titulo": "Logs do core", "texto": "journalctl -u charles-core -n 200"}]

    ruins: list[Any] = [
        [{"titulo": "x"}],
        [{"titulo": "x", "texto": "y", "extra": 1}],
        [{"titulo": "", "texto": "y"}],
        [{"titulo": "x", "texto": "   "}],
        [{"titulo": "x", "texto": "y" * 1001}],
        [{"titulo": "x", "texto": "a\x1bb"}],
        [{"titulo": "x", "texto": "export TOKEN=abc123"}],
        [{"titulo": "x", "texto": "curl -H 'Authorization: Bearer abcdefgh12345'"}],
        [{"titulo": "x", "texto": "y"}] * 31,
        {"titulo": "x", "texto": "y"},
    ]
    for valor in ruins:
        assert client.put("/api/v1/preferencias/snippets", json={"valor": valor}, headers=H).status_code == 422


def test_modelos_de_missao(client: Any) -> None:
    """MIS-12: modelos do Daniel com os campos do formulário; nome único; campos fechados."""
    login(client)
    assert client.get("/api/v1/preferencias").json()["modelos_missao"] == []
    bom = [{"nome": " Docs ", "campos": {"titulo": "Revisar docs", "objetivo": "o" * 4000, "max_acoes": "50"}}]
    r = client.put("/api/v1/preferencias/modelos_missao", json={"valor": bom}, headers=H)
    assert r.status_code == 200 and r.json()["modelos_missao"][0]["nome"] == "Docs"

    ruins: list[Any] = [
        [{"nome": "a", "campos": {"comando": "rm -rf /"}}],  # campo fora da lista
        [{"nome": "a", "campos": {"titulo": 1}}],
        [{"nome": "a", "campos": {"titulo": "t" * 121}}],
        [{"nome": "a"}],
        [{"nome": "a", "campos": {}}, {"nome": "a", "campos": {}}],  # nome repetido
        [{"nome": "", "campos": {}}],
        [{"nome": f"m{i}", "campos": {}} for i in range(16)],
    ]
    for valor in ruins:
        assert client.put("/api/v1/preferencias/modelos_missao", json={"valor": valor}, headers=H).status_code == 422


def test_bloqueada_le_mas_nao_grava_e_token_so_ve_padroes(client: Any) -> None:
    login(client)
    client.put("/api/v1/preferencias/tema", json={"valor": "claro"}, headers=H)
    client.post("/api/v1/auth/lock", headers=H)
    assert client.get("/api/v1/preferencias").json()["tema"] == "claro"  # o tema vale até no modo vitrine
    assert client.put("/api/v1/preferencias/tema", json={"valor": "escuro"}, headers=H).status_code == 423
    token, _ = client.container.auth.create_token("leitor", ["status:read"], None)
    th = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/preferencias", headers=th).json()["tema"] == "escuro"
    assert client.put("/api/v1/preferencias/tema", json={"valor": "claro"}, headers=th).status_code == 403

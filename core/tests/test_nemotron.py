"""Testes do domínio Nemotron, sem chamadas de rede."""

from __future__ import annotations

import pytest

from charles_core.domain.nemotron import (
    FERRAMENTAS_MISSAO,
    FERRAMENTAS_OFICINA,
    FERRAMENTAS_PADRAO,
    ChamadaFerramenta,
    ContextoNemotron,
    NemotronError,
    NemotronUnavailableError,
    NemotronValidationError,
    PlanoProposto,
    RespostaNemotron,
    SolicitacaoNemotron,
    TipoFerramentaNemotron,
    validar_resposta_nemotron,
)


def test_tipo_ferramenta_enum() -> None:
    assert TipoFerramentaNemotron.LER_CONTEXTO.value == "ler_contexto"
    assert TipoFerramentaNemotron.PROPOR_PLANO.value == "propor_plano"
    assert TipoFerramentaNemotron.COORDENAR_AGENTES.value == "coordenar_agentes"
    assert TipoFerramentaNemotron.EXECUTAR_FERRAMENTA.value == "executar_ferramenta"
    assert TipoFerramentaNemotron.CONSULTAR_ESTADO.value == "consultar_estado"
    assert TipoFerramentaNemotron.GERAR_RELATORIO.value == "gerar_relatorio"
    assert TipoFerramentaNemotron.EXPLICAR_FALHA.value == "explicar_falha"


def test_contexto_nemotron_padrao() -> None:
    ctx = ContextoNemotron()
    assert ctx.agente_selecionado is None
    assert ctx.missao_selecionada is None
    assert ctx.arquivos_recentes == ()
    assert ctx.decisoes_pendentes == 0
    assert ctx.missoes_ativas == 0
    assert ctx.alertas_criticos == 0
    assert ctx.janela_execucao is None
    assert ctx.modo_foco is False


def test_contexto_nemotron_com_dados() -> None:
    ctx = ContextoNemotron(
        agente_selecionado="missao-1",
        missao_selecionada=42,
        arquivos_recentes=("src/main.py", "tests/test.py"),
        decisoes_pendentes=3,
        missoes_ativas=2,
        alertas_criticos=1,
        janela_execucao="08:00-22:00",
        modo_foco=True,
    )
    assert ctx.agente_selecionado == "missao-1"
    assert ctx.missao_selecionada == 42
    assert ctx.arquivos_recentes == ("src/main.py", "tests/test.py")
    assert ctx.decisoes_pendentes == 3
    assert ctx.missoes_ativas == 2
    assert ctx.alertas_criticos == 1
    assert ctx.janela_execucao == "08:00-22:00"
    assert ctx.modo_foco is True


def test_plano_proposto_valido() -> None:
    plano = PlanoProposto(
        passos=("Passo 1", "Passo 2", "Passo 3"),
        estimativa_acoes=10,
        estimativa_minutos=30,
        riscos_identificados=("Risco A", "Risco B"),
        requer_aprovacao=True,
    )
    assert plano.passos == ("Passo 1", "Passo 2", "Passo 3")
    assert plano.estimativa_acoes == 10
    assert plano.estimativa_minutos == 30
    assert plano.riscos_identificados == ("Risco A", "Risco B")
    assert plano.requer_aprovacao is True


def test_chamada_ferramenta() -> None:
    chamada = ChamadaFerramenta(
        ferramenta=TipoFerramentaNemotron.LER_CONTEXTO,
        argumentos={"consulta": "teste", "limite": 5},
        requer_aprovacao=False,
        descricao="Ler arquivos recentes",
    )
    assert chamada.ferramenta == TipoFerramentaNemotron.LER_CONTEXTO
    assert chamada.argumentos == {"consulta": "teste", "limite": 5}
    assert chamada.requer_aprovacao is False
    assert chamada.descricao == "Ler arquivos recentes"


def test_resposta_nemotron_simples() -> None:
    resposta = RespostaNemotron(texto="Olá, como posso ajudar?")
    assert resposta.texto == "Olá, como posso ajudar?"
    assert resposta.chamadas_ferramenta == ()
    assert resposta.plano_proposto is None
    assert resposta.requer_aprovacao_humana is False


def test_resposta_nemotron_com_plano() -> None:
    plano = PlanoProposto(
        passos=("Analisar", "Implementar", "Testar"),
        estimativa_acoes=15,
        estimativa_minutos=20,
        riscos_identificados=("Modificação de produção",),
        requer_aprovacao=True,
    )
    resposta = RespostaNemotron(
        texto="Aqui está o plano proposto.",
        plano_proposto=plano,
        requer_aprovacao_humana=True,
    )
    assert resposta.plano_proposto == plano
    assert resposta.requer_aprovacao_humana is True


def test_resposta_nemotron_com_chamadas() -> None:
    chamadas = (
        ChamadaFerramenta(
            ferramenta=TipoFerramentaNemotron.CONSULTAR_ESTADO,
            argumentos={"tipo": "agentes"},
            requer_aprovacao=False,
            descricao="Listar agentes",
        ),
    )
    resposta = RespostaNemotron(
        texto="Vou consultar o estado.",
        chamadas_ferramenta=chamadas,
        requer_aprovacao_humana=False,
    )
    assert len(resposta.chamadas_ferramenta) == 1
    assert resposta.chamadas_ferramenta[0].ferramenta == TipoFerramentaNemotron.CONSULTAR_ESTADO


def test_solicitacao_nemotron() -> None:
    ctx = ContextoNemotron(agente_selecionado="missao-1")
    solicitacao = SolicitacaoNemotron(
        mensagem="Crie um plano para a missão",
        contexto=ctx,
        historico_recente=("Mensagem anterior",),
        ferramentas_disponiveis=(TipoFerramentaNemotron.PROPOR_PLANO,),
    )
    assert solicitacao.mensagem == "Crie um plano para a missão"
    assert solicitacao.contexto.agente_selecionado == "missao-1"
    assert solicitacao.historico_recente == ("Mensagem anterior",)
    assert solicitacao.ferramentas_disponiveis == (TipoFerramentaNemotron.PROPOR_PLANO,)


def test_ferramentas_padrao() -> None:
    assert FERRAMENTAS_PADRAO == (
        TipoFerramentaNemotron.LER_CONTEXTO,
        TipoFerramentaNemotron.CONSULTAR_ESTADO,
        TipoFerramentaNemotron.PROPOR_PLANO,
    )


def test_ferramentas_oficina() -> None:
    assert (
        *FERRAMENTAS_PADRAO,
        TipoFerramentaNemotron.COORDENAR_AGENTES,
        TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,
    ) == FERRAMENTAS_OFICINA


def test_ferramentas_missao() -> None:
    assert (
        *FERRAMENTAS_PADRAO,
        TipoFerramentaNemotron.COORDENAR_AGENTES,
        TipoFerramentaNemotron.GERAR_RELATORIO,
        TipoFerramentaNemotron.EXPLICAR_FALHA,
    ) == FERRAMENTAS_MISSAO


def test_validar_resposta_nemotron_ok() -> None:
    resposta = RespostaNemotron(
        texto="OK",
        chamadas_ferramenta=(
            ChamadaFerramenta(
                ferramenta=TipoFerramentaNemotron.LER_CONTEXTO,
                argumentos={},
                requer_aprovacao=False,
                descricao="Ler",
            ),
        ),
        plano_proposto=PlanoProposto(
            passos=("A", "B"),
            estimativa_acoes=5,
            estimativa_minutos=10,
            riscos_identificados=(),
            requer_aprovacao=True,
        ),
    )
    validar_resposta_nemotron(resposta, set(FERRAMENTAS_PADRAO))


def test_validar_resposta_nemotron_ferramenta_nao_permitida() -> None:
    resposta = RespostaNemotron(
        texto="OK",
        chamadas_ferramenta=(
            ChamadaFerramenta(
                ferramenta=TipoFerramentaNemotron.EXECUTAR_FERRAMENTA,  # não está em FERRAMENTAS_PADRAO
                argumentos={},
                requer_aprovacao=True,
                descricao="Executar",
            ),
        ),
    )
    with pytest.raises(NemotronValidationError, match="Ferramenta não permitida"):
        validar_resposta_nemotron(resposta, set(FERRAMENTAS_PADRAO))


def test_validar_resposta_nemotron_sem_descricao() -> None:
    resposta = RespostaNemotron(
        texto="OK",
        chamadas_ferramenta=(
            ChamadaFerramenta(
                ferramenta=TipoFerramentaNemotron.LER_CONTEXTO,
                argumentos={},
                requer_aprovacao=False,
                descricao="",  # vazio
            ),
        ),
    )
    with pytest.raises(NemotronValidationError, match="sem descrição"):
        validar_resposta_nemotron(resposta, set(FERRAMENTAS_PADRAO))


def test_validar_resposta_nemotron_plano_sem_passos() -> None:
    resposta = RespostaNemotron(
        texto="OK",
        plano_proposto=PlanoProposto(
            passos=(),  # vazio
            estimativa_acoes=5,
            estimativa_minutos=10,
            riscos_identificados=(),
            requer_aprovacao=True,
        ),
    )
    with pytest.raises(NemotronValidationError, match="sem passos"):
        validar_resposta_nemotron(resposta, set(FERRAMENTAS_PADRAO))


def test_validar_resposta_nemotron_plano_estimativa_invalida() -> None:
    resposta = RespostaNemotron(
        texto="OK",
        plano_proposto=PlanoProposto(
            passos=("A",),
            estimativa_acoes=0,  # inválido
            estimativa_minutos=10,
            riscos_identificados=(),
            requer_aprovacao=True,
        ),
    )
    with pytest.raises(NemotronValidationError, match="Estimativa de ações inválida"):
        validar_resposta_nemotron(resposta, set(FERRAMENTAS_PADRAO))


def test_erros_nemotron() -> None:
    err1 = NemotronUnavailableError("API down")
    assert err1.recuperavel is True

    err2 = NemotronValidationError("Invalid response")
    assert err2.recuperavel is False

    # Herança
    assert isinstance(err1, NemotronError)
    assert isinstance(err2, NemotronError)

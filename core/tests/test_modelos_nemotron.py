"""Testes locais do validador Nemotron, sem chamadas de rede."""

from __future__ import annotations

import pytest

from charles_core.domain.errors import ValidationFailedError
from charles_core.domain.modelos_nemotron import (
    MODELO_NEMOTRON_MAX,
    PREFIXO_NEMOTRON,
    validar_modelo_nemotron,
)

ULTRA = "nvidia/nemotron-3-ultra-550b-a55b"


def test_aceita_ultra_autorizado() -> None:
    assert validar_modelo_nemotron(ULTRA, (ULTRA,)) == ULTRA


@pytest.mark.parametrize("permitidos", [(), ("nvidia/nemotron-teste-sintetico",)])
def test_recusa_sem_autorizacao(permitidos: tuple[str, ...]) -> None:
    with pytest.raises(ValidationFailedError):
        validar_modelo_nemotron(ULTRA, permitidos)


@pytest.mark.parametrize(
    "entrada",
    [
        "",
        "outro-provedor/modelo",
        "claude",
        "nvidia/nemotron3-ultra",
        "nvidia/nemotron-",
        "nvidia/nemotron-.teste",
        "nvidia/nemotron--teste",
        " nvidia/nemotron-teste",
        "nvidia/nemotron-teste ",
        "nvidia/nemotron-t este",
        "nvidia/nemotron-teste\n",
        "nvidia/nemotron-teste\r",
        "nvidia/nemotron-teste\t",
        "nvidia/nemotron-teste\x00",
        "nvidia/nemotron-teste/extra",
        "nvidia//nemotron-teste",
        "../nvidia/nemotron-teste",
        "nvidia/nemotron-testé",
        "nvidia/nemotron-Teste",
        "NVIDIA/nemotron-teste",
        "nvidia/nemotron-teste;",
        "nvidia/nemotron-teste$(id)",
        "nvidia/nemotron-teste`id`",
        "nvidia/nemotron-teste|",
        "nvidia/nemotron-teste&",
        "nvidia/nemotron-teste>",
        "nvidia/nemotron-teste_",
    ],
)
def test_lista_nao_contorna_sintaxe(entrada: str) -> None:
    with pytest.raises(ValidationFailedError):
        validar_modelo_nemotron(entrada, (entrada,))


@pytest.mark.parametrize(
    "sufixo",
    ["teste-sintetico.", "teste-sintetico-", "3-ultraid"],
)
def test_aceita_variantes_sinteticas(sufixo: str) -> None:
    """Dados sintéticos: não afirmam a existência de modelos remotos."""
    modelo = PREFIXO_NEMOTRON + sufixo
    assert validar_modelo_nemotron(modelo, (modelo,)) == modelo


def test_limite_128() -> None:
    """Identificador sintético no limite permitido."""
    assert MODELO_NEMOTRON_MAX == 128
    modelo = PREFIXO_NEMOTRON + "a" * (128 - len(PREFIXO_NEMOTRON))
    assert len(modelo) == 128
    assert validar_modelo_nemotron(modelo, (modelo,)) == modelo


def test_recusa_129() -> None:
    """Identificador sintético acima do limite."""
    modelo = PREFIXO_NEMOTRON + "a" * (129 - len(PREFIXO_NEMOTRON))
    assert len(modelo) == 129
    with pytest.raises(ValidationFailedError, match="excede o limite"):
        validar_modelo_nemotron(modelo, (modelo,))


def test_erro_nao_expoe_entrada() -> None:
    entrada = "nvidia/nemotron-teste;MARCADOR_PRIVADO"
    with pytest.raises(ValidationFailedError) as erro:
        validar_modelo_nemotron(entrada, (entrada,))
    assert "MARCADOR_PRIVADO" not in str(erro.value)

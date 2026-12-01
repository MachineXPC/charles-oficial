"""Validação local de identificadores NVIDIA Nemotron."""

from __future__ import annotations

from .errors import ValidationFailedError

MODELO_NEMOTRON_MAX = 128
PREFIXO_NEMOTRON = "nvidia/nemotron-"


def validar_modelo_nemotron(modelo: str, modelos_permitidos: tuple[str, ...]) -> str:
    """Valida sintaxe e autorização, sem comprovar disponibilidade remota.

    Retorna o identificador original, sem normalização.
    Levanta ValidationFailedError sem reproduzir a entrada inválida.
    """
    if not modelos_permitidos:
        raise ValidationFailedError("Nenhum modelo Nemotron permitido configurado.")

    if modelo not in modelos_permitidos:
        raise ValidationFailedError("Modelo Nemotron não permitido.")

    if len(modelo) > MODELO_NEMOTRON_MAX:
        raise ValidationFailedError("Identificador de modelo Nemotron excede o limite de 128 caracteres.")

    if not modelo.startswith(PREFIXO_NEMOTRON):
        raise ValidationFailedError("Prefixo de modelo Nemotron inválido.")

    sufixo = modelo[len(PREFIXO_NEMOTRON) :]
    if not sufixo:
        raise ValidationFailedError("Identificador de modelo Nemotron sem sufixo.")

    primeiro = sufixo[0]
    if not ("a" <= primeiro <= "z" or "0" <= primeiro <= "9"):
        raise ValidationFailedError("Sufixo deve começar com letra minúscula ASCII ou dígito.")

    for caractere in sufixo:
        if not ("a" <= caractere <= "z" or "0" <= caractere <= "9" or caractere in ".-"):
            raise ValidationFailedError("Identificador de modelo Nemotron contém caractere inválido.")

    return modelo

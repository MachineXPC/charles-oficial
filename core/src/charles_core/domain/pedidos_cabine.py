"""Pedidos prontos da Cabine (V3, CAB-07, CAB-10, CAB-13, CAB-15, CAB-18): mensagens ao agente
montadas a partir de MODELOS FIXOS + texto do Daniel. Viram uma mensagem comum (chegam quando o
agente termina a vez, então não interrompem). O modelo de commit diz explicitamente para NÃO
commitar (R10): sugerir a mensagem é do agente, fazer o commit é do Daniel."""

from __future__ import annotations

from enum import StrEnum

from .errors import ValidationFailedError

TEXTO_MAX = 1500


class Pedido(StrEnum):
    POR_QUE = "por-que"  # CAB-10
    ALTERNATIVAS = "alternativas"  # CAB-07
    LATERAL = "lateral"  # CAB-13
    COMMIT = "commit"  # CAB-15
    AULA = "aula"  # CAB-18


MODELOS = {
    Pedido.POR_QUE: "Por que você fez esta mudança? Explique o motivo em poucas linhas. Não mude nada agora.",
    Pedido.ALTERNATIVAS: (
        "Antes de seguir, proponha DUAS abordagens diferentes para isto, com prós e contras de cada uma, "
        "e me pergunte qual prefiro (use a pergunta com opções). Não implemente nenhuma ainda."
    ),
    Pedido.LATERAL: "Pergunta rápida (responda em poucas linhas, sem mudar o que está fazendo):",
    Pedido.COMMIT: (
        "Sugira uma mensagem de commit em português, curta e clara, para as mudanças atuais. "
        "NÃO faça o commit nem o push: só escreva a mensagem para eu revisar."
    ),
    Pedido.AULA: (
        "Modo aula: a partir de agora, para cada mudança, explique o porquê em linguagem simples "
        "(estou estudando). Continue o trabalho normalmente."
    ),
}


def montar_pedido(pedido: Pedido, texto: str | None, trecho: str | None) -> str:
    """`texto` é do Daniel; `trecho` é o contexto (arquivo:linha + linhas do diff), já montado."""
    extra = (texto or "").strip()
    if pedido is Pedido.LATERAL and not extra:
        raise ValidationFailedError("Escreva a pergunta.")
    if len(extra) > TEXTO_MAX:
        raise ValidationFailedError(f"Texto com mais de {TEXTO_MAX} caracteres.")
    partes = [MODELOS[pedido]]
    if extra:
        partes.append(extra if pedido is Pedido.LATERAL else f"Observação do Daniel: {extra}")
    if trecho:
        partes.append(trecho)
    return "\n\n".join(partes)

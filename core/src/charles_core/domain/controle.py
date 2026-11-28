"""PARAR: pausar, retomar, encerrar e o botão de pânico. Regras puras, sem banco nem rede.

Por que a pausa é *cooperativa*: o Charles não tem como congelar um processo do Claude Code de
fora sem um runtime (tmux) na máquina dos agentes. O que ele tem com certeza é o hook: antes de cada
ferramenta, um hook síncrono e rápido pergunta ao Core "estou pausado?" e, se sim, a ferramenta é
recusada com uma mensagem clara. O agente para na próxima ação, não no meio dela. A parada
imediata (Esc/C-c na sessão) é trabalho do runtime, quando existir (porta RuntimeAgentes)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

MOTIVO_MAX = 200


class Comando(StrEnum):
    """O que o Daniel mandou um agente fazer. Gravado por agente (tabela agente_controle)."""

    SEGUIR = "seguir"  # normal
    PAUSAR = "pausar"  # a próxima ferramenta é recusada até retomar
    ENCERRAR = "encerrar"  # termine a vez; o runtime encerra a sessão se não terminar


@dataclass(frozen=True, slots=True)
class ControleAgente:
    agente: str
    comando: Comando
    motivo: str | None
    por: str
    em: datetime


@dataclass(frozen=True, slots=True)
class EstadoGeral:
    """Estado que vale para todos: "pausar todos" e o pânico.

    pausa_geral também pausa um agente que aparecer DEPOIS do PARAR (senão um agente novo
    escaparia da parada). Pânico é pausa geral + tela travada em todas as janelas; sair dele
    exige o PIN."""

    pausa_geral: bool = False
    panico: bool = False
    desde: datetime | None = None
    por: str | None = None


@dataclass(frozen=True, slots=True)
class Veredito:
    """O que o hook de pausa responde ao agente."""

    pausado: bool
    encerrar: bool
    motivo: str | None


def veredito(geral: EstadoGeral, proprio: ControleAgente | None) -> Veredito:
    """Junta o estado geral e o do agente. Encerrar vence pausar; o pânico vence tudo."""
    if proprio is not None and proprio.comando is Comando.ENCERRAR:
        return Veredito(True, True, proprio.motivo or "O Daniel pediu para encerrar esta sessão.")
    if geral.panico:
        return Veredito(True, False, "Botão de pânico do Charles: todos os agentes estão parados.")
    if proprio is not None and proprio.comando is Comando.PAUSAR:
        return Veredito(True, False, proprio.motivo or "O Daniel pausou este agente pelo Charles.")
    if geral.pausa_geral:
        return Veredito(True, False, "O Daniel pausou todos os agentes pelo Charles.")
    return Veredito(False, False, None)


def mensagem_para_o_agente(v: Veredito) -> str:
    """Texto que o Claude lê quando a ferramenta é recusada. Diz o que fazer, sem ambiguidade."""
    if v.encerrar:
        return f"{v.motivo} Não chame mais ferramentas: resuma o que fez e termine a sua vez agora."
    return (
        f"{v.motivo} Não tente de novo nem contorne: termine a sua vez e espere. "
        "Quando o Daniel retomar, você recebe a mensagem para continuar."
    )


def retomar_exige_pin(geral: EstadoGeral) -> bool:
    """Matriz de PIN (6.7): retomar de uma pausa comum não pede PIN; depois do pânico, pede."""
    return geral.panico

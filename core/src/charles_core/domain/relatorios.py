"""Resumo dos agentes (V3, NUC-17): fatos e texto, regras puras.

O texto vai para o Telegram (servidores de fora): leva só CONTAGENS e nomes de agentes. Nunca o
comando, o resumo de um pedido, uma resposta ou o texto de uma nota (R3: o Telegram só avisa)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

AGENTES_NO_TEXTO = 6


@dataclass(frozen=True, slots=True)
class UsoAgente:
    agente: str
    acoes: int
    minutos: float


@dataclass(frozen=True, slots=True)
class FatosAgentes:
    desde: datetime
    ate: datetime
    dias: int
    pedidos: int
    aprovadas_por_voce: int
    negadas_por_voce: int
    negadas_por_regra: int
    aprovadas_pelo_modo: int
    expiradas: int
    esperando_agora: int
    sugestoes_de_nota: int
    uso: tuple[UsoAgente, ...]
    missoes: str | None = None  # MIS-07: linha só com contagens (domain/missoes.linha_telegram)


def texto_resumo(f: FatosAgentes) -> str:
    titulo = "Resumo do dia" if f.dias == 1 else f"Resumo dos últimos {f.dias} dias"
    linhas = [f"🤖 {titulo} · agentes do Charles · {f.ate:%d/%m}"]
    if not f.pedidos and not f.uso:
        linhas.append("• Nenhum agente trabalhou no período.")
    else:
        linhas.append(
            f"• Pedidos: {f.pedidos} · você aprovou {f.aprovadas_por_voce}, negou {f.negadas_por_voce}"
            + (f" · suas regras negaram {f.negadas_por_regra}" if f.negadas_por_regra else "")
            + (f" · leitura aprovada pelo modo {f.aprovadas_pelo_modo}" if f.aprovadas_pelo_modo else "")
            + (f" · expiraram {f.expiradas}" if f.expiradas else "")
        )
        for u in sorted(f.uso, key=lambda u: -u.acoes)[:AGENTES_NO_TEXTO]:
            linhas.append(f"   – {u.agente}: {u.acoes} ações, {u.minutos:.0f} min ativo")
        if len(f.uso) > AGENTES_NO_TEXTO:
            linhas.append(f"   – e mais {len(f.uso) - AGENTES_NO_TEXTO} agente(s)")
    if f.esperando_agora:
        linhas.append(f"• ⏳ {f.esperando_agora} pedido(s) esperando você agora")
    if f.sugestoes_de_nota:
        linhas.append(f"• 📝 {f.sugestoes_de_nota} sugestão(ões) de nota para revisar")
    if f.missoes:
        linhas.append(f.missoes)
    linhas.append("Detalhes só no painel.")
    return "\n".join(linhas)


def texto_markdown(f: FatosAgentes) -> str:
    """Exportação (NUC-32): o mesmo conteúdo do resumo, em Markdown, para guardar."""
    corpo = [
        f"# Resumo dos agentes — {f.desde:%d/%m/%Y %H:%M} a {f.ate:%d/%m/%Y %H:%M}",
        "",
        "| Pedidos | Você aprovou | Você negou | Regras negaram | Modo aprovou (leitura) | Expiraram | Esperando |",
        "|---|---|---|---|---|---|---|",
        f"| {f.pedidos} | {f.aprovadas_por_voce} | {f.negadas_por_voce} | {f.negadas_por_regra}"
        f" | {f.aprovadas_pelo_modo} | {f.expiradas} | {f.esperando_agora} |",
        "",
        "| Agente | Ações | Minutos ativo | Tokens |",
        "|---|---|---|---|",
    ]
    corpo += [f"| {u.agente} | {u.acoes} | {u.minutos:.0f} | n/d |" for u in f.uso]
    corpo += ["", f"Sugestões de nota esperando revisão: {f.sugestoes_de_nota}", ""]
    return "\n".join(corpo)

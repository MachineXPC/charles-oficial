"""Cartão de pedido da Cabine (V3, CAB-04): tudo que o Daniel precisa para decidir, num lugar só.

Só regras puras e textos FIXOS. Nada aqui é gerado por modelo: "se negar…" e a explicação do risco
são escritos por ferramenta e por nível, para o Daniel poder confiar que o cartão não "vende" a
ação. Arquivos citados num comando são uma ESTIMATIVA (o cartão diz isso)."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass

from .agentes import Decisao, EstadoPasso, Passo, Risco, TipoDecisao

ARQUIVOS_MAX = 10
_EDICAO = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
_PARECE_CAMINHO = re.compile(r"^(?:~|\.{1,2})?/?[\w.@+-]+(?:/[\w.@+-]*)+$|^[\w@+-][\w.@+-]*\.[A-Za-z0-9]{1,8}$")

SE_NEGAR = {
    "Bash": "O comando não roda. O agente recebe a negativa e costuma tentar outro caminho ou te perguntar.",
    "edicao": "O arquivo não é alterado. O agente recebe a negativa e pode propor outra mudança.",
    "WebFetch": "A página não é baixada. O agente segue sem ela ou pede outra fonte.",
    "WebSearch": "Nada é buscado na internet. O agente segue com o que já tem.",
    "Task": "O subagente não é iniciado. O agente principal continua sozinho.",
    "pergunta": "Sem resposta, o agente continua esperando você (ou você responde no terminal dele).",
    "outra": "A ferramenta não roda e o agente recebe a negativa.",
}
POR_QUE_RISCO = {
    Risco.LEITURA: "Reconhecido com certeza como somente leitura (lista fechada de comandos).",
    Risco.NORMAL: "Não foi reconhecido como somente leitura: pode mudar arquivos ou estado. Na dúvida, é risco.",
    Risco.ALTO: "Mexe com rede, permissões, instalação, git que altera o histórico ou arquivos sensíveis.",
    Risco.IRREVERSIVEL: "Pode apagar ou sobrescrever algo sem volta (rm, push forçado, formatação…).",
}


@dataclass(frozen=True, slots=True)
class Cartao:
    decisao_id: int
    agente: str
    tipo: TipoDecisao
    ferramenta: str | None
    intencao: str | None  # o passo do plano em andamento, se o agente usa o TodoWrite
    comando: str | None
    arquivos: tuple[str, ...]
    arquivos_estimados: bool  # True = tirados do texto do comando (pode faltar ou sobrar)
    risco: Risco
    por_que_risco: str
    se_negar: str


def _chave_ferramenta(d: Decisao) -> str:
    if d.tipo is TipoDecisao.PERGUNTA:
        return "pergunta"
    f = d.ferramenta or ""
    if f in _EDICAO:
        return "edicao"
    if f == "Agent":
        return "Task"
    return f if f in SE_NEGAR else "outra"


def _comando(d: Decisao) -> str | None:
    if d.ferramenta == "Bash":
        texto = (d.detalhe or d.resumo.removeprefix("Bash: ")).strip()
        return texto.split("\n", 1)[0] or None
    return d.detalhe.split("\n", 1)[0] if d.detalhe else None


def arquivos_do_comando(comando: str) -> tuple[str, ...]:
    """Palavras do comando que parecem caminho de arquivo. Estimativa: não entende o shell."""
    try:
        palavras = shlex.split(comando, comments=True)
    except ValueError:
        palavras = comando.split()
    vistos: list[str] = []
    for palavra in palavras:
        p = palavra.strip("'\"")
        if p.startswith("-") or "://" in p or not _PARECE_CAMINHO.match(p) or p in vistos:
            continue
        vistos.append(p)
        if len(vistos) >= ARQUIVOS_MAX:
            break
    return tuple(vistos)


def montar_cartao(d: Decisao, plano: tuple[Passo, ...]) -> Cartao:
    intencao = next((p.texto for p in plano if p.estado is EstadoPasso.FAZENDO), None)
    comando = _comando(d)
    arquivos: tuple[str, ...]
    if d.ferramenta in _EDICAO:
        caminho = d.resumo.removeprefix(f"{d.ferramenta} ").strip()
        arquivos, estimados = ((caminho,) if caminho else ()), False
    elif d.ferramenta == "Bash" and comando:
        arquivos, estimados = arquivos_do_comando(comando), True
    else:
        arquivos, estimados = (), False
    return Cartao(
        decisao_id=d.id,
        agente=d.agente,
        tipo=d.tipo,
        ferramenta=d.ferramenta,
        intencao=intencao,
        comando=comando,
        arquivos=arquivos,
        arquivos_estimados=estimados,
        risco=d.risco,
        por_que_risco=POR_QUE_RISCO[d.risco],
        se_negar=SE_NEGAR[_chave_ferramenta(d)],
    )

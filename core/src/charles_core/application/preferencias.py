"""Preferências do painel por usuário (NUC-30, NUC-33): edição, tema, densidade, atalhos, perfis.

Ficam no servidor (não no navegador) para valerem em todas as janelas e monitores e sobreviverem a
reinício. Lista FECHADA de chaves, cada uma com validação própria: o painel não consegue guardar
qualquer coisa, e nada daqui vira instrução para agente."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..domain.agentes import ocultar_segredos
from ..domain.errors import ValidationFailedError
from ..domain.macros import validar_macros
from .barramento import Barramento
from .ports import Clock, PreferenciasRepository

VALOR_MAX = 32_000  # bytes do JSON de UMA chave (os modelos de missão têm objetivos longos)
_ATALHO_RE = re.compile(r"^[a-z0-9:._-]{1,60}$")
_TECLA_RE = re.compile(r"^(Ctrl\+|Alt\+|Shift\+|Meta\+){0,3}[A-Za-z0-9.,;/\[\]\\`'=+\-]{1,10}$")


def _escolha(*opcoes: str) -> Callable[[Any], Any]:
    def validar(v: Any) -> Any:
        if v not in opcoes:
            raise ValidationFailedError(f"Use um destes valores: {', '.join(opcoes)}.")
        return v

    return validar


def _fonte(v: Any) -> Any:
    if not isinstance(v, int) or isinstance(v, bool) or not 12 <= v <= 22:
        raise ValidationFailedError("Tamanho de fonte entre 12 e 22.")
    return v


def _atalhos(v: Any) -> Any:
    if not isinstance(v, dict) or len(v) > 80:
        raise ValidationFailedError("Atalhos: um objeto {ação: tecla}, até 80.")
    for acao, tecla in v.items():
        if not _ATALHO_RE.fullmatch(str(acao)) or not isinstance(tecla, str) or not _TECLA_RE.fullmatch(tecla):
            raise ValidationFailedError(f"Atalho inválido: {acao}.")
    return v


def _layout(v: Any) -> Any:
    # Perfis de layout: {"<sistema>.<edição>": {"recolhidos": [...], "visao": "..."}}. Só formato.
    if not isinstance(v, dict) or len(v) > 12:
        raise ValidationFailedError("Perfis de layout: um objeto com até 12 entradas.")
    for chave, perfil in v.items():
        if not re.fullmatch(r"^[a-z0-9]{1,10}\.[a-z0-9]{1,10}$", str(chave)) or not isinstance(perfil, dict):
            raise ValidationFailedError(f"Perfil de layout inválido: {chave}.")
    return v


def _recentes(v: Any) -> Any:
    if not isinstance(v, list) or len(v) > 20 or not all(isinstance(x, str) and _ATALHO_RE.fullmatch(x) for x in v):
        raise ValidationFailedError("Recentes: lista de até 20 ids de ação.")
    return v


def _momento(v: Any) -> Any:
    """Data/hora ISO (ex.: a última vez que o Daniel viu o resumo das missões) ou null."""
    if v is None:
        return None
    if not isinstance(v, str) or len(v) > 40:
        raise ValidationFailedError("Use uma data/hora ISO.")
    try:
        datetime.fromisoformat(v)
    except ValueError:
        raise ValidationFailedError("Use uma data/hora ISO.") from None
    return v


_NOME_LISTA_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}$")
CHECKLIST_ITENS_MAX = 25
CHECKLIST_ITEM_MAX = 160

# CAB-17: modelos de partida. São só lembretes para o Daniel na revisão — nada aqui vai a agente.
CHECKLISTS_PADRAO: dict[str, list[str]] = {
    "seguranca": [
        "Nenhum segredo, token ou senha no diff",
        "Entrada de fora é validada (tamanho, formato) antes de usar",
        "Sem shell montado com texto de fora (subprocess com lista de argumentos)",
        "Rota nova exige o escopo certo; nada de painel vira escopo de token",
        "Texto de agente passa por limpar_texto antes de gravar ou mostrar",
    ],
    "desempenho": [
        "Sem laço de fundo novo (ou com intervalo e motivo escritos)",
        "Dados retidos com limite de linhas e dias",
        "Consulta ao banco usa índice; sem N+1",
        "Front: componente novo carregado por import() só no sistema que usa",
    ],
    "acessibilidade": [
        "Tudo funciona só com o teclado; foco visível",
        "Rótulos (aria-label) em campos e botões só com ícone",
        "Mudança importante anunciada com aria-live",
        "Contraste de texto 4,5:1 (use os tokens)",
        "Respeita prefers-reduced-motion",
    ],
}


def _item_ok(i: Any) -> bool:
    return isinstance(i, str) and bool(i.strip()) and len(i) <= CHECKLIST_ITEM_MAX and all(ord(c) >= 32 for c in i)


def _checklists(v: Any) -> Any:
    """{nome: [item, ...]}: até 6 listas e 25 itens de até 160 caracteres, uma linha cada."""
    if not isinstance(v, dict) or len(v) > 6:
        raise ValidationFailedError("Checklists: um objeto {nome: [itens]}, até 6 listas.")
    limpo: dict[str, list[str]] = {}
    for nome, itens in v.items():
        if not _NOME_LISTA_RE.fullmatch(str(nome)):
            raise ValidationFailedError(f"Nome de checklist inválido: {nome} (minúsculas, números e '-').")
        if not isinstance(itens, list) or len(itens) > CHECKLIST_ITENS_MAX:
            raise ValidationFailedError(f"Checklist {nome}: lista de até {CHECKLIST_ITENS_MAX} itens.")
        if not all(_item_ok(i) for i in itens):
            raise ValidationFailedError(
                f"Checklist {nome}: cada item é uma linha de até {CHECKLIST_ITEM_MAX} caracteres."
            )
        limpo[str(nome)] = [i.strip() for i in itens]
    return limpo


SNIPPETS_MAX = 30
SNIPPET_TITULO_MAX = 60
SNIPPET_TEXTO_MAX = 1000


def _snippets(v: Any) -> Any:
    """OFI-13: [{titulo, texto}] do Daniel — comandos e trechos que ele copia. O painel só copia
    para a área de transferência: nada daqui roda sozinho nem vai a agente."""
    if not isinstance(v, list) or len(v) > SNIPPETS_MAX:
        raise ValidationFailedError(f"Snippets: lista de até {SNIPPETS_MAX}.")
    limpo: list[dict[str, str]] = []
    for s in v:
        if not isinstance(s, dict) or set(s) != {"titulo", "texto"}:
            raise ValidationFailedError("Cada snippet é {titulo, texto}.")
        titulo, texto = s["titulo"], s["texto"]
        if not _item_ok(titulo) or len(titulo) > SNIPPET_TITULO_MAX:
            raise ValidationFailedError(f"Título do snippet: uma linha de até {SNIPPET_TITULO_MAX} caracteres.")
        if not isinstance(texto, str) or not texto.strip() or len(texto) > SNIPPET_TEXTO_MAX:
            raise ValidationFailedError(f"Texto do snippet: até {SNIPPET_TEXTO_MAX} caracteres.")
        if any(ord(c) < 32 and c not in "\n\t" for c in texto):
            raise ValidationFailedError("Texto do snippet com caractere de controle.")
        if ocultar_segredos(texto) != texto or ocultar_segredos(titulo) != titulo:
            # O banco e a tela não são cofre (R4): segredo fica no charles-secret, não num snippet.
            raise ValidationFailedError("Esse snippet parece ter um segredo (token/senha). Não guarde segredos aqui.")
        limpo.append({"titulo": titulo.strip(), "texto": texto.rstrip()})
    return limpo


MODELOS_MAX = 15
# Campos do formulário de missão nova (os mesmos nomes do front). Valores são o TEXTO do formulário:
# a missão criada a partir do modelo passa pela validação normal de POST /missoes.
CAMPOS_MODELO = {
    "titulo": 120,
    "objetivo": 4000,
    "criterios": 2000,
    "prioridade": 10,
    "repositorio": 300,
    "max_acoes": 10,
    "max_minutos": 10,
    "pastas": 1000,
    "ferramentas": 500,
    "horario": 20,
}


def _modelos_missao(v: Any) -> Any:
    """MIS-12: [{nome, campos}] — modelos que o DANIEL escreveu (nunca texto de agente, R11)."""
    if not isinstance(v, list) or len(v) > MODELOS_MAX:
        raise ValidationFailedError(f"Modelos de missão: lista de até {MODELOS_MAX}.")
    nomes: set[str] = set()
    limpo: list[dict[str, Any]] = []
    for mod in v:
        if not isinstance(mod, dict) or set(mod) != {"nome", "campos"}:
            raise ValidationFailedError("Cada modelo é {nome, campos}.")
        nome, campos = mod["nome"], mod["campos"]
        if not _item_ok(nome) or len(nome) > 40 or nome.strip() in nomes:
            raise ValidationFailedError("Nome do modelo: uma linha de até 40 caracteres, sem repetir.")
        if not isinstance(campos, dict) or not set(campos) <= set(CAMPOS_MODELO):
            raise ValidationFailedError(f"Campos do modelo: só {', '.join(CAMPOS_MODELO)}.")
        for chave, valor in campos.items():
            if not isinstance(valor, str) or len(valor) > CAMPOS_MODELO[chave]:
                raise ValidationFailedError(f"Campo {chave} do modelo: texto de até {CAMPOS_MODELO[chave]}.")
        nomes.add(nome.strip())
        limpo.append({"nome": nome.strip(), "campos": dict(campos)})
    return limpo


def _booleano(v: Any) -> Any:
    if not isinstance(v, bool):
        raise ValidationFailedError("Valor: true ou false.")
    return v


VALIDADORES: dict[str, Callable[[Any], Any]] = {
    "macros": validar_macros,
    "foco": _booleano,
    "modelos_missao": _modelos_missao,
    "snippets": _snippets,
    "checklists": _checklists,
    "missoes_visto_em": _momento,
    "ui": _escolha("v2", "v3"),
    "edicao": _escolha("auto", "1tela", "3telas"),
    "tema": _escolha("escuro", "claro"),
    "densidade": _escolha("auto", "baixa", "media", "alta"),
    "movimento": _escolha("auto", "reduzido"),
    "fonte": _fonte,
    "atalhos": _atalhos,
    "layout": _layout,
    "recentes": _recentes,
}
PADROES: dict[str, Any] = {
    "ui": "v2",  # a etapa 8 troca para v3
    "edicao": "auto",
    "tema": "escuro",
    "densidade": "auto",
    "movimento": "auto",
    "fonte": 15,
    "atalhos": {},
    "layout": {},
    "recentes": [],
    "missoes_visto_em": None,
    "checklists": CHECKLISTS_PADRAO,
    "snippets": [],
    "modelos_missao": [],
    "foco": False,
    "macros": [],
}


_CHAVE_FOCO = "foco"


class PreferenciasService:
    def __init__(self, repo: PreferenciasRepository, clock: Clock, barramento: Barramento) -> None:
        self._repo = repo
        self._clock = clock
        self._barramento = barramento

    def todas(self, usuario: str | None) -> dict[str, Any]:
        """Padrões + o que o usuário gravou. Valor gravado que ficou inválido volta ao padrão."""
        saida = dict(PADROES)
        if usuario is None:
            return saida
        for chave, bruto in self._repo.todas(usuario).items():
            if chave not in VALIDADORES:
                continue
            try:
                saida[chave] = VALIDADORES[chave](json.loads(bruto))
            except (ValueError, ValidationFailedError):
                continue
        return saida

    def gravar(self, usuario: str, chave: str, valor: Any) -> dict[str, Any]:
        validar = VALIDADORES.get(chave)
        if validar is None:
            raise ValidationFailedError(f"Preferência desconhecida: {chave}.")
        limpo = validar(valor)
        bruto = json.dumps(limpo, ensure_ascii=False, separators=(",", ":"))
        if len(bruto) > VALOR_MAX:
            raise ValidationFailedError("Preferência grande demais.")
        self._repo.gravar(usuario, chave, bruto, self._clock.now())
        self._barramento.publicar("preferencias")
        return self.todas(usuario)

    def foco_ligado(self) -> bool:
        """MIS-18: o Telegram é um chat só (o do Daniel), então basta um usuário em foco."""
        return self._repo.alguem_com(_CHAVE_FOCO, "true")

    def restaurar(self, usuario: str, chave: str) -> dict[str, Any]:
        if chave not in VALIDADORES:
            raise ValidationFailedError(f"Preferência desconhecida: {chave}.")
        self._repo.apagar(usuario, chave)
        self._barramento.publicar("preferencias")
        return self.todas(usuario)

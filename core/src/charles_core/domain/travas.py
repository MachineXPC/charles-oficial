"""Arquivos travados (V3, OFI-05): o Daniel diz "este agente não mexe aqui".

Três camadas, porque nenhuma sozinha é garantia:
  1. uma regra NEGAR (regras ensinadas) para Edit/Write/MultiEdit/NotebookEdit naquele caminho —
     vale quando o Claude Code pede permissão para editar (o padrão);
  2. um aviso ao agente (mensagem) e o caminho no prompt quando ele é iniciado pela Oficina;
  3. a verificação no diff: se um arquivo travado mudou mesmo assim (por Bash, ou com o modo
     acceptEdits), a Cabine/Oficina mostra em destaque.
Limite honesto: um comando de shell pode escrever no arquivo sem passar pela regra; a camada 3
mostra, mas não impede."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .git import validar_caminho_relativo

TRAVAS_POR_AGENTE = 20
FERRAMENTAS_DE_EDICAO = ("Edit", "Write", "MultiEdit", "NotebookEdit")


@dataclass(frozen=True, slots=True)
class Trava:
    agente: str
    caminho: str
    regra_id: int
    por: str
    em: datetime


def validar_trava(caminho: str) -> str:
    return validar_caminho_relativo(caminho.strip().rstrip("/"))


def padrao_regra(caminho: str) -> str:
    """Regex sobre o texto que as regras recebem (o detalhe do pedido, ou o resumo se não houver):
      Edit/Write  detalhe "core/auth.py\\n- …"   resumo "Edit core/auth.py"
      MultiEdit/NotebookEdit  detalhe JSON {"file_path": "/abs/…/core/auth.py", …}
    Casa o caminho e o que estiver dentro dele (se for pasta). Na dúvida, casa a mais (fail-closed)."""
    ferramentas = "|".join(FERRAMENTAS_DE_EDICAO)
    c = re.escape(caminho)
    texto = rf"^(?:(?:{ferramentas}) )?(?:\./)?{c}(?:/[^\n]*)?(?:\n|$)"
    json = rf"\"(?:file_path|notebook_path)\": \"(?:[^\"]*/)?{c}(?:/[^\"]*)?\""
    return f"{texto}|{json}"

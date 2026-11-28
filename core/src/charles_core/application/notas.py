"""Notas e memória do Charles (V3, NUC-12).

O Daniel cria, edita, apaga e marca "usar como contexto". Um agente só sugere (fila de sugestões,
limitada por agente); a sugestão fica parada até o Daniel promover ou rejeitar (R11). Tudo que é
texto passa por limpar_texto antes de gravar (R4) e toda mudança do Daniel vai para a auditoria."""

from __future__ import annotations

from dataclasses import replace

from ..domain.agentes import limpar_texto, validar_nome
from ..domain.errors import NotFoundError, RateLimitedError, ValidationFailedError
from ..domain.notas import (
    SUGESTOES_MAX,
    TEXTO_MAX,
    TITULO_MAX,
    Escopo,
    EstadoNota,
    Nota,
    Origem,
    contexto_para,
    marcar_contexto,
    normalizar_tags,
    promover,
    rejeitar,
    validar_escopo,
)
from .barramento import Barramento
from .ports import AuditLog, Clock, NotasRepository

LISTA_MAX = 200


class NotasService:
    def __init__(self, repo: NotasRepository, clock: Clock, barramento: Barramento, auditoria: AuditLog) -> None:
        self._repo = repo
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria

    # ------------------------------------------------------------------ leitura
    def listar(
        self,
        escopo: Escopo | None = None,
        alvo: str | None = None,
        estado: EstadoNota | None = None,
        tag: str | None = None,
        limite: int = 100,
    ) -> list[Nota]:
        return self._repo.listar(escopo, alvo, estado, tag, max(1, min(limite, LISTA_MAX)))

    def obter(self, nid: int) -> Nota:
        n = self._repo.obter(nid)
        if n is None:
            raise NotFoundError("Nota não encontrada.")
        return n

    def contexto_de(self, agente: str, projeto: str | None = None) -> list[Nota]:
        """O que pode entrar no prompt de um agente (só o marcado pelo Daniel, R11)."""
        return contexto_para(self._repo.listar(None, None, EstadoNota.ATIVA, None, LISTA_MAX), agente, projeto)

    # ------------------------------------------------------------------ Daniel
    def criar(
        self,
        escopo: Escopo,
        alvo: str | None,
        titulo: str,
        texto: str,
        tags: list[str],
        quem: str,
        contexto: bool = False,
    ) -> Nota:
        agora = self._clock.now()
        nota = Nota(
            0,
            escopo,
            validar_escopo(escopo, alvo),
            _titulo(titulo),
            _texto(texto),
            normalizar_tags(tags),
            Origem.DANIEL,
            EstadoNota.ATIVA,
            contexto,
            quem,
            agora,
            agora,
        )
        nova = self._repo.criar(nota)
        self._registrar("notas_criada", nova, quem)
        return nova

    def editar(self, nid: int, titulo: str, texto: str, tags: list[str], quem: str) -> Nota:
        n = replace(
            self.obter(nid),
            titulo=_titulo(titulo),
            texto=_texto(texto),
            tags=normalizar_tags(tags),
            atualizada_em=self._clock.now(),
        )
        self._repo.salvar(n)
        self._registrar("notas_editada", n, quem)
        return n

    def promover(self, nid: int, quem: str) -> Nota:
        n = promover(self.obter(nid), self._clock.now())
        self._repo.salvar(n)
        self._registrar("notas_promovida", n, quem)
        return n

    def rejeitar(self, nid: int, quem: str) -> Nota:
        n = rejeitar(self.obter(nid), self._clock.now())
        self._repo.salvar(n)
        self._registrar("notas_rejeitada", n, quem)
        return n

    def usar_como_contexto(self, nid: int, usar: bool, quem: str) -> Nota:
        n = marcar_contexto(self.obter(nid), usar, self._clock.now())
        self._repo.salvar(n)
        self._registrar("notas_contexto" if usar else "notas_sem_contexto", n, quem)
        return n

    def apagar(self, nid: int, quem: str) -> None:
        n = self.obter(nid)
        self._repo.apagar(nid)
        self._registrar("notas_apagada", n, quem)

    # ------------------------------------------------------------------ agente (só sugere)
    def sugerir(self, agente: str, titulo: str, texto: str, tags: list[str]) -> Nota:
        nome = validar_nome(agente)
        if self._repo.sugeridas_de(nome) >= SUGESTOES_MAX:
            raise RateLimitedError(f"O agente já tem {SUGESTOES_MAX} sugestões esperando o Daniel.", 300)
        agora = self._clock.now()
        nota = Nota(
            0,
            Escopo.AGENTE,
            nome,
            _titulo(titulo),
            _texto(texto),
            normalizar_tags(tags),
            Origem.AGENTE,
            EstadoNota.SUGERIDA,
            False,  # nunca: só o Daniel liga o "usar como contexto"
            nome,
            agora,
            agora,
        )
        nova = self._repo.criar(nota)
        self._barramento.publicar("notas")
        return nova

    def _registrar(self, evento: str, n: Nota, quem: str) -> None:
        self._auditoria.record(evento, self._clock.now(), None, f"{quem}: nota {n.id} ({n.titulo[:60]})")
        self._barramento.publicar("notas")


def _titulo(texto: str) -> str:
    t = limpar_texto(texto, TITULO_MAX, uma_linha=True)
    if not t:
        raise ValidationFailedError("Dê um título à nota.")
    return t


def _texto(texto: str) -> str:
    return limpar_texto(texto, TEXTO_MAX) or ""

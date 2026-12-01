"""Regras que o Daniel ensina (V3, CAB-08) e precedentes (CAB-09).

As regras ficam em memória (lista pequena, relida a cada mudança) porque são consultadas em TODO
pedido de permissão: assim o hook não espera uma leitura de disco a mais. Só o painel cria, liga,
desliga ou apaga regras (agentes:decide); tudo vai para a auditoria."""

from __future__ import annotations

import threading

from ..domain.agentes import Decisao, limpar_texto, validar_nome
from ..domain.errors import NotFoundError, ValidationFailedError
from ..domain.regras import (
    MOTIVO_MAX,
    Casamento,
    Efeito,
    Precedente,
    Regra,
    precedentes,
    primeira_regra,
    validar_padrao,
)
from .barramento import Barramento
from .ports import AuditLog, Clock, RegrasRepository

REGRAS_MAX = 200
HISTORICO = 300  # decisões da mesma ferramenta consultadas para achar precedentes


class RegrasService:
    def __init__(self, repo: RegrasRepository, clock: Clock, barramento: Barramento, auditoria: AuditLog) -> None:
        self._repo = repo
        self._clock = clock
        self._barramento = barramento
        self._auditoria = auditoria
        self._trava = threading.Lock()
        self._cache = repo.listar()

    def listar(self) -> list[Regra]:
        return list(self._cache)

    def avaliar(self, agente: str, ferramenta: str | None, texto: str) -> Regra | None:
        """Chamado pelo AgentesService antes da política do modo. Nunca levanta exceção (uma regex
        estranha não pode derrubar o pedido): na dúvida, não casa e o modo decide (que é esperar)."""
        try:
            return primeira_regra(self._cache, agente, ferramenta, texto)
        except Exception:  # pragma: no cover - validar_padrao já recusa regex inválida
            return None

    def criar(
        self,
        efeito: Efeito,
        casamento: Casamento,
        padrao: str,
        motivo: str,
        quem: str,
        ferramenta: str | None = None,
        agente: str | None = None,
    ) -> Regra:
        if len(self._cache) >= REGRAS_MAX:
            raise ValidationFailedError(f"No máximo {REGRAS_MAX} regras.")
        texto_motivo = limpar_texto(motivo, MOTIVO_MAX, uma_linha=True)
        if not texto_motivo:
            raise ValidationFailedError("Escreva o motivo (o agente lê quando a regra negar).")
        regra = Regra(
            0,
            efeito,
            casamento,
            validar_padrao(casamento, padrao),
            (ferramenta or "").strip() or None,
            validar_nome(agente) if agente else None,
            texto_motivo,
            True,
            quem,
            self._clock.now(),
        )
        nova = self._repo.criar(regra)
        self._mudou("regras_criada", nova, quem)
        return nova

    def ativar(self, rid: int, ativa: bool, quem: str) -> Regra:
        r = self._existente(rid)
        self._repo.ativar(rid, ativa)
        self._mudou("regras_ligada" if ativa else "regras_desligada", r, quem)
        return self._existente(rid)

    def apagar(self, rid: int, quem: str) -> None:
        r = self._existente(rid)
        self._repo.apagar(rid)
        self._mudou("regras_apagada", r, quem)

    def precedentes(self, d: Decisao) -> list[Precedente]:
        return precedentes(d, self._repo.historico(d.ferramenta, HISTORICO))

    def _existente(self, rid: int) -> Regra:
        r = self._repo.obter(rid)
        if r is None:
            raise NotFoundError("Regra não encontrada.")
        return r

    def _mudou(self, evento: str, r: Regra, quem: str) -> None:
        with self._trava:
            self._cache = self._repo.listar()
        detalhe = f"{quem}: regra {r.id} {r.efeito.value} {r.casamento.value} '{r.padrao[:60]}'"
        self._auditoria.record(evento, self._clock.now(), None, detalhe)
        self._barramento.publicar("agentes")

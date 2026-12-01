"""Travar arquivos por agente (V3, OFI-05). Ver domain/travas.py para as três camadas e o limite."""

from __future__ import annotations

import contextlib

from ..domain.agentes import validar_nome
from ..domain.errors import ConflictError, NotFoundError, ValidationFailedError
from ..domain.regras import Casamento, Efeito
from ..domain.runtime import tocou_travado
from ..domain.travas import TRAVAS_POR_AGENTE, Trava, padrao_regra, validar_trava
from .agentes import AgentesService
from .barramento import Barramento
from .ports import Clock, TravasRepository
from .regras import RegrasService


class TravasService:
    def __init__(
        self,
        repo: TravasRepository,
        regras: RegrasService,
        agentes: AgentesService,
        clock: Clock,
        barramento: Barramento,
    ) -> None:
        self._repo = repo
        self._regras = regras
        self._agentes = agentes
        self._clock = clock
        self._barramento = barramento

    def listar(self, agente: str | None = None) -> list[Trava]:
        return self._repo.listar(validar_nome(agente) if agente else None)

    def caminhos(self, agente: str) -> tuple[str, ...]:
        return tuple(t.caminho for t in self._repo.listar(agente))

    def tocados(self, agente: str, arquivos: list[str]) -> list[str]:
        """Camada 3: arquivos do diff que caem num caminho travado."""
        return tocou_travado(arquivos, self.caminhos(agente))

    def travar(self, agente: str, caminho: str, quem: str) -> Trava:
        nome, c = validar_nome(agente), validar_trava(caminho)
        atuais = self._repo.listar(nome)
        if any(t.caminho == c for t in atuais):
            raise ConflictError(f"{c} já está travado para {nome}.")
        if len(atuais) >= TRAVAS_POR_AGENTE:
            raise ValidationFailedError(f"No máximo {TRAVAS_POR_AGENTE} travas por agente.")
        motivo = f"{c} está travado pelo Daniel para este agente: não altere."
        regra = self._regras.criar(Efeito.NEGAR, Casamento.REGEX, padrao_regra(c), motivo, quem, agente=nome)
        trava = Trava(nome, c, regra.id, quem, self._clock.now())
        self._repo.gravar(trava)
        if self._agentes.agente(nome) is not None:
            self._agentes.enviar_mensagem(nome, f"O Daniel travou {c}: não altere este caminho.", quem)
        self._barramento.publicar("revisao")
        return trava

    def destravar(self, agente: str, caminho: str, quem: str) -> None:
        nome, c = validar_nome(agente), validar_trava(caminho)
        t = self._repo.apagar(nome, c)
        if t is None:
            raise NotFoundError("Trava não encontrada.")
        # Se o Daniel já tinha apagado a regra à mão, a trava sai do mesmo jeito.
        with contextlib.suppress(NotFoundError):
            self._regras.apagar(t.regra_id, quem)
        self._barramento.publicar("revisao")

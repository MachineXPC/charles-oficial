"""Entidades de domínio para Autorregeneração Supervisionada.

Estas entidades modelam o ciclo completo de detecção, diagnóstico, reprodução,
correção, testes, revisão, aprovação, aplicação, verificação e recuperação.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4


def now_iso() -> str:
    return datetime.now().isoformat()


def new_id() -> str:
    return str(uuid4())


class IncidenteStatus(StrEnum):
    NOVO = "novo"
    CLASSIFICADO = "classificado"
    REPRODUZINDO = "reproduzindo"
    CORRIGINDO = "corrigindo"
    TESTANDO = "testando"
    REVISANDO = "revisando"
    APROVANDO = "aprovando"
    APLICANDO = "aplicando"
    VERIFICANDO = "verificando"
    RECUPERANDO = "recuperando"
    CONCLUIDO = "concluido"
    ARQUIVADO = "arquivado"
    ESCALADO = "escalado"
    CANCELADO_USUARIO = "cancelado_usuario"


class IncidenteFonte(StrEnum):
    AUDITORIA = "auditoria"
    METRICA = "metrica"
    FERRAMENTA = "ferramenta"
    TESTE = "teste"
    USUARIO = "usuario"


class IncidenteSeveridade(StrEnum):
    BAIXA = "baixa"
    MEDIA = "media"
    ALTA = "alta"
    CRITICA = "critica"


class DiagnosticoTipo(StrEnum):
    BUG = "bug"
    CONFIG = "config"
    INDISPONIBILIDADE = "indisponibilidade"


class Prioridade(StrEnum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class ReproducaoStatus(StrEnum):
    SUCESSO = "sucesso"
    FALHA = "falha"
    TIMEOUT = "timeout"


class CorrecaoStatus(StrEnum):
    PENDENTE = "pendente"
    TESTANDO = "testando"
    REVISANDO = "revisando"
    APROVADA = "aprovada"
    REJEITADA = "rejeitada"
    IMPLANTADA = "implantada"


class AprovacaoStatus(StrEnum):
    VALIDA = "valida"
    EXPIRADA = "expirada"
    RECUSADA = "recusada"
    INVALIDADA = "invalidada"


class AplicacaoAcao(StrEnum):
    CONCLUIDO = "concluido"
    ROLLBACK = "rollback"
    MONITORAMENTO_ESTENDIDO = "monitoramento_estendido"


class RecuperacaoCenario(StrEnum):
    A = "a"  # Nova versão não inicia
    B = "b"  # Inicia mas falha teste funcional
    C = "c"  # Interrompido durante atualização
    D = "d"  # Banco/arquivos mutaram
    E = "e"  # Efeito externo irreversível
    F = "f"  # Versão anterior também falha


class RecuperacaoAcao(StrEnum):
    ROLLBACK_CODIGO = "rollback_codigo"
    ROLLBACK_BANCO = "rollback_banco"
    RESTART_SERVICO = "restart_servico"
    NOTIFY_HUMANO = "notify_humano"
    HALT = "halt"
    ESCALACAO_HUMANA = "escalacao_humana"


@dataclass(frozen=True, slots=True)
class Incidente:
    """Um incidente operacional detectado."""

    incidente_id: str
    timestamp: str
    fonte: str
    sintomas: list[str]
    severidade: str
    contexto_sanitizado: dict[str, Any]
    status: str = IncidenteStatus.NOVO
    contador_reproducao: int = 0
    contador_correcao: int = 0
    contador_revisao: int = 0
    contador_deploy: int = 0
    contador_recovery: int = 0
    criado_em: str = field(default_factory=now_iso)
    atualizado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        fonte: IncidenteFonte,
        sintomas: list[str],
        severidade: IncidenteSeveridade,
        contexto_sanitizado: dict[str, Any],
    ) -> Incidente:
        return cls(
            incidente_id=new_id(),
            timestamp=now_iso(),
            fonte=fonte.value,
            sintomas=sintomas,
            severidade=severidade.value,
            contexto_sanitizado=contexto_sanitizado,
        )

    def incrementar_contador(self, contador: str) -> Incidente:
        """Incrementa um contador específico e retorna nova instância."""
        valores = {
            "contador_reproducao": self.contador_reproducao,
            "contador_correcao": self.contador_correcao,
            "contador_revisao": self.contador_revisao,
            "contador_deploy": self.contador_deploy,
            "contador_recovery": self.contador_recovery,
        }
        valores[contador] += 1
        return Incidente(
            incidente_id=self.incidente_id,
            timestamp=self.timestamp,
            fonte=self.fonte,
            sintomas=self.sintomas,
            severidade=self.severidade,
            contexto_sanitizado=self.contexto_sanitizado,
            status=self.status,
            contador_reproducao=valores["contador_reproducao"],
            contador_correcao=valores["contador_correcao"],
            contador_revisao=valores["contador_revisao"],
            contador_deploy=valores["contador_deploy"],
            contador_recovery=valores["contador_recovery"],
            criado_em=self.criado_em,
            atualizado_em=now_iso(),
        )

    def mudar_status(self, novo_status: IncidenteStatus) -> Incidente:
        return Incidente(
            incidente_id=self.incidente_id,
            timestamp=self.timestamp,
            fonte=self.fonte,
            sintomas=self.sintomas,
            severidade=self.severidade,
            contexto_sanitizado=self.contexto_sanitizado,
            status=novo_status.value,
            contador_reproducao=self.contador_reproducao,
            contador_correcao=self.contador_correcao,
            contador_revisao=self.contador_revisao,
            contador_deploy=self.contador_deploy,
            contador_recovery=self.contador_recovery,
            criado_em=self.criado_em,
            atualizado_em=now_iso(),
        )


@dataclass(frozen=True, slots=True)
class Diagnostico:
    """Classificação de um incidente."""

    incidente_id: str
    tipo: str
    componente_afetado: str
    hipotesa_raiz: str
    reproduzivel: bool
    prioridade: str
    tags: list[str]
    classificador_id: str
    confianca: float
    alternativas_consideradas: list[str]
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        incidente_id: str,
        tipo: DiagnosticoTipo,
        componente_afetado: str,
        hipotesa_raiz: str,
        reproduzivel: bool,
        prioridade: Prioridade,
        tags: list[str],
        classificador_id: str,
        confianca: float,
        alternativas_consideradas: list[str],
    ) -> Diagnostico:
        return cls(
            incidente_id=incidente_id,
            tipo=tipo.value,
            componente_afetado=componente_afetado,
            hipotesa_raiz=hipotesa_raiz,
            reproduzivel=reproduzivel,
            prioridade=prioridade.value,
            tags=tags,
            classificador_id=classificador_id,
            confianca=confianca,
            alternativas_consideradas=alternativas_consideradas,
        )


@dataclass(frozen=True, slots=True)
class Reproducao:
    """Tentativa de reproduzir um incidente em ambiente isolado."""

    incidente_id: str
    sucesso: bool
    passos: list[str]
    ambiente_isolado_id: str | None
    logs: list[str]
    artefatos: dict[str, str]
    erro: str | None
    tentativa: int
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        incidente_id: str,
        sucesso: bool,
        passos: list[str],
        ambiente_isolado_id: str | None,
        logs: list[str],
        artefatos: dict[str, str],
        erro: str | None,
        tentativa: int,
    ) -> Reproducao:
        return cls(
            incidente_id=incidente_id,
            sucesso=sucesso,
            passos=passos,
            ambiente_isolado_id=ambiente_isolado_id,
            logs=logs,
            artefatos=artefatos,
            erro=erro,
            tentativa=tentativa,
        )


@dataclass(frozen=True, slots=True)
class CorrecaoCandidata:
    """Uma correção proposta para um incidente."""

    incidente_id: str
    diff: str
    arquivos_afetados: list[str]
    testes_regressao: list[str]
    hipoteses_correcao: str
    hash_versao_testada: str
    autor_id: str
    branch_manutencao: str
    status: str = CorrecaoStatus.PENDENTE
    criado_em: str = field(default_factory=now_iso)
    atualizado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        incidente_id: str,
        diff: str,
        arquivos_afetados: list[str],
        testes_regressao: list[str],
        hipoteses_correcao: str,
        hash_versao_testada: str,
        autor_id: str,
        branch_manutencao: str,
    ) -> CorrecaoCandidata:
        return cls(
            incidente_id=incidente_id,
            diff=diff,
            arquivos_afetados=arquivos_afetados,
            testes_regressao=testes_regressao,
            hipoteses_correcao=hipoteses_correcao,
            hash_versao_testada=hash_versao_testada,
            autor_id=autor_id,
            branch_manutencao=branch_manutencao,
        )

    def com_status(self, novo_status: CorrecaoStatus) -> CorrecaoCandidata:
        return CorrecaoCandidata(
            incidente_id=self.incidente_id,
            diff=self.diff,
            arquivos_afetados=self.arquivos_afetados,
            testes_regressao=self.testes_regressao,
            hipoteses_correcao=self.hipoteses_correcao,
            hash_versao_testada=self.hash_versao_testada,
            autor_id=self.autor_id,
            branch_manutencao=self.branch_manutencao,
            status=novo_status.value,
            criado_em=self.criado_em,
            atualizado_em=now_iso(),
        )


@dataclass(frozen=True, slots=True)
class ResultadoTestes:
    """Resultado da bateria de testes para uma correção."""

    correcao_id: int
    passou: bool
    relatorio: dict[str, Any]
    cobertura: dict[str, Any]
    metricas: dict[str, Any]
    hash_versao_testada: str
    duracao_segundos: int
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        correcao_id: int,
        passou: bool,
        relatorio: dict[str, Any],
        cobertura: dict[str, Any],
        metricas: dict[str, Any],
        hash_versao_testada: str,
        duracao_segundos: int,
    ) -> ResultadoTestes:
        return cls(
            correcao_id=correcao_id,
            passou=passou,
            relatorio=relatorio,
            cobertura=cobertura,
            metricas=metricas,
            hash_versao_testada=hash_versao_testada,
            duracao_segundos=duracao_segundos,
        )


@dataclass(frozen=True, slots=True)
class Revisao:
    """Revisão independente de uma correção candidata."""

    correcao_id: int
    aprovada: bool
    revisor_id: str
    comentarios: list[str]
    riscos_identificados: list[str]
    checklist: dict[str, bool]
    timestamp: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        correcao_id: int,
        aprovada: bool,
        revisor_id: str,
        comentarios: list[str],
        riscos_identificados: list[str],
        checklist: dict[str, bool],
    ) -> Revisao:
        return cls(
            correcao_id=correcao_id,
            aprovada=aprovada,
            revisor_id=revisor_id,
            comentarios=comentarios,
            riscos_identificados=riscos_identificados,
            checklist=checklist,
        )


@dataclass(frozen=True, slots=True)
class Aprovacao:
    """Aprovação humana vinculada a hash exato da versão testada."""

    correcao_id: int
    hash_versao_aprovada: str
    aprovador_id: str
    timestamp: str
    escopo_aprovado: list[str]
    expiracao: str
    assinatura: str | None
    sessao_id: str | None
    status: str = AprovacaoStatus.VALIDA
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        correcao_id: int,
        hash_versao_aprovada: str,
        aprovador_id: str,
        escopo_aprovado: list[str],
        expiracao: str,
        assinatura: str | None = None,
        sessao_id: str | None = None,
    ) -> Aprovacao:
        return cls(
            correcao_id=correcao_id,
            hash_versao_aprovada=hash_versao_aprovada,
            aprovador_id=aprovador_id,
            timestamp=now_iso(),
            escopo_aprovado=escopo_aprovado,
            expiracao=expiracao,
            assinatura=assinatura,
            sessao_id=sessao_id,
        )

    @property
    def expirada(self) -> bool:
        return datetime.fromisoformat(self.expiracao) <= datetime.now()

    def invalidar(self) -> Aprovacao:
        return Aprovacao(
            correcao_id=self.correcao_id,
            hash_versao_aprovada=self.hash_versao_aprovada,
            aprovador_id=self.aprovador_id,
            timestamp=self.timestamp,
            escopo_aprovado=self.escopo_aprovado,
            expiracao=self.expiracao,
            assinatura=self.assinatura,
            sessao_id=self.sessao_id,
            status=AprovacaoStatus.INVALIDADA,
            criado_em=self.criado_em,
        )

    def recusar(self) -> Aprovacao:
        return Aprovacao(
            correcao_id=self.correcao_id,
            hash_versao_aprovada=self.hash_versao_aprovada,
            aprovador_id=self.aprovador_id,
            timestamp=self.timestamp,
            escopo_aprovado=self.escopo_aprovado,
            expiracao=self.expiracao,
            assinatura=self.assinatura,
            sessao_id=self.sessao_id,
            status=AprovacaoStatus.RECUSADA,
            criado_em=self.criado_em,
        )


@dataclass(frozen=True, slots=True)
class Aplicacao:
    """Aplicação (deploy) de uma correção aprovada."""

    correcao_id: int
    aprovacao_id: int
    sucesso: bool
    versao_anterior_hash: str
    versao_nova_hash: str
    tempo_deploy_segundos: int
    rollback_automatico: bool
    saude_pos_deploy: dict[str, Any]
    steps: list[str]
    erro: str | None
    criado_em: str = field(default_factory=now_iso)
    concluido_em: str | None = None

    @classmethod
    def criar(
        cls,
        correcao_id: int,
        aprovacao_id: int,
        versao_anterior_hash: str,
        versao_nova_hash: str,
        steps: list[str],
    ) -> Aplicacao:
        return cls(
            correcao_id=correcao_id,
            aprovacao_id=aprovacao_id,
            sucesso=False,  # será atualizado no final
            versao_anterior_hash=versao_anterior_hash,
            versao_nova_hash=versao_nova_hash,
            tempo_deploy_segundos=0,
            rollback_automatico=False,
            saude_pos_deploy={},
            steps=steps,
            erro=None,
        )

    def concluir(
        self,
        sucesso: bool,
        tempo_deploy_segundos: int,
        rollback_automatico: bool,
        saude_pos_deploy: dict[str, Any],
        erro: str | None = None,
    ) -> Aplicacao:
        return Aplicacao(
            correcao_id=self.correcao_id,
            aprovacao_id=self.aprovacao_id,
            sucesso=sucesso,
            versao_anterior_hash=self.versao_anterior_hash,
            versao_nova_hash=self.versao_nova_hash,
            tempo_deploy_segundos=tempo_deploy_segundos,
            rollback_automatico=rollback_automatico,
            saude_pos_deploy=saude_pos_deploy,
            steps=self.steps,
            erro=erro,
            criado_em=self.criado_em,
            concluido_em=now_iso(),
        )


@dataclass(frozen=True, slots=True)
class Verificacao:
    """Verificação de saúde pós-deploy."""

    aplicacao_id: int
    saudavel: bool
    metricas: dict[str, Any]
    anomalias: list[str]
    janela_inicio: str
    janela_fim: str
    acao: str
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        aplicacao_id: int,
        saudavel: bool,
        metricas: dict[str, Any],
        anomalias: list[str],
        janela_inicio: str,
        janela_fim: str,
        acao: AplicacaoAcao,
    ) -> Verificacao:
        return cls(
            aplicacao_id=aplicacao_id,
            saudavel=saudavel,
            metricas=metricas,
            anomalias=anomalias,
            janela_inicio=janela_inicio,
            janela_fim=janela_fim,
            acao=acao.value,
        )


@dataclass(frozen=True, slots=True)
class Recuperacao:
    """Ação de recuperação automática ou escalação."""

    incidente_id: str
    cenario: str
    acao: str
    sucesso: bool
    evidencias: list[str]
    tempo_decorrido_segundos: int
    versao_restaurada_hash: str | None
    contador: int = 1
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        incidente_id: str,
        cenario: RecuperacaoCenario,
        acao: RecuperacaoAcao,
        sucesso: bool,
        evidencias: list[str],
        tempo_decorrido_segundos: int,
        versao_restaurada_hash: str | None = None,
        contador: int = 1,
    ) -> Recuperacao:
        return cls(
            incidente_id=incidente_id,
            cenario=cenario.value,
            acao=acao.value,
            sucesso=sucesso,
            evidencias=evidencias,
            tempo_decorrido_segundos=tempo_decorrido_segundos,
            versao_restaurada_hash=versao_restaurada_hash,
            contador=contador,
        )

    def proxima_tentativa(self) -> Recuperacao:
        return Recuperacao(
            incidente_id=self.incidente_id,
            cenario=self.cenario,
            acao=self.acao,
            sucesso=self.sucesso,
            evidencias=self.evidencias,
            tempo_decorrido_segundos=self.tempo_decorrido_segundos,
            versao_restaurada_hash=self.versao_restaurada_hash,
            contador=self.contador + 1,
        )

    @property
    def deve_escalar(self) -> bool:
        # Cenário F (versão anterior também falha) escala imediatamente
        if self.cenario == RecuperacaoCenario.F.value:
            return True
        return self.contador >= 3

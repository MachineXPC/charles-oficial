"""Sistema Multiagente do Charles V3 — Domínio Puro.

Entidades, estados e regras para a orquestração Planner → Executor → Reviewer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any


class PapelAgente(StrEnum):
    """Papéis dos agentes especializados no sistema multiagente."""

    PLANNER = "planner"
    EXECUTOR = "executor"
    REVIEWER = "reviewer"


class EstadoPlanoMultiagente(StrEnum):
    """Estados do plano multiagente (ciclo de vida completo)."""

    CRIADO = "criado"
    VALIDANDO = "validando"
    AGUARDANDO_APROVACAO = "aguardando_aprovacao"
    APROVADO = "aprovado"
    EXECUTANDO = "executando"
    EM_REVISAO = "em_revisao"
    CONCLUIDO = "concluido"
    REPROVADO = "reprovado"
    FALHOU = "falhou"
    CANCELADO = "cancelado"

    @property
    def final(self) -> bool:
        return self in (
            EstadoPlanoMultiagente.CONCLUIDO,
            EstadoPlanoMultiagente.REPROVADO,
            EstadoPlanoMultiagente.FALHOU,
            EstadoPlanoMultiagente.CANCELADO,
        )

    @property
    def ativo(self) -> bool:
        return self in (
            EstadoPlanoMultiagente.VALIDANDO,
            EstadoPlanoMultiagente.AGUARDANDO_APROVACAO,
            EstadoPlanoMultiagente.APROVADO,
            EstadoPlanoMultiagente.EXECUTANDO,
            EstadoPlanoMultiagente.EM_REVISAO,
        )


class EstadoTarefaAgente(StrEnum):
    """Estados de uma tarefa individual atribuída a um agente."""

    OCIOSO = "ocioso"
    PLANEJANDO = "planejando"
    EXECUTANDO = "executando"
    AGUARDANDO_APROVACAO = "aguardando_aprovacao"
    CONCLUIDO = "concluido"
    FALHOU = "falhou"
    CANCELADO = "cancelado"

    @property
    def final(self) -> bool:
        return self in (
            EstadoTarefaAgente.CONCLUIDO,
            EstadoTarefaAgente.FALHOU,
            EstadoTarefaAgente.CANCELADO,
        )

    @property
    def em_andamento(self) -> bool:
        return self in (
            EstadoTarefaAgente.PLANEJANDO,
            EstadoTarefaAgente.EXECUTANDO,
            EstadoTarefaAgente.AGUARDANDO_APROVACAO,
        )


class EstadoExecucao(StrEnum):
    """Estados de uma execução individual (tentativa)."""

    EM_ANDAMENTO = "em_andamento"
    CONCLUIDA = "concluida"
    FALHOU = "falhou"
    TIMEOUT = "timeout"
    CANCELADA = "cancelada"


class DecisaoRevisao(StrEnum):
    """Decisão do Reviewer após avaliar evidências."""

    APROVADO = "aprovado"
    REPROVADO = "reprovado"
    INCONCLUSIVO = "inconclusivo"


@dataclass(frozen=True, slots=True)
class LimitesTarefa:
    """Limites operacionais para uma tarefa."""

    max_acoes: int = 50
    max_minutos: int = 30
    escopo_arquivos: tuple[str, ...] = ()
    ferramentas_permitidas: tuple[str, ...] = ()

    def to_json(self) -> str:
        return json.dumps(
            {
                "max_acoes": self.max_acoes,
                "max_minutos": self.max_minutos,
                "escopo_arquivos": list(self.escopo_arquivos),
                "ferramentas_permitidas": list(self.ferramentas_permitidas),
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, data: str) -> LimitesTarefa:
        if not data:
            return cls()
        d = json.loads(data)
        return cls(
            max_acoes=d.get("max_acoes", 50),
            max_minutos=d.get("max_minutos", 30),
            escopo_arquivos=tuple(d.get("escopo_arquivos", ())),
            ferramentas_permitidas=tuple(d.get("ferramentas_permitidas", ())),
        )


@dataclass(frozen=True, slots=True)
class PlanoMultiagente:
    """Plano decomposto em tarefas para agentes especializados."""

    id: int
    missao_id: int
    objetivo: str
    versao: int
    estado: EstadoPlanoMultiagente
    criado_por: str
    criado_em: datetime
    atualizado_em: datetime

    @property
    def finalizado(self) -> bool:
        return self.estado.final


@dataclass(frozen=True, slots=True)
class TarefaAgente:
    """Uma tarefa atribuída a um agente especializado (Planner/Executor/Reviewer)."""

    id: int
    plano_id: int
    tarefa_id: str  # Identificador legível: "1-planner-0", "2-executor-1", etc.
    papel: PapelAgente
    objetivo: str
    dependencias: tuple[str, ...]  # Lista de tarefa_ids dos quais depende
    limites: LimitesTarefa
    estado: EstadoTarefaAgente
    tentativas: int
    max_tentativas: int
    criado_em: datetime
    iniciada_em: datetime | None
    concluida_em: datetime | None
    resultado: dict[str, Any] | None
    erro: str | None

    @property
    def pode_executar(self) -> bool:
        return self.estado == EstadoTarefaAgente.OCIOSO and self.tentativas < self.max_tentativas

    @property
    def finalizada(self) -> bool:
        return self.estado.final


@dataclass(frozen=True, slots=True)
class ExecucaoTarefa:
    """Registro de uma tentativa de execução de uma tarefa."""

    id: int
    tarefa_id: int
    tentativa: int
    agente_nome: str
    ferramentas_permitidas: tuple[str, ...]
    entrada: dict[str, Any]
    saida: dict[str, Any] | None
    estado: EstadoExecucao
    erro: str | None
    iniciada_em: datetime
    concluida_em: datetime | None


@dataclass(frozen=True, slots=True)
class Revisao:
    """Resultado da avaliação do Reviewer."""

    id: int
    tarefa_reviewer_id: int  # ID da tarefa do reviewer
    tarefa_executada_id: int  # ID da tarefa do executor que foi revisada
    execucao_id: int
    aprovada: bool
    criterios: tuple[str, ...]
    evidencias: tuple[dict[str, Any], ...]
    problemas: tuple[str, ...]
    justificativa: str
    necessita_reexecucao: bool
    recomendacoes: tuple[str, ...]
    rodada: int
    max_rodadas: int
    criada_em: datetime

    @property
    def pode_revisar_novamente(self) -> bool:
        return self.rodada < self.max_rodadas


@dataclass(frozen=True, slots=True)
class HistoricoTransicao:
    """Registro de transição de estado no plano ou tarefa."""

    id: int
    plano_id: int
    tarefa_id: int | None
    de_estado: str | None
    para_estado: str
    agente_responsavel: str | None
    detalhes: dict[str, Any] | None
    em: datetime


@dataclass(frozen=True, slots=True)
class LimitesOrquestrador:
    """Limites globais do orquestrador multiagente."""

    max_tentativas_execucao: int = 3
    max_rodadas_revisao: int = 3
    timeout_tarefa_segundos: int = 1800  # 30 min
    timeout_missao_segundos: int = 86400  # 24h
    max_tarefas_simultaneas: int = 5
    max_acoes_por_tarefa: int = 50
    max_minutos_por_tarefa: int = 30


# Transições válidas do plano multiagente
TRANSICOES_PLANO: dict[EstadoPlanoMultiagente, tuple[EstadoPlanoMultiagente, ...]] = {
    EstadoPlanoMultiagente.CRIADO: (EstadoPlanoMultiagente.VALIDANDO, EstadoPlanoMultiagente.CANCELADO),
    EstadoPlanoMultiagente.VALIDANDO: (
        EstadoPlanoMultiagente.AGUARDANDO_APROVACAO,
        EstadoPlanoMultiagente.FALHOU,
        EstadoPlanoMultiagente.CANCELADO,
    ),
    EstadoPlanoMultiagente.AGUARDANDO_APROVACAO: (
        EstadoPlanoMultiagente.APROVADO,
        EstadoPlanoMultiagente.REPROVADO,
        EstadoPlanoMultiagente.CANCELADO,
    ),
    EstadoPlanoMultiagente.APROVADO: (
        EstadoPlanoMultiagente.EXECUTANDO,
        EstadoPlanoMultiagente.CANCELADO,
    ),
    EstadoPlanoMultiagente.EXECUTANDO: (
        EstadoPlanoMultiagente.EM_REVISAO,
        EstadoPlanoMultiagente.FALHOU,
        EstadoPlanoMultiagente.CANCELADO,
        EstadoPlanoMultiagente.AGUARDANDO_APROVACAO,  # replanejar
    ),
    EstadoPlanoMultiagente.EM_REVISAO: (
        EstadoPlanoMultiagente.CONCLUIDO,
        EstadoPlanoMultiagente.EXECUTANDO,  # ajustar
        EstadoPlanoMultiagente.REPROVADO,
        EstadoPlanoMultiagente.CANCELADO,
    ),
    EstadoPlanoMultiagente.REPROVADO: (
        EstadoPlanoMultiagente.EXECUTANDO,  # tentar de novo após correção
        EstadoPlanoMultiagente.CANCELADO,
    ),
}

# Transições válidas das tarefas
TRANSICOES_TAREFA: dict[EstadoTarefaAgente, tuple[EstadoTarefaAgente, ...]] = {
    EstadoTarefaAgente.OCIOSO: (
        EstadoTarefaAgente.PLANEJANDO,
        EstadoTarefaAgente.EXECUTANDO,
        EstadoTarefaAgente.CANCELADO,
    ),
    EstadoTarefaAgente.PLANEJANDO: (
        EstadoTarefaAgente.CONCLUIDO,
        EstadoTarefaAgente.FALHOU,
        EstadoTarefaAgente.CANCELADO,
    ),
    EstadoTarefaAgente.EXECUTANDO: (
        EstadoTarefaAgente.CONCLUIDO,
        EstadoTarefaAgente.FALHOU,
        EstadoTarefaAgente.AGUARDANDO_APROVACAO,
        EstadoTarefaAgente.CANCELADO,
    ),
    EstadoTarefaAgente.AGUARDANDO_APROVACAO: (
        EstadoTarefaAgente.CONCLUIDO,
        EstadoTarefaAgente.FALHOU,
        EstadoTarefaAgente.CANCELADO,
    ),
}


def validar_transicao_plano(atual: EstadoPlanoMultiagente, proximo: EstadoPlanoMultiagente) -> bool:
    """Verifica se a transição de estado do plano é válida."""
    if atual == proximo:
        return True
    permitidas = TRANSICOES_PLANO.get(atual, ())
    return proximo in permitidas


def validar_transicao_tarefa(atual: EstadoTarefaAgente, proximo: EstadoTarefaAgente) -> bool:
    """Verifica se a transição de estado da tarefa é válida."""
    if atual == proximo:
        return True
    permitidas = TRANSICOES_TAREFA.get(atual, ())
    return proximo in permitidas


# Ferramentas por papel (centralizado para consistência)
FERRAMENTAS_PLANNER: tuple[str, ...] = (
    "ler_contexto",
    "consultar_estado",
    "propor_plano",
)

FERRAMENTAS_EXECUTOR: tuple[str, ...] = (
    "ler_contexto",
    "consultar_estado",
    "coordenar_agentes",
    "executar_ferramenta",
    "gerar_relatorio",
)

FERRAMENTAS_REVIEWER: tuple[str, ...] = (
    "ler_contexto",
    "consultar_estado",
    "explicar_falha",
    "gerar_relatorio",
)

FERRAMENTAS_POR_PAPEL: dict[PapelAgente, tuple[str, ...]] = {
    PapelAgente.PLANNER: FERRAMENTAS_PLANNER,
    PapelAgente.EXECUTOR: FERRAMENTAS_EXECUTOR,
    PapelAgente.REVIEWER: FERRAMENTAS_REVIEWER,
}


# Prompts especializados por papel
PROMPT_PLANNER = (
    "Você é o PLANNER do Charles V3. Sua responsabilidade é transformar objetivos "
    "em planos estruturados e executáveis.\n\n"
    "REGRAS:\n"
    "1. Decomponha o objetivo em tarefas claras, pequenas e verificáveis\n"
    "2. Identifique dependências entre tarefas (ordem de execução)\n"
    "3. Atribua cada tarefa ao papel apropriado: planner, executor ou reviewer\n"
    "4. Defina critérios objetivos de conclusão para cada tarefa\n"
    "5. Identifique riscos e tarefas que exigem aprovação humana\n"
    "6. NÃO execute ações externas — apenas planeje\n"
    "7. Retorne APENAS JSON válido com a estrutura especificada\n\n"
    "ESTRUTURA DE RESPOSTA ESPERADA:\n"
    "{\n"
    '  "tarefas": [\n'
    "    {\n"
    '      "papel": "planner|executor|reviewer",\n'
    '      "objetivo": "descrição clara da tarefa",\n'
    '      "dependencias": ["tarefa_id_anterior"],\n'
    '      "limites": {"max_acoes": 20, "max_minutos": 15, "escopo_arquivos": [], '
    '"ferramentas_permitidas": []},\n'
    '      "criterios_aceitacao": ["critério 1", "critério 2"]\n'
    "    }\n"
    "  ]\n"
    "}"
)

PROMPT_EXECUTOR = (
    "Você é o EXECUTOR do Charles V3. Sua responsabilidade é executar as etapas "
    "autorizadas de um plano.\n\n"
    "REGRAS:\n"
    "1. Execute APENAS a tarefa atribuída a você\n"
    "2. Verifique se as dependências foram concluídas antes de iniciar\n"
    "3. Use SOMENTE as ferramentas permitidas para seu papel\n"
    "4. Valide argumentos antes de invocar ferramentas\n"
    "5. Registre resultados e evidências claras\n"
    "6. Comunique falhas ao orquestrador imediatamente\n"
    "7. NÃO altere suas próprias permissões\n"
    "8. NÃO aprove seu próprio trabalho\n"
    "9. NÃO execute ferramentas fora de sua autorização\n"
    "10. Declare conclusão APENAS com resultado verificável\n\n"
    "FERRAMENTAS DISPONÍVEIS: coordenar_agentes, executar_ferramenta, "
    "gerar_relatorio, ler_contexto, consultar_estado"
)

PROMPT_REVIEWER = (
    "Você é o REVIEWER do Charles V3. Sua responsabilidade é avaliar criticamente "
    "o resultado produzido pelo Executor.\n\n"
    "REGRAS CRÍTICAS:\n"
    "1. NUNCA aprove automaticamente apenas porque recebeu uma resposta do Executor\n"
    "2. Analise as evidências disponíveis contra os critérios de aceitação\n"
    "3. Identifique inconsistências, resultados incompletos, possíveis erros\n"
    "4. Justifique sua decisão de forma estruturada\n"
    "5. Se não houver evidências suficientes, REPROVE ou marque como INCONCLUSIVO\n"
    "6. Você é INDEPENDENTE do Executor em responsabilidade e decisão\n\n"
    "ESTRUTURA DE RESPOSTA OBRIGATÓRIA (JSON):\n"
    "{\n"
    '  "decisao": "aprovado|reprovado|inconclusivo",\n'
    '  "criterios_avaliados": ["critério 1: atendido/não atendido", "critério 2: ..."],\n'
    '  "evidencias_encontradas": [{"tipo": "arquivo|teste|log|saida", "descricao": '
    '"...", "conteudo": "..."}],\n'
    '  "problemas_identificados": ["problema 1", "problema 2"],\n'
    '  "justificativa": "Explicação detalhada da decisão",\n'
    '  "necessita_reexecucao": true|false,\n'
    '  "recomendacoes": ["recomendação 1", "recomendação 2"]\n'
    "}\n\n"
    "FERRAMENTAS DISPONÍVEIS: ler_contexto, consultar_estado, explicar_falha, "
    "gerar_relatorio"
)

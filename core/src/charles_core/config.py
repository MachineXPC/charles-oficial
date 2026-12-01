"""Configuração do Core: arquivo TOML (não secreto) + segredos lidos de arquivos.

Segredos vêm do diretório de credenciais do systemd ($CREDENTIALS_DIRECTORY, via
LoadCredential=), que só o processo do serviço enxerga. Nunca de variáveis de ambiente."""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from .domain.agenda import ler_horario
from .domain.errors import DomainError
from .domain.missoes import validar_horario
from .domain.notify import QuietHours, parse_clock
from .domain.verificacoes import validar_argv, validar_verificacoes

NAME_RE = r"^[a-z][a-z0-9-]{0,30}$"
SECRET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class ConfigError(Exception):
    pass


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerConfig(_Model):
    host: str = "127.0.0.1"
    port: Annotated[int, Field(ge=1, le=65535)] = 8700
    allowed_origins: Annotated[list[str], Field(min_length=1)] = ["https://charles.lan"]
    secure_cookies: bool = True
    web_dir: Path = Path("/opt/charles/web")
    trusted_proxies: list[str] = ["127.0.0.1"]
    enable_docs: bool = False

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, values: list[str]) -> list[str]:
        for v in values:
            if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+", v):
                raise ValueError(f"origem inválida: {v!r} (ex.: https://charles.lan, sem barra final)")
        return values


class DatabaseConfig(_Model):
    path: Path = Path("/var/lib/charles/charles.db")


class AuthConfig(_Model):
    session_ttl_hours: Annotated[int, Field(ge=1, le=168)] = 12
    kiosk_session_ttl_days: Annotated[int, Field(ge=1, le=90)] = 30
    idle_lock_minutes: Annotated[int, Field(ge=0, le=240)] = 10
    login_max_failures: Annotated[int, Field(ge=3, le=20)] = 5
    login_global_max_failures: Annotated[int, Field(ge=5, le=200)] = 30
    login_window_minutes: Annotated[int, Field(ge=1, le=1440)] = 15
    pin_max_failures: Annotated[int, Field(ge=3, le=10)] = 5


class HomeConfig(_Model):
    name: str = "Casa"
    latitude: Annotated[float, Field(ge=-90, le=90)] = -23.55
    longitude: Annotated[float, Field(ge=-180, le=180)] = -46.63
    timezone: str = "America/Sao_Paulo"

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"fuso horário desconhecido: {value!r} (ex.: America/Sao_Paulo)") from exc
        return value


class PrometheusConfig(_Model):
    url: str
    username: str | None = None
    password_secret: str | None = None
    ca_file: Path | None = None
    timeout_seconds: Annotated[float, Field(gt=0, le=30)] = 4.0


class GeoIPConfig(_Model):
    city_db: Path | None = Path("/var/lib/charles/geoip/dbip-city-lite.mmdb")
    asn_db: Path | None = Path("/var/lib/charles/geoip/dbip-asn-lite.mmdb")


class NodeConfig(_Model):
    name: Annotated[str, Field(pattern=NAME_RE)]
    label: Annotated[str, Field(min_length=1, max_length=40)]
    role: Annotated[str, Field(pattern=r"^(principal|sentinela|backend|display|storage)$")]
    # Antes se chamavam agent_url/agent_key_secret: os nomes antigos continuam aceitos.
    sonda_url: Annotated[str | None, Field(validation_alias=AliasChoices("sonda_url", "agent_url"))] = None
    sonda_key_secret: Annotated[
        str | None, Field(validation_alias=AliasChoices("sonda_key_secret", "agent_key_secret"))
    ] = None

    @model_validator(mode="after")
    def _sonda(self) -> NodeConfig:
        if self.sonda_url and not self.sonda_key_secret:
            raise ValueError(f"nó {self.name}: sonda_url exige sonda_key_secret")
        return self


class VolumeConfig(_Model):
    name: Annotated[str, Field(min_length=1, max_length=40)]
    node: Annotated[str, Field(pattern=NAME_RE)]
    mountpoint: Annotated[str, Field(pattern=r"^/[A-Za-z0-9/_.\-]*$")]


class TasksConfig(_Model):
    wip_limit: Annotated[int, Field(ge=0, le=20)] = 3


class ThresholdsConfig(_Model):
    temp_warning: float = 70.0
    temp_critical: float = 80.0
    memory_warning: float = 85.0
    memory_critical: float = 95.0
    disk_warning: float = 85.0
    disk_critical: float = 95.0
    cpu_warning: float = 90.0


class DemoConfig(_Model):
    enabled: bool = False
    simulate_agents: bool = True  # agentes de demonstração se mexendo (dá para ver o "ao vivo")


class ActionsConfig(_Model):
    """Reinício dos serviços do Charles pelo painel/Claude (lista fechada + regra do polkit)."""

    enabled: bool = True


class AgentesConfig(_Model):
    """Agentes (IAs do Claude Code). Na etapa 1 o painel só mostra; trocar de modo vem depois."""

    modo: Literal["autonomo", "copiloto", "manual"] = "copiloto"
    aviso_telegram: bool = True  # avisa no celular quando um agente fica esperando você
    max_janelas: Annotated[int, Field(ge=1, le=64)] = 16  # conexões de atualização ao vivo (SSE)
    # Caixa-preta (V3): o registro encadeado de tudo que os agentes e o Charles fizeram. Guarda o
    # que for MENOR entre os dias e o número de linhas (peso no disco do hardware pequeno, R12).
    caixa_preta_dias: Annotated[int, Field(ge=1, le=365)] = 30
    caixa_preta_linhas: Annotated[int, Field(ge=1000, le=1_000_000)] = 50_000
    # Agentes ao mesmo tempo (V3). Uma sessão além disso nasce PAUSADA. 8 cabe no T110 (8 GB) pela
    # conta de ~700 MB por agente; num Pi de 1 GB use 1. GET /api/v1/agentes/uso mostra a sugestão
    # calculada com a RAM medida desta máquina.
    max_simultaneos: Annotated[int, Field(ge=1, le=32)] = 8
    # Cabine (V3): pastas onde ficam as worktrees dos agentes. O Charles só roda git DENTRO delas
    # (o caminho da worktree vem do hook, ou seja, do agente). Vazio = diff/checkpoints desligados.
    raizes_git: Annotated[list[Path], Field(max_length=10)] = []

    # Verificações da Cabine (CAB-05): nome -> comando FIXO (lista de argumentos, sem shell). O painel
    # só escolhe pelo nome. Rodam na worktree do agente, acionadas pelo Daniel, nunca sozinhas.
    verificacoes: dict[str, list[str]] = {}
    # Prefixo OBRIGATÓRIO que troca de usuário (ex.: ["sudo", "-n", "-u", "agentes", "--"]). Vazio =
    # verificações desligadas: o código da worktree é do agente e não pode rodar como o Core.
    executor_prefixo: list[str] = []
    verificacao_timeout: Annotated[int, Field(ge=10, le=1800)] = 300
    # Oficina (V3, OFI-03): de quais repositórios o Daniel pode iniciar agentes (lista FECHADA) e onde
    # nascem as worktrees (precisa ficar dentro de raizes_git). Sem isso, a Oficina não inicia agentes.
    repositorios: Annotated[list[Path], Field(max_length=20)] = []
    worktrees: Path | None = None
    modelos: Annotated[list[str], Field(max_length=10)] = []  # NUC-27: modelos que dá para escolher
    claude: str = "claude"  # executável do Claude Code na máquina dos agentes
    # Oficina (OFI-08): autor dos commits que o DANIEL faz pelo painel (o Charles nunca commita sozinho).
    git_autor: str = "Daniel"
    git_email: str = "daniel@localhost"
    # Oficina (OFI-10): pontos de montagem que o inspetor mostra (uso de disco).
    inspetor_discos: Annotated[list[str], Field(max_length=10)] = ["/"]
    # MIS-17: horário em que um agente pode COMEÇAR (Oficina e Missão), na hora de [home] timezone.
    # Ex.: "08:00-22:00" (pode virar a meia-noite: "22:00-06:00"). Vazio = a qualquer hora. Quem já
    # roda não é parado pelo relógio. "Modo noturno" dos avisos = [telegram] quiet_hours.
    janela_execucao: str | None = None
    # Nemotron (V3): integração com NeMo Agent Toolkit para orquestração.
    # O segredo da API fica em charles-secret nemotron-api-key.
    nemotron_api_key_secret: str | None = None
    modelo_nemotron: str | None = None  # ex.: nvidia/nemotron-3-ultra-550b-a55b
    # Nemotron: limite máximo de iterações no loop de execução de ferramentas.
    # 0 = ilimitado (cuidado com loops). Padrão 3.
    nemotron_max_iteracoes: Annotated[int, Field(ge=0, le=50)] = 3
    # Nemotron: permitir continuação explícita após atingir o limite (evita repetição).
    nemotron_continuacao_explicita: bool = True
    # Nemotron: resiliência HTTP
    nemotron_max_retries: Annotated[int, Field(ge=0, le=10)] = 3
    nemotron_backoff_base_seconds: Annotated[float, Field(ge=0.1, le=60.0)] = 1.0
    nemotron_backoff_max_seconds: Annotated[float, Field(ge=1.0, le=300.0)] = 30.0
    nemotron_backoff_jitter: Annotated[float, Field(ge=0.0, le=1.0)] = 0.1
    nemotron_circuit_breaker_threshold: Annotated[int, Field(ge=1, le=100)] = 5
    nemotron_circuit_breaker_timeout_seconds: Annotated[float, Field(ge=1.0, le=600.0)] = 30.0
    nemotron_max_concurrent_requests: Annotated[int, Field(ge=1, le=50)] = 5
    nemotron_timeout_seconds: Annotated[float, Field(ge=5.0, le=300.0)] = 60.0

    @field_validator("janela_execucao")
    @classmethod
    def _janela(cls, value: str | None) -> str | None:
        if not value:
            return None
        try:
            validar_horario(value)
        except DomainError as exc:
            raise ValueError(str(exc)) from exc
        return value

    @field_validator("verificacoes")
    @classmethod
    def _verificacoes(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        try:
            return validar_verificacoes(value)
        except DomainError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("executor_prefixo")
    @classmethod
    def _prefixo(cls, value: list[str]) -> list[str]:
        if not value:
            return value
        try:
            return validar_argv(value, "executor_prefixo")
        except DomainError as exc:
            raise ValueError(str(exc)) from exc

    @model_validator(mode="after")
    def _worktrees_nas_raizes(self) -> AgentesConfig:
        for p in self.repositorios:
            if not p.is_absolute():
                raise ValueError(f"repositorios: use caminhos absolutos (não '{p}').")
        if self.worktrees is not None:
            dentro = any(self.worktrees == r or self.worktrees.is_relative_to(r) for r in self.raizes_git)
            if not self.worktrees.is_absolute() or not dentro:
                raise ValueError("worktrees: caminho absoluto DENTRO de uma das raizes_git.")
        return self

    @field_validator("raizes_git")
    @classmethod
    def _raizes_absolutas(cls, value: list[Path]) -> list[Path]:
        for p in value:
            if not p.is_absolute() or p == Path("/"):
                raise ValueError(f"raizes_git: use caminhos absolutos e específicos (não '{p}').")
        return value

    @field_validator("modelo_nemotron")
    @classmethod
    def _modelo_nemotron(cls, value: str | None) -> str | None:
        if not value:
            return None
        # A validação estrita será feita no domínio com a lista de permitidos
        # Aqui só validamos o prefixo básico
        if not value.startswith("nvidia/nemotron-"):
            raise ValueError("modelo_nemotron: prefixo deve ser 'nvidia/nemotron-'")
        if len(value) > 128:
            raise ValueError("modelo_nemotron: excede 128 caracteres")
        return value


class TelegramConfig(_Model):
    """Avisos no celular. O token do bot fica num arquivo de segredo (charles-secret telegram-bot-token)."""

    enabled: bool = True
    token_secret: str = "telegram-bot-token"  # noqa: S105 - nome do arquivo de segredo, não o segredo
    chat_id: int  # descubra com: charles-admin telegram-chat-id
    quiet_hours: str | None = "23:00-07:00"  # só o que é crítico toca de madrugada ("" desliga)
    daily_summary: str | None = "08:00"  # resumo da manhã ("" desliga)
    min_severity: Literal["warning", "critical"] = "warning"
    security_events: bool = True
    task_titles: bool = False  # títulos das tarefas no resumo (vão para os servidores do Telegram)
    interval_seconds: Annotated[int, Field(ge=10, le=300)] = 30
    # V3: resumo dos agentes (só contagens e nomes, nunca comandos). Desligados por padrão.
    # Formatos: "diario HH:MM" ou "semanal <seg..dom> HH:MM".
    resumo_agentes: str | None = None
    resumo_agentes_semanal: str | None = None

    @field_validator("resumo_agentes", "resumo_agentes_semanal")
    @classmethod
    def _agenda(cls, value: str | None) -> str | None:
        if not value:
            return None
        try:
            return str(ler_horario(value))
        except DomainError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("quiet_hours", "daily_summary")
    @classmethod
    def _times(cls, value: str | None, info: ValidationInfo) -> str | None:
        if not value:
            return None
        try:
            if info.field_name == "quiet_hours":
                QuietHours.parse(value)
            else:
                parse_clock(value)
        except DomainError as exc:
            raise ValueError(str(exc)) from exc
        return value


class Settings(_Model):
    server: ServerConfig = ServerConfig()
    database: DatabaseConfig = DatabaseConfig()
    auth: AuthConfig = AuthConfig()
    home: HomeConfig = HomeConfig()
    prometheus: PrometheusConfig | None = None
    geoip: GeoIPConfig = GeoIPConfig()
    nodes: Annotated[list[NodeConfig], Field(min_length=1)]
    volumes: list[VolumeConfig] = []
    tasks: TasksConfig = TasksConfig()
    thresholds: ThresholdsConfig = ThresholdsConfig()
    demo: DemoConfig = DemoConfig()
    actions: ActionsConfig = ActionsConfig()
    telegram: TelegramConfig | None = None
    agentes: AgentesConfig = AgentesConfig()
    assistant_node: str | None = "backend"
    drive_configured: bool = False
    secrets_dir: Path = Path("/etc/charles/credentials")

    @model_validator(mode="after")
    def _consistency(self) -> Settings:
        names = [n.name for n in self.nodes]
        if len(set(names)) != len(names):
            raise ValueError("nomes de nós repetidos")
        for v in self.volumes:
            if v.node not in names:
                raise ValueError(f"volume {v.name}: nó desconhecido {v.node!r}")
        if self.assistant_node and self.assistant_node not in names:
            raise ValueError(f"assistant_node {self.assistant_node!r} não é um nó configurado")
        # [prometheus] é opcional: sem nó de storage (ex.: só os 2 Pis), o Core sobe e o painel
        # mostra "sem dados" nas métricas, com o motivo.
        return self


def load_settings(path: Path) -> Settings:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"arquivo de configuração não encontrado: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"TOML inválido em {path}: {exc}") from exc
    try:
        return Settings.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors(include_url=False)
        )
        raise ConfigError(f"configuração inválida ({path}): {details}") from exc


class SecretStore:
    """Lê segredos de arquivos. Nome validado contra path traversal (ex.: '../../etc/shadow')."""

    def __init__(self, fallback_dir: Path) -> None:
        credentials = os.environ.get("CREDENTIALS_DIRECTORY")
        self._dirs = [Path(credentials)] if credentials else []
        self._dirs.append(fallback_dir)

    def read(self, name: str) -> str:
        if not SECRET_NAME_RE.fullmatch(name):
            raise ConfigError(f"nome de segredo inválido: {name!r}")
        for directory in self._dirs:
            path = directory / name
            if path.is_file():
                value = path.read_text(encoding="utf-8").strip()
                if not value:
                    raise ConfigError(f"segredo vazio: {name}")
                return value
        raise ConfigError(f"segredo '{name}' não encontrado em {', '.join(map(str, self._dirs))}")

"""Raiz de composição: o único ponto que conhece as implementações concretas.
Troque um adaptador aqui (ex.: modo demo) sem tocar em domínio, aplicação ou API."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .application.agenda import Agenda
from .application.agentes import AgentesService
from .application.auditoria import AuditoriaService
from .application.auth import AuthService, AuthSettings
from .application.barramento import Barramento
from .application.busca import BuscaService
from .application.cache import AsyncTTLCache
from .application.caixa_preta import CaixaPretaService
from .application.controle import ControleService
from .application.executor import ExecutorService
from .application.git_oficina import GitOficinaService
from .application.grafo_codigo import GrafoCodigoService
from .application.internet import InternetMonitor
from .application.missoes import MissoesService
from .application.monitoring import MonitoringService, SondaSnapshots
from .application.nemotron import NemotronService
from .application.nemotron_manager import NemotronManager
from .application.network import NetworkService
from .application.notas import NotasService
from .application.notifications import DailySummary, NotificationService, NotifySettings
from .application.oficina import OficinaService
from .application.orquestrador import MultiAgentOrchestrator
from .application.passos import PassoAPassoService
from .application.planner import PlannerService
from .application.plano import PlanoService
from .application.ports import (
    AprovacaoFerramentaStore,
    BancoLeituraPort,
    BuscaArquivosPort,
    ConnectivitySource,
    ExecutorPort,
    GeoLocator,
    GitPort,
    InspetorPort,
    MetricsSource,
    MultiagenteRepository,
    NemotronClient,
    RuntimeAgentes,
    ServiceManager,
    SondaGateway,
    VolumeSpec,
)
from .application.preferencias import PreferenciasService
from .application.ratelimit import FailureLimiter
from .application.recorrencias import RecorrenciasService
from .application.regras import RegrasService
from .application.relatorios import RelatoriosService
from .application.reviewer import ReviewerService
from .application.revisao import RevisaoService
from .application.services import ServiceControl
from .application.storage import StorageService
from .application.tasks import TaskService
from .application.travas import TravasService
from .application.verificacoes import VerificacoesService
from .application.workspace import WorkspaceService
from .config import ConfigError, SecretStore, Settings
from .domain.agenda import ler_horario
from .domain.agentes import Decisao, Modo, Risco, TipoDecisao
from .domain.foco import TipoAviso, silenciado
from .domain.missoes import Coleira, linha_telegram, validar_horario
from .domain.monitoring import AlertSeverity, NodeInfo, Thresholds
from .domain.network import HomeLocation
from .domain.notify import QuietHours, parse_clock
from .domain.projects import EntryDraft, EntryKind, EntryStatus, ProjectPatch
from .domain.relatorios import texto_resumo
from .domain.tasks import Column, Priority, TaskDraft
from .domain.uso import Orcamento
from .infrastructure.agenda import SqliteAgendaEstado
from .infrastructure.agentes import SqliteAgentesRepository
from .infrastructure.aprovacao_ferramenta import AprovacaoFerramentaMemoria
from .infrastructure.busca import SqliteBuscaRepository
from .infrastructure.busca_arquivos import BuscaArquivosDemo, BuscaArquivosPython, BuscaArquivosRg
from .infrastructure.caixa_preta import SqliteCaixaPretaRepository
from .infrastructure.controle import SqliteControleRepository, SqlitePreferenciasRepository
from .infrastructure.db import Database
from .infrastructure.demo import (
    DemoConnectivitySource,
    DemoGeoLocator,
    DemoMetricsSource,
    DemoServiceManager,
    DemoSondaGateway,
)
from .infrastructure.demo_agentes import (
    encerrar_demo,
    iniciar_demo,
    seed_demo_agentes,
    seed_demo_controle,
    seed_demo_notas,
    seed_demo_plano,
    seed_demo_regras,
    simular,
)
from .infrastructure.demo_git import GitDemo
from .infrastructure.executor import ExecutorComPrefixo, ExecutorDemo
from .infrastructure.geoip import build_geolocator
from .infrastructure.git_cli import GitCli
from .infrastructure.inspetor import BancoSomenteLeitura, InspetorProc
from .infrastructure.leitor_codigo import LeitorCodigoDemo, LeitorCodigoDisco
from .infrastructure.missoes import SqliteMissoesRepository
from .infrastructure.multiagente import SqliteMultiagenteRepository
from .infrastructure.nemotron_client import NemotronDemoClient, criar_cliente_nemotron
from .infrastructure.notas import SqliteNotasRepository
from .infrastructure.passos import SqlitePassoAPasso
from .infrastructure.plano import SqlitePlanoRepository
from .infrastructure.prometheus import PrometheusClient, PrometheusConnectivitySource, PrometheusMetricsSource
from .infrastructure.recorrencias import SqliteRecorrencias
from .infrastructure.regras import SqliteRegrasRepository
from .infrastructure.repositories import (
    SqliteActivityLog,
    SqliteAuditLog,
    SqliteEntryRepository,
    SqliteNotificationStore,
    SqliteProjectRepository,
    SqliteSessionRepository,
    SqliteTaskRepository,
    SqliteTokenRepository,
    SqliteTotpChallengeStore,
    SqliteUserRepository,
)
from .infrastructure.runtime_falso import RuntimeFalso, SemRuntime
from .infrastructure.runtime_tmux import RuntimeTmux
from .infrastructure.security import Argon2Hasher, SystemClock, Totp
from .infrastructure.sistema import ram_total_mb
from .infrastructure.sondas import HttpSondaGateway, SondaEndpoint
from .infrastructure.systemd import SystemdServiceManager
from .infrastructure.telegram import TelegramNotifier
from .infrastructure.travas import SqliteTravas
from .infrastructure.unavailable import UnavailablePrometheus

log = logging.getLogger(__name__)

DEMO_WORKTREES = ".claude/wt"  # onde os agentes de demonstração "estão" (só nome; nada é criado)


@dataclass
class Container:
    settings: Settings
    db: Database
    tasks: TaskService
    auth: AuthService
    monitoring: MonitoringService
    network: NetworkService
    storage: StorageService
    services: ServiceControl
    internet: InternetMonitor
    agentes: AgentesService
    controle: ControleService
    preferencias: PreferenciasService
    plano: PlanoService
    caixa_preta: CaixaPretaService
    busca: BuscaService
    notas: NotasService
    regras: RegrasService
    relatorios: RelatoriosService
    auditoria: AuditoriaService
    revisao: RevisaoService
    grafo_codigo: GrafoCodigoService
    verificacoes: VerificacoesService
    passos: PassoAPassoService
    oficina: OficinaService
    travas: TravasService
    git_oficina: GitOficinaService
    inspetor: InspetorPort
    banco: BancoLeituraPort
    missoes: MissoesService
    recorrencias: RecorrenciasService
    barramento: Barramento
    workspace: WorkspaceService
    notifications: NotificationService | None = None
    nemotron: NemotronClient | None = None
    nemotron_service: NemotronService | None = None
    aprovacao_ferramenta: AprovacaoFerramentaStore | None = None
    nemotron_manager: NemotronManager | None = None
    # Multiagente (Fase 2)
    multiagente_repo: MultiagenteRepository | None = None
    planner: PlannerService | None = None
    executor: ExecutorService | None = None
    reviewer: ReviewerService | None = None
    orquestrador: MultiAgentOrchestrator | None = None
    # Tarefas de fundo extras (ex.: a simulação da demo), iniciadas junto com o app.
    background_jobs: list[tuple[str, Callable[[], Coroutine[Any, Any, None]]]] = field(default_factory=list)
    clients: list[httpx.AsyncClient] = field(default_factory=list)
    # RAM total medida na partida (para sugerir o limite de agentes). None fora do Linux.
    ram_total_mb: int | None = None
    agenda: Agenda | None = None

    @property
    def demo(self) -> bool:
        return self.settings.demo.enabled

    async def aclose(self) -> None:
        for client in self.clients:
            await client.aclose()


def _http_client(ca_file: Path | None, timeout: float, **kwargs: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        verify=str(ca_file) if ca_file else True,
        timeout=httpx.Timeout(timeout, connect=min(2.0, timeout)),
        follow_redirects=False,
        trust_env=False,  # ignora variáveis de proxy do sistema: tráfego interno não sai da rede
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        **kwargs,  # type: ignore[arg-type]
    )


def build_auth(settings: Settings, db: Database) -> AuthService:
    a = settings.auth
    clock = SystemClock()
    return AuthService(
        users=SqliteUserRepository(db),
        sessions=SqliteSessionRepository(db),
        tokens=SqliteTokenRepository(db),
        hasher=Argon2Hasher(),
        otp=Totp(),
        audit=SqliteAuditLog(db),
        clock=clock,
        limiter=FailureLimiter(a.login_max_failures, a.login_global_max_failures, a.login_window_minutes * 60),
        challenges=SqliteTotpChallengeStore(db),
        settings=AuthSettings(
            session_ttl=timedelta(hours=a.session_ttl_hours),
            kiosk_session_ttl=timedelta(days=a.kiosk_session_ttl_days),
            idle_lock=timedelta(minutes=a.idle_lock_minutes) if a.idle_lock_minutes else None,
            pin_max_failures=a.pin_max_failures,
        ),
    )


def build_prometheus(
    settings: Settings, secrets: SecretStore, clients: list[httpx.AsyncClient]
) -> tuple[MetricsSource, ConnectivitySource]:
    """Prometheus (na máquina principal ou no nó de storage). Se ele ainda não existe (ou falta o certificado
    ou a senha dele), o Core sobe mesmo assim e as métricas aparecem como indisponíveis, com o motivo."""
    prom = settings.prometheus
    if prom is None:
        down = UnavailablePrometheus("não configurado: veja [prometheus] no core.toml")
        return down, down
    if prom.ca_file is not None and not prom.ca_file.is_file():
        log.warning("certificado do storage ausente: %s", prom.ca_file)
        down = UnavailablePrometheus(f"certificado do storage ainda não instalado ({prom.ca_file})")
        return down, down
    auth = None
    if prom.username and prom.password_secret:
        try:
            auth = httpx.BasicAuth(prom.username, secrets.read(prom.password_secret))
        except ConfigError as exc:
            log.warning("senha do Prometheus ausente: %s", exc)
            down = UnavailablePrometheus(
                f"senha do Prometheus ainda não instalada (sudo charles-secret {prom.password_secret})"
            )
            return down, down
    prom_client = _http_client(prom.ca_file, prom.timeout_seconds, auth=auth)
    clients.append(prom_client)
    prometheus = PrometheusClient(prom_client, prom.url)
    return PrometheusMetricsSource(prometheus), PrometheusConnectivitySource(prometheus)


def build_container(settings: Settings, secrets: SecretStore | None = None) -> Container:
    secrets = secrets or SecretStore(settings.secrets_dir)
    db = Database(settings.database.path)
    db.initialize()
    clock = SystemClock()
    cache = AsyncTTLCache()
    clients: list[httpx.AsyncClient] = []

    metrics: MetricsSource
    connectivity: ConnectivitySource
    sondas: SondaGateway
    geo: GeoLocator

    if settings.demo.enabled:
        log.warning("MODO DEMO ATIVO: dados sintéticos, nada é lido dos nós reais")
        metrics, sondas, geo = DemoMetricsSource(), DemoSondaGateway(), DemoGeoLocator()
        connectivity = DemoConnectivitySource()
    else:
        metrics, connectivity = build_prometheus(settings, secrets, clients)

        sonda_client = _http_client(None, 3.0)
        clients.append(sonda_client)
        endpoints: list[SondaEndpoint] = []
        unavailable: dict[str, str] = {}
        for n in settings.nodes:
            if not (n.sonda_url and n.sonda_key_secret):
                continue
            try:
                endpoints.append(SondaEndpoint(n.name, n.sonda_url, secrets.read(n.sonda_key_secret).encode()))
            except ConfigError as exc:
                # Normal antes de instalar o nó: o Core sobe e o painel mostra o motivo.
                log.warning("sonda de %s indisponível: %s", n.name, exc)
                unavailable[n.name] = f"chave da sonda ainda não instalada (sudo charles-secret {n.sonda_key_secret})"
        sondas = HttpSondaGateway(sonda_client, endpoints, unavailable=unavailable)
        geo = build_geolocator(settings.geoip.city_db, settings.geoip.asn_db)

    manager: ServiceManager = DemoServiceManager() if settings.demo.enabled else SystemdServiceManager()
    services = ServiceControl(manager, SqliteAuditLog(db), clock, cache, enabled=settings.actions.enabled)

    nodes = [NodeInfo(n.name, n.label, n.role) for n in settings.nodes]
    snapshots = SondaSnapshots(sondas, cache)
    t = settings.thresholds
    barramento = Barramento(settings.agentes.max_janelas)
    projects = SqliteProjectRepository(db)
    activity = SqliteActivityLog(db)
    tasks = TaskService(
        SqliteTaskRepository(db),
        clock,
        settings.tasks.wip_limit,
        ZoneInfo(settings.home.timezone),
        activity=activity,
        projects=projects,
    )
    auth = build_auth(settings, db)
    agentes, controle, runtime = build_agentes(settings, db, barramento, auth)
    caixa_preta = build_caixa_preta(settings, db, agentes)
    regras = RegrasService(SqliteRegrasRepository(db), clock, barramento, SqliteAuditLog(db))
    notas = NotasService(SqliteNotasRepository(db), clock, barramento, SqliteAuditLog(db))
    agentes.ligar_regras(regras.avaliar)
    revisao, travas, verificacoes, oficina, missoes = build_trabalho(
        settings, db, agentes, controle, runtime, regras, barramento
    )
    container = Container(
        settings=settings,
        db=db,
        tasks=tasks,
        auth=auth,
        monitoring=MonitoringService(
            nodes,
            metrics,
            snapshots,
            settings.assistant_node,
            Thresholds(**t.model_dump()),
            clock,
            cache,
            services=services,
        ),
        network=NetworkService(
            snapshots,
            geo,
            HomeLocation(settings.home.name, settings.home.latitude, settings.home.longitude),
            clock,
            cache,
        ),
        storage=StorageService(
            metrics,
            [VolumeSpec(v.name, v.node, v.mountpoint) for v in settings.volumes],
            settings.drive_configured,
            clock,
            cache,
        ),
        services=services,
        internet=InternetMonitor(connectivity, clock, cache),
        agentes=agentes,
        controle=controle,
        preferencias=PreferenciasService(SqlitePreferenciasRepository(db), clock, barramento),
        plano=PlanoService(SqlitePlanoRepository(db), agentes, clock, barramento, SqliteAuditLog(db)),
        caixa_preta=caixa_preta,
        busca=build_busca(settings, db),
        notas=notas,
        regras=regras,
        relatorios=RelatoriosService(
            agentes, caixa_preta, notas, clock, lambda desde: linha_telegram(missoes.resumo(desde))
        ),
        auditoria=AuditoriaService(SqliteAuditLog(db), SqliteAuditLog(db), clock),
        revisao=revisao,
        grafo_codigo=GrafoCodigoService(revisao, LeitorCodigoDemo() if settings.demo.enabled else LeitorCodigoDisco()),
        verificacoes=verificacoes,
        oficina=oficina,
        missoes=missoes,
        recorrencias=RecorrenciasService(
            SqliteRecorrencias(db), missoes, clock, ZoneInfo(settings.home.timezone), barramento, SqliteAuditLog(db)
        ),
        travas=travas,
        inspetor=InspetorProc(settings.agentes.inspetor_discos),
        banco=BancoSomenteLeitura(settings.database.path),
        git_oficina=GitOficinaService(
            revisao.git,
            revisao,
            agentes,
            controle,
            clock,
            barramento,
            SqliteAuditLog(db),
            settings.agentes.git_autor,
            settings.agentes.git_email,
        ),
        passos=PassoAPassoService(SqlitePassoAPasso(db), agentes, controle, clock, barramento, SqliteAuditLog(db)),
        barramento=barramento,
        workspace=WorkspaceService(projects, SqliteEntryRepository(db), activity, tasks, clock),
        clients=clients,
        ram_total_mb=ram_total_mb(),
    )
    container.notifications = build_notifications(settings, secrets, container, metrics, db, clients)
    container.agenda = build_agenda(settings, db, container)
    container.nemotron = build_nemotron(settings, secrets, container)
    container.aprovacao_ferramenta = AprovacaoFerramentaMemoria()
    container.nemotron_service = build_nemotron_service(settings, secrets, container)
    container.nemotron_manager = build_nemotron_manager(container)
    # Multiagente (Fase 2)
    container.multiagente_repo = build_multiagente_repo(container)
    container.planner = build_planner_service(settings, secrets, container)
    container.executor = build_executor_service(settings, secrets, container)
    container.reviewer = build_reviewer_service(settings, secrets, container)
    container.orquestrador = build_orquestrador(container)
    if settings.demo.enabled:
        semear_demo(container, settings.demo.simulate_agents)
    return container


def semear_demo(container: Container, simular_agentes: bool) -> None:
    """Dados sintéticos e determinísticos da demo (sem hardware)."""
    seed_demo_tasks(container.tasks)
    seed_demo_agentes(container.agentes)
    seed_demo_controle(container.controle)
    seed_demo_plano(container.plano)
    seed_demo_notas(container.notas)
    seed_demo_regras(container.regras)
    seed_demo_recorrencia(container)
    if simular_agentes:
        agentes, controle = container.agentes, container.controle
        container.background_jobs.append(("charles-demo-agentes", lambda: simular(agentes, controle.pausado)))
    seed_demo_workspace(container.workspace)


def seed_demo_recorrencia(container: Container) -> None:
    """MIS-11 na demo: uma missão-modelo no backlog e uma recorrência semanal dela (desligada, para
    a demo não encher o quadro sozinha; ligar é um clique)."""
    if container.recorrencias.listar():
        return
    m = container.missoes.criar(
        "demo",
        "Conferir dependências desatualizadas",
        "Listar as dependências Python e Node com versão nova e dizer o risco de atualizar cada uma.",
        ["lista em Markdown", "nada atualizado sem eu pedir"],
        "baixa",
        None,
        Orcamento(max_acoes=60, max_minutos=20),
        Coleira(),
        DEMO_REPOSITORIO,
    )
    r = container.recorrencias.criar(m.id, "semanal seg 08:00", "demo")
    container.recorrencias.ativar(r.id, False, "demo")


def build_nemotron(
    settings: Settings,
    secrets: SecretStore,
    container: Container,
) -> NemotronClient:
    """Cria o cliente Nemotron (demo ou real via NeMo Agent Toolkit)."""
    if settings.demo.enabled:
        log.info("Nemotron: modo demo ativado")
        return NemotronDemoClient()  # type: ignore[return-value]

    # Produção: usa NeMo Agent Toolkit com NIM
    api_key = None
    if settings.agentes.nemotron_api_key_secret:
        try:
            api_key = secrets.read(settings.agentes.nemotron_api_key_secret)
        except ConfigError as exc:
            log.warning("Segredo da API Nemotron não encontrado: %s", exc)

    modelo = settings.agentes.modelo_nemotron or "nvidia/nemotron-3-ultra-550b-a55b"
    modelos_permitidos = tuple(settings.agentes.modelos)
    return criar_cliente_nemotron(
        demo=False,
        modelo=modelo,
        api_key=api_key,
        modelos_permitidos=modelos_permitidos,
        max_retries=settings.agentes.nemotron_max_retries,
        backoff_base_seconds=settings.agentes.nemotron_backoff_base_seconds,
        backoff_max_seconds=settings.agentes.nemotron_backoff_max_seconds,
        backoff_jitter=settings.agentes.nemotron_backoff_jitter,
        circuit_breaker_threshold=settings.agentes.nemotron_circuit_breaker_threshold,
        circuit_breaker_timeout_seconds=settings.agentes.nemotron_circuit_breaker_timeout_seconds,
        max_concurrent_requests=settings.agentes.nemotron_max_concurrent_requests,
        timeout_seconds=settings.agentes.nemotron_timeout_seconds,
    )


def build_nemotron_service(
    settings: Settings,
    secrets: SecretStore,
    container: Container,
) -> NemotronService:
    """Cria o serviço Nemotron (usa o cliente e adiciona serviços do Charles)."""
    build_nemotron(settings, secrets, container)
    # Campos garantidos não-None após build_container
    auditoria_log = container.auditoria._log
    if auditoria_log is None:
        raise RuntimeError("Audit log not configured")
    aprovacao_store = container.aprovacao_ferramenta
    if aprovacao_store is None:
        raise RuntimeError("Aprovação de ferramenta não configurada")
    return NemotronService(
        cliente=build_nemotron(settings, secrets, container),
        oficina=container.oficina,
        missoes=container.missoes,
        agentes=container.agentes,
        controle=container.controle,
        busca=container.busca,
        caixa_preta=container.caixa_preta,
        auditoria=auditoria_log,
        clock=container.auth._clock,
        barramento=container.barramento,
        aprovacao_store=aprovacao_store,
        max_iteracoes=settings.agentes.nemotron_max_iteracoes,
        continuacao_explicita=settings.agentes.nemotron_continuacao_explicita,
    )


def build_nemotron_manager(container: Container) -> NemotronManager:
    """Cria o gerente de agentes Nemotron (legado - mantido para compatibilidade)."""
    if container.nemotron_service is None:
        raise RuntimeError("Nemotron service not configured")
    if container.aprovacao_ferramenta is None:
        raise RuntimeError("Aprovação de ferramenta não configurada")
    if container.auditoria._log is None:
        raise RuntimeError("Audit log not configured")
    return NemotronManager(
        nemotron_service=container.nemotron_service,
        missoes=container.missoes,
        oficina=container.oficina,
        agentes=container.agentes,
        controle=container.controle,
        busca=container.busca,
        caixa_preta=container.caixa_preta,
        aprovacao_store=container.aprovacao_ferramenta,
        clock=container.auth._clock,
        barramento=container.barramento,
        auditoria=container.auditoria._log,
    )


def build_multiagente_repo(container: Container) -> MultiagenteRepository:
    """Cria o repositório multiagente."""
    return SqliteMultiagenteRepository(container.db)


def build_planner_service(
    settings: Settings,
    secrets: SecretStore,
    container: Container,
) -> PlannerService:
    """Cria o serviço Planner."""
    if container.nemotron is None:
        raise RuntimeError("Nemotron client not configured")
    if container.aprovacao_ferramenta is None:
        raise RuntimeError("Aprovação de ferramenta não configurada")
    if container.auditoria._log is None:
        raise RuntimeError("Audit log not configured")

    return PlannerService(
        cliente=container.nemotron,
        missoes=container.missoes,
        caixa_preta=container.caixa_preta,
        busca=container.busca,
        auditoria=container.auditoria._log,
        clock=container.auth._clock,
        barramento=container.barramento,
        aprovacao_store=container.aprovacao_ferramenta,
        max_iteracoes=settings.agentes.nemotron_max_iteracoes,
        continuacao_explicita=settings.agentes.nemotron_continuacao_explicita,
    )


def build_executor_service(
    settings: Settings,
    secrets: SecretStore,
    container: Container,
) -> ExecutorService:
    """Cria o serviço Executor."""
    if container.nemotron is None:
        raise RuntimeError("Nemotron client not configured")
    if container.aprovacao_ferramenta is None:
        raise RuntimeError("Aprovação de ferramenta não configurada")
    if container.auditoria._log is None:
        raise RuntimeError("Audit log not configured")

    return ExecutorService(
        cliente=container.nemotron,
        oficina=container.oficina,
        missoes=container.missoes,
        agentes=container.agentes,
        controle=container.controle,
        busca=container.busca,
        caixa_preta=container.caixa_preta,
        auditoria=container.auditoria._log,
        clock=container.auth._clock,
        barramento=container.barramento,
        aprovacao_store=container.aprovacao_ferramenta,
        max_iteracoes=settings.agentes.nemotron_max_iteracoes,
        continuacao_explicita=settings.agentes.nemotron_continuacao_explicita,
    )


def build_reviewer_service(
    settings: Settings,
    secrets: SecretStore,
    container: Container,
) -> ReviewerService:
    """Cria o serviço Reviewer."""
    if container.nemotron is None:
        raise RuntimeError("Nemotron client not configured")
    if container.aprovacao_ferramenta is None:
        raise RuntimeError("Aprovação de ferramenta não configurada")
    if container.auditoria._log is None:
        raise RuntimeError("Audit log not configured")

    return ReviewerService(
        cliente=container.nemotron,
        missoes=container.missoes,
        caixa_preta=container.caixa_preta,
        busca=container.busca,
        auditoria=container.auditoria._log,
        clock=container.auth._clock,
        barramento=container.barramento,
        aprovacao_store=container.aprovacao_ferramenta,
        max_iteracoes=settings.agentes.nemotron_max_iteracoes,
        continuacao_explicita=settings.agentes.nemotron_continuacao_explicita,
    )


def build_orquestrador(container: Container) -> MultiAgentOrchestrator:
    """Cria o orquestrador multiagente."""
    if container.planner is None:
        raise RuntimeError("Planner service not configured")
    if container.executor is None:
        raise RuntimeError("Executor service not configured")
    if container.reviewer is None:
        raise RuntimeError("Reviewer service not configured")
    if container.multiagente_repo is None:
        raise RuntimeError("Multiagente repository not configured")
    if container.auditoria._log is None:
        raise RuntimeError("Audit log not configured")

    # Obtém limites do repositório
    limites = container.multiagente_repo.obter_limites()

    return MultiAgentOrchestrator(
        planner=container.planner,
        executor=container.executor,
        reviewer=container.reviewer,
        missoes_repo=container.missoes._repo,
        multiagente_repo=container.multiagente_repo,
        auditoria=container.auditoria._log,
        clock=container.auth._clock,
        barramento=container.barramento,
        limites=limites,
    )


def build_notifications(
    settings: Settings,
    secrets: SecretStore,
    container: Container,
    metrics: MetricsSource,
    db: Database,
    clients: list[httpx.AsyncClient],
) -> NotificationService | None:
    tg = settings.telegram
    if tg is None or not tg.enabled:
        return None
    client = _http_client(None, 10.0)
    clients.append(client)
    clock = SystemClock()
    tz = ZoneInfo(settings.home.timezone)
    summary = DailySummary(
        container.monitoring, container.internet, container.storage, container.tasks, clock, tg.task_titles
    )
    return NotificationService(
        notifier=TelegramNotifier(client, secrets.read(tg.token_secret), tg.chat_id),
        store=SqliteNotificationStore(db),
        # Sem Prometheus configurado não há alertas a vigiar (e nem aviso falso de "Prometheus fora").
        metrics=metrics if settings.prometheus is not None else None,
        audit=SqliteAuditLog(db),
        clock=clock,
        settings=NotifySettings(
            tz=tz,
            quiet_hours=QuietHours.parse(tg.quiet_hours),
            daily_summary_at=parse_clock(tg.daily_summary) if tg.daily_summary else None,
            min_severity=AlertSeverity(tg.min_severity),
            security_events=tg.security_events,
            task_titles=tg.task_titles,
            interval_seconds=float(tg.interval_seconds),
        ),
        summary=summary.facts,
        foco=container.preferencias.foco_ligado,
    )


_RISCO = {Risco.LEITURA: "", Risco.NORMAL: "", Risco.ALTO: " (risco alto)", Risco.IRREVERSIVEL: " (⚠️ irreversível)"}


def build_agentes(
    settings: Settings, db: Database, barramento: Barramento, auth: AuthService
) -> tuple[AgentesService, ControleService, RuntimeAgentes]:
    clock = SystemClock()
    agentes = AgentesService(
        SqliteAgentesRepository(db),
        clock,
        barramento,
        Modo(settings.agentes.modo),
        avisar=build_decision_notice(settings, db),
        auditoria=SqliteAuditLog(db),
    )
    # Runtime: na demo, falso; com executor_prefixo, tmux real como o usuário dos agentes (ADR-30);
    # sem prefixo, nenhum (só a pausa cooperativa do hook funciona, e a Oficina não inicia agentes).
    runtime: RuntimeAgentes
    if settings.demo.enabled:
        runtime = RuntimeFalso(
            ao_encerrar=lambda nome: encerrar_demo(agentes, nome),
            ao_iniciar=lambda pedido, wt: iniciar_demo(agentes, pedido.nome, wt, pedido.tarefa),
        )
    elif settings.agentes.executor_prefixo:
        runtime = RuntimeTmux(settings.agentes.executor_prefixo, settings.agentes.claude)
    else:
        runtime = SemRuntime()
    controle = ControleService(
        SqliteControleRepository(db),
        agentes,
        runtime,
        clock,
        barramento,
        SqliteAuditLog(db),
        travar_janelas=auth.lock_all,
        avisar=build_text_notice(settings, db),
    )
    agentes.ligar_limite(settings.agentes.max_simultaneos, controle.pausar_por_limite)
    return agentes, controle, runtime


def build_trabalho(
    settings: Settings,
    db: Database,
    agentes: AgentesService,
    controle: ControleService,
    runtime: RuntimeAgentes,
    regras: RegrasService,
    barramento: Barramento,
) -> tuple[RevisaoService, TravasService, VerificacoesService, OficinaService, MissoesService]:
    """Cabine, Oficina e Missão (V3): revisão, travas e Oficina são usadas por mais de um sistema
    (a Missão inicia e continua os agentes pela Oficina e lê o diff pela revisão)."""
    clock = SystemClock()
    revisao = build_revisao(settings, db, agentes, controle, barramento)
    travas = TravasService(SqliteTravas(db), regras, agentes, clock, barramento)
    verificacoes = build_verificacoes(settings, db, revisao, barramento)
    oficina = build_oficina(settings, db, runtime, agentes, controle, barramento, travas)
    missoes = MissoesService(
        SqliteMissoesRepository(db),
        oficina,
        controle,
        agentes,
        runtime,
        revisao,
        verificacoes,
        clock,
        barramento,
        SqliteAuditLog(db),
        fuso=ZoneInfo(settings.home.timezone),
    )
    return revisao, travas, verificacoes, oficina, missoes


def build_caixa_preta(settings: Settings, db: Database, agentes: AgentesService) -> CaixaPretaService:
    cfg = settings.agentes
    caixa_preta = CaixaPretaService(
        SqliteCaixaPretaRepository(db), SystemClock(), cfg.caixa_preta_dias, cfg.caixa_preta_linhas
    )
    caixa_preta.podar()  # retenção na partida; depois, a cada poucas centenas de registros
    agentes.ligar_caixa_preta(caixa_preta.registrar)
    return caixa_preta


def build_revisao(
    settings: Settings, db: Database, agentes: AgentesService, controle: ControleService, barramento: Barramento
) -> RevisaoService:
    """Cabine. Na demo, git em memória e a raiz é a pasta das worktrees de demonstração."""
    git: GitPort
    raizes: tuple[Path, ...]
    if settings.demo.enabled:
        git, raizes = GitDemo(), (Path(DEMO_WORKTREES),)
    else:
        git, raizes = GitCli(), tuple(settings.agentes.raizes_git)
    return RevisaoService(git, agentes, controle, SystemClock(), barramento, SqliteAuditLog(db), raizes)


DEMO_REPOSITORIO = "/demo/charles-v1"  # só um nome na demo: o RuntimeFalso não toca no disco


def build_busca(settings: Settings, db: Database) -> BuscaService:
    """NUC-11. Arquivos: só nos repositórios e raízes da lista fechada; rg se houver, senão Python."""
    arquivos: BuscaArquivosPort
    raizes: tuple[Path, ...]
    if settings.demo.enabled:
        arquivos, raizes = BuscaArquivosDemo(), (Path(DEMO_REPOSITORIO),)
    else:
        rg = shutil.which("rg")
        arquivos = BuscaArquivosRg(rg) if rg else BuscaArquivosPython()
        cfg = settings.agentes
        raizes = tuple(dict.fromkeys([*cfg.repositorios, *cfg.raizes_git]))
    return BuscaService(SqliteBuscaRepository(db), arquivos, raizes)


def build_oficina(
    settings: Settings,
    db: Database,
    runtime: RuntimeAgentes,
    agentes: AgentesService,
    controle: ControleService,
    barramento: Barramento,
    travas: TravasService,
) -> OficinaService:
    cfg = settings.agentes
    repos: tuple[Path, ...]
    worktrees: Path | None
    if settings.demo.enabled:
        repos, worktrees = (Path(DEMO_REPOSITORIO),), Path(DEMO_WORKTREES).resolve()
    else:
        repos, worktrees = tuple(cfg.repositorios), cfg.worktrees
    return OficinaService(
        runtime,
        agentes,
        controle,
        SystemClock(),
        barramento,
        SqliteAuditLog(db),
        repos,
        worktrees,
        tuple(cfg.modelos),
        travar=travas.travar,
        janela=validar_horario(cfg.janela_execucao),
        fuso=ZoneInfo(settings.home.timezone),
    )


DEMO_VERIFICACOES = {"testes": ["make", "test"], "lint": ["make", "lint"], "tipos": ["make", "typecheck"]}


def build_verificacoes(
    settings: Settings, db: Database, revisao: RevisaoService, barramento: Barramento
) -> VerificacoesService:
    cfg = settings.agentes
    executor: ExecutorPort
    if settings.demo.enabled:
        executor, comandos = ExecutorDemo(), cfg.verificacoes or DEMO_VERIFICACOES
    else:
        executor, comandos = ExecutorComPrefixo(cfg.executor_prefixo), cfg.verificacoes
    return VerificacoesService(
        executor, revisao, comandos, float(cfg.verificacao_timeout), SystemClock(), barramento, SqliteAuditLog(db)
    )


def _tarefa_resumo(
    avisar: Callable[[str], None], relatorios: RelatoriosService, dias: int, foco: Callable[[], bool]
) -> Callable[[datetime], None]:
    def tarefa(_agora: datetime) -> None:
        if silenciado(TipoAviso.RESUMO, foco()):  # MIS-18: no foco, o resumo daquele horário não vai
            return
        avisar(texto_resumo(relatorios.fatos(dias)))

    return tarefa


def build_agenda(settings: Settings, db: Database, container: Container) -> Agenda:
    """Agendador mínimo: as recorrências de missão (sempre — o Daniel cria com o Core rodando) e
    os resumos dos agentes (só se ligados no [telegram])."""
    agenda = Agenda(SqliteAgendaEstado(db), SystemClock(), ZoneInfo(settings.home.timezone))
    agenda.a_cada_volta("missoes-recorrentes", container.recorrencias.tick)
    avisar = build_text_notice(settings, db)
    tg = settings.telegram
    if avisar is not None and tg is not None:
        relatorios = container.relatorios
        for nome, horario, dias in (
            ("resumo-agentes", tg.resumo_agentes, 1),
            ("resumo-agentes-semanal", tg.resumo_agentes_semanal, 7),
        ):
            if horario:
                agenda.adicionar(
                    nome,
                    ler_horario(horario),
                    _tarefa_resumo(avisar, relatorios, dias, container.preferencias.foco_ligado),
                )
    if not agenda.vazia:
        container.background_jobs.append(("charles-agenda", agenda.rodar_sempre))
    return agenda


def build_text_notice(settings: Settings, db: Database) -> Callable[[str], None] | None:
    """Aviso de texto fixo no Telegram (ex.: pânico). Quem chama garante que não há comando nem segredo."""
    tg = settings.telegram
    if tg is None or not tg.enabled:
        return None
    store = SqliteNotificationStore(db)
    clock = SystemClock()
    return lambda texto: store.enqueue(texto, clock.now())


def build_decision_notice(settings: Settings, db: Database) -> Callable[[Decisao], None] | None:
    """Avisa no Telegram quando um agente fica esperando você. A mensagem leva só o nome do agente
    e o tipo — nunca o comando (que pode conter caminhos ou dados): os detalhes ficam na bancada."""
    tg = settings.telegram
    if tg is None or not tg.enabled or not settings.agentes.aviso_telegram:
        return None
    store = SqliteNotificationStore(db)
    clock = SystemClock()

    def avisar(d: Decisao) -> None:
        oque = "tem uma pergunta para você" if d.tipo is TipoDecisao.PERGUNTA else "pede sua permissão"
        store.enqueue(f"⏳ Agente {d.agente} {oque}{_RISCO[d.risco]}. Veja na bancada do Charles.", clock.now())

    return avisar


def seed_demo_tasks(tasks: TaskService) -> None:
    if tasks.list():
        return
    today = tasks.today()
    for title, column, priority, project, due in [
        ("Comprar um nobreak pequeno para o T110", Column.NEXT, Priority.HIGH, "Homelab", 1),
        ("Instalar o Debian no T110 II (SSD + HDD)", Column.NEXT, Priority.NORMAL, "Homelab", 4),
        ("Estudar ponteiros em C (lista 3)", Column.DOING, Priority.NORMAL, "ADS", 0),
        ("Documentar chamado da impressora no Notion", Column.DOING, Priority.URGENT, "Trabalho", -1),
        ("Cópia externa do backup (HD fora de casa)", Column.SOMEDAY, Priority.NORMAL, "Homelab", None),
        ("Configurar o drive pessoal (Nextcloud/Seafile)", Column.SOMEDAY, Priority.LOW, "Homelab", None),
        ("Entregar trabalho de banco de dados", Column.NEXT, Priority.HIGH, "ADS", 6),
        ("Escolher o servidor: Dell T110 II como máquina principal", Column.DONE, Priority.HIGH, "Homelab", None),
    ]:
        tasks.create(
            TaskDraft(
                title=title,
                column=column,
                priority=priority,
                project=project,
                due_date=today + timedelta(days=due) if due is not None else None,
            )
        )


def seed_demo_workspace(workspace: WorkspaceService) -> None:
    """Exemplo do modo demo: um projeto com contexto e alguns registros (dados fictícios)."""
    homelab = workspace.find("Homelab")
    if homelab is None or homelab.context:
        return
    who = "demo"
    workspace.update(
        homelab.id,
        ProjectPatch(
            description="Servidor caseiro: Dell T110 II (principal) + 2 Raspberry Pi 3B (Display e sentinela).",
            objectives=(
                "- Charles rodando estável no T110\n- Backup do HDD com cópia externa\n"
                "- Sentinela avisando se o T110 cair"
            ),
            context=(
                "Hardware: Dell T110 II (8 GB, SSD 240 GB, HDD 4 TB) + 2× Raspberry Pi 3B (1 GB). "
                "Agentes, Prometheus e Docker só no T110; os Pis só mostram e vigiam."
            ),
        ),
        who,
    )
    today = workspace.today()
    for kind, title, status, day in [
        (EntryKind.DECISION, "Tudo no T110: o Pi de 1 GB não comporta agentes nem Prometheus", EntryStatus.DONE, None),
        (EntryKind.ISSUE, "Backup só no mesmo computador: falta cópia externa", EntryStatus.OPEN, None),
        (EntryKind.MILESTONE, "Charles instalado no T110", EntryStatus.DONE, today - timedelta(days=3)),
        (EntryKind.MILESTONE, "Sentinela avisando no Telegram", EntryStatus.OPEN, today + timedelta(days=20)),
        (EntryKind.RESEARCH, "Medir o consumo do T110 com um wattímetro", EntryStatus.ACTIVE, None),
    ]:
        workspace.add_entry(homelab.id, EntryDraft(kind, title, status=status, happens_on=day), who)

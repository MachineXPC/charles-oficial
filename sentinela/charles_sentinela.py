#!/usr/bin/env python3
"""Charles Sentinela — vigia a máquina principal e avisa no Telegram quando ela para de responder.

Roda num Raspberry Pi à parte (o antigo Pi Backend). A máquina principal junta painel, monitoramento,
backup e avisos: se ela cair, nada avisaria. A sentinela é o "alguém de fora" que percebe. A cada
minuto pede o /healthz do painel (HTTPS, conferindo o certificado do Charles); depois de 3 falhas
seguidas manda uma mensagem; enquanto continuar fora, lembra de tempos em tempos; quando volta, avisa.
Se o roteador também não responde, a mensagem diz que provavelmente é a rede de casa.

Segurança:
- Só biblioteca padrão do Python; roda como usuário sem privilégios, com sandbox do systemd.
- O token do bot fica num arquivo de credencial (nunca em log, nunca na mensagem).
- A mensagem não leva dado nenhum do painel: só se ele respondeu e há quanto tempo não.
- Só sai para a máquina principal (HTTPS) e para o Telegram (HTTPS); não abre porta nenhuma.
Guia: docs/PRINCIPAL.md, seção "Sentinela".
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import shutil
import signal
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("charles-sentinela")

MAX_PENDING = 10


# ---------------------------------------------------------------- regra (pura, testável)
@dataclass(frozen=True)
class Evento:
    tipo: str  # "queda" | "lembrete" | "volta"
    desde: float  # momento da primeira falha da série (epoch)
    agora: float


@dataclass
class Vigia:
    """Conta falhas seguidas e decide quando avisar. Não faz entrada/saída."""

    limite: int
    lembrete_s: float  # 0 = sem lembrete
    falhas: int = 0
    desde: float | None = None
    avisou_queda: bool = False
    ultimo_aviso: float = 0.0

    def observar(self, ok: bool, agora: float) -> list[Evento]:
        if ok:
            eventos = [Evento("volta", self.desde or agora, agora)] if self.avisou_queda else []
            self.falhas, self.desde, self.avisou_queda, self.ultimo_aviso = 0, None, False, 0.0
            return eventos
        if self.desde is None:
            self.desde = agora
        self.falhas += 1
        if not self.avisou_queda:
            if self.falhas >= self.limite:
                self.avisou_queda, self.ultimo_aviso = True, agora
                return [Evento("queda", self.desde, agora)]
            return []
        if self.lembrete_s > 0 and agora - self.ultimo_aviso >= self.lembrete_s:
            self.ultimo_aviso = agora
            return [Evento("lembrete", self.desde, agora)]
        return []


def duracao(segundos: float) -> str:
    minutos = max(0, round(segundos / 60))
    if minutos < 1:
        return "menos de 1 min"
    if minutos < 60:
        return f"{minutos} min"
    horas, resto = divmod(minutos, 60)
    return f"{horas} h" if resto == 0 else f"{horas} h {resto} min"


def mensagem(ev: Evento, roteador: bool | None) -> str:
    """Texto do aviso. `roteador`: True responde, False não, None não sei."""
    desde = time.strftime("%H:%M", time.localtime(ev.desde))
    fora = duracao(ev.agora - ev.desde)
    if ev.tipo == "volta":
        return f"✅ Charles: a máquina principal voltou (ficou sem responder por {fora}, desde as {desde})."
    cabeca = "🔴 Charles: a máquina principal não responde"
    if ev.tipo == "lembrete":
        cabeca = "🔴 Charles: a máquina principal continua sem responder"
    dica = {
        True: "O roteador responde: o problema é nela (desligada, travada ou sem energia).",
        False: "O roteador também não responde: provavelmente é a rede ou a energia de casa, não a máquina.",
        None: "Não consegui testar o roteador.",
    }[roteador]
    return f"{cabeca} há {fora} (desde as {desde}). {dica} Aviso de novo quando ela voltar."


# ---------------------------------------------------------------- entrada e saída
def conferir(url: str, ca_file: str | None, timeout: float) -> bool:
    """True se o painel respondeu 200 em /healthz com o certificado do Charles válido."""
    try:
        contexto = ssl.create_default_context(cafile=ca_file) if ca_file else ssl.create_default_context()
        pedido = urllib.request.Request(url, headers={"User-Agent": "charles-sentinela"})  # noqa: S310
        with urllib.request.urlopen(pedido, timeout=timeout, context=contexto) as resp:  # noqa: S310
            return bool(resp.status == 200)
    except (OSError, ValueError, http.client.HTTPException):  # URLError, HTTPError, SSLError e timeout são OSError
        return False


def roteador_responde(ip: str | None) -> bool | None:
    ping = shutil.which("ping")
    if not ip or not ping:
        return None
    try:
        done = subprocess.run([ping, "-c", "1", "-W", "2", ip], capture_output=True, timeout=6, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.returncode == 0


def enviar_telegram(token: str, chat_id: int, texto: str, timeout: float = 10.0) -> bool:
    """Manda a mensagem. Nunca registra o token nem o endereço (que o contém): só o tipo do erro."""
    corpo = json.dumps({"chat_id": chat_id, "text": texto}).encode()
    pedido = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=corpo,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resp:  # noqa: S310
            return bool(resp.status == 200)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        log.warning("não consegui falar com o Telegram (%s); tento de novo no próximo ciclo", type(exc).__name__)
        return False


@dataclass
class Sentinela:
    vigia: Vigia
    checar: Callable[[], bool]
    roteador: Callable[[], bool | None]
    enviar: Callable[[str], bool]
    agora: Callable[[], float] = time.time
    pendentes: list[str] = field(default_factory=list)

    def passo(self) -> None:
        """Um ciclo: confere, decide, e entrega o que estiver na fila (na ordem)."""
        ok = self.checar()
        agora = self.agora()
        eventos = self.vigia.observar(ok, agora)
        if eventos:
            teste = self.roteador() if any(e.tipo != "volta" for e in eventos) else None
            for ev in eventos:
                log.info("%s (falhas seguidas: %d)", ev.tipo, self.vigia.falhas)
                self.pendentes.append(mensagem(ev, teste))
            del self.pendentes[:-MAX_PENDING]
        while self.pendentes:
            if not self.enviar(self.pendentes[0]):
                return
            self.pendentes.pop(0)


# ---------------------------------------------------------------- configuração
@dataclass(frozen=True)
class Config:
    url: str
    ca_file: str | None
    router_ip: str | None
    chat_id: int
    token: str
    interval: float
    failures: int
    reminder_hours: float


def _inteiro(env: Mapping[str, str], nome: str, padrao: int, minimo: int, maximo: int) -> int:
    bruto = env.get(nome, "").strip() or str(padrao)
    try:
        valor = int(bruto)
    except ValueError:
        raise SystemExit(f"{nome} precisa ser um número inteiro (recebi {bruto!r})") from None
    if not minimo <= valor <= maximo:
        raise SystemExit(f"{nome} fora da faixa {minimo}–{maximo}: {valor}")
    return valor


def load_config(env: Mapping[str, str]) -> Config:
    url = env.get("CHARLES_SENTINELA_URL", "").strip()
    if not url.startswith("https://") or any(c.isspace() for c in url):
        raise SystemExit(
            "CHARLES_SENTINELA_URL precisa ser um endereço https:// (ex.: https://charles.home.arpa/healthz)"
        )
    ca_file = env.get("CHARLES_SENTINELA_CA_FILE", "").strip() or None
    if ca_file and not Path(ca_file).is_file():
        raise SystemExit(f"certificado do painel não encontrado: {ca_file}")
    credenciais = env.get("CREDENTIALS_DIRECTORY", "")
    token_file = Path(
        env.get("CHARLES_SENTINELA_TOKEN_FILE") or (Path(credenciais) / "telegram-bot-token" if credenciais else "")
    )
    try:
        token = token_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SystemExit(f"não consegui ler o token do bot em {token_file}: {exc.strerror}") from None
    if not token:
        raise SystemExit("o token do bot está vazio (sudo charles-secret telegram-bot-token)")
    chat = env.get("CHARLES_SENTINELA_CHAT_ID", "").strip()
    if not chat.lstrip("-").isdigit():
        raise SystemExit("CHARLES_SENTINELA_CHAT_ID precisa ser o número do chat (veja docs/PRINCIPAL.md)")
    return Config(
        url=url,
        ca_file=ca_file,
        router_ip=env.get("CHARLES_SENTINELA_ROUTER_IP", "").strip() or None,
        chat_id=int(chat),
        token=token,
        interval=float(_inteiro(env, "CHARLES_SENTINELA_INTERVAL", 60, 10, 3600)),
        failures=_inteiro(env, "CHARLES_SENTINELA_FAILURES", 3, 1, 20),
        reminder_hours=float(_inteiro(env, "CHARLES_SENTINELA_REMINDER_HOURS", 6, 0, 168)),
    )


def build(config: Config) -> Sentinela:
    return Sentinela(
        vigia=Vigia(limite=config.failures, lembrete_s=config.reminder_hours * 3600),
        checar=lambda: conferir(config.url, config.ca_file, timeout=8.0),
        roteador=lambda: roteador_responde(config.router_ip),
        enviar=lambda texto: enviar_telegram(config.token, config.chat_id, texto),
    )


def autoteste(config: Config) -> int:
    """`--teste`: confere o painel e manda uma mensagem de teste. Sai com 0 se tudo funcionou."""
    painel = conferir(config.url, config.ca_file, timeout=8.0)
    print(f"painel {config.url}: {'respondeu' if painel else 'NÃO respondeu'}")
    sent = enviar_telegram(
        config.token, config.chat_id, "✅ Charles: a sentinela está funcionando (mensagem de teste)."
    )
    print(
        f"Telegram: {'mensagem enviada' if sent else 'NÃO consegui enviar (token ou chat_id errados, ou sem internet)'}"
    )
    return 0 if painel and sent else 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    config = load_config(dict(os.environ))
    if "--teste" in argv:
        return autoteste(config)
    sentinela = build(config)
    parar = threading.Event()
    for sinal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sinal, lambda *_: parar.set())
    log.info(
        "sentinela vigiando %s a cada %.0f s (aviso após %d falhas seguidas)",
        config.url,
        config.interval,
        config.failures,
    )
    while not parar.is_set():
        sentinela.passo()
        parar.wait(config.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())

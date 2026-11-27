from __future__ import annotations

import http.server
import json
import logging
import shutil
import ssl
import subprocess
import threading
import time
import urllib.error
from collections.abc import Iterator
from pathlib import Path

import pytest

import charles_sentinela as sn

T0 = 1_700_000_000.0  # um instante qualquer; só as diferenças importam


# --------------------------------------------------------------------------- a regra
def _vigia(limite: int = 3, lembrete: float = 3600) -> sn.Vigia:
    return sn.Vigia(limite=limite, lembrete_s=lembrete)


def test_does_not_warn_before_the_limit_and_warns_once_at_it() -> None:
    v = _vigia()
    assert v.observar(False, T0) == []
    assert v.observar(False, T0 + 60) == []
    (queda,) = v.observar(False, T0 + 120)
    assert queda.tipo == "queda" and queda.desde == T0  # conta desde a PRIMEIRA falha da série
    assert v.observar(False, T0 + 180) == []  # só uma vez, sem repetir a cada ciclo


def test_a_single_blip_is_silent_and_resets_the_count() -> None:
    v = _vigia()
    v.observar(False, T0)
    v.observar(False, T0 + 60)
    assert v.observar(True, T0 + 120) == []  # voltou antes do limite: ninguém é incomodado
    assert v.observar(False, T0 + 180) == []
    assert v.observar(False, T0 + 240) == []  # a contagem recomeçou do zero


def test_reminds_while_still_down_and_announces_the_return() -> None:
    v = _vigia(lembrete=3600)
    for i in range(3):
        v.observar(False, T0 + 60 * i)
    assert v.observar(False, T0 + 3000) == []  # ainda não deu 1 h desde o aviso
    (lembrete,) = v.observar(False, T0 + 120 + 3600)
    assert lembrete.tipo == "lembrete"
    assert v.observar(False, T0 + 120 + 3660) == []  # e não repete no ciclo seguinte
    (volta,) = v.observar(True, T0 + 9000)
    assert volta.tipo == "volta" and volta.desde == T0
    assert v.observar(True, T0 + 9060) == []  # depois de avisar a volta, volta ao normal
    assert v.observar(False, T0 + 9120) == [] and v.falhas == 1  # e uma nova queda conta de novo


def test_reminder_can_be_turned_off() -> None:
    v = _vigia(lembrete=0)
    for i in range(3):
        v.observar(False, T0 + 60 * i)
    assert v.observar(False, T0 + 10 * 86400) == []


# --------------------------------------------------------------------------- o texto
def test_message_tells_whether_the_router_answers() -> None:
    ev = sn.Evento("queda", T0, T0 + 180)
    assert "O roteador responde" in sn.mensagem(ev, True)
    assert "rede ou a energia de casa" in sn.mensagem(ev, False)
    assert "Não consegui testar o roteador" in sn.mensagem(ev, None)
    assert "há 3 min" in sn.mensagem(ev, True)


def test_message_for_return_and_reminder() -> None:
    assert "voltou" in sn.mensagem(sn.Evento("volta", T0, T0 + 5400), True)
    assert "1 h 30 min" in sn.mensagem(sn.Evento("volta", T0, T0 + 5400), True)
    assert "continua sem responder" in sn.mensagem(sn.Evento("lembrete", T0, T0 + 7200), False)


@pytest.mark.parametrize(
    ("segundos", "texto"),
    [(10, "menos de 1 min"), (60, "1 min"), (3600, "1 h"), (3660, "1 h 1 min"), (7200 + 1500, "2 h 25 min")],
)
def test_duration_is_human(segundos: float, texto: str) -> None:
    assert sn.duracao(segundos) == texto


# --------------------------------------------------------------------------- o ciclo completo
class Fake:
    def __init__(self, respostas: list[bool]) -> None:
        self.respostas = respostas
        self.enviadas: list[str] = []
        self.telegram_ok = True
        self.relogio = T0
        self.sentinela = sn.Sentinela(
            vigia=_vigia(),
            checar=lambda: self.respostas.pop(0),
            roteador=lambda: True,
            enviar=self._enviar,
            agora=lambda: self.relogio,
        )

    def _enviar(self, texto: str) -> bool:
        if not self.telegram_ok:
            return False
        self.enviadas.append(texto)
        return True

    def passo(self) -> None:
        self.sentinela.passo()
        self.relogio += 60


def test_cycle_sends_down_then_up() -> None:
    f = Fake([False, False, False, False, True])
    for _ in range(5):
        f.passo()
    assert len(f.enviadas) == 2
    assert "não responde" in f.enviadas[0] and "voltou" in f.enviadas[1]


def test_messages_wait_in_the_queue_while_telegram_is_unreachable() -> None:
    f = Fake([False, False, False, False, False, True])
    f.telegram_ok = False  # sem internet: a queda é percebida, mas não dá para avisar
    for _ in range(5):
        f.passo()
    assert f.enviadas == [] and len(f.sentinela.pendentes) == 1
    f.telegram_ok = True
    f.passo()  # a internet voltou junto com a máquina: entrega na ordem certa
    assert len(f.enviadas) == 2 and "não responde" in f.enviadas[0] and "voltou" in f.enviadas[1]
    assert f.sentinela.pendentes == []


def test_queue_is_capped() -> None:
    f = Fake([])
    f.telegram_ok = False
    f.sentinela.pendentes = [f"m{i}" for i in range(sn.MAX_PENDING)]
    f.respostas = [False, False, False]
    for _ in range(3):
        f.passo()
    assert len(f.sentinela.pendentes) == sn.MAX_PENDING and f.sentinela.pendentes[0] == "m1"  # a mais antiga saiu


# --------------------------------------------------------------------------- configuração
def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    token = tmp_path / "telegram-bot-token"
    token.write_text("123456:SEGREDO-DO-BOT\n")
    return {
        "CHARLES_SENTINELA_URL": "https://charles.home.arpa/healthz",
        "CHARLES_SENTINELA_CHAT_ID": "42",
        "CHARLES_SENTINELA_TOKEN_FILE": str(token),
        **extra,
    }


def test_config_defaults(tmp_path: Path) -> None:
    c = sn.load_config(_env(tmp_path))
    assert (c.interval, c.failures, c.reminder_hours, c.chat_id) == (60.0, 3, 6.0, 42)
    assert c.token == "123456:SEGREDO-DO-BOT" and c.ca_file is None and c.router_ip is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"CHARLES_SENTINELA_URL": "http://charles.home.arpa/healthz"}, "https://"),
        ({"CHARLES_SENTINELA_URL": ""}, "https://"),
        ({"CHARLES_SENTINELA_CHAT_ID": "abc"}, "CHAT_ID"),
        ({"CHARLES_SENTINELA_INTERVAL": "2"}, "fora da faixa"),
        ({"CHARLES_SENTINELA_FAILURES": "0"}, "fora da faixa"),
        ({"CHARLES_SENTINELA_FAILURES": "muitas"}, "número inteiro"),
        ({"CHARLES_SENTINELA_CA_FILE": "/nao/existe.crt"}, "não encontrado"),
        ({"CHARLES_SENTINELA_TOKEN_FILE": "/nao/existe"}, "token do bot"),
    ],
)
def test_config_rejects_bad_values(tmp_path: Path, change: dict[str, str], message: str) -> None:
    with pytest.raises(SystemExit, match=message):
        sn.load_config({**_env(tmp_path), **change})


def test_config_rejects_an_empty_token(tmp_path: Path) -> None:
    env = _env(tmp_path)
    Path(env["CHARLES_SENTINELA_TOKEN_FILE"]).write_text("\n")
    with pytest.raises(SystemExit, match="vazio"):
        sn.load_config(env)


def test_token_comes_from_the_systemd_credential_directory(tmp_path: Path) -> None:
    env = _env(tmp_path)
    del env["CHARLES_SENTINELA_TOKEN_FILE"]
    (tmp_path / "telegram-bot-token").write_text("abc:def\n")
    assert sn.load_config({**env, "CREDENTIALS_DIRECTORY": str(tmp_path)}).token == "abc:def"


# --------------------------------------------------------------------------- Telegram e segredo
def test_telegram_failure_never_logs_the_token(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(*_: object, **__: object) -> None:
        raise urllib.error.URLError("https://api.telegram.org/bot123456:SEGREDO-DO-BOT/sendMessage")

    monkeypatch.setattr(sn.urllib.request, "urlopen", boom)
    with caplog.at_level(logging.DEBUG):
        assert sn.enviar_telegram("123456:SEGREDO-DO-BOT", 42, "oi") is False
    assert "SEGREDO" not in caplog.text and "URLError" in caplog.text


def test_telegram_request_has_the_chat_and_text(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    class Resp:
        status = 200

        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def fake(req: object, timeout: float) -> Resp:
        seen["req"], seen["timeout"] = req, timeout
        return Resp()

    monkeypatch.setattr(sn.urllib.request, "urlopen", fake)
    assert sn.enviar_telegram("tok", 7, "olá") is True
    req = seen["req"]
    assert req.full_url == "https://api.telegram.org/bottok/sendMessage"  # type: ignore[attr-defined]
    assert json.loads(req.data) == {"chat_id": 7, "text": "olá"}  # type: ignore[attr-defined]


# --------------------------------------------------------------------------- o painel de verdade (HTTPS local)
@pytest.fixture
def painel(tmp_path: Path) -> Iterator[tuple[str, Path, dict[str, int]]]:
    if not shutil.which("openssl"):
        pytest.skip("openssl é necessário")
    cert, key = tmp_path / "ca.crt", tmp_path / "ca.key"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert),
         "-days", "2", "-subj", "/CN=charles-teste", "-addext", "subjectAltName=IP:127.0.0.1"],
        check=True, capture_output=True,
    )  # fmt: skip
    estado = {"status": 200}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(estado["status"])
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *_: object) -> None:
            return None

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(cert, key)
    server.socket = contexto.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"https://127.0.0.1:{server.server_address[1]}/healthz", cert, estado
    server.shutdown()


def test_check_trusts_only_the_charles_certificate(painel: tuple[str, Path, dict[str, int]]) -> None:
    url, cert, estado = painel
    assert sn.conferir(url, str(cert), timeout=5) is True
    assert sn.conferir(url, None, timeout=5) is False  # certificado desconhecido (outra autoridade): recusa
    estado["status"] = 500
    assert sn.conferir(url, str(cert), timeout=5) is False  # respondeu, mas com erro


def test_check_is_false_when_nobody_is_listening() -> None:
    started = time.monotonic()
    assert sn.conferir("https://127.0.0.1:1/healthz", None, timeout=3) is False
    assert time.monotonic() - started < 5


def test_router_check_without_an_ip_is_unknown() -> None:
    assert sn.roteador_responde(None) is None

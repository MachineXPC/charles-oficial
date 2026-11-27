"""Garante que o HUD continua compatível com a CSP estrita e livre de padrões de XSS."""

from __future__ import annotations

import re
from typing import Any

from core_helpers import WEB_DIR

JS_FILES = sorted(WEB_DIR.rglob("*.js"))
HTML_FILES = sorted(WEB_DIR.rglob("*.html"))


def test_hud_files_exist() -> None:
    assert (WEB_DIR / "index.html").is_file()
    assert (WEB_DIR / "assets" / "world-110m.json").is_file()
    assert JS_FILES


def test_no_dangerous_dom_apis() -> None:
    forbidden = re.compile(r"\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval|new Function)\b")
    offenders = [f"{p.name}: {m.group(0)}" for p in JS_FILES for m in forbidden.finditer(p.read_text())]
    assert not offenders, f"APIs que interpretam HTML/código: {offenders}"


def test_html_has_no_inline_code_or_styles() -> None:
    for page in HTML_FILES:
        html = page.read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), f"script embutido em {page.name}"
        assert not re.search(r"\son[a-z]+\s*=", html), f"handler inline (onclick=...) em {page.name}"
        assert not re.search(r"\sstyle\s*=", html), f"atributo style= em {page.name}"
        assert "<style" not in html, f"bloco <style> em {page.name}"


def test_js_does_not_set_style_attribute() -> None:
    offenders = [p.name for p in JS_FILES if re.search(r"setAttribute\(\s*[\"']style[\"']", p.read_text())]
    assert not offenders, "use el.style.setProperty (permitido pela CSP), não setAttribute('style')"


def test_static_is_served_with_hud_csp(client: Any) -> None:
    resp = client.get("/")
    assert resp.status_code == 200 and "<title>Charles V2</title>" in resp.text
    csp = resp.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp and "frame-ancestors 'none'" in csp
    assert client.get("/js/app.js").headers["content-type"].startswith(("text/javascript", "application/javascript"))


# ------------------------------------------------------------------ bancada (/bancada/)
BANCADA = WEB_DIR / "bancada"


def test_bancada_paginas_servidas_com_csp(client: Any) -> None:
    for path in ("/bancada/", "/bancada/painel.html"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        csp = resp.headers["content-security-policy"]
        assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp


def test_bancada_imports_relativos_existem() -> None:
    """Sem etapa de build: um import com caminho errado só quebraria no navegador."""
    padrao = re.compile(r"^import\s[^;]*?from\s+\"(\.[^\"]+)\";", re.MULTILINE | re.DOTALL)
    faltando = []
    for js in sorted(BANCADA.rglob("*.js")):
        for alvo in padrao.findall(js.read_text()):
            if not (js.parent / alvo).resolve().is_file():
                faltando.append(f"{js.relative_to(WEB_DIR)} → {alvo}")
    assert not faltando, faltando


def test_bancada_nao_tem_botao_de_aprovar_na_etapa_1() -> None:
    """Etapa 1 é SOMENTE LEITURA: nenhum pedido de escrita sai da bancada além de bloquear a tela."""
    codigo = "\n".join(p.read_text() for p in BANCADA.rglob("*.js"))
    escritas = re.findall(r"method:\s*\"(POST|PUT|PATCH|DELETE)\"[^\n]*", codigo)
    assert escritas == ["POST"]  # só o /auth/lock
    assert "/api/v1/auth/lock" in codigo
    assert "/agentes/eventos" not in codigo


def test_redirecionamento_de_volta_so_para_a_bancada() -> None:
    app = (WEB_DIR / "js" / "app.js").read_text()
    regra = re.search(r"const VOLTAR_RE = /(.+)/;", app)
    assert regra is not None
    voltar = re.compile(regra.group(1).replace("\\/", "/"))
    assert voltar.fullmatch("/bancada/") and voltar.fullmatch("/bancada/painel.html?p=decisoes")
    for ruim in (
        "//exemplo.com",
        "https://exemplo.com/bancada/",
        "/bancada/../api",
        "/bancada//x",
        "/bancada/?p=x&y=1",
    ):
        assert not voltar.fullmatch(ruim), ruim

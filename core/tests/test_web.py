"""Garante que o painel (V2) continua compatível com a CSP estrita e livre de padrões de XSS."""

from __future__ import annotations

import re
from typing import Any

from core_helpers import WEB_DIR

JS_FILES = sorted(WEB_DIR.rglob("*.js"))
HTML_FILES = sorted(WEB_DIR.rglob("*.html"))


def test_arquivos_do_painel_existem() -> None:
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


def test_painel_servido_com_csp(client: Any) -> None:
    resp = client.get("/")
    assert resp.status_code == 200 and "<title>Charles 3.0</title>" in resp.text
    csp = resp.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp and "frame-ancestors 'none'" in csp
    assert client.get("/js/main.js").headers["content-type"].startswith(("text/javascript", "application/javascript"))


# ------------------------------------------------------------------ V2 (bancada em /)
def test_v2_paginas_servidas_com_csp(client: Any) -> None:
    for path in ("/", "/painel.html"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        csp = resp.headers["content-security-policy"]
        assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp


def test_hud_da_v1_foi_removido() -> None:
    """A V2 substituiu o HUD antigo: nada da V1 (reator, cantoneiras, ciano) volta por engano."""
    assert not (WEB_DIR / "css" / "hud.css").exists()
    assert not (WEB_DIR / "js" / "app.js").exists()
    assert not (WEB_DIR / "bancada").exists()
    tudo = "\n".join(p.read_text() for p in [*JS_FILES, *HTML_FILES, *WEB_DIR.rglob("*.css")])
    for antigo in ("reactor", "#1fa6d6", "#7fdcff", "view-hud", "projects-dialog"):
        assert antigo not in tudo, antigo


def test_imports_relativos_existem() -> None:
    """Sem etapa de build: um import com caminho errado só quebraria no navegador."""
    padrao = re.compile(r"^import\s[^;]*?from\s+\"(\.[^\"]+)\";", re.MULTILINE | re.DOTALL)
    faltando = []
    for js in JS_FILES:
        for alvo in padrao.findall(js.read_text()):
            if not (js.parent / alvo).resolve().is_file():
                faltando.append(f"{js.relative_to(WEB_DIR)} → {alvo}")
    assert not faltando, faltando


def test_ids_usados_pelos_modulos_existem_na_pagina() -> None:
    """Cada $("id") dos módulos precisa existir no index.html (ou ser criado pelo próprio JS)."""
    html = (WEB_DIR / "index.html").read_text() + (WEB_DIR / "painel.html").read_text()
    codigo = "\n".join(p.read_text() for p in JS_FILES)
    faltando = []
    for js in JS_FILES:
        for ident in set(re.findall(r"\$\(\"([a-z0-9-]+)\"\)", js.read_text())):
            # Criado pelo próprio JS: o id aparece em algum lugar além das chamadas $("...").
            criado = codigo.count(f'"{ident}"') > codigo.count(f'$("{ident}")')
            if f'id="{ident}"' not in html and not criado:
                faltando.append(f"{js.name}: {ident}")
    assert not faltando, faltando


def test_bancada_so_le_os_agentes_na_etapa_1() -> None:
    """Etapa 1: nenhum pedido de escrita sobre agentes sai do navegador (só o hook relata)."""
    codigo = "\n".join(p.read_text() for p in JS_FILES)
    assert "/agentes/eventos" not in codigo


def test_redirecionamento_de_volta_so_para_os_paineis() -> None:
    main = (WEB_DIR / "js" / "main.js").read_text()
    regra = re.search(r"const VOLTAR_RE = /(.+)/;", main)
    assert regra is not None
    voltar = re.compile(regra.group(1).replace("\\/", "/"))
    assert voltar.fullmatch("/painel.html?p=decisoes")
    for ruim in ("//exemplo.com", "https://exemplo.com/painel.html?p=x", "/painel.html?p=x&y=1", "/../api", "/"):
        assert not voltar.fullmatch(ruim), ruim


def test_enderecos_antigos_da_bancada_redirecionam(client: Any) -> None:
    r = client.get("/bancada/", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/"
    r = client.get("/bancada/painel.html?p=decisoes", follow_redirects=False)
    assert r.headers["location"] == "/painel.html?p=decisoes"
    r = client.get("/bancada/painel.html?p=//exemplo.com", follow_redirects=False)
    assert r.headers["location"] == "/"

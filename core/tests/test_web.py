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
    assert resp.status_code == 200 and "<title>Charles V1</title>" in resp.text
    csp = resp.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp and "frame-ancestors 'none'" in csp
    assert client.get("/js/app.js").headers["content-type"].startswith(("text/javascript", "application/javascript"))

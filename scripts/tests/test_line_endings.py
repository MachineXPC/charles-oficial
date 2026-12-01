"""Finais de linha: tudo roda em Linux. Um CRLF num script quebra o bash
("set: pipefail: invalid option name"), num unit do systemd ou no Caddyfile."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    return out.stdout.splitlines()


def test_no_crlf_in_tracked_text_files() -> None:
    bad = []
    for name in tracked():
        path = ROOT / name
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data[:8000]:  # binário
            continue
        if b"\r\n" in data:
            bad.append(name)
    assert bad == [], f"arquivos com CRLF: {bad}"


def test_gitattributes_forces_lf_for_scripts() -> None:
    names = [
        "scripts/dev/run-demo.sh",
        "scripts/bootstrap.sh",
        "deploy/storage/charles-backup.sh",
        "deploy/display/xinitrc",
        "deploy/backend/charles-core.service",
        "Makefile",
    ]
    out = subprocess.run(
        ["git", "check-attr", "eol", "--", *names], cwd=ROOT, capture_output=True, text=True, check=True
    )
    assert all(line.endswith("eol: lf") for line in out.stdout.splitlines()), out.stdout
    png = subprocess.run(
        ["git", "check-attr", "text", "--", "docs/img/bancada.png"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert png.stdout.strip().endswith("text: unset")  # binário: nunca convertido


def test_crlf_really_breaks_bash(tmp_path: Path) -> None:
    """Documenta o sintoma: o mesmo script com CRLF falha exatamente como no Windows."""
    script = tmp_path / "x.sh"
    script.write_bytes(b"#!/usr/bin/env bash\r\nset -Eeuo pipefail\r\necho ok\r\n")
    result = subprocess.run(["bash", str(script)], capture_output=True, check=False)
    assert b"pipefail\r: invalid option name" in result.stderr  # o \r invisível é o culpado

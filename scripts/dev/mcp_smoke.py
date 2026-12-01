#!/usr/bin/env python3
"""Testa o servidor MCP do Charles do mesmo jeito que o Claude Code usa: processo separado
falando JSON-RPC por stdio. Lista as ferramentas e chama as de leitura.

No Pi Backend (o bootstrap instala este arquivo):
    sudo -iu charles /opt/charles/mcp/venv/bin/python /opt/charles/bin/charles-mcp-check.py
No repositório (com o Charles rodando em modo demo):
    .venv/bin/python scripts/dev/mcp_smoke.py --command .venv/bin/charles-mcp
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def run(command: str) -> int:
    params = StdioServerParameters(command=command, env=dict(os.environ))
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        info = await session.initialize()
        print(f"servidor: {info.server_info.name} {info.server_info.version}")
        tools = await session.list_tools()
        print("ferramentas:", ", ".join(t.name for t in tools.tools))
        failures = 0
        for name in ("charles_status", "charles_network", "charles_storage", "charles_list_tasks"):
            result = await session.call_tool(name, {})
            text = result.content[0].text if result.content else ""
            status = "ERRO" if result.is_error else "ok"
            failures += result.is_error
            print(f"\n--- {name} [{status}]\n{text}")
        return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--command", default="/opt/charles/mcp/venv/bin/charles-mcp")
    args = parser.parse_args()
    return asyncio.run(run(args.command))


if __name__ == "__main__":
    sys.exit(main())

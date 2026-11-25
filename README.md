# Charles V1

Assistente e central de comando do homelab, no estilo JARVIS: uma tela fixa que mostra a saúde dos
servidores, para onde eles se conectam, suas tarefas e o backup, com uma sessão do **Claude Code**
sempre aberta para conversar e agir.

![HUD do Charles em modo demonstração](docs/img/hud.png)

## O que ele faz

- **Claude sempre disponível**: sessão persistente (tmux) no Pi Backend, acessível pelo painel ou por
  SSH, que reabre sozinha e continua a última conversa.
- **O Claude age, não só conversa**: ferramentas MCP para consultar status, alertas, rede e backup e
  para gerenciar suas tarefas — com permissões mínimas.
- **Monitoramento dos 3 nós**: CPU, RAM, temperatura, disco, rede, subtensão do Raspberry Pi,
  atualizações pendentes, reinício pendente; 13 regras de alerta.
- **Reator de status**: verde/âmbar/vermelho com os motivos em português.
- **Globo de conexões**: para onde cada nó está falando (geolocalização offline) e quem foi
  bloqueado pelo fail2ban.
- **Kanban com limite de foco**: no máximo 3 tarefas em "Fazendo".
- **Git próprio (Gitea)** e **backup diário criptografado (restic)** no mini PC; drive pessoal
  previsto para depois.
- **Segurança em camadas**: HTTPS, 2FA, PIN na tela, firewall, fail2ban, sandbox do systemd,
  containers sem root, CSP estrita… detalhes em [docs/SECURITY.md](docs/SECURITY.md).

## Como é montado

| Nó | Hardware | Papel |
|---|---|---|
| Pi Backend | Raspberry Pi 3B | API + painel (Charles Core), Caddy, Claude Code, MCP |
| Pi Display | Raspberry Pi 3B + monitor | painel em tela cheia (Chromium kiosk) |
| Storage | mini PC + 3 SSDs | Prometheus, Gitea, backup |

Arquitetura completa, diagramas e o porquê de cada decisão: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Experimente agora (sem nenhum Pi)

Modo demonstração com dados sintéticos, no seu PC (Linux, macOS ou WSL, com Python 3.11+):

```bash
./scripts/dev/run-demo.sh
```
Abra http://127.0.0.1:8700 e entre com o usuário que o script pedir para criar.

## Instalar nos aparelhos

Guia passo a passo, com cada comando explicado: **[docs/DEPLOY.md](docs/DEPLOY.md)**.
Resumo: `sudo ./scripts/bootstrap.sh storage`, depois `backend`, depois `display`.

Dia a dia, atualizações, backup/restauração e solução de problemas: [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Estrutura

```
core/        Charles Core — API, autenticação, regras (Python/FastAPI, arquitetura em camadas)
agent/       agente de cada nó (Python, só biblioteca padrão)
mcp/         servidor MCP: as ferramentas do Claude
web/         HUD (HTML/CSS/JS puro, sem build)
deploy/      configurações: systemd, Caddy, Prometheus, Compose, kiosk, hardening
scripts/     bootstrap dos nós, utilitários e ferramentas de desenvolvimento
docs/        arquitetura, segurança, instalação e operação
```

## Desenvolvimento

```bash
make dev        # cria .venv com tudo
make check      # lint + tipos + testes + shellcheck (o mesmo que o CI roda)
make demo       # sobe o modo demo
make hud-smoke  # testa o painel no Chromium (precisa do Playwright e do demo rodando)
```

## Estado do projeto

Testado neste repositório: 117 testes automatizados, validação de todas as configurações com as
ferramentas oficiais (`caddy validate`, `promtool`, `systemd-analyze`, ShellCheck) e um teste de
ponta a ponta com Prometheus, Gitea e Caddy reais em Docker, agente real e backup real.

**Ainda não validado no hardware de verdade**: a execução completa dos scripts de bootstrap nos
Pis e no mini PC, o kiosk na tela física e o desempenho do Claude Code no Pi 3B (1 GB de RAM é o
ponto mais apertado do projeto — veja ARCHITECTURE.md, seção 4).

## Créditos

- Contornos dos continentes: [Natural Earth](https://www.naturalearthdata.com/) (domínio público),
  via [world-atlas](https://github.com/topojson/world-atlas) (ISC).
- Geolocalização de IPs: [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0).

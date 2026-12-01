# Editor e terminais na bancada (etapa 4)

A visão **Editor** da bancada é o **code-server** (o VS Code no navegador, com terminais lado a
lado) rodando na **máquina dos agentes** — nunca nos Raspberry Pi (o Pi Backend tem 1 GB; o
code-server sozinho usa mais que isso com um projeto aberto).

```
bancada (/editor/) ──HTTPS──▶ Caddy do Pi Backend ──(confere sua sessão)──▶ code-server (máquina dos agentes)
```

- O Caddy só repassa para o editor depois de o Core confirmar: login feito, tela desbloqueada e
  permissão de terminal (a mesma checagem do terminal do Claude). Bloqueou a tela? O editor sai da
  página.
- Cada agente trabalha no próprio worktree. Em **Agentes**, abra um agente e clique **Abrir no
  editor**: o editor abre direto na pasta dele. Você edita na mão ao lado dos agentes, cada um no
  seu branch, sem pisar um no outro.

> **Na máquina principal (T110 II)** o editor roda no próprio T110, no usuário `agentes`, escutando
> só em `127.0.0.1:8443`: rode `sudo ./scripts/bootstrap.sh principal --install-editor` e **pule todo
> o passo a passo abaixo** (o `cluster.principal.env.example` já traz `CHARLES_EDITOR_UPSTREAM=127.0.0.1:8443`).
> A senha do code-server fica em `~agentes/.config/code-server/config.yaml`. Detalhes em
> [PRINCIPAL.md](PRINCIPAL.md).

## Passo a passo (máquina dos agentes separada)

> Comandos na **máquina dos agentes**, menos o último bloco (no Pi Backend).

**1. Instale o code-server** (instalador oficial; ele mostra o que vai fazer antes):

```bash
curl -fsSL https://code-server.dev/install.sh | sh -s -- --dry-run
```

Confira o que ele vai instalar e, se estiver de acordo, rode sem o `--dry-run`:

```bash
curl -fsSL https://code-server.dev/install.sh | sh
```

**2. Configure** (`~/.config/code-server/config.yaml`): escutando na rede da casa, com senha.

```bash
mkdir -p ~/.config/code-server && printf 'bind-addr: 0.0.0.0:8443\nauth: password\npassword: %s\ncert: false\n' "$(openssl rand -base64 18)" > ~/.config/code-server/config.yaml && chmod 600 ~/.config/code-server/config.yaml
```

A senha gerada fica nesse arquivo (`cat ~/.config/code-server/config.yaml`). O code-server pede
essa senha uma vez por navegador. São duas trancas: a sua sessão do Charles **e** a senha do
editor. `cert: false` porque o HTTPS é feito pelo Caddy; o trecho até a máquina dos agentes é
dentro da sua rede.

**3. Feche a porta para todo mundo menos o Pi Backend** (troque o IP pelo do seu backend):

```bash
sudo ufw allow from 192.168.1.10 to any port 8443 proto tcp
```

Se o `ufw` não estiver ativo nessa máquina, ative com `sudo ufw enable` (cuidado se você acessa
essa máquina por SSH: rode antes `sudo ufw allow OpenSSH`, senão a conexão cai).

**4. Ligue o serviço** (sobe sozinho com a máquina):

```bash
sudo systemctl enable --now code-server@$USER
```

**5. No Pi Backend**, aponte o Charles para o editor: no `cluster.env`, preencha
`CHARLES_EDITOR_UPSTREAM` com o IP e a porta da máquina dos agentes (ex.: `192.168.1.20:8443`) e
rode o bootstrap do backend de novo:

```bash
sudo ./scripts/bootstrap.sh backend
```

Abra a bancada → **Editor**. Se aparecer "Editor ainda não ligado", confira os passos 3–5.

## O que não tem (ainda)

O mockup mostra cursores ao vivo dos agentes dentro do editor, "Aceitar/Rejeitar" por trecho e
"Assumir controle"/"Travar arquivo". Isso exigiria um editor próprio integrado aos agentes — o que
o projeto decidiu não fazer (ADR-18). O equivalente hoje: cada agente no próprio worktree/branch, o
diff de cada um revisado antes do merge, e você editando no seu branch pelo code-server.

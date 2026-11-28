// Regras puras do editor (code-server) e do terminal do Claude (ttyd) embutidos na V3 (OFI-01/02).
// Os dois ficam atrás do Caddy com forward_auth (a mesma checagem da sessão); a página só testa o
// endereço antes de abrir, para uma falha virar aviso claro e não um quadro branco.

export const EMBUTIDOS = {
  editor: { teste: "/editor/healthz", titulo: "Editor (code-server)", guia: "docs/EDITOR.md" },
  terminal: { teste: "/terminal/", titulo: "Terminal do Claude (sessão persistente)", guia: "docs/OPERATIONS.md" },
};

/** Endereço do editor numa pasta (worktree de um agente) ou na pasta padrão. */
export function enderecoEditor(pasta) {
  return pasta ? `/editor/?folder=${encodeURIComponent(pasta)}` : "/editor/";
}

/** Worktrees dos agentes vivos, sem repetição, na ordem em que aparecem. */
export function pastasDosAgentes(agentes) {
  return [...new Set((agentes ?? []).filter((a) => a.estado !== "encerrado").map((a) => a.worktree).filter(Boolean))];
}

/** Status do teste → null (pode abrir) ou {titulo, texto} do aviso. */
export function avisoDoStatus(tipo, status, { demo = false } = {}) {
  if (demo) {
    return tipo === "editor"
      ? { titulo: "Editor (code-server)", texto: "Na instalação real, aqui abre o VS Code da máquina dos agentes, na pasta escolhida. No modo demo não há editor." }
      : { titulo: "Terminal do Claude", texto: "Na máquina principal, aqui aparece a sessão persistente do Claude Code (tmux + ttyd). No modo demo não há terminal real." };
  }
  if (status === 200) return null;
  if (status === 401 || status === 403) return { titulo: "Bloqueado", texto: "Sua sessão expirou ou a tela está bloqueada. Entre de novo." };
  if (tipo === "editor") {
    return { titulo: "Editor ainda não ligado", texto: "Instale o code-server na máquina dos agentes e defina CHARLES_EDITOR_UPSTREAM no cluster.env (guia: docs/EDITOR.md)." };
  }
  if (status === 404) {
    return { titulo: "Terminal não encontrado", texto: "Abra o painel pelo endereço HTTPS do Caddy (ex.: https://charles.home.arpa); é ele que liga o terminal." };
  }
  return { titulo: "Terminal sem resposta", texto: "O ttyd não respondeu. No backend, veja: systemctl status charles-ttyd charles-claude" };
}

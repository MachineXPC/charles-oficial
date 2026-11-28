// Chat do Charles (NUC-03): interpreta o que o Daniel digita na barra global. O resultado é sempre
// uma PROPOSTA (vira botão de confirmação na tela); nada aqui executa ação (o Charles não age
// sozinho). Módulo puro: testado em tests/web/shell.test.mjs.

// Atalhos que viram um pedido completo para o agente (os mesmos do chat da V2).
export const FRASES = {
  "/plano": "Antes de continuar, monte um plano curto (lista de passos) para a tarefa atual e me mostre.",
  "/revisar": "Revise as mudanças que você fez até agora (git diff) e aponte riscos ou o que falta testar.",
  "/testar": "Rode os testes dos arquivos que você mexeu e me diga o resultado.",
  "/explicar": "Explique em poucas linhas o que você está fazendo agora e por quê.",
};

// Comandos do Charles: cada um propõe uma ação de controle.
export const CONTROLE = {
  "/parar": { acao: "parar", ajuda: "/parar [@agente] — pausa um agente (ou todos)" },
  "/retomar": { acao: "retomar", ajuda: "/retomar [@agente] — retoma um agente (ou todos)" },
  "/encerrar": { acao: "encerrar", ajuda: "/encerrar @agente — encerra a sessão (pede confirmação)" },
  "/panico": { acao: "panico", ajuda: "/panico — pausa todos e trava todas as janelas" },
};

export const AJUDA = [
  ...Object.values(CONTROLE).map((c) => c.ajuda),
  ...Object.keys(FRASES).map((k) => `${k} @agente — ${FRASES[k].slice(0, 48)}…`),
  "@agente texto — manda uma mensagem (chega quando ele terminar a vez)",
];

const MAX = 2000;

/**
 * @param {string} texto  o que foi digitado
 * @param {string[]} agentes  nomes válidos (não encerrados)
 * @param {string|null} selecionado  agente selecionado na tela (vale quando não há @)
 * @returns {{tipo: "vazio"} | {tipo: "erro", mensagem: string} | {tipo: "ajuda", linhas: string[]}
 *   | {tipo: "mensagem", agente: string, texto: string, rotulo: string}
 *   | {tipo: "acao", acao: string, agente: string|null, rotulo: string}}
 */
export function interpretar(texto, agentes, selecionado = null) {
  const bruto = String(texto ?? "").trim();
  if (!bruto) return { tipo: "vazio" };
  if (bruto.length > MAX) return { tipo: "erro", mensagem: `Mensagem longa demais (máximo ${MAX} caracteres).` };

  const partes = bruto.split(/\s+/);
  let cmd = partes[0].startsWith("/") ? partes.shift().toLowerCase() : null;
  if (cmd === "/pânico") cmd = "/panico";
  let alvo = null;
  if (partes[0]?.startsWith("@")) alvo = partes.shift().slice(1);
  const resto = partes.join(" ").trim();

  if (alvo !== null && !agentes.includes(alvo)) {
    return { tipo: "erro", mensagem: alvo ? `Não conheço o agente @${alvo}.` : "Escreva o nome depois do @." };
  }
  if (cmd === "/ajuda" || cmd === "/?") return { tipo: "ajuda", linhas: AJUDA };

  if (cmd && CONTROLE[cmd]) {
    const { acao } = CONTROLE[cmd];
    if (acao === "panico") return { tipo: "acao", acao, agente: null, rotulo: "Pânico: pausar todos e travar todas as janelas?" };
    // Sem @, /parar e /retomar valem para TODOS (explícito na proposta); /encerrar usa o selecionado.
    const agente = alvo ?? (acao === "encerrar" ? selecionado : null);
    if (acao === "encerrar") {
      if (!agente) return { tipo: "erro", mensagem: "Diga qual agente encerrar: /encerrar @nome." };
      return { tipo: "acao", acao, agente, rotulo: `Encerrar o agente @${agente}? (a worktree fica)` };
    }
    const verbo = acao === "parar" ? "Pausar" : "Retomar";
    return agente
      ? { tipo: "acao", acao, agente, rotulo: `${verbo} o agente @${agente}?` }
      : { tipo: "acao", acao: `${acao}-tudo`, agente: null, rotulo: `${verbo} todos os agentes?` };
  }

  if (cmd && !FRASES[cmd]) return { tipo: "erro", mensagem: `Comando desconhecido: ${cmd}. Digite /ajuda.` };

  const agente = alvo ?? selecionado;
  if (!agente) return { tipo: "erro", mensagem: "Para quem? Comece com @agente (ou selecione um agente)." };
  if (!agentes.includes(agente)) return { tipo: "erro", mensagem: `O agente @${agente} não está disponível.` };
  const corpo = cmd ? [FRASES[cmd], resto].filter(Boolean).join(" ") : resto;
  if (!corpo) return { tipo: "erro", mensagem: "Escreva a mensagem depois do nome do agente." };
  return { tipo: "mensagem", agente, texto: corpo, rotulo: `Enviar para @${agente}?` };
}

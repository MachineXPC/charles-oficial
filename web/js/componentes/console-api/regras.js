// OFI-11: console da API do Core. Só GET, só rotas de uma lista fechada, com a sessão do Daniel (o
// cookie que a página já tem). A resposta passa por `esconder` antes de aparecer: nenhuma chave com
// cara de segredo é mostrada, mesmo que uma rota nova passe a devolver uma por engano.

const NOME = "[a-z0-9][a-z0-9._-]{0,39}";
const ID = "\\d{1,12}";

// Rotas de leitura (sem o prefixo /api/v1). Ficam fora de propósito: /eventos (SSE, fica aberto),
// /agentes/decisoes/resposta (espera longa do hook), /me e /internal/* (sessão e autenticação),
// /caixa-preta/exportar (download; tem botão próprio).
const ROTAS = [
  "overview",
  `nodes/${NOME}/history`,
  "internet",
  "network",
  "storage",
  "services",
  "agentes",
  "agentes/resumo",
  "agentes/decisoes",
  "agentes/atividade",
  "agentes/mensagens",
  "agentes/controle",
  "agentes/controle/estado",
  "agentes/uso",
  `agentes/decisoes/${ID}/precedentes`,
  `agentes/decisoes/${ID}/cartao`,
  `agentes/${NOME}/(plano|diff|travas|checkpoints|passo-a-passo|verificacoes|git|git/log|git/blame|git/worktrees)`,
  "auditoria",
  "auditoria/eventos",
  "busca",
  "caixa-preta",
  "caixa-preta/verificar",
  "log",
  "notas",
  `notas/${ID}`,
  "regras",
  "preferencias",
  "relatorios/agentes",
  "oficina",
  "oficina/inspetor",
  "oficina/banco",
  "oficina/banco/[a-z_]{1,40}",
  "projects",
  `projects/${ID}`,
  `projects/${ID}/(resume|activity|entries)`,
  `entries/${ID}`,
  `tasks/${ID}`,
];
const ROTA_RE = new RegExp(`^/api/v1/(?:${ROTAS.join("|")})$`);
const QUERY_RE = /^[A-Za-z0-9_.,:=&%+\-/]*$/;

export const EXEMPLOS = ["/api/v1/agentes/resumo", "/api/v1/agentes/uso", "/api/v1/log?limite=20", "/api/v1/overview"];

/** Confere o endereço digitado. Devolve {ok, caminho} ou {ok: false, erro}. */
export function conferirCaminho(texto) {
  let t = String(texto ?? "").trim();
  if (t.startsWith("api/")) t = `/${t}`;
  if (!t.startsWith("/api/v1/")) t = `/api/v1/${t.replace(/^\/+/, "")}`;
  if (t.length > 300) return { ok: false, erro: "Endereço longo demais." };
  const [rota, query = "", ...resto] = t.split("?");
  if (resto.length || /\.\.|\/\/|#/.test(t)) return { ok: false, erro: "Endereço inválido." };
  if (!ROTA_RE.test(rota)) return { ok: false, erro: "Rota fora da lista de leitura do console (só GET de rotas conhecidas)." };
  if (!QUERY_RE.test(query)) return { ok: false, erro: "Parâmetros com caracteres não aceitos." };
  return { ok: true, caminho: query ? `${rota}?${query}` : rota };
}

const SEGREDO = /token|secret|segredo|senha|password|passwd|totp|cookie|sess(ao|ion)|api[_-]?key/i;

/** Copia o JSON trocando o valor de qualquer chave com cara de segredo por "•••". */
export function esconder(valor, profundidade = 0) {
  if (profundidade > 40) return "…";
  if (Array.isArray(valor)) return valor.map((v) => esconder(v, profundidade + 1));
  if (valor && typeof valor === "object") {
    const saida = {};
    for (const [k, v] of Object.entries(valor)) saida[k] = SEGREDO.test(k) ? "•••" : esconder(v, profundidade + 1);
    return saida;
  }
  return valor;
}

/** Texto da resposta para a tela: JSON escondido e formatado; texto puro como veio, cortado. */
export function textoDaResposta(corpo, max = 100_000) {
  const t = typeof corpo === "string" ? corpo : JSON.stringify(esconder(corpo), null, 2);
  return t.length > max ? `${t.slice(0, max)}\n… (cortado em ${max} caracteres)` : t;
}

// PARAR na tela (NUC-01/02). Pausar é instantâneo e sem PIN; encerrar pede confirmação; pânico
// pausa todos e trava todas as janelas; retomar depois do pânico pede o PIN (matriz 6.7).
// O backend confere tudo de novo (escopo agentes:controle, só no painel desbloqueado).
import { api } from "../api.js";
import { confirmarComPin } from "../decidir.js";
import { confirmar } from "./confirmar.js";

const BASE = "/api/v1/agentes";

function caminho(nome, verbo) {
  if (!/^[a-z0-9][a-z0-9._-]{0,39}$/.test(nome)) throw new Error("nome de agente inválido");
  return `${BASE}/${nome}/${verbo}`;
}

export function podeControlar(store) {
  return !store.bloqueada && Boolean(store.me?.scopes?.includes("agentes:controle"));
}

export async function pausar(store, nome = null) {
  if (nome) await api(caminho(nome, "parar"), { method: "POST", body: { motivo: "PARAR pelo painel" } });
  else await api(`${BASE}/parar-tudo`, { method: "POST" });
  store.agendar("controle", 0);
}

export async function retomar(store, nome = null) {
  if (nome) {
    await api(caminho(nome, "retomar"), { method: "POST" });
  } else if (store.dados.controle?.panico) {
    await new Promise((resolve) =>
      confirmarComPin({
        titulo: "Retomar todos depois do pânico?",
        aviso: "Os agentes voltam a trabalhar de onde pararam.",
        temPin: Boolean(store.me?.has_pin),
        botao: "Retomar",
        executar: async (segredo) => {
          await api(`${BASE}/retomar-tudo`, { method: "POST", body: { segredo } });
          resolve();
        },
      }),
    );
  } else {
    await api(`${BASE}/retomar-tudo`, { method: "POST", body: {} });
  }
  store.agendar("controle", 0);
}

export async function encerrar(store, nome) {
  const ok = await confirmar({
    titulo: `Encerrar o agente @${nome}?`,
    aviso: "Ele termina a vez e a sessão é fechada. A worktree e o trabalho ficam (nada é apagado).",
    botao: "Encerrar",
    perigo: true,
  });
  if (!ok) return false;
  await api(caminho(nome, "encerrar"), { method: "POST", body: { confirmar: true } });
  store.agendar("controle", 0);
  return true;
}

export async function panico(store) {
  await api(`${BASE}/panico`, { method: "POST" });
  // O servidor trava as sessões e avisa todas as janelas pelo SSE ("sessao"); esta relê já.
  await store.lerMe();
  store.recarregarTudo();
}

/** Resumo do controle para a barra: quem está pausado e se há pausa geral ou pânico. */
export function situacao(controle) {
  if (!controle) return { pausados: [], geral: false, panico: false };
  const pausados = Object.entries(controle.agentes ?? {})
    .filter(([, c]) => c.comando === "pausar" || c.comando === "encerrar")
    .map(([nome]) => nome);
  return { pausados, geral: Boolean(controle.pausa_geral), panico: Boolean(controle.panico) };
}

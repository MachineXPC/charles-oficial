// Estado compartilhado de UMA janela da bancada (hub ou painel solto).
// O servidor é a única fonte da verdade: cada janela busca os dados pela API e ouve o fluxo ao
// vivo (SSE em /api/v1/eventos), que só diz O QUE mudou. Assim o hub e os satélites em outros
// monitores mostram sempre a mesma coisa, sem uma janela precisar falar com a outra.
import { ApiError, api } from "./api.js";

// fonte → de onde vem, quais avisos do SSE pedem releitura, de quanto em quanto tempo consultar
// mesmo sem aviso, e qual escopo exige (sem ele — ex.: tela bloqueada — a fonte nem é pedida).
export const FONTES = {
  agentes: { url: "/api/v1/agentes", topicos: ["agentes", "decisoes"], cada: 60_000, escopo: "agentes:read" },
  decisoes: {
    url: "/api/v1/agentes/decisoes?resolvidas=8",
    topicos: ["decisoes"],
    cada: 60_000,
    escopo: "agentes:read",
  },
  atividade: { url: "/api/v1/agentes/atividade?limite=80", topicos: ["atividade"], cada: 60_000, escopo: "agentes:read" },
  resumo: { url: "/api/v1/agentes/resumo", topicos: ["agentes", "decisoes"], cada: 60_000, escopo: "status:read" },
  overview: { url: "/api/v1/overview", cada: 5_000, escopo: "status:read" },
  network: { url: "/api/v1/network", cada: 15_000, escopo: "network:read" },
  internet: { url: "/api/v1/internet", cada: 30_000, escopo: "status:read" },
  storage: { url: "/api/v1/storage", cada: 30_000, escopo: "status:read" },
  tasks: { url: "/api/v1/tasks", cada: 30_000, escopo: "tasks:read" },
  mensagens: { url: "/api/v1/agentes/mensagens?limite=40", topicos: ["mensagens"], cada: 60_000, escopo: "agentes:read" },
  // V3: estado do PARAR (pausas, pânico) e preferências do painel (tema, edição, atalhos…)
  controle: { url: "/api/v1/agentes/controle/estado", topicos: ["controle"], cada: 30_000, escopo: "agentes:read" },
  preferencias: { url: "/api/v1/preferencias", topicos: ["preferencias"], cada: 300_000, escopo: "status:read" },
};

const TOPICOS_SSE = ["agentes", "decisoes", "atividade", "mensagens", "controle", "preferencias", "revisao", "notas", "missoes"];

const SEM_SSE_CADA = 10_000; // sem o fluxo ao vivo, as fontes dos agentes são consultadas mais vezes

export function irParaLogin() {
  // O login fica no hub (/). Num satélite, volta para a mesma janela depois de entrar.
  if (location.pathname === "/" || location.pathname === "/index.html") location.replace("/");
  else location.href = `/?voltar=${encodeURIComponent(location.pathname + location.search)}`;
}

export class Store {
  constructor(fontes) {
    this.fontes = [...new Set(fontes)];
    this.dados = {};
    this.me = null;
    this.vivo = "conectando"; // conectando | ao-vivo | sem-ao-vivo | lotado
    this.ouvintes = new Map();
    this.timers = new Map();
    this.carregando = new Map();
    this.sse = null;
  }

  // nome: uma fonte, "me", "vivo" ou "tick" (a cada 30 s, para "há X min" envelhecer na tela)
  on(nome, fn) {
    if (!this.ouvintes.has(nome)) this.ouvintes.set(nome, new Set());
    this.ouvintes.get(nome).add(fn);
    if (nome in this.dados) fn(this.dados[nome]);
    return () => this.ouvintes.get(nome).delete(fn);
  }

  emitir(nome, valor) {
    for (const fn of this.ouvintes.get(nome) ?? []) {
      try {
        fn(valor);
      } catch (err) {
        console.error(err);
      }
    }
  }

  get bloqueada() {
    return Boolean(this.me?.locked);
  }

  pode(fonte) {
    return Boolean(this.me?.scopes?.includes(FONTES[fonte].escopo));
  }

  async iniciar() {
    if (!(await this.lerMe())) return;
    this.abrirSSE();
    this.recarregarTudo();
    setInterval(() => this.emitir("tick"), 30_000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) this.recarregarTudo();
    });
  }

  async lerMe() {
    try {
      this.me = await api("/api/v1/auth/me");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        irParaLogin();
        return false;
      }
      this.setVivo("sem-ao-vivo");
      setTimeout(() => this.lerMe().then((ok) => ok && this.recarregarTudo()), 5000);
      return false;
    }
    this.emitir("me", this.me);
    // Bloqueou: o conteúdo sensível sai da página (não só da vista).
    for (const f of this.fontes) {
      if (!this.pode(f) && this.dados[f] !== null) {
        this.dados[f] = null;
        this.emitir(f, null);
      }
    }
    return true;
  }

  recarregarTudo() {
    for (const f of this.fontes) this.agendar(f, 0);
  }

  agendar(fonte, atraso) {
    clearTimeout(this.timers.get(fonte));
    this.timers.set(
      fonte,
      setTimeout(() => this.carregar(fonte), atraso),
    );
  }

  intervalo(fonte) {
    const cfg = FONTES[fonte];
    return cfg.topicos && this.vivo !== "ao-vivo" ? Math.min(cfg.cada, SEM_SSE_CADA) : cfg.cada;
  }

  async carregar(fonte) {
    if (document.hidden) return; // volta a consultar quando a janela reaparecer
    if (!this.pode(fonte)) return;
    // Pedidos repetidos enquanto um está no ar viram um só.
    if (this.carregando.get(fonte)) return this.carregando.get(fonte);
    const pedido = (async () => {
      try {
        const dados = await api(FONTES[fonte].url);
        this.dados[fonte] = dados;
        this.emitir(fonte, dados);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) irParaLogin();
        else if (err instanceof ApiError && err.status === 423) await this.lerMe();
        else if (!(err instanceof ApiError)) console.error(err);
      } finally {
        this.carregando.delete(fonte);
        this.agendar(fonte, this.intervalo(fonte));
      }
    })();
    this.carregando.set(fonte, pedido);
    return pedido;
  }

  setVivo(estado) {
    if (this.vivo === estado) return;
    this.vivo = estado;
    this.emitir("vivo", estado);
  }

  abrirSSE() {
    if (!("EventSource" in window)) {
      this.setVivo("sem-ao-vivo");
      return;
    }
    const es = new EventSource("/api/v1/eventos");
    this.sse = es;
    es.addEventListener("pronto", () => {
      this.setVivo("ao-vivo");
      this.recarregarTudo(); // pode ter perdido avisos enquanto estava desconectado
    });
    for (const topico of TOPICOS_SSE) {
      es.addEventListener(topico, () => {
        for (const f of this.fontes) if (FONTES[f].topicos?.includes(topico)) this.agendar(f, 0);
        // Componentes V3 que buscam sozinhos (ex.: o diff do agente selecionado) ouvem "sse:<tópico>".
        this.emitir(`sse:${topico}`);
      });
    }
    es.addEventListener("sessao", async (ev) => {
      if (ev.data === "fim") {
        es.close();
        irParaLogin();
        return;
      }
      await this.lerMe(); // bloqueou ou desbloqueou em outra janela
      this.recarregarTudo();
    });
    es.addEventListener("lotado", () => {
      es.close();
      this.setVivo("lotado");
    });
    es.onerror = () => {
      // O navegador tenta de novo sozinho (retry: 5 s). Enquanto isso, consulta mais vezes.
      if (this.vivo === "lotado") return;
      this.setVivo("sem-ao-vivo");
      if (es.readyState === EventSource.CLOSED) setTimeout(() => this.abrirSSE(), 30_000);
    };
  }
}

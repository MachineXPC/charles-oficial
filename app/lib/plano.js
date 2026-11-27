// Regras puras do app (sem Electron): qual janela vai para qual monitor, quais endereços ela pode
// abrir e como ler a configuração. Testadas com `node --test` (app/test/).
"use strict";

const PAINEIS = ["decisoes", "chat", "agentes", "atividade", "cluster", "globo"];
const VISOES = ["bancada", "terminal", "tarefas", "projetos", "infra"];

/** Lê e valida a configuração. Nunca confia no arquivo: o que não for válido cai no padrão. */
function lerConfig(bruto) {
  const c = bruto && typeof bruto === "object" ? bruto : {};
  const url = validarUrl(c.url ?? "https://charles.home.arpa");
  const fp = typeof c.raiz_sha256 === "string" ? c.raiz_sha256.trim().toUpperCase() : "";
  const satelites = Array.isArray(c.satelites)
    ? c.satelites
        .filter((s) => s && Number.isInteger(s.monitor) && s.monitor >= 2 && s.monitor <= 8)
        .filter((s) => PAINEIS.includes(s.painel) || VISOES.includes(s.visao))
        .map((s) => ({ monitor: s.monitor, painel: PAINEIS.includes(s.painel) ? s.painel : null, visao: VISOES.includes(s.visao) ? s.visao : null }))
    : [];
  return {
    url,
    // Impressão digital SHA-256 da AUTORIDADE raiz do Caddy (backend-root.crt), opcional: aceita o
    // HTTPS interno sem instalar a autoridade no sistema. Fixa a raiz, não o certificado do site,
    // que o Caddy renova sozinho. Formato "AB:CD:..." (openssl) ou só hexadecimal.
    raizSha256: /^[0-9A-F:]{64,95}$/.test(fp) ? fp.replace(/:/g, "") : "",
    satelites,
    iniciarComOSistema: c.iniciar_com_o_sistema !== false,
  };
}

/** Só https:// (ou http:// para 127.0.0.1/localhost, no modo demo). Sem caminho, sem usuário. */
function validarUrl(texto) {
  let u;
  try {
    u = new URL(String(texto));
  } catch {
    throw new Error(`endereço inválido: ${texto}`);
  }
  const local = ["127.0.0.1", "localhost", "[::1]"].includes(u.hostname);
  if (u.protocol !== "https:" && !(u.protocol === "http:" && local)) {
    throw new Error("o endereço precisa ser https:// (http só para 127.0.0.1/localhost)");
  }
  if (u.username || u.password) throw new Error("o endereço não pode ter usuário/senha");
  return u.origin;
}

/**
 * Distribui as janelas pelos monitores. O hub vai para o monitor principal; cada satélite vai para
 * o monitor que a configuração pediu (contando o principal como 1). Sem configuração, um 2º
 * monitor recebe a fila "Esperando você" e um 3º, os agentes.
 * @param {{id:number, primary?:boolean, bounds:{x:number,y:number,width:number,height:number}}[]} telas
 */
function planejarJanelas(telas, config) {
  if (!telas.length) return [];
  const principal = telas.find((t) => t.primary) ?? telas[0];
  const outras = telas.filter((t) => t !== principal).sort((a, b) => a.bounds.x - b.bounds.x || a.bounds.y - b.bounds.y);
  const ordem = [principal, ...outras];
  const pedidos = config.satelites.length
    ? config.satelites
    : [
        { monitor: 2, painel: "decisoes", visao: null },
        { monitor: 3, painel: "agentes", visao: null },
      ];
  const janelas = [{ papel: "hub", tela: principal, url: `${config.url}/` }];
  const usadas = new Set([principal.id]);
  for (const p of pedidos) {
    const tela = ordem[p.monitor - 1];
    if (!tela || usadas.has(tela.id)) continue; // monitor que não existe (notebook sozinho) ou já ocupado
    usadas.add(tela.id);
    const url = p.painel ? `${config.url}/painel.html?p=${p.painel}` : `${config.url}/#${p.visao}`;
    janelas.push({ papel: "satelite", tela, url });
  }
  return janelas;
}

/** A janela só navega dentro do Charles. Links para fora abrem no navegador (só https). */
function destino(urlCharles, alvo) {
  let u;
  try {
    u = new URL(alvo);
  } catch {
    return "bloquear";
  }
  if (u.origin === urlCharles) {
    // Satélites abertos pela própria bancada (window.open em /painel.html?p=...) viram janelas do app.
    return u.pathname === "/painel.html" ? "janela" : "dentro";
  }
  return u.protocol === "https:" ? "externo" : "bloquear";
}

/**
 * Confere se a cadeia do certificado termina na autoridade raiz configurada. O Electron descreve
 * cada certificado com fingerprint "sha256/BASE64" e aponta o emissor em issuerCert.
 */
function cadeiaConfere(certificado, raizHex) {
  if (!raizHex) return false;
  let atual = certificado;
  for (let i = 0; atual && i < 6; i += 1) {
    const fp = atual.fingerprint;
    if (typeof fp === "string" && fp.startsWith("sha256/")) {
      const hex = Buffer.from(fp.slice(7), "base64").toString("hex").toUpperCase();
      if (hex.length === 64 && hex === raizHex) return true;
    }
    atual = atual.issuerCert;
  }
  return false;
}

module.exports = { PAINEIS, VISOES, lerConfig, validarUrl, planejarJanelas, destino, cadeiaConfere };

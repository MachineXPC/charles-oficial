// OFI-19: caixa de ferramentas — tudo no navegador, sem rede. Funções puras (testadas em Node).
// Cada uma devolve {ok, saida} ou {ok: false, erro}: a tela só mostra texto, nunca HTML.

export const ENTRADA_MAX = 200_000; // caracteres; acima disso o navegador do Daniel sofre à toa

const ok = (saida) => ({ ok: true, saida });
const falha = (erro) => ({ ok: false, erro });

function grande(texto) {
  return String(texto ?? "").length > ENTRADA_MAX ? falha(`Entrada com mais de ${ENTRADA_MAX} caracteres.`) : null;
}

export function formatarJson(texto, recuo = 2) {
  const g = grande(texto);
  if (g) return g;
  try {
    return ok(JSON.stringify(JSON.parse(texto), null, recuo));
  } catch (err) {
    return falha(`JSON inválido: ${err.message}`);
  }
}

export function compactarJson(texto) {
  return formatarJson(texto, 0);
}

// base64 de texto UTF-8 (btoa sozinho só aceita Latin-1).
export function paraBase64(texto) {
  const g = grande(texto);
  if (g) return g;
  const bytes = new TextEncoder().encode(String(texto ?? ""));
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return ok(btoa(bin));
}

export function deBase64(texto) {
  const g = grande(texto);
  if (g) return g;
  const limpo = String(texto ?? "").replace(/\s+/g, "").replace(/-/g, "+").replace(/_/g, "/");
  try {
    const bin = atob(limpo);
    const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
    return ok(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    return falha("Não é base64 de um texto UTF-8.");
  }
}

/** Testa uma regex: lista até 100 casamentos com posição e grupos. */
export function testarRegex(padrao, flags, texto) {
  const g = grande(texto);
  if (g) return g;
  if (String(padrao ?? "").length > 500) return falha("Padrão com mais de 500 caracteres.");
  if (!/^[dgimsuyv]*$/.test(flags ?? "")) return falha("Flags aceitas: d g i m s u y v.");
  let re;
  try {
    re = new RegExp(padrao, (flags ?? "").includes("g") ? flags : `${flags ?? ""}g`);
  } catch (err) {
    return falha(`Regex inválida: ${err.message}`);
  }
  const linhas = [];
  for (const m of String(texto ?? "").matchAll(re)) {
    if (linhas.length >= 100) {
      linhas.push("… (parou em 100)");
      break;
    }
    const grupos = m.slice(1).map((x, i) => ` $${i + 1}=${JSON.stringify(x ?? null)}`).join("");
    linhas.push(`@${m.index}: ${JSON.stringify(m[0])}${grupos}`); // matchAll já avança no casamento vazio
  }
  return ok(linhas.length ? linhas.join("\n") : "Nenhum casamento.");
}

/**
 * Converte tempo: número (epoch em s ou ms — acima de 10^11 é ms) ou data ISO → as duas formas.
 * Vazio = agora (o relógio entra como parâmetro para o teste ser determinístico).
 */
export function converterTempo(texto, agora = new Date()) {
  const t = String(texto ?? "").trim();
  let d;
  if (!t) d = agora;
  else if (/^-?\d+(\.\d+)?$/.test(t)) {
    const n = Number(t);
    d = new Date(Math.abs(n) >= 1e11 ? n : n * 1000);
  } else d = new Date(t);
  if (Number.isNaN(d.getTime())) return falha("Use um epoch (s ou ms) ou uma data ISO, ex.: 2026-11-28T14:03:00Z.");
  const ms = d.getTime();
  return ok([`ISO (UTC): ${d.toISOString()}`, `epoch s: ${Math.floor(ms / 1000)}`, `epoch ms: ${ms}`].join("\n"));
}

/** SHA-1/256/384/512 em hexadecimal. Precisa do crypto.subtle (contexto seguro: https ou localhost). */
export async function hash(texto, algoritmo = "SHA-256") {
  const g = grande(texto);
  if (g) return g;
  if (!["SHA-1", "SHA-256", "SHA-384", "SHA-512"].includes(algoritmo)) return falha("Algoritmo não suportado.");
  const sutil = globalThis.crypto?.subtle;
  if (!sutil) return falha("Hash indisponível: o navegador só libera crypto.subtle em https ou localhost.");
  const buf = await sutil.digest(algoritmo, new TextEncoder().encode(String(texto ?? "")));
  return ok([...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join(""));
}

/** Catálogo da tela: id → {titulo, executar(entrada, extra)}. */
export const FERRAMENTAS = {
  "json-formatar": { titulo: "JSON: formatar", executar: (e) => formatarJson(e) },
  "json-compactar": { titulo: "JSON: compactar", executar: (e) => compactarJson(e) },
  "b64-cod": { titulo: "base64: codificar", executar: (e) => paraBase64(e) },
  "b64-dec": { titulo: "base64: decodificar", executar: (e) => deBase64(e) },
  regex: { titulo: "Regex: testar", extra: "padrão /flags", executar: (e, x) => testarRegex(...separarRegex(x), e) },
  tempo: { titulo: "Tempo: epoch ↔ ISO", executar: (e) => converterTempo(e) },
  sha256: { titulo: "Hash: SHA-256", executar: (e) => hash(e, "SHA-256") },
  sha1: { titulo: "Hash: SHA-1", executar: (e) => hash(e, "SHA-1") },
};

/** "/a(b)+/gi" → ["a(b)+", "gi"]; sem barras, tudo é o padrão. */
export function separarRegex(texto) {
  const t = String(texto ?? "");
  const m = /^\/(.*)\/([a-z]*)$/s.exec(t);
  return m ? [m[1], m[2]] : [t, ""];
}

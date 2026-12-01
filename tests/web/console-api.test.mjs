// OFI-11: console da API — lista fechada de rotas de leitura e segredos escondidos.
import { test } from "node:test";
import assert from "node:assert/strict";

import { EXEMPLOS, conferirCaminho, esconder, textoDaResposta } from "../../web/js/componentes/console-api/regras.js";

test("aceita rotas de leitura conhecidas, com ou sem o prefixo", () => {
  for (const c of [...EXEMPLOS, "/api/v1/agentes/refactor-api/git/log?limite=5", "/api/v1/notas/12", "/api/v1/oficina/banco/tasks?pagina=1"]) {
    assert.deepEqual(conferirCaminho(c), { ok: true, caminho: c }, c);
  }
  assert.equal(conferirCaminho("agentes/resumo").caminho, "/api/v1/agentes/resumo");
  assert.equal(conferirCaminho("api/v1/overview").caminho, "/api/v1/overview");
});

test("recusa o que não é leitura conhecida ou tenta escapar da lista", () => {
  for (const c of [
    "/api/v1/eventos",
    "/api/v1/me",
    "/api/v1/internal/auth/terminal",
    "/api/v1/agentes/decisoes/resposta",
    "/api/v1/caixa-preta/exportar",
    "/api/v1/agentes/../me",
    "/api/v1/agentes/A/git",
    "/api/v1/agentes//git",
    "/api/v1/overview?x=<script>",
    "/api/v1/overview?a=1?b=2",
    "/api/v1/overview#x",
    "https://exemplo.com/api/v1/overview",
    "/v1/snapshot",
    `/api/v1/busca?q=${"a".repeat(400)}`,
  ]) {
    assert.equal(conferirCaminho(c).ok, false, c);
  }
});

test("esconde chaves com cara de segredo em qualquer profundidade", () => {
  const r = esconder({ nome: "a", api_token: "x", lista: [{ Senha: "y", ok: 1 }], sessao: { id: 2 }, totp_secret: "z", n: null });
  assert.deepEqual(r, { nome: "a", api_token: "•••", lista: [{ Senha: "•••", ok: 1 }], sessao: "•••", totp_secret: "•••", n: null });
  assert.doesNotMatch(textoDaResposta({ token: "ghp_123" }), /ghp_123/);
});

test("resposta longa é cortada", () => {
  assert.match(textoDaResposta("x".repeat(50), 10), /^x{10}\n… \(cortado em 10 caracteres\)$/);
});

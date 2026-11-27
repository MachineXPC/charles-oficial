// Teste de fumaça da bancada no Chromium (Playwright), com o modo demo rodando:
// login → volta para a bancada → hub ao vivo → satélite → bloquear no hub esconde o satélite →
// desbloquear volta para a bancada → notebook e celular sem rolagem lateral.
// Uso: node scripts/dev/bancada_smoke.cjs http://127.0.0.1:8700 <senha> <pasta-de-saída>
const { chromium, devices } = require("playwright");

const [base = "http://127.0.0.1:8700", password = "senha-de-teste-123", out = ".dev/screens"] = process.argv.slice(2);

(async () => {
  require("fs").mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  const problems = [];
  let expected = 0;
  const watch = (page, tag) => {
    page.on("console", (m) => {
      if (!["error", "warning"].includes(m.type())) return;
      if (/Failed to load resource.*status of 401/.test(m.text())) {
        expected += 1; // antes do login, /auth/me responde 401 de propósito
        return;
      }
      problems.push(`${tag} ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${tag} pageerror: ${e.message}`));
  };
  const step = async (name, fn) => {
    try {
      await fn();
      console.log(`OK   ${name}`);
    } catch (err) {
      console.log(`FAIL ${name}: ${err.message.split("\n")[0]}`);
      problems.push(`step ${name}: ${err.message.split("\n")[0]}`);
    }
  };
  const login = async (page) => {
    await page.fill("#login-user", "daniel");
    await page.fill("#login-pass", password);
    await page.press("#login-pass", "Enter");
  };
  const semTextoQuebrado = async (page) => {
    const bad = await page.evaluate(() => {
      const found = [];
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) if (/\b(null|undefined|NaN)\b/.test(walker.currentNode.textContent)) found.push(walker.currentNode.textContent.trim().slice(0, 60));
      return found;
    });
    if (bad.length) throw new Error(`texto quebrado na tela: ${bad.join(" | ")}`);
  };

  const hub = await ctx.newPage();
  watch(hub, "hub");
  await step("sem login, a bancada manda para o login com ?voltar=", async () => {
    await hub.goto(`${base}/bancada/`);
    await hub.waitForURL(/\?voltar=%2Fbancada%2F$/);
  });
  await step("depois do login, volta para a bancada", async () => {
    await login(hub);
    await hub.waitForURL("**/bancada/", { timeout: 10000 });
  });
  await step("hub mostra agentes, fila e o cluster 3D, ao vivo", async () => {
    await hub.waitForSelector(".dec");
    await hub.waitForSelector(".arow");
    await hub.waitForSelector("svg.iso polygon");
    await hub.waitForSelector(".chip:has-text('ao vivo')", { timeout: 10000 });
    await hub.waitForTimeout(1500);
    await hub.screenshot({ path: `${out}/bancada-hub.png` });
    await semTextoQuebrado(hub);
  });
  await step("a bancada não tem Aprovar/Negar (etapa 1, somente leitura)", async () => {
    const n = await hub.locator("button:has-text('Aprovar'), button:has-text('Negar')").count();
    if (n) throw new Error(`${n} botão(ões) de decisão na tela`);
  });

  const sat = await ctx.newPage();
  watch(sat, "satélite");
  await step("satélite (painel solto) abre sozinho", async () => {
    await sat.setViewportSize({ width: 900, height: 700 });
    await sat.goto(`${base}/bancada/painel.html?p=decisoes`);
    await sat.waitForSelector(".dec");
    await sat.screenshot({ path: `${out}/bancada-satelite.png` });
  });
  await step("bloquear no hub esconde o conteúdo do satélite (pelo servidor)", async () => {
    await hub.click("button:has-text('Bloquear')");
    await sat.waitForSelector(".veil", { timeout: 25000 });
    if (await sat.locator(".dec").count()) throw new Error("decisões continuam na página do satélite");
    if (await hub.locator(".arow").count()) throw new Error("agentes continuam na página do hub");
    await hub.screenshot({ path: `${out}/bancada-vitrine.png` });
  });
  await step("desbloquear pelo link volta para a bancada", async () => {
    await hub.click(".veil a >> nth=0");
    await hub.waitForSelector("#unlock-secret", { state: "visible" });
    await hub.fill("#unlock-secret", password);
    await hub.press("#unlock-secret", "Enter");
    await hub.waitForURL("**/bancada/", { timeout: 10000 });
    await hub.waitForSelector(".dec");
  });
  await step("?voltar= para outro site é ignorado", async () => {
    await hub.goto(`${base}/?voltar=${encodeURIComponent("https://exemplo.com/bancada/")}`);
    await hub.waitForTimeout(1500);
    if (!hub.url().startsWith(base)) throw new Error(`foi para ${hub.url()}`);
  });

  for (const [nome, opts] of [
    ["notebook 1366×768", { viewport: { width: 1366, height: 768 } }],
    ["celular", devices["iPhone 13"]],
  ]) {
    await step(`${nome}: sem rolagem lateral`, async () => {
      const c = await browser.newContext(opts);
      await c.addCookies(await ctx.cookies());
      const p = await c.newPage();
      watch(p, nome);
      await p.goto(`${base}/bancada/`);
      await p.waitForSelector(".dec");
      await p.waitForTimeout(800);
      const sobra = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      await p.screenshot({ path: `${out}/bancada-${nome.split(" ")[0]}.png` });
      if (sobra > 0) throw new Error(`${sobra}px de rolagem lateral`);
      await c.close();
    });
  }

  await browser.close();
  console.log(`\n${expected} resposta(s) 401 esperada(s) (antes do login).`);
  console.log(problems.length ? `PROBLEMAS (${problems.length}):\n${problems.join("\n")}` : "Sem erros de console, CSP ou rede.");
  process.exit(problems.length ? 1 : 0);
})();

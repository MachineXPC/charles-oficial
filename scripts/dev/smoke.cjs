// Teste de fumaça do Charles V2 no Chromium (Playwright), com o modo demo rodando.
// Cobre tudo que a V1 fazia (login, 2FA não, tarefas, projetos, nós, serviços, internet, rede,
// vitrine, desbloqueio) e o que a V2 trouxe (bancada, agentes, fila, satélites, SSE).
// Uso: node scripts/dev/smoke.cjs http://127.0.0.1:8700 <senha> <pasta-de-saída>
const { chromium, devices } = require("playwright");

const [base = "http://127.0.0.1:8700", password = "senha-de-teste-123", out = ".dev/screens"] = process.argv.slice(2);

(async () => {
  require("fs").mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const problems = [];
  let expected = 0;
  const watch = (p, tag) => {
    p.on("console", (m) => {
      if (!["error", "warning"].includes(m.type())) return;
      // 401 (sem login / senha errada), 409 (limite de foco), 422 (link perigoso recusado) e 429
      // (reinício repetido em menos de 1 min) são provocados de propósito pelo roteiro.
      if (/Failed to load resource.*status of (401|409|422|429)/.test(m.text())) {
        expected += 1;
        return;
      }
      problems.push(`${tag} ${m.type()}: ${m.text()}`);
    });
    p.on("pageerror", (e) => problems.push(`${tag} pageerror: ${e.message}`));
  };
  watch(page, "hub");
  const step = async (name, fn) => {
    try {
      await fn();
      console.log(`OK   ${name}`);
    } catch (err) {
      console.log(`FAIL ${name}: ${err.message.split("\n")[0]}`);
      problems.push(`step ${name}: ${err.message.split("\n")[0]}`);
      await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((d) => d.close())).catch(() => {});
    }
  };
  const visao = async (v) => {
    await page.click(`.ri[data-view=${v}]`);
    await page.waitForSelector(`#v-${v}:not([hidden])`, { timeout: 3000 });
  };
  const semTextoQuebrado = async (p, sel = "body") => {
    const bad = await p.evaluate((s) => {
      const found = [];
      const walker = document.createTreeWalker(document.querySelector(s), NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) if (/\b(null|undefined|NaN)\b/.test(walker.currentNode.textContent)) found.push(walker.currentNode.textContent.trim().slice(0, 60));
      return found;
    }, sel);
    if (bad.length) throw new Error(`texto quebrado na tela: ${bad.join(" | ")}`);
  };

  // ---------------------------------------------------------------- entrada
  await step("endereço antigo /bancada/ leva para a V2", async () => {
    await page.goto(`${base}/bancada/`);
    await page.waitForURL(`${base}/`);
  });
  await step("abre a tela de login", async () => {
    await page.waitForSelector("#view-login:not([hidden])", { timeout: 5000 });
    await page.screenshot({ path: `${out}/01-login.png` });
  });
  await step("senha errada mostra erro genérico", async () => {
    await page.fill("#login-user", "daniel");
    await page.fill("#login-pass", "errada-123");
    await page.click("#login-form button[type=submit]");
    await page.waitForFunction(() => document.getElementById("login-msg").textContent.includes("incorretos"), null, { timeout: 5000 });
  });
  await step("login como painel fixo abre a bancada ao vivo", async () => {
    await page.fill("#login-pass", password);
    await page.check("#login-kiosk");
    await page.click("#login-form button[type=submit]");
    await page.waitForSelector("#view-app:not([hidden])", { timeout: 8000 });
    await page.waitForSelector(".dec");
    await page.waitForSelector(".arow");
    await page.waitForSelector("svg.iso polygon");
    await page.waitForSelector(".pill:has-text('ao vivo')", { timeout: 10000 });
    await page.waitForTimeout(2500);
    await page.screenshot({ path: `${out}/02-bancada.png` });
  });
  await step("todos os painéis preenchidos", async () => {
    const info = await page.evaluate(() => ({
      nodes: document.querySelectorAll("#nodes .node").length,
      internet: document.querySelectorAll("#internet-probes .dot").length,
      status: document.getElementById("status-level").textContent,
      dest: document.querySelectorAll("#dest-rows tr").length,
      lanes: document.querySelectorAll("#kanban .lane").length,
      volumes: document.querySelectorAll("#volumes .meter").length,
      agentes: document.querySelectorAll(".arow").length,
      decisoes: document.querySelectorAll(".dec").length,
      scrollW: document.documentElement.scrollWidth,
    }));
    console.log("     ", JSON.stringify(info));
    if (info.nodes !== 3 || info.dest < 3 || info.lanes !== 4 || info.volumes < 1 || !info.status) throw new Error("painel incompleto");
    if (info.agentes < 3 || info.decisoes < 1) throw new Error("bancada sem agentes ou sem fila");
    if (info.scrollW > 1920) throw new Error(`rolagem horizontal (${info.scrollW}px)`);
  });
  // ---------------------------------------------------------------- etapa 2: decidir pela bancada
  await step("aprovar pela bancada pede o PIN e o primeiro clique vence", async () => {
    // Qualquer pedido de permissão pendente (a demo aprova e pede de novo em ciclos).
    const card = page.locator(".dec:has(.dec__acoes button:has-text('Aprovar'))").first();
    const id = await card.getAttribute("data-decisao", { timeout: 10000 });
    await card.locator("button:has-text('Aprovar')").click();
    await page.waitForSelector("#pin-dialog[open]", { timeout: 3000 });
    await page.fill("#pin-segredo", "errada-123");
    await page.click("#pin-dialog button[type=submit]");
    await page.waitForFunction(() => /incorret/.test(document.querySelector("#pin-dialog .form__msg").textContent), null, { timeout: 5000 });
    await page.fill("#pin-segredo", password);
    await page.click("#pin-dialog button[type=submit]");
    await page.waitForSelector("#pin-dialog:not([open])", { state: "attached", timeout: 5000 });
    await page.waitForSelector(`.dec[data-decisao='${id}']`, { state: "detached", timeout: 10000 });
    await page.waitForFunction(() => /aprovada · painel/.test(document.querySelector(".rlist")?.textContent ?? ""), null, { timeout: 10000 });
  });
  await step("responder uma pergunta do agente pela bancada", async () => {
    // A demo refaz a pergunta ~10 s depois de respondida (para o roteiro poder rodar de novo).
    const card = page.locator(".dec:has-text('homelab-docs')").first();
    await card.locator("button:has-text('Caddy')").click({ timeout: 30000 });
    await page.waitForSelector("#pin-dialog[open]", { timeout: 3000 });
    if ((await page.inputValue("#pin-resposta")) !== "Caddy") throw new Error("resposta não veio preenchida");
    await page.fill("#pin-segredo", password);
    await page.click("#pin-dialog button[type=submit]");
    await page.waitForFunction(() => /→ Caddy/.test(document.querySelector(".rlist")?.textContent ?? ""), null, { timeout: 10000 });
    await page.screenshot({ path: `${out}/02b-decidir.png` });
  });
  await step("trocar o modo pede o PIN (autônomo e volta para co-piloto)", async () => {
    for (const modo of ["Autônomo", "Co-piloto"]) {
      await page.click(`.seg button:has-text('${modo}')`);
      await page.waitForSelector("#pin-dialog[open]", { timeout: 3000 });
      await page.fill("#pin-segredo", password);
      await page.click("#pin-dialog button[type=submit]");
      await page.waitForSelector(`.seg button.on:has-text('${modo}')`, { timeout: 10000 });
    }
  });
  await step("chat: mandar mensagem para um agente", async () => {
    await page.selectOption("#chat-agente", "web-hud");
    await page.click(".chat__atalhos .chip:has-text('/testar')");
    await page.click(".chat__form button[type=submit]");
    await page.waitForFunction(() => /rode os testes/i.test(document.querySelector(".chat__lista").textContent), null, { timeout: 10000 });
  });

  // ---------------------------------------------------------------- tarefas
  await step("tarefas: criar e respeitar o limite de foco", async () => {
    await visao("tarefas");
    await page.fill("#task-title", "Tarefa criada pelo teste");
    await page.selectOption("#task-column", "doing");
    await page.click("#task-form button[type=submit]");
    await page.waitForFunction(() => document.getElementById("kanban").textContent.includes("Tarefa criada pelo teste"), null, { timeout: 5000 });
    await page.fill("#task-title", "Quarta em andamento");
    await page.selectOption("#task-column", "doing");
    await page.click("#task-form button[type=submit]");
    await page.waitForFunction(() => document.getElementById("task-msg").textContent.includes("limite"), null, { timeout: 5000 });
  });
  await step("tarefas: projeto, prazo, filtro e edição", async () => {
    const title = `Revisar backup ${Date.now() % 100000}`;
    await page.fill("#task-title", title);
    await page.selectOption("#task-column", "next");
    await page.fill("#task-project", "Homelab");
    const pastDue = new Date(Date.now() - 3 * 86400000).toISOString().slice(0, 10);
    await page.fill("#task-due", pastDue);
    await page.click("#task-form button[type=submit]");
    await page.waitForFunction((t) => document.getElementById("kanban").textContent.includes(t), title, { timeout: 5000 });
    const overdue = await page.evaluate(
      (t) => [...document.querySelectorAll("#kanban .task")].some((li) => li.textContent.includes(t) && li.textContent.includes("Atrasada")),
      title,
    );
    if (!overdue) throw new Error("tarefa vencida não aparece como atrasada");
    await page.click("#project-filter .chip:has-text('ADS')");
    const onlyAds = await page.evaluate(() => [...document.querySelectorAll("#kanban .task .proj")].every((el) => el.textContent === "ADS"));
    if (!onlyAds) throw new Error("filtro por projeto mostrou outro projeto");
    await page.click("#project-filter .chip:has-text('Todos')");
    await page.click(`#kanban button.task__title:has-text('${title}')`);
    await page.waitForSelector("#task-dialog[open]", { timeout: 3000 });
    await page.fill("#edit-due", "");
    await page.fill("#edit-notes", "conferir o dump");
    await page.click("#task-edit button[type=submit]");
    await page.waitForFunction(() => !document.getElementById("task-dialog").open, null, { timeout: 5000 });
    await page.screenshot({ path: `${out}/03-tarefas.png` });
  });

  // ---------------------------------------------------------------- projetos
  await step("projetos: projeto, contexto, tarefa, subtarefa, registros e cronograma", async () => {
    await visao("projetos");
    await page.waitForSelector(".ws__item", { timeout: 5000 });
    const name = `Computador Ternário ${Date.now() % 100000}`;
    await page.fill("#ws-new-name", name);
    await page.click("#ws-new button[type=submit]");
    await page.waitForFunction((n) => document.querySelector(".ws__name")?.textContent === n, name, { timeout: 5000 });
    await page.fill("#ws-f-objectives", "ULA ternária funcionando no simulador");
    await page.fill("#ws-f-context", "Simular antes de montar qualquer hardware.");
    await page.locator("form:has(#ws-f-context) button[type=submit]").click();
    await page.waitForFunction(() => [...document.querySelectorAll(".ws__box li")].some((li) => li.textContent.includes("editou")), null, { timeout: 5000 });
    await page.fill("#ws-task-title", "Escrever o simulador");
    await page.locator("form:has(#ws-task-title) button[type=submit]").click();
    await page.waitForSelector(".ws__task", { timeout: 5000 });
    await page.selectOption("#ws-task-parent", { index: 1 });
    await page.fill("#ws-task-title", "Tabela verdade da soma");
    await page.locator("form:has(#ws-task-title) button[type=submit]").click();
    await page.waitForSelector(".ws__subtasks li", { timeout: 5000 });
    await page.locator(".ws__subtasks input[type=checkbox]").first().check();
    await page.waitForFunction(() => document.querySelector(".ws__task")?.textContent.includes("1/1 subtarefas"), null, { timeout: 5000 });
    await page.click(".ws__add summary");
    await page.selectOption("#ws-entry-kind", "milestone");
    await page.fill("#ws-entry-title", "Simulador da ULA pronto");
    await page.fill("#ws-entry-date", "2027-03-01");
    await page.locator("form:has(#ws-entry-title) button[type=submit]").click();
    await page.waitForSelector(".ws__timeline li", { timeout: 5000 });
    await page.selectOption("#ws-entry-kind", "hypothesis");
    await page.fill("#ws-entry-title", "Base 3 economiza dígitos");
    await page.fill("#ws-entry-url", "javascript:alert(1)");
    await page.locator("form:has(#ws-entry-title) button[type=submit]").click();
    await page.waitForFunction(() => document.getElementById("ws-msg").textContent.includes("http"), null, { timeout: 5000 });
    if ((await page.inputValue("#ws-entry-title")) !== "Base 3 economiza dígitos") throw new Error("erro apagou o que foi digitado");
    await page.fill("#ws-entry-url", "https://en.wikipedia.org/wiki/Ternary_computer");
    await page.locator("form:has(#ws-entry-title) button[type=submit]").click();
    await page.waitForSelector(".ws__entry a[href^='https://en.wikipedia.org']", { timeout: 5000 });
    await semTextoQuebrado(page, "#v-projetos");
    await page.screenshot({ path: `${out}/04-projetos.png` });
    await visao("tarefas");
    await page.waitForFunction(() => [...document.querySelectorAll("#kanban .tag")].some((t) => t.textContent === "☑ 1/1"), null, { timeout: 35000 });
  });

  // ---------------------------------------------------------------- terminal
  await step("terminal: abre na visão própria", async () => {
    await visao("terminal");
    await page.waitForFunction(() => document.getElementById("terminal-slot").childElementCount > 0, null, { timeout: 5000 });
    await page.click("#btn-terminal-max");
    if (!(await page.$eval("#terminal-panel", (el) => el.classList.contains("is-max")))) throw new Error("não expandiu");
    await page.click("#btn-terminal-max");
  });

  await step("editor: visão própria e 'Abrir no editor' a partir de um agente", async () => {
    await visao("bancada");
    const agente = page.locator(".arow[aria-expanded='true']").first();
    if (!(await agente.count())) await page.locator(".arow").first().click();
    await page.click(".exp__acoes button:has-text('Abrir no editor')");
    await page.waitForSelector("#v-editor:not([hidden])", { timeout: 3000 });
    await page.waitForFunction(() => document.getElementById("editor-slot").textContent.includes("Editor"), null, { timeout: 5000 });
    const pastas = await page.$$eval("#editor-pasta option", (os) => os.length);
    if (pastas < 2) throw new Error("os worktrees dos agentes não aparecem no editor");
  });

  // ---------------------------------------------------------------- infra
  await step("nós: histórico (gráficos, dica, 7 dias, tabela)", async () => {
    await visao("infra");
    await page.click("#nodes .node__name:has-text('Pi Display')");
    await page.waitForSelector("#node-dialog[open]", { timeout: 3000 });
    await page.waitForFunction(() => document.querySelectorAll("#node-charts .chart__line").length === 5, null, { timeout: 8000 });
    const box = await page.locator("#chart-cpu svg").boundingBox();
    await page.mouse.move(box.x + box.width * 0.6, box.y + box.height / 2);
    await page.waitForFunction(() => !document.querySelector("#chart-cpu .chart__tip").hidden, null, { timeout: 3000 });
    await page.screenshot({ path: `${out}/05-historico.png` });
    await page.click("#node-range .chip[data-hours='168']");
    await page.waitForFunction(() => document.getElementById("history-caption").textContent.includes("dia"), null, { timeout: 8000 });
    const rows = await page.evaluate(() => document.querySelectorAll("#history-rows tr").length);
    if (rows < 7) throw new Error(`tabela de 7 dias com ${rows} linhas`);
    await page.click("#node-close");
  });
  await step("cluster 3D: clicar num nó abre o histórico dele", async () => {
    // O desenho tem a torre (T110) e duas placas (Display e sentinela); cada nó da legenda abre o seu histórico.
    const desenho = await page.evaluate(() => ({
      svg: document.querySelectorAll("svg.iso").length,
      legenda: [...document.querySelectorAll(".rack__name")].map((e) => e.textContent),
    }));
    if (desenho.svg !== 1) throw new Error("o cluster 3D não foi desenhado");
    for (const nome of ["T110 (principal)", "Pi Display", "Pi Sentinela"]) {
      if (!desenho.legenda.includes(nome)) throw new Error(`a legenda do cluster não tem '${nome}'`);
    }
    await page.click(".rack__node:has-text('Sentinela')");
    await page.waitForSelector("#node-dialog[open]", { timeout: 3000 });
    if (!(await page.textContent("#node-dialog-title")).includes("Sentinela")) throw new Error("abriu o nó errado");
    await page.click("#node-close");
  });
  await step("serviços da máquina principal: reiniciar com confirmação", async () => {
    await page.click("#nodes .node__name:has-text('T110')");
    await page.waitForSelector("#node-services .service", { timeout: 8000 });
    const restart = page.locator("#node-services li.service:has-text('Terminal web') button");
    await restart.click();
    if ((await restart.textContent()) !== "Confirmar?") throw new Error("reinício sem pedir confirmação");
    await restart.click();
    await page.waitForFunction(() => /Reiniciando|há pouco/.test(document.querySelector("#node-services .form__msg").textContent), null, { timeout: 5000 });
    await page.click("#node-close");
  });
  await step("internet: painel, quedas, latência e 7 dias", async () => {
    await page.waitForFunction(() => document.querySelectorAll("#internet-probes .dot").length >= 5, null, { timeout: 8000 });
    const meta = await page.textContent("#internet-meta");
    if (!/^hoje \d+(,\d)?% · \d+ quedas?$/.test(meta)) throw new Error(`resumo do dia estranho: ${meta}`);
    await page.click("#internet-open");
    await page.waitForSelector("#net-dialog[open]", { timeout: 3000 });
    await page.waitForFunction(() => document.querySelectorAll("#net-timeline .timeline__out").length === 2, null, { timeout: 8000 });
    await page.screenshot({ path: `${out}/06-internet.png` });
    await page.click("#net-range .chip[data-hours='168']");
    await page.waitForFunction(() => document.querySelectorAll("#net-timeline .timeline__out").length === 4, null, { timeout: 8000 });
    await page.click("#net-close");
    await page.screenshot({ path: `${out}/07-infra.png` });
  });
  await step("globo: passar o mouse mostra detalhes", async () => {
    const box = await page.locator(".globe canvas").boundingBox();
    let found = false;
    for (let x = box.x + 10; x < box.x + box.width && !found; x += 8) {
      for (let y = box.y + 10; y < box.y + box.height && !found; y += 8) {
        await page.mouse.move(x, y);
        found = await page.evaluate(() => !document.querySelector(".globe .tip").hidden);
      }
    }
    if (!found) throw new Error("nenhum ponto com dica encontrado");
  });

  // ---------------------------------------------------------------- satélite, vitrine e desbloqueio
  const sat = await ctx.newPage();
  watch(sat, "satélite");
  await step("satélite (painel solto) abre sozinho", async () => {
    await sat.setViewportSize({ width: 900, height: 700 });
    await sat.goto(`${base}/painel.html?p=decisoes`);
    await sat.waitForSelector(".dec");
  });
  await step("bloquear: vitrine no hub e no satélite (pelo servidor)", async () => {
    await visao("tarefas");
    await page.click("#btn-lock");
    await page.waitForSelector("#lock-card:not([hidden])", { timeout: 5000 });
    await sat.waitForSelector(".veil", { timeout: 25000 });
    await page.waitForTimeout(1500);
    const info = await page.evaluate(() => ({
      terminal: document.getElementById("terminal-slot").childElementCount + document.getElementById("editor-slot").childElementCount,
      tasks: document.getElementById("kanban").childElementCount,
      dests: document.getElementById("dest-rows").childElementCount,
      ws: document.getElementById("ws-detail").childElementCount + document.getElementById("ws-list").childElementCount,
      agentes: document.querySelectorAll(".arow").length,
      decidir: document.querySelectorAll(".dec__acoes, .chat__form:not([hidden])").length,
      nodes: document.querySelectorAll("#nodes .node").length,
      internet: document.querySelectorAll("#internet-probes .dot").length,
      infraVisivel: !document.getElementById("v-infra").hidden,
      tarefasVisivel: !document.getElementById("v-tarefas").hidden,
    }));
    console.log("     ", JSON.stringify(info));
    if (info.terminal || info.tasks || info.dests || info.ws || info.agentes || info.decidir) {
      throw new Error("conteúdo sensível (ou botões de decisão) continuou na página bloqueada");
    }
    if (info.nodes !== 3 || !(info.internet >= 5) || !info.infraVisivel || info.tarefasVisivel) throw new Error("vitrine não mostra o status");
    if (await sat.locator(".dec").count()) throw new Error("satélite continuou mostrando a fila");
    await page.screenshot({ path: `${out}/08-vitrine.png` });
  });
  await step("satélite bloqueado: desbloquear no hub e voltar para a janela", async () => {
    await sat.click(".veil a");
    await sat.waitForSelector("#unlock-secret", { state: "visible", timeout: 8000 });
    await sat.fill("#unlock-secret", password);
    await sat.press("#unlock-secret", "Enter");
    await sat.waitForURL(`${base}/painel.html?p=decisoes`, { timeout: 10000 });
    await sat.waitForSelector(".dec", { timeout: 10000 });
  });
  await step("hub volta sozinho depois do desbloqueio (pelo servidor)", async () => {
    await page.waitForSelector("#lock-card[hidden]", { state: "attached", timeout: 25000 });
    await page.waitForSelector("#v-tarefas:not([hidden])", { timeout: 5000 });
  });
  await step("?voltar= para outro site é ignorado", async () => {
    await sat.goto(`${base}/?voltar=${encodeURIComponent("https://exemplo.com/painel.html?p=x")}`);
    await sat.waitForTimeout(1500);
    if (!sat.url().startsWith(base)) throw new Error(`foi para ${sat.url()}`);
  });

  // ---------------------------------------------------------------- outros tamanhos de tela
  for (const [nome, opts] of [
    ["notebook 1366×768", { viewport: { width: 1366, height: 768 } }],
    ["celular", devices["iPhone 13"]],
  ]) {
    await step(`${nome}: todas as visões sem rolagem lateral`, async () => {
      const c = await browser.newContext(opts);
      await c.addCookies(await ctx.cookies());
      const p = await c.newPage();
      watch(p, nome);
      for (const v of ["bancada", "terminal", "editor", "tarefas", "projetos", "infra"]) {
        await p.goto(`${base}/#${v}`);
        await p.waitForSelector(`#v-${v}:not([hidden])`, { timeout: 8000 });
        await p.waitForTimeout(700);
        const sobra = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (sobra > 0) throw new Error(`${v}: ${sobra}px de rolagem lateral`);
      }
      await p.screenshot({ path: `${out}/09-${nome.split(" ")[0]}.png` });
      await c.close();
    });
  }

  // ---------------------------------------------------------------- V3 (?ui=v3), etapa 1: esqueleto + barra global
  const v3 = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  await v3.addCookies(await ctx.cookies());
  const p3 = await v3.newPage();
  watch(p3, "v3");
  const barraVisivel = async (p, onde) => {
    for (const id of ["barra-parar", "barra-chat", "barra-esperando", "barra-selo"]) {
      if (!(await p.locator(`#${id}`).isVisible())) throw new Error(`${onde}: #${id} não está visível (R1)`);
    }
    const sobra = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (sobra > 0) throw new Error(`${onde}: ${sobra}px de rolagem lateral`);
  };
  const sistemaAtual = (s) => p3.waitForSelector(`#barra-selo[data-sistema='${s}']`, { timeout: 15000 });
  const trocarSistema = async (s, comPin) => {
    await p3.click("#barra-modo");
    await p3.click(`[data-item='modo-${s}']`);
    if (comPin) {
      await p3.waitForSelector("#pin-dialog[open]", { timeout: 3000 });
      await p3.fill("#pin-segredo", password);
      await p3.click("#pin-dialog button[type=submit]");
    }
    await sistemaAtual(s);
  };
  await step("V3: hub com barra global (PARAR, chat, fila, selo) e palco", async () => {
    await p3.goto(`${base}/?ui=v3`);
    await sistemaAtual("cabine");
    await p3.waitForSelector(".v3-aba[aria-selected='true']");
    await barraVisivel(p3, "cabine 1 tela");
    await p3.screenshot({ path: `${out}/10-v3-cabine.png` });
  });
  await step("V3: Ctrl+K abre a paleta e executa uma visão", async () => {
    await p3.keyboard.press("Control+K");
    await p3.waitForSelector("#paleta[open]", { timeout: 3000 });
    await p3.fill("#paleta-busca", "ir para agentes");
    await p3.keyboard.press("Enter");
    await p3.waitForSelector("#visao-agentes:not([hidden])", { timeout: 3000 });
  });
  await step("V3: Modo Foco liga pelo selo, aparece na barra e desliga", async () => {
    await p3.click("#barra-selo");
    await p3.click("[data-item='foco']");
    await p3.waitForSelector(".barra__foco:not([hidden])", { timeout: 5000 });
    await p3.click("#barra-selo");
    await p3.click("[data-item='foco']");
    await p3.waitForSelector(".barra__foco[hidden]", { state: "attached", timeout: 5000 });
  });
  await step("V3: PARAR pausa todos no demo e retomar volta", async () => {
    await p3.click("#barra-parar");
    await p3.waitForSelector(".parar.is-ativo", { timeout: 8000 });
    await p3.click(".parar__mais");
    await p3.click("[data-item='retomar-todos']");
    await p3.waitForSelector(".parar:not(.is-ativo)", { timeout: 8000 });
  });
  await step("V3: chat do Charles só propõe (/parar vira botão de confirmação)", async () => {
    await p3.fill("#barra-chat", "/parar");
    await p3.press("#barra-chat", "Enter");
    await p3.waitForSelector("[data-proposta='parar-tudo']", { timeout: 3000 });
    if (await p3.locator(".parar.is-ativo").count()) throw new Error("o chat agiu sem confirmação");
    await p3.click(".barra__acoes button:has-text('Cancelar')");
  });
  await step("V3: trocar de sistema — Oficina sem PIN, Missão com PIN, volta para Cabine", async () => {
    await trocarSistema("oficina", false);
    await barraVisivel(p3, "oficina 1 tela");
    await trocarSistema("missao", true);
    await barraVisivel(p3, "missão 1 tela");
    await trocarSistema("cabine", false);
  });
  await step("V3 Cabine: diff por trecho, rejeitar com confirmação (checkpoint) e cartão de pedido", async () => {
    await p3.evaluate(() =>
      window.dispatchEvent(new CustomEvent("charles:selecionar", { detail: { tipo: "agente", id: "refactor-api" } })),
    );
    await p3.waitForFunction(() => document.querySelectorAll(".diff__trecho").length === 3, null, { timeout: 8000 });
    if (await p3.locator(".diff__corpo:has-text('ghp_demo')").count()) throw new Error("segredo apareceu no diff (R4)");
    await p3.click(".diff__trecho >> nth=0 >> button:has-text('Rejeitar')");
    await p3.waitForSelector("#confirmar-dialog[open]", { timeout: 3000 });
    await p3.click("#confirmar-dialog button[value=sim]");
    await p3.waitForSelector("[data-componente='diff'] p:has-text('Checkpoint 1')", { timeout: 8000 });
    await p3.waitForFunction(() => document.querySelectorAll(".diff__trecho").length === 2, null, { timeout: 8000 });
    await p3.waitForSelector(".cartao .cartao__linha", { timeout: 8000 });
    await p3.screenshot({ path: `${out}/13-v3-cabine-diff.png` });
    // Deixa a demo como estava para os próximos passos.
    await p3.evaluate(() => fetch("/api/v1/agentes/refactor-api/checkpoints/1/restaurar", { method: "POST" }));
  });
  await step("V3 Cabine: árvore marcada mostra os arquivos do diff com a marca 'mudou'", async () => {
    await p3.click("[data-componente='arvore-marcada'] button:has-text('Atualizar')");
    await p3.waitForSelector("[data-componente='arvore-marcada'] .arvore__arquivo .pill:has-text('mudou')", { timeout: 8000 });
  });
  await step("V3 Cabine 3 telas: grafo de código só monta quando pedido e mostra quem depende do diff", async () => {
    await p3.goto(`${base}/tela.html?s=cabine&t=esquerda#grafo`);
    await p3.click("[data-componente='grafo-codigo'] button:has-text('Montar o grafo')", { timeout: 8000 });
    await p3.waitForSelector("[data-componente='grafo-codigo'] [data-impacto], [data-componente='grafo-codigo'] .empty", { timeout: 8000 });
    await p3.goto(`${base}/?ui=v3`);
    await sistemaAtual("cabine");
  });
  await step("V3 Cabine: busca universal acha a nota da demo e destaca o termo", async () => {
    await p3.fill("[data-componente='busca'] input[type=search]", "SQLite");
    await p3.press("[data-componente='busca'] input[type=search]", "Enter");
    await p3.waitForSelector("[data-componente='busca'] .achado mark", { timeout: 8000 });
  });
  await step("V3 Cabine: notas (sugestão de agente espera você) e regras só perguntar/negar", async () => {
    await p3.goto(`${base}/?ui=v3#notas`);
    await sistemaAtual("cabine");
    await p3.waitForSelector("[data-componente='notas'] .nota--sugerida button:has-text('Promover')", { timeout: 8000 });
    await p3.goto(`${base}/?ui=v3#passadas`);
    await p3.waitForSelector("[data-componente='precedentes'] .regra", { timeout: 8000 });
    const efeitos = await p3.$$eval("[data-componente='precedentes'] select:first-of-type option", (os) => os.map((o) => o.value));
    if (efeitos.includes("aprovar")) throw new Error("regra de aprovar oferecida (R2)");
    await p3.goto(`${base}/?ui=v3`);
    await sistemaAtual("cabine");
  });
  await step("V3: a fila anuncia a contagem para leitor de tela (aria-live)", async () => {
    await p3.waitForSelector("[data-componente='decisoes'] .meta[aria-live='polite']", { state: "attached", timeout: 5000 });
  });
  await step("V3 Cabine: atalho N na fila abre o PIN (nunca decide sem ele)", async () => {
    await p3.focus("[data-componente='decisoes'] .dec--foco");
    await p3.keyboard.press("n");
    await p3.waitForSelector("#pin-dialog[open]", { timeout: 3000 });
    await p3.keyboard.press("Escape");
    await p3.waitForSelector("#pin-dialog:not([open])", { state: "attached", timeout: 3000 });
  });
  await step("V3 Oficina: chamar agente, Git com stage por trecho, inspetor e banco sem tabelas sensíveis", async () => {
    await trocarSistema("oficina", false);
    await p3.waitForSelector("[data-componente='chamar-agente'] select option", { state: "attached", timeout: 8000 });
    await p3.waitForSelector("[data-componente='log'] .log__filtros", { timeout: 8000 });
    // OFI-01/02: editor e terminal embutidos; na demo, aviso honesto e nenhum iframe.
    for (const [visao, tipo] of [["editor", "editor"], ["terminais", "terminal"]]) {
      await p3.goto(`${base}/?ui=v3#${visao}`);
      await p3.waitForSelector(`[data-embutido='${tipo}'] .terminal__placeholder`, { timeout: 8000 });
      if (await p3.$(`[data-embutido='${tipo}'] iframe`)) throw new Error(`${tipo}: iframe aberto na demo`);
    }
    // Tarefas e projetos da V2 adotados pela V3 (o kanban da demo tem cartões).
    await p3.goto(`${base}/?ui=v3#tarefas`);
    await p3.waitForSelector("[data-componente='tarefas'] #task-form", { timeout: 8000 });
    await p3.waitForSelector("[data-componente='tarefas'] #kanban .task", { timeout: 8000 });
    // Infra da V2 adotada (nós com histórico, internet, armazenamento, conexões, alertas).
    await p3.goto(`${base}/?ui=v3#infra`);
    await p3.waitForSelector("[data-componente='sondas'] #nodes > *", { timeout: 8000 });
    await p3.waitForSelector("[data-componente='alertas'] #alerts", { state: "attached", timeout: 8000 });
    // NUC-05/09: auditoria (o login do smoke já gravou linhas) e a cadeia da caixa-preta íntegra.
    await p3.goto(`${base}/?ui=v3#auditoria`);
    await p3.waitForSelector("[data-componente='auditoria'] tbody tr", { timeout: 8000 });
    await p3.click("[data-componente='auditoria'] button:has-text('Conferir a cadeia')");
    await p3.waitForSelector("[data-componente='auditoria'] p:has-text('Cadeia íntegra')", { timeout: 8000 });
    await p3.goto(`${base}/?ui=v3#git`);
    await sistemaAtual("oficina");
    await p3.evaluate(() =>
      window.dispatchEvent(new CustomEvent("charles:selecionar", { detail: { tipo: "agente", id: "refactor-api" } })),
    );
    await p3.click("[data-componente='git'] button:has-text('Preparar') >> nth=0");
    await p3.waitForSelector("[data-componente='git'] button:has-text('Tirar')", { timeout: 8000 });
    await p3.click("[data-componente='git'] button:has-text('Tirar') >> nth=0"); // deixa a demo como estava
    await p3.goto(`${base}/?ui=v3#inspetor`);
    await p3.waitForSelector("[data-componente='inspetor'] table tbody tr", { timeout: 8000 });
    await p3.goto(`${base}/?ui=v3#banco`);
    await p3.waitForSelector("[data-componente='db-leitura'] select option[value]:not([value=''])", { state: "attached", timeout: 8000 });
    const tabelas = await p3.$$eval("[data-componente='db-leitura'] option", (os) => os.map((o) => o.value));
    for (const proibida of ["users", "sessions", "api_tokens", "totp"]) {
      if (tabelas.some((t) => t.includes(proibida))) throw new Error(`tabela sensível no visualizador: ${proibida}`);
    }
    // OFI-14: gravar uma macro pela paleta (Ctrl+K → tema), guardar, rodar e ver na auditoria.
    await p3.goto(`${base}/?ui=v3#api`);
    await p3.click("[data-componente='macros'] button:has-text('Gravar')");
    await p3.keyboard.press("Control+k");
    await p3.fill("#paleta-busca", "Alternar tema");
    await p3.keyboard.press("Enter");
    await p3.fill("[data-componente='macros'] input[aria-label='Nome da macro']", "smoke");
    await p3.click("[data-componente='macros'] button:has-text('Parar e guardar')");
    await p3.waitForSelector("[data-componente='macros'] li:has-text('smoke') .mono:has-text('tema')", { timeout: 8000 });
    await p3.click("[data-componente='macros'] li:has-text('smoke') button:has-text('Rodar')");
    await p3.waitForSelector("[data-componente='macros'] p:has-text('1 passo(s) feito(s)')", { timeout: 8000 });
    await p3.click("[data-componente='macros'] li:has-text('smoke') button:has-text('Rodar')"); // volta o tema
    const audit = await p3.evaluate(() => fetch("/api/v1/auditoria?evento=macro_").then((r) => r.json()));
    if (!audit.linhas?.length) throw new Error("macro rodou sem auditoria");
    p3.once("dialog", (d) => d.accept());
    await p3.click("[data-componente='macros'] li:has-text('smoke') button:has-text('Apagar')");
    await p3.screenshot({ path: `${out}/14-v3-oficina.png` });
    await trocarSistema("cabine", false);
  });
  await step("V3 Missão: criar, planejar, aprovar o plano com PIN, aceitar a entrega", async () => {
    await trocarSistema("missao", true);
    await p3.waitForSelector("[data-componente='radar-faixa'] [data-radar='nós']", { timeout: 8000 });
    await p3.click(".missoes__nova > summary");
    await p3.fill(".missoes__nova label:has-text('Título') input", "Smoke: revisar o README");
    await p3.fill(".missoes__nova label:has-text('Objetivo') textarea", "Deixar o README claro");
    await p3.selectOption(".missoes__nova label:has-text('Repositório') select", { index: 1 });
    await p3.click(".missoes__nova button:has-text('Criar missão')");
    const acao = (id) => `[data-componente='detalhe-missao'] [data-acao='${id}']`;
    await p3.click(acao("planejar"), { timeout: 8000 });
    await p3.click(acao("aprovar"), { timeout: 15000 }); // a demo "planeja" em ~3 s
    await p3.waitForSelector("#pin-dialog[open]", { timeout: 3000 });
    await p3.fill("#pin-segredo", password);
    await p3.click("#pin-dialog button[type=submit]");
    // MIS-08: o bloco de dependências aparece (a demo tem a missão-modelo para escolher).
    await p3.waitForSelector("[data-componente='detalhe-missao'] [data-dependencias] select option[value]:not([value=''])", { state: "attached", timeout: 8000 });
    // MIS-11: repetir a missão aberta (só cria a recorrência; nada é planejado sozinho).
    await p3.fill("[data-componente='detalhe-missao'] [data-repetir] input", "semanal seg 08:00");
    await p3.click("[data-componente='detalhe-missao'] [data-repetir] button:has-text('Repetir')");
    await p3.waitForSelector("[data-componente='detalhe-missao'] [data-recorrencia]", { timeout: 8000 });
    await p3.click(acao("aceitar"), { timeout: 15000 }); // e "termina" em ~3 s
    await p3.waitForSelector("[data-componente='kanban-missoes'] [data-estado='entregue'] .missao", { timeout: 8000 });
    await p3.screenshot({ path: `${out}/15-v3-missao.png` });
    // A recorrência criada acima aparece na Agenda.
    await p3.goto(`${base}/?ui=v3#agenda`);
    await p3.waitForSelector("[data-componente='agenda'] [data-agenda^='missao-']", { timeout: 8000 });
    // A missão que acabou de passar por planejar → aprovar → entregue tem barras na linha do tempo.
    await p3.goto(`${base}/?ui=v3#historico`);
    await p3.waitForSelector("[data-componente='gantt'] .gantt__linha .gantt__trecho", { state: "attached", timeout: 8000 });
    // MIS-08 desenhado: liga a missão do smoke a outra pela API e confere o nó no grafo (3 telas, centro).
    const ligou = await p3.evaluate(async () => {
      const { missoes } = await (await fetch("/api/v1/missoes")).json();
      const [a, b] = missoes.filter((x) => x.estado !== "cancelada").map((x) => x.id);
      const r = await fetch(`/api/v1/missoes/${a}/dependencias`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ depende_de: b }) });
      return r.ok || r.status === 409 ? a : null;
    });
    if (!ligou) throw new Error("não deu para criar a dependência na demo");
    await p3.goto(`${base}/tela.html?s=missao&t=centro#grafo`);
    await p3.waitForSelector(`[data-componente='grafo'] .grafo__no[data-missao='${ligou}']`, { state: "attached", timeout: 8000 });
    await trocarSistema("cabine", false);
  });
  for (const [w, hgt] of [[3440, 1440], [2560, 1080], [1366, 768]]) {
    await step(`V3: 1 tela em ${w}×${hgt} sem rolagem lateral`, async () => {
      await p3.setViewportSize({ width: w, height: hgt });
      await p3.goto(`${base}/?ui=v3`);
      await sistemaAtual("cabine");
      await barraVisivel(p3, `${w}×${hgt}`);
      await p3.screenshot({ path: `${out}/11-v3-${w}.png` });
    });
  }
  await step("V3: as 9 telas da edição 3 telas abrem com a barra global", async () => {
    await p3.setViewportSize({ width: 1920, height: 1080 });
    for (const s of ["missao", "cabine", "oficina"]) {
      for (const t of ["esquerda", "centro", "direita"]) {
        await p3.goto(`${base}/tela.html?s=${s}&t=${t}`);
        await p3.waitForSelector(`.v3-grade[data-tela='${t}']`, { timeout: 8000 });
        await barraVisivel(p3, `${s}/${t}`);
      }
    }
    await p3.screenshot({ path: `${out}/12-v3-tela.png` });
  });
  await step("V3: pânico trava as janelas; desbloquear e retomar pedem o PIN", async () => {
    await p3.goto(`${base}/?ui=v3`);
    await sistemaAtual("cabine");
    await p3.click(".parar__mais");
    await p3.click("[data-item='panico']");
    await p3.waitForSelector("#lock-card:not([hidden])", { timeout: 8000 });
    await page.waitForSelector("#lock-card:not([hidden])", { timeout: 25000 });
    await p3.fill("#unlock-secret", password);
    await p3.press("#unlock-secret", "Enter");
    await p3.waitForSelector("#lock-card[hidden]", { state: "attached", timeout: 8000 });
    await p3.click(".parar__mais");
    await p3.click("[data-item='retomar-todos']");
    await p3.waitForSelector("#pin-dialog[open]", { timeout: 3000 });
    await p3.fill("#pin-segredo", password);
    await p3.click("#pin-dialog button[type=submit]");
    await p3.waitForSelector(".parar:not(.is-ativo)", { timeout: 8000 });
    await page.waitForSelector("#lock-card[hidden]", { state: "attached", timeout: 25000 });
  });
  await v3.close();

  await step("nenhum 'null'/'undefined'/'NaN' escrito na tela", async () => {
    await visao("bancada");
    await semTextoQuebrado(page);
  });
  await step("sair volta para o login", async () => {
    await page.click("#btn-logout");
    await page.waitForSelector("#view-login:not([hidden])", { timeout: 5000 });
  });

  await browser.close();
  console.log(`\n${expected} resposta(s) 401/409/422/429 esperada(s) pelo roteiro.`);
  console.log(problems.length ? `PROBLEMAS (${problems.length}):\n${problems.join("\n")}` : "Sem erros de console, CSP ou rede.");
  process.exit(problems.length ? 1 : 0);
})();

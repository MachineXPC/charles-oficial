// Teste de fumaça do HUD no Chromium (Playwright): login → painel → bloqueio → desbloqueio.
// Uso: node scripts/dev/hud_smoke.cjs http://127.0.0.1:8700 <senha> <pasta-de-saída>
const { chromium } = require("playwright");

const [base = "http://127.0.0.1:8700", password = "senha-de-teste-123", out = ".dev/screens"] = process.argv.slice(2);

(async () => {
  const fs = require("fs");
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  const problems = [];
  let expected = 0;
  page.on("console", (m) => {
    if (!["error", "warning"].includes(m.type())) return;
    // 401 (sem login / senha errada), 409 (limite de foco) e 429 (reinício repetido em menos de
    // 1 min, se o roteiro rodar duas vezes seguidas) são provocados de propósito pelo teste.
    if (/Failed to load resource.*status of (401|409|429)/.test(m.text())) {
      expected += 1;
      return;
    }
    problems.push(`${m.type()}: ${m.text()}`);
  });
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  page.on("requestfailed", (r) => problems.push(`requestfailed: ${r.url()} ${r.failure()?.errorText}`));

  const step = async (name, fn) => {
    try {
      await fn();
      console.log(`OK   ${name}`);
    } catch (err) {
      console.log(`FAIL ${name}: ${err.message.split("\n")[0]}`);
      problems.push(`step ${name}: ${err.message.split("\n")[0]}`);
      // Uma janela modal aberta bloquearia todos os passos seguintes: fecha antes de continuar.
      await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((d) => d.close())).catch(() => {});
    }
  };

  await step("abre a tela de login", async () => {
    await page.goto(base + "/");
    await page.waitForSelector("#view-login:not([hidden])", { timeout: 5000 });
    await page.screenshot({ path: `${out}/01-login.png` });
  });

  await step("senha errada mostra erro genérico", async () => {
    await page.fill("#login-user", "daniel");
    await page.fill("#login-pass", "errada-123");
    await page.click("#login-form button[type=submit]");
    await page.waitForFunction(() => document.getElementById("login-msg").textContent.includes("incorretos"), null, { timeout: 5000 });
  });

  await step("login como painel fixo", async () => {
    await page.fill("#login-pass", password);
    await page.check("#login-kiosk");
    await page.click("#login-form button[type=submit]");
    await page.waitForSelector("#view-hud:not([hidden])", { timeout: 5000 });
    await page.waitForTimeout(3500);
    await page.screenshot({ path: `${out}/02-hud.png` });
  });

  await step("painéis preenchidos", async () => {
    const info = await page.evaluate(() => ({
      nodes: document.querySelectorAll("#nodes .node").length,
      internet: document.querySelectorAll("#internet-probes .dot").length,
      reactor: document.getElementById("reactor-label").textContent,
      dest: document.querySelectorAll("#dest-rows tr").length,
      lanes: document.querySelectorAll("#kanban .lane__head").length,
      volumes: document.querySelectorAll("#volumes .meter").length,
      demo: !document.getElementById("demo-badge").hidden,
      scrollW: document.documentElement.scrollWidth,
      scrollH: document.documentElement.scrollHeight,
    }));
    console.log("     ", JSON.stringify(info));
    if (info.nodes !== 3 || info.dest < 3 || info.lanes !== 4 || info.volumes < 1) throw new Error("painel incompleto");
    if (info.scrollW > 1920) throw new Error(`rolagem horizontal (${info.scrollW}px)`);
  });

  await step("criar tarefa e respeitar limite de foco", async () => {
    await page.fill("#task-title", "Tarefa criada pelo teste");
    await page.selectOption("#task-column", "doing");
    await page.click("#task-form button[type=submit]");
    await page.waitForFunction(() => document.getElementById("kanban").textContent.includes("Tarefa criada pelo teste"), null, { timeout: 5000 });
    await page.fill("#task-title", "Quarta em andamento");
    await page.selectOption("#task-column", "doing");
    await page.click("#task-form button[type=submit]");
    await page.waitForFunction(() => document.getElementById("task-msg").textContent.includes("limite"), null, { timeout: 5000 });
  });

  await step("projeto, prazo, filtro e edição de tarefa", async () => {
    const title = `Revisar backup ${Date.now() % 100000}`; // único por rodada
    await page.fill("#task-title", title);
    await page.selectOption("#task-column", "next");
    await page.fill("#task-project", "Homelab");
    // 3 dias atrás: vencida em qualquer fuso. ("Ontem" em UTC ainda é "hoje" em São Paulo
    // entre 21h e meia-noite, e o Core usa o fuso da casa.)
    const pastDue = new Date(Date.now() - 3 * 86400000).toISOString().slice(0, 10);
    await page.fill("#task-due", pastDue);
    await page.click("#task-form button[type=submit]");
    await page.waitForFunction((t) => document.getElementById("kanban").textContent.includes(t), title, { timeout: 5000 });
    const overdue = await page.evaluate(
      (t) => [...document.querySelectorAll("#kanban .task")].some((li) => li.textContent.includes(t) && li.textContent.includes("Atrasada")),
      title,
    );
    if (!overdue) throw new Error("tarefa com prazo vencido não aparece como atrasada");
    await page.click("#project-filter .chip:has-text('ADS')");
    const onlyAds = await page.evaluate(() => [...document.querySelectorAll("#kanban .task .proj")].every((el) => el.textContent === "ADS"));
    if (!onlyAds) throw new Error("filtro por projeto mostrou tarefas de outro projeto");
    await page.click("#project-filter .chip:has-text('Todos')");
    await page.click(`#kanban button.task__title:has-text('${title}')`);
    await page.waitForSelector("#task-dialog[open]", { timeout: 3000 });
    await page.fill("#edit-due", "");
    await page.fill("#edit-notes", "conferir o dump");
    await page.click("#task-edit button[type=submit]");
    await page.waitForFunction(() => !document.getElementById("task-dialog").open, null, { timeout: 5000 });
    await page.waitForFunction(
      (t) => [...document.querySelectorAll("#kanban .task")].some((li) => li.textContent.includes(t) && !li.textContent.includes("Atrasada")),
      title,
      { timeout: 5000 },
    );
    await page.screenshot({ path: `${out}/07-kanban.png`, clip: { x: 1488, y: 60, width: 432, height: 570 } });
  });

  await step("histórico do nó (gráficos, dica, 7 dias, tabela)", async () => {
    await page.click("#nodes .node__name:has-text('Pi Display')");
    await page.waitForSelector("#node-dialog[open]", { timeout: 3000 });
    await page.waitForFunction(() => document.querySelectorAll("#node-charts .chart__line").length === 5, null, { timeout: 8000 });
    const box = await page.locator("#chart-cpu svg").boundingBox();
    await page.mouse.move(box.x + box.width * 0.6, box.y + box.height / 2);
    await page.waitForFunction(() => !document.querySelector("#chart-cpu .chart__tip").hidden, null, { timeout: 3000 });
    await page.screenshot({ path: `${out}/08-historico.png` });
    await page.click("#node-range .chip[data-hours='168']");
    await page.waitForFunction(() => document.getElementById("history-caption").textContent.includes("dia"), null, { timeout: 8000 });
    const rows = await page.evaluate(() => document.querySelectorAll("#history-rows tr").length);
    if (rows < 7) throw new Error(`tabela de 7 dias com ${rows} linhas`);
    await page.click("#node-close");
  });

  await step("serviços do backend: reiniciar com confirmação", async () => {
    await page.click("#nodes .node__name:has-text('Pi Backend')");
    await page.waitForSelector("#node-services .service", { timeout: 8000 });
    const restart = page.locator("#node-services li.service:has-text('Terminal web') button");
    await restart.click();
    if ((await restart.textContent()) !== "Confirmar?") throw new Error("reinício sem pedir confirmação");
    await restart.click();
    // Aceita sucesso ou o intervalo mínimo de 1 min (se o teste rodou há pouco no mesmo servidor).
    await page.waitForFunction(
      () => /Reiniciando|há pouco/.test(document.querySelector("#node-services .form__msg").textContent),
      null,
      { timeout: 5000 },
    );
    await page.screenshot({ path: `${out}/10-servicos.png` });
    await page.click("#node-close");
  });

  await step("internet: painel, quedas na linha do tempo, latência, 7 dias", async () => {
    await page.waitForFunction(() => document.querySelectorAll("#internet-probes .dot").length >= 5, null, { timeout: 8000 });
    const meta = await page.textContent("#internet-meta");
    if (!/^hoje \d+(,\d)?% · \d+ quedas?$/.test(meta)) throw new Error(`resumo do dia estranho: ${meta}`);
    await page.click("#internet-open");
    await page.waitForSelector("#net-dialog[open]", { timeout: 3000 });
    await page.waitForFunction(() => document.querySelectorAll("#net-timeline .timeline__out").length === 2, null, { timeout: 8000 });
    await page.waitForSelector("#chart-latency .chart__line", { timeout: 3000 });
    const box = await page.locator("#chart-latency svg").boundingBox();
    await page.mouse.move(box.x + box.width * 0.7, box.y + box.height / 2);
    await page.waitForFunction(() => !document.querySelector("#chart-latency .chart__tip").hidden, null, { timeout: 3000 });
    await page.screenshot({ path: `${out}/11-internet.png` });
    await page.click("#net-range .chip[data-hours='168']");
    await page.waitForFunction(() => document.querySelectorAll("#net-timeline .timeline__out").length === 4, null, { timeout: 8000 });
    const rows = await page.evaluate(() => document.querySelectorAll("#net-outages li").length);
    if (rows !== 4) throw new Error(`lista de quedas da semana com ${rows} linhas`);
    await page.click("#net-close");
    await page.screenshot({ path: `${out}/12-internet-painel.png`, clip: { x: 1488, y: 60, width: 432, height: 1020 } });
  });

  await step("hover no globo mostra detalhes", async () => {
    const box = await page.locator("#globe").boundingBox();
    let found = false;
    for (let x = box.x + 10; x < box.x + box.width && !found; x += 8) {
      for (let y = box.y + 10; y < box.y + box.height && !found; y += 8) {
        await page.mouse.move(x, y);
        found = await page.evaluate(() => !document.getElementById("globe-tip").hidden);
      }
    }
    if (!found) throw new Error("nenhum ponto com tooltip encontrado");
    await page.screenshot({ path: `${out}/03-globe-tooltip.png`, clip: { x: box.x - 20, y: box.y - 40, width: box.width + 360, height: box.height + 80 } });
  });

  await step("bloquear (modo vitrine)", async () => {
    await page.click("#btn-lock");
    await page.waitForSelector("#view-hud.is-locked", { timeout: 5000 });
    await page.waitForTimeout(6000);
    const info = await page.evaluate(() => ({
      terminal: document.getElementById("terminal-slot").childElementCount,
      tasks: document.getElementById("kanban").childElementCount,
      dests: document.getElementById("dest-rows").childElementCount,
      nodes: document.querySelectorAll("#nodes .node").length,
      internet: document.querySelectorAll("#internet-probes .dot").length,
      reactor: document.getElementById("reactor-label").textContent,
      lockCard: getComputedStyle(document.getElementById("lock-card")).display,
    }));
    console.log("     ", JSON.stringify(info));
    if (info.terminal || info.tasks || info.dests) throw new Error("conteúdo sensível continuou na página bloqueada");
    if (info.nodes !== 3 || !(info.internet >= 5) || info.lockCard === "none") throw new Error("modo vitrine não mostra o status");
    await page.screenshot({ path: `${out}/04-lock.png` });
  });

  await step("desbloquear com a senha (sem PIN cadastrado)", async () => {
    await page.fill("#unlock-secret", "errada");
    await page.click("#unlock-form > button.btn--primary");
    await page.waitForFunction(() => document.getElementById("unlock-msg").textContent.includes("Restam"), null, { timeout: 5000 });
    await page.fill("#unlock-secret", password);
    await page.click("#unlock-form > button.btn--primary");
    await page.waitForSelector("#view-hud:not(.is-locked)", { timeout: 5000 });
    await page.waitForFunction(() => document.getElementById("kanban").childElementCount > 0, null, { timeout: 8000 });
  });

  await step("layout em tela de notebook (1366x768)", async () => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${out}/05-hud-1366.png`, fullPage: true });
  });

  await step("layout em celular (390x844)", async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(800);
    const w = await page.evaluate(() => document.documentElement.scrollWidth);
    await page.screenshot({ path: `${out}/06-hud-mobile.png`, fullPage: true });
    if (w > 390) {
      const culprits = await page.evaluate(() =>
        [...document.querySelectorAll("body *")]
          .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 1 && el.offsetParent !== null)
          .slice(0, 6)
          .map((el) => `${el.tagName.toLowerCase()}#${el.id}.${el.className} → ${Math.round(el.getBoundingClientRect().right)}px`),
      );
      throw new Error(`rolagem horizontal no celular (${w}px): ${culprits.join(" | ")}`);
    }
  });

  await step("sair", async () => {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.click("#btn-logout");
    await page.waitForSelector("#view-login:not([hidden])", { timeout: 5000 });
  });

  await step("nenhum 'null'/'undefined'/'NaN' escrito na tela", async () => {
    await page.goto(base + "/");
    await page.fill("#login-user", "daniel");
    await page.fill("#login-pass", password);
    await page.click("#login-form button[type=submit]");
    await page.waitForSelector("#view-hud:not([hidden])", { timeout: 5000 });
    await page.waitForTimeout(3000);
    await page.click("#nodes .node__name:has-text('Pi Backend')");
    await page.waitForSelector("#node-services .service", { timeout: 8000 });
    const bad = await page.evaluate(() => {
      const found = [];
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const text = walker.currentNode.textContent;
        if (/\b(null|undefined|NaN)\b/.test(text)) found.push(text.trim().slice(0, 60));
      }
      return found;
    });
    if (bad.length) throw new Error(`texto quebrado na tela: ${bad.join(" | ")}`);
  });

  await browser.close();
  console.log(`\n${expected} resposta(s) 401/409/429 esperada(s) pelo roteiro do teste.`);
  console.log(problems.length ? `PROBLEMAS (${problems.length}):\n${problems.join("\n")}` : "Sem erros de console, CSP ou rede.");
  process.exit(problems.length ? 1 : 0);
})();

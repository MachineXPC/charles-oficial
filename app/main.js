// Charles V2 — app em tela cheia (Electron). É um CLIENTE LEVE: o Charles roda no servidor; aqui
// só abrem janelas para ele, uma por monitor (o hub no principal, satélites nos outros), como o
// Steam Big Picture. Nada roda aqui com o PC desligado — os agentes continuam no servidor.
//
// Configuração: <pasta de dados do app>/charles-app.json (veja charles-app.exemplo.json).
// Atalhos: Ctrl+Alt+C traz o Charles para a frente · F11 tela cheia · Ctrl+Alt+Q sai.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { app, BrowserWindow, globalShortcut, screen, shell } = require("electron");
const { cadeiaConfere, destino, lerConfig, planejarJanelas } = require("./lib/plano");

if (!app.requestSingleInstanceLock()) app.quit(); // uma instância só: abrir de novo só traz para a frente

let config;
const janelas = new Map(); // id da tela → BrowserWindow

function carregarConfig() {
  const arquivo = path.join(app.getPath("userData"), "charles-app.json");
  let bruto = {};
  try {
    bruto = JSON.parse(fs.readFileSync(arquivo, "utf8"));
  } catch {
    // Primeira vez: cria o arquivo de exemplo para você editar.
    try {
      fs.mkdirSync(path.dirname(arquivo), { recursive: true });
      fs.copyFileSync(path.join(__dirname, "charles-app.exemplo.json"), arquivo);
    } catch {
      // sem permissão de escrita: segue com o padrão
    }
  }
  if (process.env.CHARLES_URL) bruto.url = process.env.CHARLES_URL;
  return lerConfig(bruto);
}

function criarJanela({ papel, tela, url }) {
  const win = new BrowserWindow({
    x: tela.bounds.x,
    y: tela.bounds.y,
    width: tela.bounds.width,
    height: tela.bounds.height,
    fullscreen: true,
    autoHideMenuBar: true,
    backgroundColor: "#0d0f0c",
    title: papel === "hub" ? "Charles" : "Charles · satélite",
    webPreferences: {
      // A página é a mesma da web: sem Node, isolada e em sandbox (como num navegador).
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  carregar(win, url);
  win.webContents.on("will-navigate", (e, alvo) => {
    const d = destino(config.url, alvo);
    if (d === "dentro") return;
    e.preventDefault();
    if (d === "externo") shell.openExternal(alvo);
  });
  win.webContents.setWindowOpenHandler(({ url: alvo }) => {
    const d = destino(config.url, alvo);
    if (d === "janela") {
      // Satélite pedido pela bancada (botão ⧉): abre numa janela do app, pronta para outro monitor.
      return { action: "allow", overrideBrowserWindowOptions: { autoHideMenuBar: true, backgroundColor: "#0d0f0c" } };
    }
    if (d === "externo") shell.openExternal(alvo);
    return { action: "deny" };
  });
  win.webContents.on("did-fail-load", (_e, codigo, _desc, urlFalhou, principal) => {
    if (!principal || codigo === -3) return; // -3 = navegação cancelada (normal)
    // Servidor fora do ar ou sem rede/VPN: mostra o aviso e tenta de novo sozinho.
    win.loadFile(path.join(__dirname, "offline.html"), { query: { url: config.url } });
    setTimeout(() => !win.isDestroyed() && carregar(win, urlFalhou), 10_000);
  });
  win.webContents.on("before-input-event", (_e, input) => {
    if (input.type === "keyDown" && input.key === "F11") win.setFullScreen(!win.isFullScreen());
  });
  return win;
}

function carregar(win, url) {
  win.loadURL(url).catch(() => {
    // o did-fail-load cuida
  });
}

function montar() {
  const telas = screen.getAllDisplays();
  const plano = planejarJanelas(telas, config);
  const queremos = new Set(plano.map((p) => p.tela.id));
  for (const [id, win] of janelas) {
    if (!queremos.has(id) && !win.isDestroyed()) win.close(); // monitor desligado
  }
  for (const p of plano) {
    const atual = janelas.get(p.tela.id);
    if (atual && !atual.isDestroyed()) continue;
    const win = criarJanela(p);
    janelas.set(p.tela.id, win);
    win.on("closed", () => janelas.delete(p.tela.id));
  }
}

// HTTPS interno (Caddy "tls internal"): se a autoridade não estiver instalada no sistema, aceita
// SÓ quando a cadeia termina na raiz configurada (raiz_sha256). Qualquer outro erro: recusa.
app.on("certificate-error", (event, _wc, url, _erro, certificado, callback) => {
  const mesmoServidor = url.startsWith(`${config.url}/`) || url === config.url;
  if (mesmoServidor && cadeiaConfere(certificado, config.raizSha256)) {
    event.preventDefault();
    callback(true);
    return;
  }
  callback(false);
});

app.on("second-instance", () => {
  const hub = [...janelas.values()][0];
  if (hub) {
    hub.show();
    hub.focus();
  }
});

app.whenReady().then(() => {
  config = carregarConfig();
  if (process.platform !== "linux") app.setLoginItemSettings({ openAtLogin: config.iniciarComOSistema });
  montar();
  screen.on("display-added", montar);
  screen.on("display-removed", montar);
  screen.on("display-metrics-changed", montar);
  globalShortcut.register("CommandOrControl+Alt+C", () => {
    for (const w of janelas.values()) {
      w.show();
      w.focus();
    }
  });
  globalShortcut.register("CommandOrControl+Alt+Q", () => app.quit());
});

app.on("will-quit", () => globalShortcut.unregisterAll());
app.on("window-all-closed", () => app.quit());

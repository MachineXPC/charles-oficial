// Preload MÍNIMO e somente leitura (etapa 7): a página do Charles fica sabendo quantos monitores
// existem e a edição que o app escolheu — nada mais. Sem Node na página, contexto isolado e sandbox
// continuam valendo (só `contextBridge` e `ipcRenderer` existem aqui). Nenhuma função escreve nada.
"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("charlesApp", {
  /** @returns {Promise<{quantidade: number, edicao: "1tela"|"3telas"}>} */
  telas: () => ipcRenderer.invoke("charles:telas"),
  /** Avisa quando um monitor liga/desliga (o app pergunta antes de trocar a edição). */
  aoMudarTelas: (fn) => {
    if (typeof fn !== "function") return;
    ipcRenderer.on("charles:telas-mudaram", (_e, resumo) => fn(resumo));
  },
});

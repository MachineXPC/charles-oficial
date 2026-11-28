// Infra da V2 dentro da V3 (NUC-20): nós (com histórico e reinício de serviços), internet,
// armazenamento/backup, conexões e alertas — o mesmo código e os mesmos testes da V2. Como no
// kanban (tarefas.js), as seções são ADOTADAS da marcação que já está na página (index.html e a
// cópia em tela.html, vigiada por teste). Só os "render" dos painéis entram: o cabeçalho da V2
// (renderStatus) não existe na V3 — a barra global faz esse papel.
import { $, h } from "../dom.js";
import { bindInternet, renderInternet } from "../panels/internet.js";
import { clearNetwork, renderNetwork } from "../panels/network.js";
import { bindNodeDetail, setDetailThresholds } from "../panels/nodedetail.js";
import { renderAlerts, renderNodes } from "../panels/status.js";
import { renderStorage } from "../panels/storage.js";
import { moldura } from "../ui.js";

export const FONTES_INFRA = ["overview", "storage", "internet", "network"];
let ligado = false;

/** Liga (uma vez por página) os renders da V2 às fontes do store. */
function ligar(store) {
  if (ligado) return;
  ligado = true;
  bindInternet();
  bindNodeDetail();
  let limites = null;
  let armazenamento = null;
  store.on("overview", (ov) => {
    if (!ov) return;
    limites = ov.thresholds;
    setDetailThresholds(ov.thresholds);
    if ($("nodes")) renderNodes(ov);
    if ($("alerts")) renderAlerts(ov);
    if (armazenamento) renderStorage(armazenamento, limites);
  });
  store.on("storage", (d) => {
    armazenamento = d;
    if (d && limites) renderStorage(d, limites);
  });
  store.on("internet", (d) => d && renderInternet(d));
  store.on("network", (d) => (d ? renderNetwork(d) : clearNetwork()));
}

/** Adota as seções `seletores` (dentro de #v-infra) num componente; sem a marcação, um aviso. */
export function adotar(store, { id, titulo, seletores }) {
  const secoes = seletores.map((s) => $("v-infra")?.querySelector(s)).filter(Boolean);
  if (secoes.length !== seletores.length) {
    const m = moldura({ id, titulo, popout: false });
    m.corpo.append(
      h("p", { class: "empty", text: "Esta janela não tem os painéis de infra. " }),
      h("a", { class: "btn btn--ghost", href: "/?ui=v2#infra", target: "_blank", rel: "noopener", text: "Abrir a Infra" }),
    );
    return m.sec;
  }
  ligar(store);
  // Como na V2, a Infra aparece também no modo vitrine; o que é sensível (conexões) o servidor
  // já não manda com a tela bloqueada, e renderNetwork(null) limpa a tabela.
  return h("section", { class: "v3-infra", "aria-label": titulo }, ...secoes);
}

// NUC-20: nós (histórico e reinício de serviços), internet, armazenamento/backup e conexões da V2.
import { FONTES_INFRA, adotar } from "./infra-v2.js";

export default {
  id: "sondas",
  titulo: "Infra: nós, internet, armazenamento e conexões",
  fontes: FONTES_INFRA,
  montar(store) {
    return adotar(store, {
      id: this.id,
      titulo: this.titulo,
      seletores: [".panel--nodes", ".panel--internet", ".panel--storage", "#network-panel"],
    });
  },
};

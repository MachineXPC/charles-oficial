// NUC-20: os alertas ativos da V2 (Prometheus), sem regra nova (os "inteligentes" são a NUC-26).
import { FONTES_INFRA, adotar } from "./infra-v2.js";

export default {
  id: "alertas",
  titulo: "Alertas",
  fontes: FONTES_INFRA,
  montar(store) {
    return adotar(store, { id: this.id, titulo: this.titulo, seletores: [".panel--alerts"] });
  },
};

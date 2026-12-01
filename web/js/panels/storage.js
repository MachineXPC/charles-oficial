import { $, h } from "../dom.js";
import { ago, bytes, pct, severityClass } from "../format.js";

const BACKUP = {
  ok: { cls: "status-ok", icon: "✓", text: "Backup em dia" },
  stale: { cls: "status-warning", icon: "!", text: "Backup atrasado" },
  failed: { cls: "status-critical", icon: "✕", text: "Último backup falhou" },
  partial: { cls: "status-warning", icon: "!", text: "Backup parcial — faltou o banco do Core" },
  unknown: { cls: "status-unknown", icon: "?", text: "Sem informação de backup" },
};

export function renderStorage(data, thresholds) {
  const warn = thresholds?.disk_warning ?? 85;
  const crit = thresholds?.disk_critical ?? 95;
  const volumes = data.volumes.map((v) => {
    const used = v.size_bytes && v.available_bytes != null ? v.size_bytes - v.available_bytes : null;
    const fill = h("i", { class: "meter__fill", vars: { "--v": `${v.used_percent ?? 0}%` } });
    return h(
      "div",
      {
        class: `meter ${severityClass(v.used_percent, warn, crit)}`,
        "aria-label": `${v.name}: ${pct(v.used_percent)} usado`,
        title: `${v.node}:${v.mountpoint} — ${bytes(used)} de ${bytes(v.size_bytes)}`,
      },
      h("span", { class: "meter__name", text: v.name }),
      h("span", { class: "meter__bar" }, fill),
      h("span", {
        class: "meter__value",
        text: v.used_percent == null ? "sem dados" : `${pct(v.used_percent)} · ${bytes(v.size_bytes)}`,
      }),
    );
  });
  const box = $("volumes");
  box.classList.add("meters--wide");
  box.replaceChildren(...(volumes.length ? volumes : [h("p", { class: "empty", text: "Nenhum volume configurado." })]));

  const b = BACKUP[data.backup.state] ?? BACKUP.unknown;
  $("backup").replaceChildren(
    h("span", { class: `icon ${b.cls}`, "aria-hidden": "true", text: b.icon }),
    h("span", { text: b.text }),
    h("span", { class: "muted", text: data.backup.last_success_at ? `último sucesso ${ago(data.backup.last_success_at)}` : "" }),
  );

  $("drive").textContent = data.drive_configured ? "" : "Drive pessoal: ainda não configurado.";
}

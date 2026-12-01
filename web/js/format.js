const nf1 = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });
const timeFmt = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const shortTime = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit" });
const longDate = new Intl.DateTimeFormat("pt-BR", { weekday: "long", day: "numeric", month: "long" });

export const pct = (v) => (v == null ? "—" : `${Math.round(v)}%`);
export const celsius = (v) => (v == null ? "—" : `${Math.round(v)}°C`);

export function bytes(v) {
  if (v == null) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (Math.abs(v) >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${nf1.format(v)} ${units[i]}`;
}

export const rate = (v) => (v == null ? "—" : `${bytes(v)}/s`);

export function duration(seconds) {
  if (seconds == null) return "—";
  const s = Math.max(0, Math.floor(seconds));
  const d = Math.floor(s / 86400);
  const hrs = Math.floor((s % 86400) / 3600);
  const min = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${hrs}h`;
  if (hrs > 0) return `${hrs}h ${min}min`;
  return `${min}min`;
}

export function ago(iso) {
  if (!iso) return "—";
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000;
  if (seconds < 60) return "agora";
  if (seconds < 3600) return `há ${Math.floor(seconds / 60)} min`;
  if (seconds < 86400) return `há ${Math.floor(seconds / 3600)} h`;
  return `há ${Math.floor(seconds / 86400)} d`;
}

export const clock = (d = new Date()) => timeFmt.format(d);
export const hhmm = (d = new Date()) => shortTime.format(d);
export const dateLong = (d = new Date()) => {
  const text = longDate.format(d);
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const LEVEL = {
  ok: { label: "Nominal", icon: "✓", cls: "status-ok" },
  warning: { label: "Atenção", icon: "!", cls: "status-warning" },
  critical: { label: "Crítico", icon: "✕", cls: "status-critical" },
  unknown: { label: "Sem dados", icon: "?", cls: "status-unknown" },
};

export const SEVERITY = {
  critical: { label: "Crítico", icon: "✕", cls: "status-critical" },
  warning: { label: "Atenção", icon: "!", cls: "status-warning" },
  info: { label: "Info", icon: "i", cls: "status-unknown" },
};

export function severityClass(value, warn, crit) {
  if (value == null) return "";
  if (value >= crit) return "meter--critical";
  if (value >= warn) return "meter--warning";
  return "";
}

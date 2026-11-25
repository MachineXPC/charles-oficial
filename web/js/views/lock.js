import { api } from "../api.js";
import { $, h } from "../dom.js";
import { LEVEL, dateLong, hhmm } from "../format.js";

function message(text) {
  $("unlock-msg").textContent = text ?? "";
}

export function bindLock({ onUnlocked, onLogout }) {
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"];
  $("keypad").replaceChildren(
    ...keys.map((k) =>
      h("button", {
        class: "btn",
        type: k === "OK" ? "submit" : "button",
        "aria-label": k === "⌫" ? "Apagar" : k === "OK" ? "Desbloquear" : k,
        text: k,
        on:
          k === "OK"
            ? {}
            : {
                click: () => {
                  const input = $("unlock-secret");
                  input.value = k === "⌫" ? input.value.slice(0, -1) : input.value + k;
                  input.focus();
                },
              },
      }),
    ),
  );

  $("unlock-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const secret = $("unlock-secret").value;
    if (!secret) return;
    message("");
    try {
      await api("/api/v1/auth/unlock", { method: "POST", body: { secret } });
      $("unlock-secret").value = "";
      onUnlocked();
    } catch (err) {
      $("unlock-secret").value = "";
      message(err.message);
      if (err.status === 401 && err.message.includes("Sessão encerrada")) setTimeout(onLogout, 1500);
    }
  });

  $("lock-logout").addEventListener("click", onLogout);
}

export function prepareLock(me) {
  const pin = me.has_pin;
  $("unlock-label").textContent = pin ? "PIN" : "Senha";
  $("unlock-secret").setAttribute("inputmode", pin ? "numeric" : "text");
  $("keypad").hidden = !pin;
  $("unlock-form").querySelector(":scope > .btn--primary").hidden = pin;
  message("");
  tickLockClock();
  setTimeout(() => $("unlock-secret").focus(), 50);
}

export function tickLockClock() {
  const now = new Date();
  $("lock-clock").textContent = hhmm(now);
  $("lock-date").textContent = dateLong(now);
}

export function renderLockStatus(overview) {
  const level = LEVEL[overview.health.level] ?? LEVEL.unknown;
  const alerts = overview.alerts.length;
  $("lock-status").replaceChildren(
    h("span", { class: `tag ${level.cls}`, text: `Sistemas: ${level.label}` }),
    h("span", { class: "tag tag--plain", text: alerts ? `${alerts} alerta(s)` : "sem alertas" }),
  );
}

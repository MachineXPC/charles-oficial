import { api } from "../api.js";
import { $ } from "../dom.js";

let challenge = null;

function message(text) {
  $("login-msg").textContent = text ?? "";
}

function showStep(totp) {
  $("login-form").hidden = totp;
  $("totp-form").hidden = !totp;
  (totp ? $("totp-code") : $("login-user")).focus();
}

export function bindLogin(onSuccess) {
  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    message("");
    const username = $("login-user").value.trim();
    const password = $("login-pass").value;
    if (!username || !password) {
      message("Preencha usuário e senha.");
      return;
    }
    const button = e.submitter;
    button.disabled = true;
    try {
      const result = await api("/api/v1/auth/login", {
        method: "POST",
        body: { username, password, kiosk: $("login-kiosk").checked },
      });
      $("login-pass").value = "";
      if (result.status === "totp_required") {
        challenge = result.challenge;
        showStep(true);
        return;
      }
      onSuccess();
    } catch (err) {
      message(err.message);
    } finally {
      button.disabled = false;
    }
  });

  $("totp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    message("");
    const code = $("totp-code").value.trim();
    if (!/^\d{6}$/.test(code)) {
      message("O código tem 6 dígitos.");
      return;
    }
    try {
      await api("/api/v1/auth/totp", { method: "POST", body: { challenge, code } });
      challenge = null;
      $("totp-code").value = "";
      showStep(false);
      onSuccess();
    } catch (err) {
      $("totp-code").value = "";
      message(err.message);
      if (err.message.includes("Comece de novo")) showStep(false);
    }
  });

  $("totp-cancel").addEventListener("click", () => {
    challenge = null;
    message("");
    showStep(false);
  });
}

export function focusLogin() {
  showStep(false);
}

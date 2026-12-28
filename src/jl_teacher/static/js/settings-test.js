// Test of the provider on the settings page, with the values of the form.

import * as api from "./api.js";
import { el } from "./dom.js";
import { showFieldErrors } from "./form.js";
import { newId } from "./running.js";
import { t } from "./texts.js";

const LABELS = { ok: t("test.ok"), warning: t("test.warning"), error: t("test.error") };

/**
 * A button that tests the provider, and the results by function.
 * @param {() => Object} read - Returns the values of the form.
 * @param {Object<string, string>} names - The names of the functions.
 * @returns {HTMLElement} The element with both.
 */
export function connectionTest(read, names) {
  const status = el("p", { attrs: { role: "status" } });
  const results = el("ul", { className: "settings-checks" });
  let running = null;  // {id, controller}

  async function test() {
    running = { id: newId(), controller: new AbortController() };
    button.textContent = t("action.cancel");
    status.textContent = t("test.running");
    results.replaceChildren();
    try {
      const checks = await api.testConnection(read(), { id: running.id, signal: running.controller.signal });
      const failed = checks.filter((check) => check.status !== "ok");
      status.textContent = failed.length ? t("test.problems") : t("test.works");
      results.replaceChildren(...checks.map(({ function: name, status: result, messages }) => el("li", {}, [
        el("strong", { className: `check-${result}`, text: LABELS[result] }),
        ` ${names[name]}${messages.length ? `: ${messages.join(" ")}` : ""}`,
      ])));
      showFieldErrors(button.closest("form"), {});
    } catch (error) {
      status.textContent = running.controller.signal.aborted ? t("test.cancelled") : error.message;
      if (error.cause) showFieldErrors(button.closest("form"), error.cause);
    }
    running = null;
    button.textContent = t("test.start");
  }

  function cancel() {
    api.cancelRequest(running.id).catch(() => {});  // the server then sends no further requests to the provider
    running.controller.abort();
  }

  const button = el("button", {
    className: "button", text: t("test.start"), attrs: { type: "button" },
    on: { click: () => (running ? cancel() : test()) },
  });
  return el("div", { className: "settings-test" }, [
    button,
    el("p", { className: "hint", text: t("test.hint") }),
    status, results,
  ]);
}

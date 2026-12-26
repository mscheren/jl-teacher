// Test of the provider on the settings page, with the values of the form.

import * as api from "./api.js";
import { el } from "./dom.js";
import { showFieldErrors } from "./form.js";
import { newId } from "./running.js";

const LABELS = { ok: "OK", warning: "Warning", error: "Error" };

/**
 * A button that tests the provider, and the results by function.
 * @param {HTMLElement} root - Contains the fields.
 * @param {() => Object} read - Returns the values of the form.
 * @param {Object<string, string>} names - The names of the functions.
 */
export function connectionTest(root, read, names) {
  const status = el("p", { attrs: { role: "status" } });
  const results = el("ul", { className: "settings-checks" });
  let running = null;  // {id, controller}

  async function test() {
    running = { id: newId(), controller: new AbortController() };
    button.textContent = "Cancel";
    status.textContent = "Testing...";
    results.replaceChildren();
    try {
      const checks = await api.testConnection(read(), { id: running.id, signal: running.controller.signal });
      const failed = checks.filter((check) => check.status !== "ok");
      status.textContent = failed.length ? "The test found problems." : "The connection works.";
      results.replaceChildren(...checks.map((check) => el("li", {}, [
        el("strong", { className: `check-${check.status}`, text: LABELS[check.status] }),
        ` ${names[check.function]}${check.message ? `: ${check.message}` : ""}`,
      ])));
      showFieldErrors(root, {});
    } catch (error) {
      status.textContent = running.controller.signal.aborted ? "The test was cancelled." : error.message;
      if (error.cause) showFieldErrors(root, error.cause);
    }
    running = null;
    button.textContent = "Test connection";
  }

  function cancel() {
    api.cancelRequest(running.id).catch(() => {});  // the server then sends no further requests to the provider
    running.controller.abort();
  }

  const button = el("button", {
    className: "button", text: "Test connection", attrs: { type: "button" },
    on: { click: () => (running ? cancel() : test()) },
  });
  return el("div", { className: "settings-test" }, [
    button,
    el("p", {
      className: "hint",
      text: "Sends about 4 small requests to the providers, more if the model rejects a parameter. Nothing is saved.",
    }),
    status, results,
  ]);
}

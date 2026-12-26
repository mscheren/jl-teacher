// Settings page. Empty fields use the value from .env or the default.

import * as api from "./api.js";
import { $, el } from "./dom.js";
import { field, select, showFieldErrors } from "./form.js";
import { providerFields, readProvider } from "./settings-llm.js";

/** Show a message below the form. */
function report(text) {
  const status = $("settings-status");
  status.textContent = text;
  status.scrollIntoView({ block: "nearest" });
}

/**
 * Send a change and draw the new state. The form stays as it is if that fails.
 * @param {HTMLElement} root - Locked while the request runs.
 * @param {() => Promise<Object>} send - Resolves with the new state.
 * @param {(state: Object) => string} done - Returns the message for the new state.
 */
async function change(root, send, done) {
  root.inert = true;
  report("Saving...");
  try {
    const state = await send();
    draw(state);
    $("settings-area").querySelector("[type=submit]")?.focus();
    report(done(state));
  } catch (error) {
    root.inert = false;
    report(error.message);
    if (error.cause) showFieldErrors(root, error.cause);
  }
}

function reset(form) {
  if (!confirm("Remove the API keys and the settings of all providers that are stored in the app?")) return;
  change(form, api.resetSettings, () => "The stored settings were removed.");
}

function problemNode(problem) {
  const root = el("div", { className: "card" }, [
    el("p", { className: "form-error", text: `${problem} They are not used and cannot be changed.` }),
    el("p", {
      text: "Repair the file and start the app again, or start with empty settings. The file is then renamed.",
    }),
    el("button", {
      className: "button", text: "Start with empty settings", attrs: { type: "button" },
      on: { click: () => change(root, api.discardSettings, () => "The settings are empty now.") },
    }),
  ]);
  return root;
}

function introduction() {
  return el("p", {
    text: "The app needs an API key of a provider for language models. " +
      "Your texts and images are sent to this provider.",
  });
}

/** The result of saving. The app shortens an address that ends with the path of a function. */
function savedText(entered, { provider, providers }) {
  const used = providers[provider].llm.base_url;
  const isChanged = entered && used && entered.replace(/\/*$/, "/") !== used;
  return isChanged ? `Saved. The address was changed to ${used}` : "Saved.";
}

/** @param {Object} state - See SettingsState in services/settings_state.py. */
function draw(state) {
  if (state.problem) {
    $("settings-area").replaceChildren(problemNode(state.problem));
    return;
  }
  const { providers } = state;
  const isOpen = $("settings-area").querySelector("details")?.open ?? false;
  const selection = select("provider", Object.entries(providers).map(([id, { label }]) => [id, label]), state.provider);
  const read = () => ({ provider: selection.value, ...readProvider(form, providers[selection.value]) });
  const fields = () => providerFields(providers[selection.value], read, isOpen);
  const isReady = Object.values(providers).some(({ key_source: source, llm }) => source || llm.base_url);
  const provider = el("div", {}, [fields()]);
  selection.addEventListener("change", () => {
    provider.replaceChildren(fields());
    report("");
  });
  const form = el("form", { className: "card settings-form", attrs: { novalidate: "" }, on: {
    submit: (event) => {
      event.preventDefault();
      const update = read();
      change(form, () => api.saveSettings(update), (saved) => savedText(update.llm.base_url, saved));
    },
  } }, [
    isReady ? null : introduction(),
    field("Provider", selection),
    provider,
    el("div", { className: "settings-buttons" }, [
      el("button", { className: "button primary", text: "Save", attrs: { type: "submit" } }),
      el("button", { className: "button", text: "Reset", attrs: { type: "button" }, on: { click: () => reset(form) } }),
    ]),
  ]);
  $("settings-area").replaceChildren(form);
}

export const settingsPage = {
  title: "Settings",
  async open() {
    $("settings-status").textContent = "";
    $("settings-area").replaceChildren();
    try {
      draw(await api.getSettings());
    } catch (error) {
      report(error.message);
    }
  },
};

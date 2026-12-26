// Settings page: API key, models and reasoning effort. Empty fields use the value from .env or the default.

import * as api from "./api.js";
import { $, el } from "./dom.js";
import { field, select, showFieldErrors, textInput } from "./form.js";

const KEY_PAGE = "https://aistudio.google.com/apikey";
const SOURCES = { env: "from .env", default: "default" };
const FUNCTIONS = {
  recognition: "Recognition of images",
  chat: "Questions in the chat",
  correction: "Text correction",
  conversation: "Conversation partner",
};
const EFFORTS = { "": "Off (for models that reject it)", low: "Low", medium: "Medium", high: "High" };
const UNSET = "unset";  // an empty effort is a value of its own

const fallbackText = ({ value, source }, names = {}) => `${names[value] ?? value} (${SOURCES[source]})`;

/** Show a message below the form. */
function report(text) {
  const status = $("settings-status");
  status.textContent = text;
  status.scrollIntoView({ block: "nearest" });
}

/** What applies if the model for all functions is empty. */
function commonFallback(fallback) {
  const models = Object.values(fallback).map(({ model }) => model);
  return models.every(({ value }) => value === models[0].value) ? fallbackText(models[0]) : "Different per function";
}

function keyField({ has_key: hasKey, key_source: source }) {
  const states = { ui: "Stored. Enter another key to replace it.", env: "Set in .env. Enter a key to use another one." };
  const input = textInput("api_key", "", hasKey ? "Key is set" : "", { type: "password", autocomplete: "new-password" });
  return field("API key", input, states[source] ?? "No key is set.");
}

function functionFields(name, { llm, fallback }) {
  const { model, effort } = llm[name];
  const efforts = [[UNSET, fallbackText(fallback[name].effort, EFFORTS)], ...Object.entries(EFFORTS)];
  const placeholder = llm.model ?? fallbackText(fallback[name].model);
  return el("fieldset", { className: "settings-function" }, [
    el("legend", { text: FUNCTIONS[name] }),
    field("Model", textInput(`llm.${name}.model`, model ?? "", placeholder)),
    field("Reasoning effort", select(`llm.${name}.effort`, efforts, effort ?? UNSET)),
  ]);
}

/** The values of the form as in the API. Empty fields are not stored. */
function readForm(form) {
  const value = (name) => form.elements.namedItem(name).value.trim();
  const effort = (name) => (value(name) === UNSET ? null : value(name));
  const functions = Object.keys(FUNCTIONS).map((name) => [
    name, { model: value(`llm.${name}.model`) || null, effort: effort(`llm.${name}.effort`) },
  ]);
  return { api_key: value("api_key") || null, llm: { model: value("llm.model") || null, ...Object.fromEntries(functions) } };
}

/**
 * Send a change and draw the new state. The form stays as it is if that fails.
 * @param {HTMLElement} root - Locked while the request runs.
 * @param {() => Promise<Object>} send - Resolves with the new state.
 * @param {string} done - The message afterwards.
 */
async function change(root, send, done) {
  root.inert = true;
  report("Saving...");
  try {
    draw(await send());
    $("settings-area").querySelector("[type=submit]")?.focus();
    report(done);
  } catch (error) {
    root.inert = false;
    report(error.message);
    if (error.cause) showFieldErrors(root, error.cause);
  }
}

function reset(form) {
  if (!confirm("Remove the API key and the settings that are stored in the app?")) return;
  change(form, () => api.saveSettings({ api_key: "", llm: null }), "The stored settings were removed.");
}

function problemNode(problem) {
  const root = el("div", { className: "card" }, [
    el("p", { className: "form-error", text: `${problem} They are not used and cannot be changed.` }),
    el("p", { text: "Repair the file and start the app again, or start with empty settings. The file is then renamed." }),
    el("button", {
      className: "button", text: "Start with empty settings", attrs: { type: "button" },
      on: { click: () => change(root, api.discardSettings, "The settings are empty now.") },
    }),
  ]);
  return root;
}

function introduction() {
  return el("p", {}, [
    "The app needs an API key for Google Gemini. You can create one for free at ",
    el("a", { text: "Google AI Studio", attrs: { href: KEY_PAGE, target: "_blank", rel: "noopener" } }),
    ". Your texts, images and recordings are sent to Google with this key.",
  ]);
}

/** @param {Object} state - See SettingsState in services/settings.py. */
function draw(state) {
  if (state.problem) {
    $("settings-area").replaceChildren(problemNode(state.problem));
    return;
  }
  const { llm, fallback } = state;
  const isAdvanced = Object.keys(FUNCTIONS).some((name) => llm[name].model !== null || llm[name].effort !== null);
  const isOpen = $("settings-area").querySelector("details")?.open ?? isAdvanced;
  const form = el("form", { className: "card settings-form", attrs: { novalidate: "" }, on: {
    submit: (event) => {
      event.preventDefault();
      change(form, () => api.saveSettings(readForm(form)), "Saved.");
    },
  } }, [
    state.has_key ? null : introduction(),
    el("p", { text: "Provider: Google Gemini" }),
    keyField(state),
    field("Model", textInput("llm.model", llm.model ?? "", commonFallback(fallback)), "Used for all functions."),
    el("details", { attrs: isOpen ? { open: "" } : {} }, [
      el("summary", { text: "Advanced" }),
      el("p", { className: "hint", text: "A model that is set here is used instead of the one for all functions." }),
      ...Object.keys(FUNCTIONS).map((name) => functionFields(name, state)),
    ]),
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

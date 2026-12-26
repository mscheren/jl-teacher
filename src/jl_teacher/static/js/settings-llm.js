// Form for the provider of the language model: address, API key, models and reasoning effort.

import * as api from "./api.js";
import { el } from "./dom.js";
import { field, select, showFieldErrors, textInput } from "./form.js";
import { connectionTest } from "./settings-test.js";

const SOURCES = { env: "from .env", default: "default" };
const FUNCTIONS = {
  recognition: "Recognition of images",
  chat: "Questions in the chat",
  correction: "Text correction",
  conversation: "Conversation partner",
};
const EFFORTS = { "": "Off (for models that reject it)", low: "Low", medium: "Medium", high: "High" };
const UNSET = "unset";  // an empty effort is a value of its own
const MODEL_LIST = "model-list";

const fallbackText = ({ value, source }, names = {}) => (value ? `${names[value] ?? value} (${SOURCES[source]})` : "");
const effortText = (fallback) => `${EFFORTS[fallback.value]} (${SOURCES[fallback.source]})`;
const modelInput = (name, value, placeholder) => textInput(name, value, placeholder, { list: MODEL_LIST });
const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");

/** What applies if the model for all functions is empty. */
function commonFallback(fallback) {
  const models = Object.values(fallback).map(({ model }) => model);
  return models.every(({ value }) => value === models[0].value) ? fallbackText(models[0]) : "Different per function";
}

/** The values of the placeholders in an address, null if it does not fit the template. */
function placeholderValues(template, names, url) {
  const pattern = names.reduce((text, name) => text.replace(escaped(`{${name}}`), "([^/.]+)"), escaped(template));
  return new RegExp(`^${pattern}$`).exec(url)?.slice(1) ?? null;
}

/** The address, with an own input per placeholder that fills it in. */
function addressFields({ template, placeholders, llm, base_url: fallback }) {
  const names = Object.keys(placeholders);
  const url = llm.base_url ?? (fallback || template);
  const address = textInput("llm.base_url", url, "https://", { inputmode: "url" });
  const values = placeholderValues(template, names, url) ?? [];
  const inputs = names.map((name, index) => {
    const value = values[index] === `{${name}}` ? "" : values[index] ?? "";
    return textInput(`placeholder.${name}`, value);
  });
  const fill = () => {
    address.value = names.reduce(
      (text, name, index) => text.replace(`{${name}}`, inputs[index].value.trim() || `{${name}}`), template,
    );
  };
  for (const input of inputs) input.addEventListener("input", fill);
  return [...names.map((name, index) => field(placeholders[name], inputs[index])), field("Address", address)];
}

function keyField({ key_source: source, is_key_required: isRequired, key_page: page }) {
  const states = {
    ui: "Stored. Enter another key to replace it.",
    env: "Set in .env. Enter a key to use another one.",
  };
  const attrs = { type: "password", autocomplete: "new-password" };
  const input = textInput("api_key", "", source ? "Key is set" : "", attrs);
  const link = el("a", { text: "Create a key", attrs: { href: page, target: "_blank", rel: "noopener" } });
  return el("div", {}, [
    field("API key", input, states[source] ?? (isRequired ? "No key is set." : "No key is set. It is optional.")),
    page && !source ? el("p", { className: "hint" }, [link]) : null,
  ]);
}

function functionFields(name, { llm, fallback }) {
  const { model, effort } = llm[name];
  const efforts = [[UNSET, effortText(fallback[name].effort)], ...Object.entries(EFFORTS)];
  const placeholder = llm.model ?? fallbackText(fallback[name].model);
  return el("fieldset", { className: "settings-function" }, [
    el("legend", { text: FUNCTIONS[name] }),
    field("Model", modelInput(`llm.${name}.model`, model ?? "", placeholder)),
    field("Reasoning effort", select(`llm.${name}.effort`, efforts, effort ?? UNSET)),
  ]);
}

/** A button that suggests the models of the provider in the model fields. */
function modelListButton(root, read) {
  const status = el("p", { className: "hint", attrs: { role: "status" } });
  const load = async () => {
    button.disabled = true;
    status.textContent = "Loading...";
    try {
      const models = await api.listModels(read());
      const options = models.map((id) => el("option", { attrs: { value: id } }));
      root.querySelector(`#${MODEL_LIST}`).replaceChildren(...options);
      status.textContent = `${models.length} models. They are suggested when you type in a model field.`;
      showFieldErrors(root, {});
    } catch (error) {
      status.textContent = error.message;
      if (error.cause) showFieldErrors(root, error.cause);
    }
    button.disabled = false;
  };
  const button = el("button", {
    className: "button", text: "Load available models", attrs: { type: "button" }, on: { click: load },
  });
  return el("div", { className: "settings-models" }, [button, status]);
}

/**
 * The fields for a provider.
 * @param {Object} state - See ProviderState in services/settings_state.py.
 * @param {() => Object} read - Returns the values of the form.
 * @param {boolean} isOpen - Show the settings per function.
 */
export function providerFields(state, read, isOpen) {
  const { llm, fallback } = state;
  const isAdvanced = Object.keys(FUNCTIONS).some((name) => llm[name].model !== null || llm[name].effort !== null);
  const root = el("div", { className: "settings-provider" });
  root.append(
    ...state.notes.map((text) => el("p", { className: "hint", text })),
    ...addressFields(state),
    keyField(state),
    field("Model", modelInput("llm.model", llm.model ?? "", commonFallback(fallback)), "Used for all functions."),
    el("datalist", { attrs: { id: MODEL_LIST } }),
    ...(state.lists_models ? [modelListButton(root, read)] : []),
    el("details", { attrs: isOpen || isAdvanced ? { open: "" } : {} }, [
      el("summary", { text: "Advanced" }),
      el("p", { className: "hint", text: "A model that is set here is used instead of the one for all functions." }),
      ...Object.keys(FUNCTIONS).map((name) => functionFields(name, state)),
    ]),
    connectionTest(root, read, FUNCTIONS),
  );
  return root;
}

/** The values of the form as in the API. Empty fields and an unchanged address are not stored. */
export function readProvider(form, { base_url: fallback }) {
  const value = (name) => form.elements.namedItem(name).value.trim();
  const effort = (name) => (value(name) === UNSET ? null : value(name));
  const functions = Object.keys(FUNCTIONS).map((name) => [
    name, { model: value(`llm.${name}.model`) || null, effort: effort(`llm.${name}.effort`) },
  ]);
  const url = value("llm.base_url");
  return {
    api_key: value("api_key") || null,
    llm: {
      base_url: url === fallback ? null : url || null,
      model: value("llm.model") || null,
      ...Object.fromEntries(functions),
    },
  };
}

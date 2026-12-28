// Form for the provider of the language model: address, API key, models and reasoning effort.

import * as api from "./api.js";
import { el } from "./dom.js";
import { field, select, showFieldErrors, textInput } from "./form.js";
import { keyField } from "./settings-key.js";
import { t } from "./texts.js";

/** @type {Object<string, string>} */
export const FUNCTION_NAMES = {
  recognition: t("settings.function_recognition"),
  chat: t("settings.function_chat"),
  correction: t("settings.function_correction"),
  conversation: t("settings.function_conversation"),
  focus: t("settings.function_focus"),
};
const EFFORTS = {
  "": t("settings.effort_off"),
  low: t("settings.effort_low"), medium: t("settings.effort_medium"), high: t("settings.effort_high"),
};
const UNSET = "unset";  // an empty effort is a value of its own
const MODEL_LIST = "model-list";
const LIKE_CHAT = t("settings.like_chat");

/**
 * A value that applies if a field is empty, with its source.
 * @param {string} value - The value.
 * @param {string} source - "env" or "default".
 * @returns {string} The text for the placeholder.
 */
export const sourceText = (value, source) => (
  source === "env" ? t("settings.from_env", { value }) : t("settings.from_default", { value })
);
const modelText = ({ value, source }) => (value ? sourceText(value, source) : "");
const modelInput = (name, value, placeholder) => textInput(name, value, placeholder, { list: MODEL_LIST });
const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");

/** What applies if the model for all functions is empty. */
function commonFallback(fallback) {
  const models = Object.values(fallback).map(({ model }) => model);
  return models.every(({ value }) => value === models[0].value) ? modelText(models[0]) : t("settings.different");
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
  return [
    ...names.map((name, index) => field(placeholders[name], inputs[index])), field(t("settings.address"), address),
  ];
}

function functionFields(name, { llm, fallback }) {
  const { model, effort } = llm[name];
  const isLikeChat = name === "focus";
  const { value, source } = fallback[name].effort;
  const unset = isLikeChat ? LIKE_CHAT : sourceText(EFFORTS[value], source);
  const efforts = [[UNSET, unset], ...Object.entries(EFFORTS)];
  const placeholder = isLikeChat ? LIKE_CHAT : llm.model ?? modelText(fallback[name].model);
  return el("fieldset", { className: "settings-function" }, [
    el("legend", { text: FUNCTION_NAMES[name] }),
    field(t("settings.model"), modelInput(`llm.${name}.model`, model ?? "", placeholder)),
    field(t("settings.effort"), select(`llm.${name}.effort`, efforts, effort ?? UNSET)),
  ]);
}

/** A button that suggests the models of the provider in the model fields. */
function modelListButton(root, read) {
  const status = el("p", { className: "hint", attrs: { role: "status" } });
  const load = async () => {
    button.disabled = true;
    status.textContent = t("settings.loading");
    try {
      const models = await api.listModels(read());
      const options = models.map((id) => el("option", { attrs: { value: id } }));
      root.querySelector(`#${MODEL_LIST}`).replaceChildren(...options);
      status.textContent = t("settings.models", { count: models.length });
      showFieldErrors(button.closest("form"), {});
    } catch (error) {
      status.textContent = error.message;
      if (error.cause) showFieldErrors(button.closest("form"), error.cause);
    }
    button.disabled = false;
  };
  const button = el("button", {
    className: "button", text: t("settings.load_models"), attrs: { type: "button" }, on: { click: load },
  });
  return el("div", { className: "settings-models" }, [button, status]);
}

/**
 * The fields for a provider.
 * @param {Object} state - See ProviderState in services/settings_state.py.
 * @param {() => Object} read - Returns the values of the form.
 * @param {boolean} isOpen - Show the settings per function.
 * @returns {HTMLElement} The section.
 */
export function providerFields(state, read, isOpen) {
  const { llm, fallback } = state;
  const isAdvanced = Object.keys(fallback).some((name) => llm[name].model !== null || llm[name].effort !== null);
  const root = el("div", { className: "settings-provider" });
  root.append(
    ...state.notes.map((text) => el("p", { className: "hint", text })),
    ...addressFields(state),
    keyField("api_key", t("settings.key"), state),
    field(t("settings.model"), modelInput("llm.model", llm.model ?? "", commonFallback(fallback)),
      t("settings.model_hint")),
    el("datalist", { attrs: { id: MODEL_LIST } }),
    ...(state.lists_models ? [modelListButton(root, read)] : []),
    el("details", { attrs: isOpen || isAdvanced ? { open: "" } : {} }, [
      el("summary", { text: t("settings.advanced") }),
      el("p", { className: "hint", text: t("settings.advanced_hint") }),
      ...Object.keys(fallback).map((name) => functionFields(name, state)),
    ]),
  );
  return root;
}

/**
 * The values of the form as in the API. Empty fields and an unchanged address are not stored.
 * @param {Object} form - The form element.
 * @param {Object} state - The ProviderState of the selected provider.
 * @returns {Object} The values `llm` and `api_key` of SettingsUpdate.
 */
export function readProvider(form, { base_url: defaultUrl, fallback }) {
  const value = (name) => form.elements.namedItem(name).value.trim();
  const effort = (name) => (value(name) === UNSET ? null : value(name));
  const functions = Object.keys(fallback).map((name) => [
    name, { model: value(`llm.${name}.model`) || null, effort: effort(`llm.${name}.effort`) },
  ]);
  const url = value("llm.base_url");
  return {
    api_key: value("api_key") || null,
    llm: {
      base_url: url === defaultUrl ? null : url || null,
      model: value("llm.model") || null,
      ...Object.fromEntries(functions),
    },
  };
}

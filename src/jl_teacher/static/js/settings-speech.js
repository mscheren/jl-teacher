// Fields for speech to text on the settings page.

import { el } from "./dom.js";
import { field, select, textInput } from "./form.js";
import { keyField } from "./settings-key.js";
import { sourceText } from "./settings-llm.js";
import { t } from "./texts.js";

const AUTOMATIC = "";

function hostOf(address) {
  try {
    return new URL(address).host;
  } catch {
    return null;
  }
}

/** The name of a field, as in the error messages of the API. */
const fieldName = (service, name) => `speech.services.${service}.${name}`;

/** The fields of a service. The key is only asked for if the language model does not use the same host. */
function serviceFields(service, state, llmAddress) {
  const { stored, base_url: fallback, model } = state;
  const address = textInput(
    fieldName(service, "base_url"), stored.base_url ?? fallback, "https://", { inputmode: "url" },
  );
  const key = keyField("speech_api_key", t("recording.key"), state);
  const common = el("p", { className: "hint", text: t("recording.common_key") });
  const drawKey = () => {
    const isCommon = hostOf(address.value) === hostOf(llmAddress.value);
    key.hidden = isCommon;
    common.hidden = !isCommon;
  };
  for (const input of [address, llmAddress]) input.addEventListener("input", drawKey);
  drawKey();
  const placeholder = sourceText(model.value, model.source);
  return [
    el("p", { className: "hint", text: state.note }),
    field(t("recording.address"), address), key, common,
    field(t("recording.model"), textInput(fieldName(service, "model"), stored.model ?? "", placeholder)),
  ];
}

/**
 * The section for speech to text.
 * @param {Object} speech - See SpeechState in services/settings_state.py.
 * @param {string} automatic - The service without a choice: the one of .env, or the one that fits the provider.
 * @param {string} chosen - The selected service, empty for the automatic one.
 * @param {HTMLInputElement} llmAddress - The field with the address of the language model.
 * @returns {HTMLElement} The section.
 */
export function speechFields(speech, automatic, chosen, llmAddress) {
  const names = { off: t("recording.off") };
  for (const [id, { label }] of Object.entries(speech.services)) names[id] = label;
  const options = [[AUTOMATIC, t("recording.automatic", { name: names[automatic] })], ...Object.entries(names)];
  const selection = select("speech.service", options, chosen);
  const fields = el("div", { className: "settings-provider" });
  const draw = () => {
    const service = selection.value || automatic;
    fields.replaceChildren(...(service === "off"
      ? [el("p", { className: "hint", text: t("recording.hidden") })]
      : serviceFields(service, speech.services[service], llmAddress)));
  };
  selection.addEventListener("change", draw);
  draw();
  return el("fieldset", { className: "settings-section" }, [
    el("legend", { text: t("recording.title") }), field(t("recording.service"), selection), fields,
  ]);
}

/**
 * The values of the section as in the API. The values of the other services are kept.
 * @param {Object} form - The form element.
 * @param {Object} speech - The present SpeechState.
 * @param {string} automatic - As for `speechFields`.
 * @returns {Object} The values `speech` and `speech_api_key` of SettingsUpdate.
 */
export function readSpeech(form, { services }, automatic) {
  const input = (name) => form.elements.namedItem(name);
  const choice = input("speech.service").value;
  const service = choice || automatic;
  const values = Object.fromEntries(Object.entries(services).map(([id, { stored }]) => [id, stored]));
  if (service === "off") return { speech: { service: choice || null, services: values }, speech_api_key: null };
  const address = input(fieldName(service, "base_url")).value.trim();
  values[service] = {
    base_url: address === services[service].base_url ? null : address || null,
    model: input(fieldName(service, "model")).value.trim() || null,
  };
  const key = input("speech_api_key");
  return {
    speech: { service: choice || null, services: values },
    speech_api_key: key.closest("[hidden]") ? null : key.value.trim() || null,
  };
}

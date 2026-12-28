// Voice of the conversation partner. The learner's own lines are spoken by the other voice.

import { $, all } from "./dom.js";
import { playButton } from "./player.js";
import { loadChoice, saveChoice } from "./storage.js";
import { t } from "./texts.js";

const STORAGE_KEY = "jl-teacher-voice";
const select = () => $("voice-select");
/** @returns {Iterable<any>} */
const radios = () => all("input[name=voice]");
const voiceIds = () => Array.from(radios(), (radio) => radio.value);

function setVoice(id) {
  select().value = id;
  for (const radio of radios()) radio.checked = radio.value === id;
}

function choose(id) {
  setVoice(id);
  saveChoice(STORAGE_KEY, id);
}

/**
 * The voice that speaks a message.
 * @param {string} role - `user` or `assistant`.
 * @returns {string} The id of the voice.
 */
export function voiceFor(role) {
  const partner = select().value;
  return role === "assistant" ? partner : voiceIds().find((id) => id !== partner) ?? partner;
}

/** Wire up the voice choice of the start page and the one in the conversation. */
export function initVoices() {
  const stored = loadChoice(STORAGE_KEY);
  setVoice(voiceIds().includes(stored) ? stored : voiceIds()[0]);
  select().addEventListener("change", () => choose(select().value));
  for (const radio of radios()) {
    radio.addEventListener("change", () => choose(radio.value));
    const label = t("voice.sample", { name: radio.dataset.name });
    const button = playButton(`sample-${radio.value}`, label, () => `/api/voices/${radio.value}/sample`);
    radio.closest(".voice-option").append(button);
  }
}

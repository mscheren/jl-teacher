// Voice of the conversation partner, kept in localStorage. The learner's own lines are spoken by the other voice.

import { playButton } from "./player.js";

const STORAGE_KEY = "jl-teacher-voice";
const select = () => document.getElementById("voice-select");
const voiceIds = () => Array.from(select().options, (option) => option.value);

function stored() {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;  // storage blocked: the first voice
  }
}

function setVoice(id) {
  select().value = id;
  for (const radio of document.querySelectorAll("input[name=voice]")) radio.checked = radio.value === id;
}

function choose(id) {
  setVoice(id);
  try {
    localStorage.setItem(STORAGE_KEY, id);
  } catch {
    // storage blocked: the choice only lasts until the page is reloaded
  }
}

/** The voice that speaks a message. */
export function voiceFor(role) {
  const partner = select().value;
  return role === "assistant" ? partner : voiceIds().find((id) => id !== partner) ?? partner;
}

/** Wire up the voice choice of the start page and the one in the conversation. */
export function initVoices() {
  setVoice(voiceIds().includes(stored()) ? stored() : voiceIds()[0]);
  select().addEventListener("change", () => choose(select().value));
  for (const radio of document.querySelectorAll("input[name=voice]")) {
    radio.addEventListener("change", () => choose(radio.value));
    const label = `Play a sample of ${radio.dataset.name}`;
    const button = playButton(`sample-${radio.value}`, label, () => `/api/voices/${radio.value}/sample`);
    radio.closest(".voice-option").append(button);
  }
}

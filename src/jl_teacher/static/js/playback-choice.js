// When the answers of the conversation partner are played by themselves.

import { all } from "./dom.js";
import { loadChoice, saveChoice } from "./storage.js";
import { hasVoiceInput, onVoiceSetting } from "./voice-setting.js";

const STORAGE_KEY = "jl-teacher-playback";
const VALUES = ["always", "spoken", "button"];
const DEFAULT = "spoken";

let value = DEFAULT;  // also while it is not shown, because voice input is switched off

/** @returns {NodeListOf<HTMLSelectElement>} The same choice on the start page and in the conversation. */
const selects = () => /** @type {any} */ (all(".playback-choice select"));

function draw() {
  for (const select of selects()) {
    /** @type {HTMLOptionElement} */ (select.querySelector("[value=spoken]")).hidden = !hasVoiceInput();
    select.value = value === "spoken" && !hasVoiceInput() ? "button" : value;  // has the same effect without a voice
  }
}

function setValue(choice) {
  value = choice;
  draw();
}

/**
 * Whether to play an answer without a click on its button.
 * @param {boolean} isSpoken - At least a part of the message before it was spoken.
 * @returns {boolean} The choice of the user for this case.
 */
export const isPlayed = (isSpoken) => value === "always" || (value === "spoken" && isSpoken);

/** Wire up the choice. */
export function initPlaybackChoice() {
  const stored = loadChoice(STORAGE_KEY);
  setValue(VALUES.includes(stored) ? stored : DEFAULT);
  onVoiceSetting(draw);
  for (const select of selects()) {
    select.addEventListener("change", () => {
      setValue(select.value);
      saveChoice(STORAGE_KEY, value);
    });
  }
}

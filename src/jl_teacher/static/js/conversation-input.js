// Input of the conversation, by voice (default) or text. data-states names the states in which a part is visible:
//   voice    the voice bar, see voice-bar.js
//   confirm  recognized text that can be changed before it is sent
//   text     input by keyboard
//   kept     input by keyboard next to a recording that was not recognized

import { inputHint, submitOnEnter } from "./composer.js";
import { isTouch } from "./device.js";
import { $, all } from "./dom.js";
import { loadDraft, saveDraft } from "./drafts.js";
import { loadChoice, saveChoice } from "./storage.js";
import { t } from "./texts.js";
import { createVoiceBar } from "./voice-bar.js";
import { hasVoiceInput, onVoiceSetting } from "./voice-setting.js";

const MODE_KEY = "jl-teacher-input";
const AUTO_SEND_KEY = "jl-teacher-auto-send";

let onSend = null;  // see initInput()
let mode = "voice";  // or "text"
let voiceBar = null;
let isSpoken = false;  // at least a part of the text, until the input is left, sent or emptied
let draft = null;  // key of the shown text, see drafts.js

function currentState() {
  if (!hasVoiceInput()) return "text";
  if (voiceBar.state() === "kept") return "kept";
  if (voiceBar.state() !== "idle") return "voice";
  if (mode === "text") return "text";
  return $("conversation-text").value.trim() ? "confirm" : "voice";
}

function draw() {
  const state = currentState();
  for (const part of all("[data-states]", $("conversation-form"))) {
    part.hidden = !part.dataset.states.split(" ").includes(state);
  }
  if (!hasVoiceInput()) $("use-voice").hidden = true;
}

/**
 * Focus the main control with a mouse and keyboard, unless the user is busy elsewhere on the page.
 * @param {boolean} [force] - Also if another element has the focus.
 */
export function focusInput(force = false) {
  const { activeElement } = document;
  const isFree = activeElement === document.body || $("conversation-form").contains(activeElement);
  if (isTouch() || !(force || isFree)) return;
  const state = currentState();
  if (state === "voice" || (state === "kept" && !force)) voiceBar.focus();
  else $("conversation-text").focus();
}

function setText(text) {
  $("conversation-text").value = text;
  saveDraft(draft, text);
  draw();
}

function setMode(value) {
  mode = value;
  saveChoice(MODE_KEY, value);
  draw();
}

function takeText(text, isRetry) {
  const written = isRetry ? inputText() : "";  // otherwise the user wanted to replace it
  setText([written, text].filter(Boolean).join("\n"));
  isSpoken = true;
  if ($("auto-send").checked && !written) onSend(text, isSpoken);
  else focusInput();
}

/** The text that was not sent. */
export const inputText = () => $("conversation-text").value;

/**
 * Replace the text in the input, so that the user can change it. It is not sent, also with "Send automatically".
 * @param {string} text - The text.
 */
export function fillInput(text) {
  setText(text);
  isSpoken = false;
  focusInput(true);
}

/** Empty the input after its text was taken over. */
export function clearInput() {
  setText("");
  isSpoken = false;
}

/** True while speech is recorded or recognized. */
export const isListening = () => !["idle", "kept"].includes(voiceBar.state());

const isRecordingKept = () => hasVoiceInput() && voiceBar.state() === "kept";

/** True if there is a text or a recording that was not sent. */
export const hasInput = () => isListening() || isRecordingKept() || inputText().trim() !== "";

/** Hide the input and drop a running recording. A text stays until the input is shown again. */
export function hideInput() {
  $("conversation-form").hidden = true;
  voiceBar.cancel();
}

/** Empty the input when it is left, also drop a running recording. The text stays as a draft. */
export function resetInput() {
  voiceBar.cancel();
  draft = null;
  clearInput();
}

/**
 * Return a text that could not be sent, in front of what was typed in the meantime.
 * @param {string} text - The text.
 * @param {boolean} wasSpoken - At least a part of it was spoken.
 */
export function returnText(text, wasSpoken) {
  setText([text, inputText()].filter(Boolean).join("\n"));
  isSpoken ||= wasSpoken;
}

/**
 * Show the input in an element, in the conversation above its end.
 * @param {HTMLElement} container - The element.
 * @param {boolean} isBusy - The partner is answering, so nothing can be sent.
 * @param {string} key - The key of the draft to show, see drafts.js.
 */
export function placeInput(container, isBusy, key) {
  if (key !== draft) {
    draft = key;
    setText(loadDraft(key));
    voiceBar.setPlace(`voice-${key}`);
  }
  const form = $("conversation-form");
  const moved = form.parentElement !== container;
  if (moved) container.insertBefore(form, container.querySelector(":scope > .conversation-end"));
  form.hidden = false;
  voiceBar.setBusy(isBusy ? t("conversation.waiting") : null);
  $("record-again").disabled = $("conversation-send").hidden = isBusy;
  $("conversation-cancel").hidden = !isBusy;
  draw();
  focusInput(moved);
}

/**
 * Wire up the input.
 * @param {(text: string, isSpoken: boolean) => void} send - Takes the text and calls clearInput() if it was accepted.
 * @param {() => void} cancel - Cancel the answer that the user is waiting for.
 * @param {() => void} onListening - `isListening` may have changed.
 */
export function initInput(send, cancel, onListening) {
  onSend = send;
  mode = loadChoice(MODE_KEY) === "text" ? "text" : "voice";
  voiceBar = createVoiceBar({
    onState: () => { draw(); focusInput(); onListening(); },
    onText: takeText,
    onCancelBusy: cancel,
    idleStart: [$("use-text")],
    idleEnd: [$("auto-send").closest("label")],
  });
  $("conversation-voice").append(voiceBar.element);
  const text = $("conversation-text");
  const submit = () => onSend(text.value, isSpoken);
  text.placeholder = inputHint(t("conversation.input_example"));
  submitOnEnter(text, submit);
  text.addEventListener("input", () => {
    saveDraft(draft, text.value);
    if (!text.value) isSpoken = false;
  });
  $("conversation-form").addEventListener("submit", (event) => { event.preventDefault(); submit(); });
  $("record-again").addEventListener("click", voiceBar.listen);
  $("conversation-cancel").addEventListener("click", cancel);
  $("use-text").addEventListener("click", () => { setMode("text"); text.focus(); });
  $("use-voice").addEventListener("click", () => { setMode("voice"); focusInput(); });
  $("auto-send").checked = loadChoice(AUTO_SEND_KEY) === "on";
  $("auto-send").addEventListener("change", (event) => saveChoice(AUTO_SEND_KEY, event.target.checked ? "on" : null));
  onVoiceSetting(draw);
  draw();
}

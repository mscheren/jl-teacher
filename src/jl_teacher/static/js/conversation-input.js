// Input of the conversation, by voice (default) or text. data-states names the states in which a part is visible:
//   voice        ready to record
//   starting     waiting for the microphone, e.g. while the browser asks for the permission
//   recording    until the button is pressed again
//   recognizing  waiting for the recognized text
//   confirm      recognized text that can be changed before it is sent
//   text         input by keyboard

import { transcribe } from "./api.js";
import { inputHint, submitOnEnter } from "./composer.js";
import { isTouch } from "./device.js";
import { showError } from "./dom.js";
import { setAudioEnabled, stopAudio } from "./player.js";
import { MAX_SECONDS, startRecording } from "./recorder.js";
import { loadChoice, saveChoice } from "./storage.js";

const MODE_KEY = "jl-teacher-input";
const AUTO_SEND_KEY = "jl-teacher-auto-send";
const $ = (id) => document.getElementById(id);

let onSend = null;  // see initInput()
let mode = "voice";  // or "text"
let state = "voice";
let busy = false;  // the partner is answering
let recording = null;  // see recorder.js
let attempt = 0;  // number of the current recording, changed by cancelling so that late results are ignored
let timer = null;

const press = () => (isTouch() ? "Tap" : "Click");
const formatTime = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

function idleState() {
  if (mode === "text") return "text";
  return $("conversation-text").value.trim() ? "confirm" : "voice";
}

function statusText() {
  if (state === "starting") return "Starting the microphone...";
  if (state === "recording") return `${press()} to stop`;
  if (state === "recognizing") return "Recognizing speech...";
  return busy ? "Waiting for the answer..." : `${press()} to speak`;
}

function drawState() {
  const form = $("conversation-form");
  const button = $("voice-button");
  const label = state === "recording" ? "Stop recording" : "Speak";
  form.dataset.input = state;
  for (const part of form.querySelectorAll("[data-states]")) {
    part.hidden = !part.dataset.states.split(" ").includes(state);
  }
  button.title = label;
  button.setAttribute("aria-label", label);
  button.disabled = busy || state === "starting" || state === "recognizing";
  $("record-again").disabled = $("conversation-send").disabled = busy;
  $("voice-status").textContent = statusText();
  setAudioEnabled(state !== "starting" && state !== "recording");  // playback would be recorded
}

function setState(value) {
  state = value;
  drawState();
}

/** Focus the main control with a mouse and keyboard, unless the user is busy elsewhere on the page. */
export function focusInput(force = false) {
  const { activeElement } = document;
  const isFree = activeElement === document.body || $("conversation-form").contains(activeElement);
  if (isTouch() || !(force || isFree)) return;
  (state === "text" || state === "confirm" ? $("conversation-text") : $("voice-button")).focus();
}

function startTimer() {
  const start = performance.now();
  const draw = () => {
    $("recording-time").textContent = `${formatTime((performance.now() - start) / 1000)} / ${formatTime(MAX_SECONDS)}`;
  };
  draw();
  timer = setInterval(draw, 250);
}

/** Record, recognize the speech and show or send the text. */
async function listen() {
  attempt += 1;
  const current = attempt;
  const isCurrent = () => attempt === current;
  stopAudio();
  setState("starting");
  try {
    const started = await startRecording();
    if (!isCurrent()) {
      started.stop();
      return;
    }
    recording = started;
    setState("recording");
    startTimer();
    focusInput();
    const audio = await started.finished;
    if (!isCurrent()) return;
    clearInterval(timer);
    setState("recognizing");
    const text = await transcribe(audio);
    if (!isCurrent()) return;
    $("conversation-text").value = text;
    setState(idleState());
    if ($("auto-send").checked) onSend(text);
    else focusInput();
  } catch (error) {
    if (!isCurrent()) return;
    setState(idleState());
    focusInput();
    showError(error.message);
  }
}

function cancelRecording() {
  attempt += 1;
  clearInterval(timer);
  recording?.stop();
  recording = null;
  setState(idleState());
}

function setMode(value) {
  mode = value;
  saveChoice(MODE_KEY, value);
  setState(idleState());
}

/** Empty the input after its text was taken over. */
export function clearInput() {
  $("conversation-text").value = "";
  setState(idleState());
}

/** Drop everything that was not sent, also a running recording. */
export function resetInput() {
  $("conversation-text").value = "";
  cancelRecording();
}

/** Return a text that could not be sent, in front of what was typed in the meantime. */
export function returnText(text) {
  const input = $("conversation-text");
  input.value = [text, input.value].filter(Boolean).join("\n");
  setState(idleState());
}

/**
 * Show the input in an element.
 * @param {HTMLElement} container
 * @param {boolean} isBusy - The partner is answering, so nothing can be sent.
 */
export function placeInput(container, isBusy) {
  const form = $("conversation-form");
  const moved = form.parentElement !== container;
  busy = isBusy;
  if (moved) container.append(form);
  drawState();
  focusInput(moved);
}

/**
 * Wire up the input.
 * @param {(text: string) => void} send - Takes the text and calls clearInput() if it was accepted.
 */
export function initInput(send) {
  onSend = send;
  const text = $("conversation-text");
  const submit = () => onSend(text.value);
  text.placeholder = inputHint("Say something in Japanese");
  submitOnEnter(text, submit);
  $("conversation-form").addEventListener("submit", (event) => { event.preventDefault(); submit(); });
  $("voice-button").addEventListener("click", () => { if (state === "recording") recording.stop(); else listen(); });
  $("record-again").addEventListener("click", listen);
  $("cancel-recording").addEventListener("click", () => { cancelRecording(); focusInput(); });
  $("use-text").addEventListener("click", () => { setMode("text"); text.focus(); });
  $("use-voice").addEventListener("click", () => { setMode("voice"); focusInput(); });
  $("auto-send").checked = loadChoice(AUTO_SEND_KEY) === "on";
  $("auto-send").addEventListener("change", (event) => saveChoice(AUTO_SEND_KEY, event.target.checked ? "on" : null));
  mode = loadChoice(MODE_KEY) === "text" ? "text" : "voice";
  setState(idleState());
}

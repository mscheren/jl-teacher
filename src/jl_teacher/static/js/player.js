// Playback of spoken text, one at a time. Elements with data-audio="<key>" show the state of their audio: data-state is
// "loading", "playing" or missing.

import { fetchAudio } from "./api.js";
import { all, el, showError } from "./dom.js";
import { icon } from "./icons.js";
import { t } from "./texts.js";

const audio = new Audio();
let current = null;  // {key, state}
let enabled = true;

/** Show the state on all elements. Call it after elements with data-audio were added. */
export function markAudio() {
  for (const element of all("[data-audio]")) {
    if (element.dataset.audio === current?.key) element.dataset.state = current.state;
    else delete element.dataset.state;
    if (!(element instanceof HTMLButtonElement)) continue;
    element.setAttribute("aria-pressed", String(element.dataset.state !== undefined));
    element.disabled = !enabled;
  }
}

/**
 * Allow or prevent playback with the buttons.
 * @param {boolean} value - False disables the buttons.
 */
export function setAudioEnabled(value) {
  enabled = value;
  markAudio();
}

/** Stop what is playing. */
export function stopAudio() {
  current = null;
  audio.pause();
  if (audio.src) URL.revokeObjectURL(audio.src);
  audio.removeAttribute("src");
  markAudio();
}

/**
 * Play audio and stop what is playing. Failures are shown to the user.
 * @param {string} key - The data-audio value of the elements that belong to the audio.
 * @param {string} url - The address of the audio.
 */
export async function playAudio(key, url) {
  stopAudio();
  const request = { key, state: "loading" };
  current = request;
  markAudio();
  try {
    const blob = await fetchAudio(url);
    if (current !== request) return;
    audio.src = URL.createObjectURL(blob);
    await audio.play();
    if (current !== request) return;
    request.state = "playing";
    markAudio();
  } catch (error) {
    if (current !== request) return;  // stopped by the user or by other audio
    stopAudio();
    showError(error.name === "NotAllowedError"
      ? t("voice.blocked") : error.message);
  }
}

/**
 * Create a button that plays audio, or stops it while it plays.
 * @param {string} key - See playAudio().
 * @param {string} label - Accessible name.
 * @param {() => string} url - Evaluated on every click, because the voice can change.
 * @returns {HTMLButtonElement} The button.
 */
export function playButton(key, label, url) {
  return el("button", {
    className: "icon-button play-button",
    attrs: { type: "button", title: label, "aria-label": label, "aria-pressed": "false", "data-audio": key },
    on: { click: () => { if (current?.key === key) stopAudio(); else playAudio(key, url()); } },
  }, [icon("play"), icon("stop")]);
}

audio.addEventListener("ended", stopAudio);

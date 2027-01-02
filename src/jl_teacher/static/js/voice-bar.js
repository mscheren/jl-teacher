// Voice input: a button that starts and stops a recording, the elapsed time, a cancel button and the status. A recording
// that was not recognized is kept, see kept-media.js.

import { transcribe } from "./api.js";
import { isTouch } from "./device.js";
import { el, showError } from "./dom.js";
import { icon } from "./icons.js";
import { dropMedia, keptMedia, mediaLoaded, sendKept } from "./kept-media.js";
import { setAudioEnabled, stopAudio } from "./player.js";
import { MAX_SECONDS, startRecording } from "./recorder.js";
import { t } from "./texts.js";

const formatTime = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

const STATUS = {
  starting: () => t("recording.starting"),
  recording: () => (isTouch() ? t("recording.tap_to_stop") : t("recording.click_to_stop")),
  recognizing: () => t("recording.recognizing"),
  kept: () => t("recording.kept"),
};

let cancelCurrent = null;  // cancels the running recording

/** Drop a running recording, but not the recognition of a finished one. */
export const cancelRecording = () => cancelCurrent?.();

/**
 * Create a voice bar. Its states are "idle", "starting" (waiting for the microphone, e.g. while the user is asked for
 * the permission), "recording" (until the button is pressed again), "recognizing" and "kept" (a recording waits to be
 * sent again or discarded). Call setPlace() before the first recording.
 * @param {Object} options - The content and the reactions.
 * @param {() => void} options.onState - The state has changed.
 * @param {(text: string, isRetry: boolean) => void} options.onText - Takes the recognized text. The bar is idle again.
 *   `isRetry`: the recording was sent again, a text can have been written in the meantime.
 * @param {() => void} [options.onCancelBusy] - Cancel what setBusy() waits for.
 * @param {HTMLElement[]} [options.idleStart] - Shown to the left of the button while idle and not busy.
 * @param {HTMLElement[]} [options.idleEnd] - Shown to the right of the button while idle and not busy.
 * @returns {Object} The element and the functions to control it.
 */
export function createVoiceBar({ onState, onText, onCancelBusy, idleStart = [], idleEnd = [] }) {
  let state = "idle";
  let busyText = null;
  let recording = null;  // see recorder.js
  let place = null;  // key of the kept recording, see kept-media.js
  let attempt = 0;  // number of the current recording, changed by cancelling so that late results are ignored
  let timer = null;

  const button = el("button", {
    className: "voice-button", attrs: { type: "button" },
    on: { click: () => { if (state === "recording") recording.stop(); else listen(); } },
  }, [icon("mic"), icon("stop")]);
  const cancelButton = el("button", {
    className: "button", text: t("action.cancel"), attrs: { type: "button" },
    on: { click: () => { if (state === "idle" || state === "kept") onCancelBusy(); else cancel(); } },
  });
  const keptButton = (text, onClick) => el("button", {
    className: "button", text, attrs: { type: "button" }, on: { click: onClick },
  });
  const retryButton = keptButton(t("action.try_again"), () => recognize(keptMedia(place).blob, true));
  const discardButton = keptButton(t("action.discard"), () => { dropMedia(place); setState("idle"); });
  const time = el("span", { className: "recording-time" });
  const status = el("p", { className: "voice-status", attrs: { role: "status" } });
  const element = el("div", { className: "voice-bar" }, [
    el("div", { className: "voice-bar-start" }, [...idleStart, cancelButton, retryButton]),
    button,
    el("div", { className: "voice-bar-end" }, [...idleEnd, time, discardButton]),
    status,
  ]);

  function draw() {
    const label = state === "recording" ? t("recording.stop") : t("recording.speak");
    const isFree = state === "idle" && busyText === null;
    element.dataset.voice = state;
    button.title = label;
    button.setAttribute("aria-label", label);
    button.disabled = busyText !== null || state === "starting" || state === "recognizing";
    for (const node of [...idleStart, ...idleEnd]) node.hidden = !isFree;
    button.hidden = state === "kept";
    retryButton.hidden = discardButton.hidden = state !== "kept";
    retryButton.disabled = busyText !== null;
    cancelButton.hidden = isFree || (state === "kept" && busyText === null);
    time.hidden = state !== "recording";
    status.textContent = STATUS[state]?.() ?? busyText ??
      (isTouch() ? t("recording.tap_to_speak") : t("recording.click_to_speak"));
  }

  function setState(value) {
    state = value;
    draw();
    const isRecording = state === "starting" || state === "recording";
    cancelCurrent = isRecording ? cancel : null;
    setAudioEnabled(!isRecording);  // playback would be recorded
    onState();
  }

  function startTimer() {
    const start = performance.now();
    const drawTime = () => {
      time.textContent = `${formatTime((performance.now() - start) / 1000)} / ${formatTime(MAX_SECONDS)}`;
    };
    drawTime();
    timer = setInterval(drawTime, 250);
  }

  /** Record, recognize the speech and pass on the text. Failures are shown to the user. */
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
      startTimer();
      setState("recording");
      const audio = await started.finished;
      if (!isCurrent()) return;
      clearInterval(timer);
      recognize(audio);
    } catch (error) {
      if (!isCurrent()) return;
      setState("idle");
      showError(error);
    }
  }

  /** Recognize the speech in a recording and pass on the text. The result of a cancelled attempt is ignored. */
  async function recognize(audio, isRetry = false) {
    attempt += 1;
    const current = attempt;
    setState("recognizing");
    try {
      const text = await sendKept(place, audio, async () => {
        const checkCurrent = () => { if (attempt !== current) throw new Error("cancelled"); };  // the recording stays
        checkCurrent();
        const [answer] = await Promise.allSettled([transcribe(audio)]);
        checkCurrent();
        if (answer.status === "rejected") throw answer.reason;
        return answer.value;
      });
      setState("idle");
      onText(text, isRetry);
    } catch (error) {
      if (attempt !== current) return;
      setState(keptMedia(place) ? "kept" : "idle");
      showError(error);
    }
  }

  /** Drop a running recording or end the recognition. A finished recording is kept. */
  function cancel() {
    if (state === "idle" || state === "kept") return;
    attempt += 1;
    clearInterval(timer);
    recording?.stop();
    recording = null;
    setState(keptMedia(place) ? "kept" : "idle");
  }

  /** Use the bar for another input, with the recording that was kept there. @param {string} key */
  function setPlace(key) {
    cancel();
    place = key;
    setState(keptMedia(place) ? "kept" : "idle");
  }

  /** Prevent recordings and show the reason, or allow them again with null. */
  function setBusy(text) {
    busyText = text;
    draw();
  }

  mediaLoaded.then(() => { if (state === "idle" && keptMedia(place)) setState("kept"); });
  draw();
  const focus = () => (state === "kept" ? retryButton : button).focus();
  return { element, listen, cancel, setBusy, setPlace, focus, state: () => state };
}

// Recording from the microphone. The microphone is released as soon as a recording ends.

import { t } from "./texts.js";

export const MAX_SECONDS = 120;

const BITS_PER_SECOND = 32000;  // sufficient for speech
const FORMATS = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"];  // see SIGNATURES in audio.py
const PROBLEMS = {
  NotAllowedError: t("recording.blocked"),
  NotFoundError: t("recording.no_microphone"),
};

async function openMicrophone() {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error(t("recording.needs_https"));
  }
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    throw new Error(PROBLEMS[error.name] ?? t("recording.not_started"));
  }
}

/**
 * Start a recording.
 * @returns {Promise<{stop: () => void, finished: Promise<Blob>}>} `finished` resolves after stop(), after MAX_SECONDS
 *   or when the microphone is disconnected.
 * @throws {Error} With a message for the user, if there is no access to the microphone.
 */
export async function startRecording() {
  const stream = await openMicrophone();
  const mimeType = FORMATS.find((format) => MediaRecorder.isTypeSupported(format));
  const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: BITS_PER_SECOND });
  const chunks = [];
  const stop = () => { if (recorder.state !== "inactive") recorder.stop(); };
  const limit = setTimeout(stop, MAX_SECONDS * 1000);
  recorder.addEventListener("dataavailable", (event) => chunks.push(event.data));
  const finished = new Promise((resolve) => {
    recorder.addEventListener("stop", () => {
      clearTimeout(limit);
      for (const track of stream.getTracks()) track.stop();
      resolve(new Blob(chunks, { type: recorder.mimeType }));
    });
  });
  recorder.start();
  return { stop, finished };
}

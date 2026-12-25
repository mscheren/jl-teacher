// Recording from the microphone. The microphone is released as soon as a recording ends.

export const MAX_SECONDS = 120;

const BITS_PER_SECOND = 32000;  // sufficient for speech
const FORMATS = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"];  // see SIGNATURES in audio.py
const PROBLEMS = {
  NotAllowedError: "The microphone is blocked. Allow it for this page or type your message.",
  NotFoundError: "No microphone was found.",
};

async function openMicrophone() {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error("The browser offers the microphone only on localhost or with HTTPS. Type your message instead.");
  }
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    throw new Error(PROBLEMS[error.name] ?? "The microphone could not be started.");
  }
}

/**
 * Start a recording. Throws an Error with a user-readable message if there is no access to the microphone.
 * @returns {Promise<{stop: () => void, finished: Promise<Blob>}>} `finished` resolves after stop(), after MAX_SECONDS
 *   or when the microphone is disconnected.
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

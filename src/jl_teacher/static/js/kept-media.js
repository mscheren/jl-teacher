// Recordings and photos that were not recognized yet, so that they can be sent again.

const REJECTED = [400, 413, 422];  // empty, wrong format, too large or without speech: the same file fails again

const media = new Map();  // key -> Blob

/**
 * The recording or photo of a place.
 * @param {string} key - The place, see draftKey() in drafts.js.
 * @returns {Blob|null} Null if there is none.
 */
export const keptMedia = (key) => media.get(key) ?? null;

/**
 * Remove a recording or photo.
 * @param {string} key - The place.
 * @param {Blob} [blob] - Only this one, not a later one of the same place.
 */
export function dropMedia(key, blob = undefined) {
  if (blob === undefined || media.get(key) === blob) media.delete(key);
}

/**
 * Remove the recordings and photos of a session.
 * @param {number} sessionId - The session.
 */
export function dropMediaOf(sessionId) {
  for (const key of media.keys()) if (key.endsWith(`-${sessionId}`)) dropMedia(key);
}

/**
 * Keep a recording or photo until its request succeeds.
 * @template T
 * @param {string} key - The place.
 * @param {Blob} blob - The recording or photo.
 * @param {() => Promise<T>} send - Sends it.
 * @returns {Promise<T>} The answer.
 * @throws {Error} The one of `send`. The file stays, unless it would fail again.
 */
export async function sendKept(key, blob, send) {
  media.set(key, blob);
  try {
    const answer = await send();
    dropMedia(key, blob);
    return answer;
  } catch (error) {
    if (REJECTED.includes(error.status)) dropMedia(key, blob);
    throw error;
  }
}

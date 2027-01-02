// Reads the photos of impressions one after another, also while another page is open.

import { readPhoto } from "./api-impressions.js";

let current = null;  // session id of the photo that is being read
let waiting = [];
const errors = new Map();  // session id -> error of the last attempt
const listeners = [];
const ONLY_THIS_PHOTO = [404, 422];  // deleted, or not readable. Other failures concern the provider.

const notify = () => { for (const listener of listeners) listener(); };

/**
 * Call `listener` after every change of the state of a photo.
 * @param {() => void} listener - Takes no values.
 */
export const onPhotoChange = (listener) => { listeners.push(listener); };

/**
 * Whether a photo is read or waits for it.
 * @param {number} id - The session.
 * @returns {boolean} False also after a failure.
 */
export const isReading = (id) => id === current || waiting.includes(id);

/**
 * Why the last attempt to read a photo failed.
 * @param {number} id - The session.
 * @returns {import("./dom.js").Failure|undefined} The error, undefined if it did not fail.
 */
export const readingError = (id) => errors.get(id);

/**
 * Read photos after the ones that already wait. A failure of the provider ends all.
 * @param {number[]} ids - The sessions.
 */
export async function readPhotos(ids) {
  const added = ids.filter((id) => !isReading(id));
  if (added.length === 0) return;
  for (const id of added) errors.delete(id);
  waiting.push(...added);
  if (current !== null) {
    notify();
    return;
  }
  while (waiting.length > 0) {
    current = waiting.shift();
    notify();
    try {
      await readPhoto(current);
    } catch (error) {
      errors.set(current, error);
      if (!ONLY_THIS_PHOTO.includes(error.status)) waiting = [];
    }
  }
  current = null;
  notify();
}

/**
 * A photo was deleted and does not need to be read.
 * @param {number} id - The session.
 */
export function dropPhoto(id) {
  waiting = waiting.filter((other) => other !== id);
}

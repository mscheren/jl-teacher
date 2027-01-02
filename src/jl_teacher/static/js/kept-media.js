// Recordings and photos that were not recognized yet, so that they can be sent again, also after a restart of the app. If
// the browser blocks the storage or it is full, they stay until the page is loaded again.

const REJECTED = [400, 413, 422];  // empty, wrong format, too large or without speech: the same file fails again
const MAX_AGE = 7 * 24 * 60 * 60 * 1000;  // milliseconds
const STORE = "media";

/** @typedef {{key: string, blob: Blob, time: number, context: string|null}} Kept - `context`: see sendKept(). */

const media = new Map();  // key -> Kept
let database = null;  // null: only in memory

/** @param {IDBRequest} request */
const finished = (request) => new Promise((resolve, reject) => {
  request.addEventListener("success", () => resolve(request.result));
  request.addEventListener("error", () => reject(request.error));
});

async function load() {
  const request = indexedDB.open("jl-teacher", 1);
  request.addEventListener("upgradeneeded", () => request.result.createObjectStore(STORE, { keyPath: "key" }));
  database = await finished(request);
  for (const kept of await finished(database.transaction(STORE).objectStore(STORE).getAll())) {
    if (media.has(kept.key)) continue;  // newer
    media.set(kept.key, kept);
    if (Date.now() - kept.time > MAX_AGE) dropMedia(kept.key);
  }
}

/** Resolves when the files of an earlier start are available. */
export const mediaLoaded = load().catch(() => {});

/** Change the storage. Returns false if it is blocked or full. @param {(store: IDBObjectStore) => void} change */
function write(change) {
  return new Promise((resolve) => {
    try {
      const transaction = database.transaction(STORE, "readwrite");
      transaction.addEventListener("complete", () => resolve(true));
      transaction.addEventListener("abort", () => resolve(false));
      change(transaction.objectStore(STORE));
    } catch {
      resolve(false);
    }
  });
}

/**
 * The recording or photo of a place.
 * @param {string} key - The place, see draftKey() in drafts.js.
 * @returns {Kept|null} Null if there is none.
 */
export const keptMedia = (key) => media.get(key) ?? null;

/**
 * Remove a recording or photo.
 * @param {string} key - The place.
 * @param {Blob} [blob] - Only this one, not a later one of the same place.
 */
export function dropMedia(key, blob = undefined) {
  if (!media.has(key) || (blob !== undefined && media.get(key).blob !== blob)) return;
  media.delete(key);
  write((store) => store.delete(key));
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
 * @param {string|null} [context] - What the place contained before, to find out later whether the request succeeded.
 * @returns {Promise<T>} The answer.
 * @throws {Error} The one of `send`. The file stays, unless it would fail again.
 */
export async function sendKept(key, blob, send, context = null) {
  const kept = { key, blob, time: Date.now(), context };
  media.set(key, kept);
  const isStored = await write((store) => store.put(kept));
  if (!isStored) await write((store) => store.delete(key));  // an older file of this place
  try {
    const answer = await send();
    dropMedia(key, blob);
    return answer;
  } catch (error) {
    if (REJECTED.includes(error.status)) dropMedia(key, blob);
    throw error;
  }
}

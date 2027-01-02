// Texts that were entered but not sent. They survive another page and a restart of the app.

import { dropMediaOf } from "./kept-media.js";
import { loadChoice, saveChoice, storedKeys } from "./storage.js";

const PREFIX = "jl-teacher-draft-";
const SENT = "sent-";  // in front of a key: the text of a running request
const MAX_AGE = 30 * 24 * 60 * 60 * 1000;  // milliseconds

/** @returns {{text: string, time: number}|null} The stored draft, null if there is none. */
function read(storageKey) {
  try {
    return JSON.parse(loadChoice(storageKey));
  } catch {
    return null;
  }
}

/**
 * The key of an input.
 * @param {string} place - The name of the input.
 * @param {number|null} [sessionId] - The session, null before there is one.
 * @returns {string} The key for the other functions.
 */
export const draftKey = (place, sessionId = null) => `${place}-${sessionId ?? "new"}`;

/**
 * The text to show in an input.
 * @param {string|null} key - See draftKey(), null if the input has no draft.
 * @param {string} [saved] - The text without a draft.
 * @returns {string} The draft, otherwise `saved`.
 */
export const loadDraft = (key, saved = "") => (key === null ? null : read(PREFIX + key)?.text) ?? saved;

/**
 * Keep the text of an input.
 * @param {string|null} key - See draftKey(), null if the input has no draft.
 * @param {string} text - The text.
 * @param {string} [saved] - The text without a draft. The same text removes the draft.
 */
export function saveDraft(key, text, saved = "") {
  if (key === null) return;
  if (text === saved) saveChoice(PREFIX + key, null);
  else if (read(PREFIX + key)?.text !== text) saveChoice(PREFIX + key, JSON.stringify({ text, time: Date.now() }));
}

/**
 * Keep the text of a running request whose input can already be used for the next text.
 * @param {string} key - See draftKey().
 * @param {string} text - The text, empty as soon as it was stored or is back in the input.
 */
export const saveSent = (key, text) => saveDraft(SENT + key, text);

/** Return the texts of requests that ended with the page to their inputs. */
function returnSent() {
  for (const storageKey of storedKeys(PREFIX + SENT)) {
    const key = storageKey.slice((PREFIX + SENT).length);
    saveDraft(key, [read(storageKey)?.text, loadDraft(key)].filter(Boolean).join("\n"));
    saveChoice(storageKey, null);
  }
}

/**
 * Remove the texts, recordings and photos of a session that was deleted.
 * @param {number} sessionId - The session.
 */
export function dropDrafts(sessionId) {
  dropMediaOf(sessionId);
  for (const key of storedKeys(PREFIX)) if (key.endsWith(`-${sessionId}`)) saveChoice(key, null);
}

/** Prepare the drafts at the start of the page: return the texts of interrupted requests and remove old drafts. */
export function initDrafts() {
  returnSent();
  for (const key of storedKeys(PREFIX)) {
    if (!(Date.now() - read(key)?.time < MAX_AGE)) saveChoice(key, null);  // also if it is not readable
  }
}

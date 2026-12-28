// API of the impressions. The answers are sessions, see SessionPayload in web/payloads.py.

import { downscale } from "./downscale.js";
import { request } from "./http.js";

/**
 * All impressions.
 * @returns {Promise<Object[]>} The newest one first.
 */
export async function listImpressions() {
  return (await (await request("GET", "/api/impressions")).json()).impressions;
}

/**
 * Add a photo, which is read in a second request.
 * @param {File} file - The photo.
 * @returns {Promise<Object>} The new session.
 */
export async function addPhoto(file) {
  const form = new FormData();
  form.append("image", await downscale(file));
  return (await request("POST", "/api/impressions", form)).json();
}

/**
 * Add a text.
 * @param {string} text - What the learner read or heard.
 * @param {"text"|"voice"} source - How it was entered.
 * @returns {Promise<Object>} The new session.
 */
export async function addText(text, source) {
  const form = new FormData();
  form.append("text", text);
  form.append("source", source);
  return (await request("POST", "/api/impressions", form)).json();
}

/**
 * Change text or note.
 * @param {number} id - The session.
 * @param {{text?: string, note?: string}} values - A missing value stays as it is.
 * @returns {Promise<Object>} The changed session.
 */
export async function changeImpression(id, values) {
  return (await request("PATCH", `/api/sessions/${id}/impression`, values)).json();
}

/**
 * Let the learning focus use an impression again.
 * @param {number} id - The session.
 * @returns {Promise<Object>} The changed session.
 */
export async function practiseAgain(id) {
  return (await request("POST", `/api/sessions/${id}/impression/again`)).json();
}

/**
 * Let the model read the photo of an impression.
 * @param {number} id - The session.
 * @returns {Promise<Object>} The session with the text.
 */
export async function readPhoto(id) {
  return (await request("POST", `/api/sessions/${id}/impression/reading`)).json();
}

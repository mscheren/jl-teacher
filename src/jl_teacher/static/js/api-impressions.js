// API of the impressions. The answers are sessions, see SessionPayload in web/payloads.py.

import { downscale } from "./downscale.js";
import { request } from "./http.js";

/** All impressions, newest first. */
export async function listImpressions() {
  return (await (await request("GET", "/api/impressions")).json()).impressions;
}

/** Add a photo, which is read in a second request. */
export async function addPhoto(file) {
  const form = new FormData();
  form.append("image", await downscale(file));
  return (await request("POST", "/api/impressions", form)).json();
}

/** @param {string} text @param {"text"|"voice"} source */
export async function addText(text, source) {
  const form = new FormData();
  form.append("text", text);
  form.append("source", source);
  return (await request("POST", "/api/impressions", form)).json();
}

/** @param {number} id @param {{text?: string, note?: string}} values - A missing value stays as it is. */
export async function changeImpression(id, values) {
  return (await request("PATCH", `/api/sessions/${id}/impression`, values)).json();
}

/** Let the learning focus use an impression again. */
export async function practiseAgain(id) {
  return (await request("POST", `/api/sessions/${id}/impression/again`)).json();
}

/** Let the model read the photo of an impression. */
export async function readPhoto(id) {
  return (await request("POST", `/api/sessions/${id}/impression/reading`)).json();
}

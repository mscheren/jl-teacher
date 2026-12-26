// JSON API client. Every function throws an Error with a user-readable message on failure.
// Requests to the model take `options` to cancel them, see running.js: {id: string, signal: AbortSignal}

import { downscale } from "./downscale.js";

const NOT_REACHABLE = "The app does not answer. Please start it again.";
export const INTERRUPTED = "The answer was interrupted. Please try again.";

/** Wait for the network. Browsers describe connection errors in their own words, so they get a readable message. */
async function connected(promise, message, signal) {
  try {
    return await promise;
  } catch (error) {
    throw signal?.aborted ? error : new Error(message);
  }
}

/**
 * @param {string} method
 * @param {string} url
 * @param {FormData|Blob|Object} [body] - Any other object than a form or a file is sent as JSON.
 * @param {{id?: string, signal?: AbortSignal}} [options]
 * @returns {Promise<Response|null>} Null if the answer has no content.
 */
async function request(method, url, body, { id, signal } = {}) {
  const options = { method, headers: id ? { "X-Request-Id": id } : {}, signal };
  if (body instanceof FormData || body instanceof Blob) {
    options.body = body;
  } else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await connected(fetch(url, options), NOT_REACHABLE, signal);
  if (!response.ok) throw await responseError(response);
  return response.status === 204 ? null : response;
}

/** The error of the API. `cause` contains the messages for single fields, if there are any. */
async function responseError(response) {
  let data = {};
  try {
    data = await response.json();
  } catch {
    // no JSON, for example from a proxy
  }
  return new Error(data.error || `Request failed (${response.status}).`, { cause: data.fields });
}

export async function listSessions(kind) {
  return (await (await request("GET", `/api/sessions?kind=${kind}`)).json()).sessions;
}

export async function createSession(kind) {
  return (await request("POST", "/api/sessions", { kind })).json();
}

export async function getSession(id) {
  return (await request("GET", `/api/sessions/${id}`)).json();
}

export async function renameSession(id, name) {
  return (await (await request("PATCH", `/api/sessions/${id}`, { name })).json()).session;
}

export async function deleteSession(id) {
  await request("DELETE", `/api/sessions/${id}`);
}

/** Add the sessions of an exported file. Resolves with {added, skipped}, the numbers of sessions. */
export async function importSessions(file) {
  return (await request("POST", "/api/import", file)).json();
}

/** The settings from the UI and the values that apply without them, see SettingsState in services/settings.py. */
export async function getSettings() {
  return (await request("GET", "/api/settings")).json();
}

/**
 * Store the settings, all or none, and use the provider. On invalid values the error has the messages by field
 * name in `cause`.
 * @param {Object} update - See SettingsUpdate in services/settings.py.
 */
export async function saveSettings(update) {
  return (await request("PUT", "/api/settings", update)).json();
}

/** Remove all settings and keys. */
export async function resetSettings() {
  return (await request("POST", "/api/settings/reset")).json();
}

/** The models that a provider offers. Errors and the parameter as in `saveSettings`. */
export async function listModels(update) {
  return (await (await request("POST", "/api/settings/models", update)).json()).models;
}

/**
 * Test a provider with values that are not saved. Errors as in `saveSettings`.
 * @returns {Promise<{function: string, status: string, message: string}[]>} See Check in services/connection_test.py.
 */
export async function testConnection(update, options) {
  return (await (await request("POST", "/api/settings/test", update, options)).json()).checks;
}

/** Give up stored settings that cannot be read. */
export async function discardSettings() {
  return (await request("POST", "/api/settings/discard")).json();
}

/**
 * A report with the learning focus and the history, see FocusPayload in web/focus.py.
 * @param {number|null} id - Null for the latest report.
 */
export async function getFocus(id) {
  return (await request("GET", id === null ? "/api/focus" : `/api/focus/${id}`)).json();
}

/** The latest report without its content as {report: {id, created_at, title} | null}. */
export async function getLatestFocus() {
  return (await request("GET", "/api/focus/latest")).json();
}

/** Create a report about the recent sessions, see CreatedPayload in web/focus.py. */
export async function createFocus(options) {
  return (await request("POST", "/api/focus", undefined, options)).json();
}

/**
 * The connected cloud storage and the state of the synchronization, see `get_state` in web/storage.py.
 * @param {number|null} since - Revision for the ids in `changed`. Null for none.
 */
export async function getStorage(since) {
  return (await request("GET", since === null ? "/api/storage" : `/api/storage?since=${since}`)).json();
}

/**
 * Start the login at Google. Resolves with the address of its page, null if the browser of the phone shows it.
 * @param {Object} [client] - {type, client_id, client_secret}. Without it, the client of the connected storage.
 */
export async function startLogin(client) {
  return (await (await request("POST", "/api/storage/login", client)).json()).url;
}

/** Finish the login with the address that the browser shows. Resolves with the state as in `getStorage`. */
export async function sendLoginAddress(address) {
  return (await request("POST", "/api/storage/login/answer", { address })).json();
}

/** Drop a login that is not connected. Resolves with the state as in `getStorage`. */
export async function cancelLogin() {
  return (await request("DELETE", "/api/storage/login")).json();
}

/** Check a storage that is not connected yet. Resolves with the numbers of sessions as {here, storage, both}. */
export async function previewStorage(connection) {
  return (await request("POST", "/api/storage/preview", connection)).json();
}

/** Connect a storage and start the first synchronization. Resolves with the state as in `getStorage`. */
export async function connectStorage(connection) {
  return (await request("PUT", "/api/storage", connection)).json();
}

/** Stop the synchronization on this device. Resolves with the state as in `getStorage`. */
export async function disconnectStorage() {
  return (await request("DELETE", "/api/storage")).json();
}

/** Delete all files of the app in the storage and disconnect it. Resolves with the state as in `getStorage`. */
export async function deleteStorageFiles() {
  return (await request("DELETE", "/api/storage/files")).json();
}

/** Synchronize now. @param {string} deletions - "ask", "apply" or "undo" if many sessions were deleted. */
export async function startSync(deletions) {
  await request("POST", "/api/storage/sync", { deletions });
}

/** What prevents the notifications on this device: "notifications", "exact", "battery". */
export async function listAlertProblems() {
  return (await (await request("GET", "/api/alerts")).json()).problems;
}

/** Open the system settings for one of these problems. */
export async function openAlertSettings(problem) {
  await request("POST", `/api/alerts/${problem}`);
}

/** Cancel a request to the model. Returns false if its result is already stored. */
export async function cancelRequest(requestId) {
  return (await (await request("POST", `/api/requests/${requestId}/cancel`)).json()).cancelled;
}

export async function uploadRender(id, file, options) {
  const form = new FormData();
  form.append("image", await downscale(file));
  return (await request("POST", `/api/sessions/${id}/render`, form, options)).json();
}

export async function correctText(id, text, options) {
  return (await request("POST", `/api/sessions/${id}/correction`, { text }, options)).json();
}

/** Say something in a conversation. Resolves with the session including the answer. */
export async function sendTurn(id, text, options) {
  return (await request("POST", `/api/sessions/${id}/turns`, { text }, options)).json();
}

/** Recognize the speech in a recording. */
export async function transcribe(recording) {
  const form = new FormData();
  form.append("audio", recording, "recording");
  return (await (await request("POST", "/api/transcriptions", form)).json()).text;
}

export async function fetchAudio(url) {
  return (await request("GET", url)).blob();
}

/** Call onEvent for every NDJSON event of a streamed answer. */
async function readEvents(response, onEvent, signal) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await connected(reader.read(), INTERRUPTED, signal);
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (line.trim()) onEvent(JSON.parse(line));
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer));
}

/**
 * Send a chat message and call onEvent for every event of the streamed answer.
 * @param {number} id - Session id.
 * @param {string} content - Message text.
 * @param {File[]} files - Image attachments.
 * @param {(event: Object) => void} onEvent
 * @param {{id: string, signal: AbortSignal}} options
 */
export async function sendMessage(id, content, files, onEvent, options) {
  const form = new FormData();
  form.append("content", content);
  for (const file of files) form.append("images", await downscale(file));
  await readEvents(await request("POST", `/api/sessions/${id}/messages`, form, options), onEvent, options.signal);
}

/** Request the answer to the last message of a chat again. The events are the same as for a new message. */
export async function repeatMessage(id, messageId, onEvent, options) {
  const url = `/api/sessions/${id}/messages/${messageId}/answer`;
  await readEvents(await request("POST", url, undefined, options), onEvent, options.signal);
}

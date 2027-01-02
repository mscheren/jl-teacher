// JSON API client. Every function throws an Error with a user-readable message on failure.
// Requests to the model take `options` to cancel them, see running.js: {id: string, signal: AbortSignal}

import { downscale } from "./downscale.js";
import { readEvents, request } from "./http.js";

/**
 * The sessions of a function.
 * @param {string} kind - The function, see `id` in features.js.
 * @returns {Promise<Object[]>} The most recently changed one first.
 */
export async function listSessions(kind) {
  return (await (await request("GET", `/api/sessions?kind=${kind}`)).json()).sessions;
}

/**
 * Create a session without a name.
 * @param {string} kind - The function, see `id` in features.js.
 * @returns {Promise<Object>} See SessionPayload in web/payloads.py.
 */
export async function createSession(kind) {
  return (await request("POST", "/api/sessions", { kind })).json();
}

/**
 * A session with its messages and content.
 * @param {number} id - The session.
 * @returns {Promise<Object>} See SessionPayload in web/payloads.py.
 */
export async function getSession(id) {
  return (await request("GET", `/api/sessions/${id}`)).json();
}

/**
 * Rename a session.
 * @param {number} id - The session.
 * @param {string} name - The new name.
 * @returns {Promise<Object>} The entry as in `listSessions`.
 */
export async function renameSession(id, name) {
  return (await (await request("PATCH", `/api/sessions/${id}`, { name })).json()).session;
}

/**
 * Delete a session with all its data.
 * @param {number} id - The session.
 */
export async function deleteSession(id) {
  await request("DELETE", `/api/sessions/${id}`);
}

/**
 * Add the sessions of an exported file.
 * @param {File} file - The export.
 * @returns {Promise<{added: number, skipped: number}>} The numbers of sessions.
 */
export async function importSessions(file) {
  return (await request("POST", "/api/import", file)).json();
}

/**
 * The settings from the UI and the values that apply without them.
 * @returns {Promise<Object>} See SettingsState in services/settings_state.py.
 */
export async function getSettings() {
  return (await request("GET", "/api/settings")).json();
}

/**
 * Store the settings, all or none, and use the provider. On invalid values the error has the messages by field name in
 * `cause`.
 * @param {Object} update - See SettingsUpdate in services/settings.py.
 * @returns {Promise<Object>} The new state as in `getSettings`.
 */
export async function saveSettings(update) {
  return (await request("PUT", "/api/settings", update)).json();
}

/**
 * Store language and level of the learner, and nothing else.
 * @param {string} language - The code of the language of the app.
 * @param {string|null} level - For example N5. Null: not chosen yet.
 * @returns {Promise<Object>} The new state as in `getSettings`.
 */
export async function saveProfile(language, level) {
  return (await request("PUT", "/api/settings/profile", { language, level })).json();
}

/**
 * Check a key, then store it and use its provider. All other settings stay. Errors as in `saveSettings`.
 * @param {string} provider - The id of the provider.
 * @param {string} key - The API key.
 * @returns {Promise<Object>} The new state as in `getSettings`.
 */
export async function saveKey(provider, key) {
  return (await request("PUT", "/api/settings/key", { provider, api_key: key })).json();
}

/**
 * Remove all settings and keys.
 * @returns {Promise<Object>} The new state as in `getSettings`.
 */
export async function resetSettings() {
  return (await request("POST", "/api/settings/reset")).json();
}

/**
 * The models that a provider offers. Errors as in `saveSettings`.
 * @param {Object} update - As for `saveSettings`, but not stored.
 * @returns {Promise<string[]>} The ids of the models.
 */
export async function listModels(update) {
  return (await (await request("POST", "/api/settings/models", update)).json()).models;
}

/**
 * Test a provider with values that are not saved. Errors as in `saveSettings`.
 * @param {Object} update - As for `saveSettings`, but not stored.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<{function: string, status: string, messages: string[]}[]>} See Check in
 *   services/connection_test.py.
 */
export async function testConnection(update, options) {
  return (await (await request("POST", "/api/settings/test", update, options)).json()).checks;
}

/**
 * Give up stored settings that cannot be read.
 * @returns {Promise<Object>} The new state as in `getSettings`.
 */
export async function discardSettings() {
  return (await request("POST", "/api/settings/discard")).json();
}

/**
 * A report with the learning focus and the history.
 * @param {number|null} id - Null for the latest report.
 * @returns {Promise<Object>} See FocusPayload in web/focus.py.
 */
export async function getFocus(id) {
  return (await request("GET", id === null ? "/api/focus" : `/api/focus/${id}`)).json();
}

/**
 * Assess a point of a report.
 * @param {number} id - The report.
 * @param {string} uid - The point.
 * @param {"open"|"known"|"dismissed"|"wrong"} state - What the user says about it.
 * @returns {Promise<Object>} See FocusPayload in web/focus.py.
 */
export async function setPointState(id, uid, state) {
  return (await request("PUT", `/api/focus/${id}/points/${uid}`, { state })).json();
}

/**
 * The latest report without its content.
 * @returns {Promise<{report: {id: number, created_at: string, title: string}|null}>} Null if there is none.
 */
export async function getLatestFocus() {
  return (await request("GET", "/api/focus/latest")).json();
}

/**
 * Create a report about the recent sessions.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<Object>} See CreatedPayload in web/focus.py.
 */
export async function createFocus(options) {
  return (await request("POST", "/api/focus", undefined, options)).json();
}

/**
 * The connected cloud storage and the state of the synchronization.
 * @param {number|null} since - Revision for the ids in `changed`. Null for none.
 * @returns {Promise<Object>} See `get_state` in web/storage.py.
 */
export async function getStorage(since) {
  return (await request("GET", since === null ? "/api/storage" : `/api/storage?since=${since}`)).json();
}

/**
 * Start the login at Google.
 * @param {Object} [client] - {type, client_id, client_secret}. Without it, the client of the connected storage.
 * @returns {Promise<string|null>} The address of its page, null if the browser of the phone shows it.
 */
export async function startLogin(client) {
  return (await (await request("POST", "/api/storage/login", client)).json()).url;
}

/**
 * Finish the login with the address that the browser shows.
 * @param {string} address - The address with the answer of Google.
 * @returns {Promise<Object>} The state as in `getStorage`.
 */
export async function sendLoginAddress(address) {
  return (await request("POST", "/api/storage/login/answer", { address })).json();
}

/**
 * Finish the login that was confirmed in the browser of the phone. The state then contains the result.
 */
export async function completeLogin() {
  await request("POST", "/api/storage/login/complete");
}

/**
 * Drop a login that is not connected.
 * @returns {Promise<Object>} The state as in `getStorage`.
 */
export async function cancelLogin() {
  return (await request("DELETE", "/api/storage/login")).json();
}

/**
 * Check a storage that is not connected yet.
 * @param {Object} connection - The type of the storage and its fields, see `_requested` in web/storage.py.
 * @returns {Promise<{here: number, storage: number, both: number}>} The numbers of sessions.
 */
export async function previewStorage(connection) {
  return (await request("POST", "/api/storage/preview", connection)).json();
}

/**
 * Connect a storage and start the first synchronization.
 * @param {Object} connection - As for `previewStorage`.
 * @returns {Promise<Object>} The state as in `getStorage`.
 */
export async function connectStorage(connection) {
  return (await request("PUT", "/api/storage", connection)).json();
}

/**
 * Stop the synchronization on this device.
 * @returns {Promise<Object>} The state as in `getStorage`.
 */
export async function disconnectStorage() {
  return (await request("DELETE", "/api/storage")).json();
}

/**
 * Delete all files of the app in the storage and disconnect it.
 * @returns {Promise<Object>} The state as in `getStorage`.
 */
export async function deleteStorageFiles() {
  return (await request("DELETE", "/api/storage/files")).json();
}

/**
 * Synchronize now.
 * @param {string} deletions - What to do if many sessions were deleted: "ask", "apply" or "undo".
 */
export async function startSync(deletions) {
  await request("POST", "/api/storage/sync", { deletions });
}

/**
 * What prevents the notifications on this device.
 * @returns {Promise<string[]>} "notifications", "exact" or "battery".
 */
export async function listAlertProblems() {
  return (await (await request("GET", "/api/alerts")).json()).problems;
}

/**
 * Open the system settings for a problem.
 * @param {string} problem - One of `listAlertProblems`.
 */
export async function openAlertSettings(problem) {
  await request("POST", `/api/alerts/${problem}`);
}

/**
 * Cancel a request to the model.
 * @param {string} requestId - The `id` of its options.
 * @returns {Promise<boolean>} False if its result is already stored.
 */
export async function cancelRequest(requestId) {
  return (await (await request("POST", `/api/requests/${requestId}/cancel`)).json()).cancelled;
}

/**
 * Recognize an image and make it the one of the session.
 * @param {number} id - The session.
 * @param {File} file - The image.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function uploadRender(id, file, options) {
  const form = new FormData();
  form.append("image", await downscale(file));
  return (await request("POST", `/api/sessions/${id}/render`, form, options)).json();
}

/**
 * Correct a text.
 * @param {number} id - The session.
 * @param {string} text - What the learner wrote.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function correctText(id, text, options) {
  return (await request("POST", `/api/sessions/${id}/correction`, { text }, options)).json();
}

/**
 * Find the word for a description.
 * @param {number} id - The session.
 * @param {string} text - The description.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function findWord(id, text, options) {
  return (await request("POST", `/api/sessions/${id}/lookup`, { text }, options)).json();
}

/**
 * Say something in a conversation.
 * @param {number} id - The session.
 * @param {string} text - What the learner says.
 * @param {Object|null} asked - The help of the Answer Assistant, see AskedHelp in repository/messages.py.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<Object>} The session as in `getSession`, including the answer.
 */
export async function sendTurn(id, text, asked, options) {
  return (await request("POST", `/api/sessions/${id}/turns`, { text, asked }, options)).json();
}

/**
 * Sentences that the learner could say next in a conversation. Nothing is stored.
 * @param {number|null} id - The session, null before the first message.
 * @param {string} kind - What the learner needs, see HelpKind in services/suggestions.py.
 * @param {string} text - Describes what the learner wants to say.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<{sentence: string, note: string}[]>} At least one.
 */
export async function suggestAnswers(id, kind, text, options) {
  return (await (await request("POST", "/api/suggestions", { session_id: id, kind, text }, options)).json())
    .suggestions;
}

/**
 * Mark an edit of a corrected text as wrong, or take it back.
 * @param {number} id - The session.
 * @param {number} index - The position in the segments.
 * @param {boolean} isRejected
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function rejectEdit(id, index, isRejected) {
  return (await request("PUT", `/api/sessions/${id}/correction/segments/${index}`, { is_rejected: isRejected })).json();
}

/**
 * Mark an entry of the dictionary as the wrong word, or take it back.
 * @param {number} id - The session.
 * @param {number} index - The position in the entries.
 * @param {boolean} isRejected
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function rejectEntry(id, index, isRejected) {
  return (await request("PUT", `/api/sessions/${id}/lookup/entries/${index}`, { is_rejected: isRejected })).json();
}

/**
 * Mark a message of a conversation as misheard, or take it back.
 * @param {number} id - The session.
 * @param {number} messageId
 * @param {boolean} isMisheard
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function setMisheard(id, messageId, isMisheard) {
  return (await request("PUT", `/api/sessions/${id}/messages/${messageId}`, { is_misheard: isMisheard })).json();
}

/**
 * Mark a correction in the summary of a conversation as wrong, or take it back.
 * @param {number} id - The session.
 * @param {number} index - The position in the corrections.
 * @param {boolean} isRejected
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function rejectPhrase(id, index, isRejected) {
  return (await request("PUT", `/api/sessions/${id}/summary/corrections/${index}`, { is_rejected: isRejected })).json();
}

/**
 * Close a conversation with a learning summary.
 * @param {number} id - The session.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 * @returns {Promise<Object>} The session as in `getSession`, including the summary.
 */
export async function wrapUp(id, options) {
  return (await request("POST", `/api/sessions/${id}/summary`, undefined, options)).json();
}

/**
 * Delete the summary of a conversation, so that it can be continued.
 * @param {number} id - The session.
 * @returns {Promise<Object>} The session as in `getSession`.
 */
export async function resumeConversation(id) {
  return (await request("DELETE", `/api/sessions/${id}/summary`)).json();
}

/**
 * Recognize the speech in a recording.
 * @param {Blob} recording - The recording.
 * @returns {Promise<string>} The text.
 */
export async function transcribe(recording) {
  const form = new FormData();
  form.append("audio", recording, "recording");
  return (await (await request("POST", "/api/transcriptions", form)).json()).text;
}

/**
 * Load the audio of a message or a voice.
 * @param {string} url - The address in the API.
 * @returns {Promise<Blob>} The audio.
 */
export async function fetchAudio(url) {
  return (await request("GET", url)).blob();
}

/**
 * Send a chat message and call onEvent for every event of the streamed answer.
 * @param {number} id - Session id.
 * @param {string} content - Message text.
 * @param {File[]} files - Image attachments.
 * @param {(event: Object) => void} onEvent - Takes the events, see ChatEvent in web/payloads.py.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 */
export async function sendMessage(id, content, files, onEvent, options) {
  const form = new FormData();
  form.append("content", content);
  for (const file of files) form.append("images", await downscale(file));
  await readEvents(await request("POST", `/api/sessions/${id}/messages`, form, options), onEvent, options.signal);
}

/**
 * Request the answer to the last message of a chat again.
 * @param {number} id - The session.
 * @param {number} messageId - The message without an answer.
 * @param {(event: Object) => void} onEvent - As for `sendMessage`.
 * @param {{id: string, signal: AbortSignal}} options - To cancel it.
 */
export async function repeatMessage(id, messageId, onEvent, options) {
  const url = `/api/sessions/${id}/messages/${messageId}/answer`;
  await readEvents(await request("POST", url, undefined, options), onEvent, options.signal);
}

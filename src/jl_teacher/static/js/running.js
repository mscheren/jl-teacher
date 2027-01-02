// Requests that can take longer than their session is open, because the user can open another one in the meantime.
// A view draws its session from the state kept here, so nothing is lost when the user leaves and returns.

import { cancelRequest } from "./api.js";
import { showError } from "./dom.js";
import { t } from "./texts.js";

let finished = 0;
let others = 0;  // see tracked()
const requestsOfViews = [];  // the running requests by session id, one map per view

/**
 * An id for `options` in api.js. crypto.randomUUID() is missing on other devices, because it needs HTTPS.
 * @returns {string} The id.
 */
export function newId() {
  return Array.from(crypto.getRandomValues(new Uint32Array(4)), (part) => part.toString(16)).join("-");
}

/**
 * Whether a request of a session runs in any view.
 * @param {number|string} sessionId - The id as in `createRequests`.
 * @returns {boolean} True while it runs.
 */
export const isRunning = (sessionId) => requestsOfViews.some((running) => running.has(sessionId));

/**
 * Keep track of work that is no request of a session, for example an import.
 * @template T
 * @param {Promise<T>} work - The work.
 * @returns {Promise<T>} The same result.
 */
export async function tracked(work) {
  others += 1;
  try {
    return await work;
  } finally {
    others -= 1;
  }
}

/**
 * Whether a request of any view or other tracked work runs.
 * @returns {boolean} True while it runs.
 */
export const isAnyRunning = () => others > 0 || requestsOfViews.some((running) => running.size > 0);

/** Cancel the requests of all sessions, also on the server, before the page is left. */
export async function cancelAll() {
  const requests = requestsOfViews.flatMap((running) => Array.from(running.values()));
  await Promise.allSettled(requests.map(({ id }) => cancelRequest(id)));
}

/**
 * The number of finished requests.
 * @returns {number} If it changes while a session is loaded, the loaded data can be outdated.
 */
export const finishedRequests = () => finished;

/**
 * The requests of a view, at most one per session.
 * @param {{currentId: () => *}} app - See main.js. A page without sessions uses its name as the id.
 * @param {() => void} redraw - Draw the state of the open session. Shows a failure and returns its input to the user.
 * @returns {Object} Functions to start, cancel and query them.
 */
export function createRequests(app, redraw) {
  const running = new Map();  // session id -> {input, id, controller}
  requestsOfViews.push(running);
  const failed = new Map();  // session id -> {input, message, page}

  function end(sessionId) {
    running.delete(sessionId);
    finished += 1;
  }

  return {
    /** The input of the running request of a session, undefined if there is none. */
    running: (sessionId) => running.get(sessionId)?.input,

    /**
     * The last failure of a session as {input, message, page}, undefined if there is none or it was taken before.
     * The message is empty if the user cancelled the request.
     */
    takeFailure(sessionId) {
      const failure = failed.get(sessionId);
      failed.delete(sessionId);
      return failure;
    },

    /**
     * Send a request for the open session.
     * @param {number|string} sessionId
     * @param {*} input - What the request sends, for the view.
     * @param {(options: Object) => Promise<Object>} send - Takes the options for api.js.
     * @returns {Promise<Object|null>} The answer, or null if the request failed or was cancelled.
     */
    async run(sessionId, input, send) {
      const id = newId();
      const controller = new AbortController();
      running.set(sessionId, { input, id, controller });
      redraw();
      try {
        const answer = await send({ id, signal: controller.signal });
        end(sessionId);
        return answer;
      } catch (error) {
        end(sessionId);
        const message = controller.signal.aborted ? "" : error.message;
        failed.set(sessionId, { input, message, page: error.page });
        if (app.currentId() === sessionId) redraw();
        else if (message) showError(error);
        return null;
      }
    },

    /** Cancel the running request of the open session, unless the server has already stored its result. */
    async cancel() {
      const sessionId = app.currentId();
      const request = running.get(sessionId);
      if (!request) return;
      try {
        if (await cancelRequest(request.id)) request.controller.abort();
        else if (running.get(sessionId) === request) showError(t("error.already_done"));
      } catch (error) {
        showError(error);
      }
    },
  };
}

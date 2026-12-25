// Requests that can take longer than their session is open, because the user can open another one in the meantime.
// A view draws its session from the state kept here, so nothing is lost when the user leaves and returns.

import { showError } from "./dom.js";

let finished = 0;

/** The number of finished requests. If it changes while a session is loaded, the loaded data can be outdated. */
export const finishedRequests = () => finished;

/**
 * The requests of a view, at most one per session.
 * @param {Object} app - See main.js.
 * @param {() => void} redraw - Draw the state of the open session. Shows a failure and returns its input to the user.
 */
export function createRequests(app, redraw) {
  const running = new Map();  // session id -> input
  const failed = new Map();  // session id -> {input, message}

  function end(sessionId) {
    running.delete(sessionId);
    finished += 1;
  }

  return {
    /** The input of the running request of a session, undefined if there is none. */
    running: (sessionId) => running.get(sessionId),

    /** The last failure of a session as {input, message}, undefined if there is none or it was taken before. */
    takeFailure(sessionId) {
      const failure = failed.get(sessionId);
      failed.delete(sessionId);
      return failure;
    },

    /**
     * Send a request for the open session.
     * @param {number} sessionId
     * @param {*} input - What the request sends, for the view.
     * @param {() => Promise<Object>} send
     * @returns {Promise<Object|null>} The answer, or null if the request failed.
     */
    async run(sessionId, input, send) {
      running.set(sessionId, input);
      redraw();
      try {
        const answer = await send();
        end(sessionId);
        return answer;
      } catch (error) {
        end(sessionId);
        failed.set(sessionId, { input, message: error.message });
        if (app.currentId() === sessionId) redraw();
        else showError(error.message);
        return null;
      }
    },
  };
}

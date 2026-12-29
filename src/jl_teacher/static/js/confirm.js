// Questions that the user has to confirm. The Android app would show the address of the page above a native confirm().

import { $, freeToast } from "./dom.js";

const dialog = () => $("confirm");
let answer = null;  // resolves the open question

/** Close the dialog and answer the open question. Returns whether there was one. */
function settle(isConfirmed) {
  if (!answer) return false;
  const resolve = answer;
  answer = null;
  dialog().close();
  freeToast(dialog());
  resolve(isConfirmed);
  return true;
}

/**
 * Whether a question is open.
 * @returns {boolean} True until it is answered.
 */
export const isAsking = () => answer !== null;

/**
 * Decline the open question.
 * @returns {boolean} Whether there was one.
 */
export const cancelQuestion = () => settle(false);

/**
 * Ask the user to confirm an action. A question that is still open is declined.
 * @param {string} question - The text, with line breaks.
 * @param {string} action - Label of the button that confirms.
 * @returns {Promise<boolean>} Whether the user confirmed. Escape, a click outside and another address decline.
 */
export function askConfirm(question, action) {
  cancelQuestion();
  $("confirm-question").textContent = question;
  $("confirm-accept").textContent = action;
  dialog().showModal();
  return new Promise((resolve) => { answer = resolve; });
}

/** Wire up the dialog. */
export function initConfirm() {
  $("confirm-cancel").addEventListener("click", cancelQuestion);
  // Only the first click of a double click, because the next question can follow at the same place
  $("confirm-accept").addEventListener("click", (event) => { if (event.detail < 2) settle(true); });
  // The panel fills the dialog, so only a tap on the backdrop has the dialog itself as target
  dialog().addEventListener("click", (event) => { if (event.target === dialog()) cancelQuestion(); });
  // For Escape. The event arrives late, when the dialog can already show the next question.
  dialog().addEventListener("close", () => { if (!dialog().open) cancelQuestion(); });
  window.addEventListener("hashchange", cancelQuestion);
}

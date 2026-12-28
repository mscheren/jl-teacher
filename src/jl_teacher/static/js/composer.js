// Keyboard behaviour shared by all text inputs that send something.

import { isTouch } from "./device.js";
import { showError } from "./dom.js";
import { t } from "./texts.js";

/**
 * Enter sends, Shift+Enter writes a new line. With an on-screen keyboard Enter writes a new line and the button sends.
 * @param {HTMLTextAreaElement} input - The input.
 * @param {() => void} submit - Sends the content.
 */
export function submitOnEnter(input, submit) {
  input.addEventListener("keydown", (event) => {
    if (isTouch() || event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    submit();
  });
}

/**
 * Check the length of a text before it is sent. Shows an error if it is too long.
 * @param {string} text - The text.
 * @param {number} limit - See limits.js.
 * @param {import("./texts.js").TextKey} key - The error, with the values `limit` and `length`.
 * @returns {boolean} False if it is too long.
 */
export function checkLength(text, limit, key) {
  const { length } = Array.from(text.trim().normalize("NFC"));  // characters as counted by the server
  if (length > limit) showError(t(key, { limit, length }));
  return length <= limit;
}

/**
 * Placeholder text with the keys that work on this device.
 * @param {string} text - What to write.
 * @returns {string} On touch devices the text alone.
 */
export const inputHint = (text) => (isTouch() ? text : t("composer.keys", { text }));

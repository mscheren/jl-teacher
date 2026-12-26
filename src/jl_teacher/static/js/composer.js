// Keyboard behaviour shared by all text inputs that send something.

import { isTouch } from "./device.js";
import { showError } from "./dom.js";

/**
 * Enter sends, Shift+Enter writes a new line. With an on-screen keyboard Enter writes a new line and the button sends.
 * @param {HTMLTextAreaElement} input
 * @param {() => void} submit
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
 * @param {string} text
 * @param {number} limit - See limits.js.
 * @param {string} name - What the error calls the text.
 */
export function checkLength(text, limit, name) {
  const { length } = Array.from(text.trim().normalize("NFC"));  // characters as counted by the server
  if (length > limit) showError(`The ${name} must not be longer than ${limit} characters. It has ${length}.`);
  return length <= limit;
}

/** Placeholder text with the keys that work on this device. */
export const inputHint = (text) => (isTouch() ? text : `${text} (Enter to send, Shift+Enter for a new line)`);

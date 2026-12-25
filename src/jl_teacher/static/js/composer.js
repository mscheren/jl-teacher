// Keyboard behaviour shared by all text inputs that send something.

import { isTouch } from "./device.js";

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

/** Placeholder text with the keys that work on this device. */
export const inputHint = (text) => (isTouch() ? text : `${text} (Enter to send, Shift+Enter for a new line)`);

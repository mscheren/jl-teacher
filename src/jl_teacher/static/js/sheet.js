// Bottom sheet for touch devices, a native modal <dialog>: focus stays inside, Escape and a tap outside close it.

import { $ } from "./dom.js";

const sheet = () => $("sheet");

/**
 * Show the sheet.
 * @param {string} label - Accessible name.
 * @param {Array<Node>} children - Content below the close button.
 */
export function openSheet(label, children) {
  const dialog = sheet();
  dialog.setAttribute("aria-label", label);
  $("sheet-content").replaceChildren(...children);
  if (!dialog.open) dialog.showModal();
}

/**
 * Close the sheet.
 * @returns {boolean} Whether it was open.
 */
export function closeSheet() {
  const dialog = sheet();
  if (!dialog.open) return false;
  dialog.close();
  return true;
}

/** Wire up the sheet. */
export function initSheet() {
  $("sheet-close").addEventListener("click", closeSheet);
  // The panel fills the dialog, so only a tap on the backdrop has the dialog itself as target
  sheet().addEventListener("click", (event) => { if (event.target === sheet()) closeSheet(); });
}

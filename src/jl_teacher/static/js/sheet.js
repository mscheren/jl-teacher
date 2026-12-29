// Pop-up window, on touch devices a bottom sheet. A native modal <dialog>: focus stays inside, Escape and a click
// outside close it.

import { $ } from "./dom.js";

const sheet = () => $("sheet");
let onClosed = null;  // of the present content

/**
 * Whether the sheet is open.
 * @returns {boolean} True while it is shown.
 */
export const isSheetOpen = () => sheet().open;

/** Report once that the content was closed or replaced. */
function reportClosed() {
  const report = onClosed;
  onClosed = null;
  if (!isSheetOpen() && sheet().contains($("toast"))) document.body.append($("toast"));  // see showError()
  report?.();
}

/**
 * Show the sheet.
 * @param {string} label - Accessible name.
 * @param {Array<Node>} children - Content below the close button.
 * @param {() => void} [onClose] - Called once when the sheet is closed in any way or shows other content.
 */
export function openSheet(label, children, onClose) {
  const dialog = sheet();
  reportClosed();
  onClosed = onClose ?? null;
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
  reportClosed();
  return true;
}

/** Wire up the sheet. */
export function initSheet() {
  $("sheet-close").addEventListener("click", closeSheet);
  // The panel fills the dialog, so only a tap on the backdrop has the dialog itself as target
  sheet().addEventListener("click", (event) => { if (event.target === sheet()) closeSheet(); });
  // For Escape. The event arrives late, when the sheet can already show the next content.
  sheet().addEventListener("close", () => { if (!isSheetOpen()) reportClosed(); });
}
